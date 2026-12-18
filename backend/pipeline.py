"""Validate a dataset in a non-interactive local or CI pipeline."""

import argparse
import json
import sys
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

from .assessment import MAX_UPLOAD_BYTES, profile, read_table
from .optimization import optimize
from .protection import ProtectionConfig, export_csv, protect
from .utility import enforce_utility_requirement, evaluate_utility


class PipelinePolicy(BaseModel):
    roles: dict[str, Literal["direct", "quasi", "sensitive", "other"]]
    protection: ProtectionConfig


def evaluate_file(source, policy):
    with source.open("rb") as file:
        payload = file.read(MAX_UPLOAD_BYTES + 1)
    if len(payload) > MAX_UPLOAD_BYTES:
        raise ValueError(f"The dataset exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MiB input limit.")
    header, rows = read_table(source.name, payload)
    if set(policy.roles) != set(header):
        raise ValueError("The policy must classify every dataset column.")
    columns = profile(header, rows)
    for column in columns:
        column["role"] = policy.roles[column["name"]]
    config = policy.protection
    if config.min_utility_retention is not None and not config.utility_target:
        raise ValueError("Select a prediction target to require utility retention.")
    if config.optimize:
        config, report, protected_header, candidate = optimize(columns, rows, config)
    else:
        report, protected_header, candidate = protect(columns, rows, config)
    report["dataset_sha256"] = sha256(payload).hexdigest()
    report["method"] = config.method
    report["utility"] = evaluate_utility(columns, rows, config)
    enforce_utility_requirement(report, config.min_utility_retention)
    return report, export_csv(protected_header, candidate) if report["passed"] else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("policy", type=Path)
    parser.add_argument("output", type=Path, help="New directory for this run's artifacts")
    args = parser.parse_args()
    try:
        policy = PipelinePolicy.model_validate_json(args.policy.read_text())
        if args.output.exists():
            raise ValueError("Choose a new output directory for each pipeline run.")
        with redirect_stdout(sys.stderr):
            report, protected = evaluate_file(args.dataset, policy)
        args.output.mkdir(mode=0o700, parents=True)
        (args.output / "audit.json").write_text(json.dumps(report, indent=2) + "\n")
        if protected is not None:
            (args.output / "protected.csv").write_text(protected, newline="")
        print(f"{'Passed' if report['passed'] else 'Blocked'}. Audit: {args.output / 'audit.json'}")
        return 0 if report["passed"] else 2
    except (OSError, ValidationError, ValueError) as exc:
        print(f"Pipeline error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
