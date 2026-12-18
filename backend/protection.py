import csv
import io
import re
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_FLOOR
from functools import partial
from importlib.util import find_spec
from typing import Literal

from pydantic import BaseModel, Field

from .assessment import assess
from .partition import fit_partition


def anjana_available():
    return find_spec("anjana") is not None and find_spec("pycanon") is not None


class Generalization(BaseModel):
    width: int = Field(default=0, ge=0, le=1_000_000)
    prefix: int = Field(default=0, ge=0, le=100)
    categories: dict[str, str] = Field(default_factory=dict, max_length=200)
    collapse: bool = False


class ProtectionConfig(BaseModel):
    method: Literal["fixed", "adaptive", "anjana"] = "fixed"
    partition_scale: int = Field(default=1, ge=1, le=8)
    optimize: bool = False
    k: int = Field(default=5, ge=2, le=50_000)
    l: int | None = Field(default=None, ge=2, le=50_000)
    t: float | None = Field(default=None, ge=0, le=1)
    suppression_percent: float = Field(default=10, ge=0, le=100)
    max_risk: float | None = Field(default=None, ge=0, le=1)
    min_utility_retention: float | None = Field(default=None, ge=0, le=1)
    utility_target: str | None = Field(default=None, max_length=65535)
    utility_model: Literal["logistic", "forest"] = "logistic"
    generalizations: dict[str, Generalization] = Field(default_factory=dict, max_length=100)


def generalize(value, rule):
    if rule.collapse:
        return "*"
    if not value:
        return value
    if rule.prefix:
        return value[:rule.prefix] + "*" if len(value) > rule.prefix else value
    if rule.width:
        if not re.fullmatch(r"[+-]?(?:\d{1,14}(?:\.\d{0,10})?|\.\d{1,10})", value):
            raise ValueError("Numeric intervals require plain decimal values of up to 14 whole digits and 10 decimal places.")
        width = Decimal(rule.width)
        start = int((Decimal(value) / width).to_integral_value(rounding=ROUND_FLOOR)) * rule.width
        return f"[{start}, {start + rule.width})"
    return rule.categories.get(value, value)


def too_little_diversity(group, sensitive, minimum):
    return any(len({row[index] for row in group if row[index]}) < minimum for index in sensitive)


def fit_hierarchy(rows, columns, quasi, rules, config):
    if not anjana_available():
        raise ValueError("ANJANA requires the project dependencies on Python 3.11 or 3.12.")
    import pandas as pd
    from anjana.anonymity._k_anonymity import k_anonymity_inner

    names = [columns[index]["name"] for index in quasi]
    hierarchy = {}
    levels = {}
    for index in quasi:
        name = columns[index]["name"]
        manual = rules.get(index)
        if manual and (manual.width or manual.prefix or manual.categories or manual.collapse):
            levels[index] = [manual]
        elif columns[index]["type"] in ("numeric", "integer"):
            widths = [Generalization(width=width) for width in (5, 10, 20)]
            if all(not row[index] or re.fullmatch(r"[+-]?(?:\d{1,14}(?:\.\d{0,10})?|\.\d{1,10})", row[index]) for row in rows):
                levels[index] = widths
            else:
                levels[index] = []
        else:
            levels[index] = []
        if not levels[index] or not levels[index][-1].collapse:
            levels[index].append(Generalization(collapse=True))
        values = sorted({row[index] for row in rows})
        hierarchy[name] = {0: values, **{
            level: [generalize(value, rule) for value in values]
            for level, rule in enumerate(levels[index], 1)
        }}

    frame = pd.DataFrame(rows, columns=[column["name"] for column in columns])
    _, _, selected = k_anonymity_inner(frame, [], names, config.k, config.suppression_percent, hierarchy)
    fitted = {
        index: levels[index][selected[columns[index]["name"]] - 1]
        for index in quasi if selected.get(columns[index]["name"], 0) > 0
    }
    return partial(rule_replacements, rules=fitted), set(fitted)


def rule_replacements(row, rules):
    return {index: generalize(row[index], rule) for index, rule in rules.items()}


def prepare_candidate(columns, rows, config, *, suppress=True, partition=None):
    kept = [(index, column) for index, column in enumerate(columns) if column["role"] != "direct"]
    protected_columns = [column for _, column in kept]
    quasi = [index for index, column in enumerate(protected_columns) if column["role"] == "quasi"]
    sensitive = [index for index, column in enumerate(protected_columns) if column["role"] == "sensitive"]
    if not quasi:
        raise ValueError("Confirm at least one quasi-identifier before running protection.")
    if (config.l is not None or config.t is not None) and not sensitive:
        raise ValueError("Select at least one sensitive attribute to validate L or T.")
    if set(config.generalizations) - {protected_columns[index]["name"] for index in quasi}:
        raise ValueError("Only quasi-identifiers can be generalized.")
    rules = {index: config.generalizations[protected_columns[index]["name"]]
             for index in quasi if protected_columns[index]["name"] in config.generalizations}
    for index, rule in rules.items():
        if sum(map(bool, (rule.width, rule.prefix, rule.collapse, rule.categories))) > 1:
            raise ValueError("Choose one generalization method per column.")
        if rule.width and protected_columns[index]["type"] not in ("integer", "numeric"):
            raise ValueError("Numeric intervals can only be applied to numeric columns.")
        if any(not value.strip() or len(value) > 200 for value in rule.categories.values()):
            raise ValueError("Category replacements must contain between 1 and 200 characters.")

    if config.method == "adaptive":
        if rules:
            raise ValueError("Adaptive partitioning determines its own generalizations.")
        if partition is None:
            inputs = [[row[index] for index, _ in kept] for row in rows]
            tree, keys = fit_partition(inputs, protected_columns, quasi, config.k * config.partition_scale)
            partition = partial(tree.transform, keys=keys), set(quasi)
    elif config.method == "anjana" and partition is None:
        inputs = [[row[index] for index, _ in kept] for row in rows]
        partition = fit_hierarchy(inputs, protected_columns, quasi, rules, config)

    groups = defaultdict(list)
    transformed = []
    changes = Counter()
    for offset, source in enumerate(rows):
        row = [source[index] for index, _ in kept]
        replacements = (
            partition[0](row) if partition else rule_replacements(row, rules)
        )
        for index, replacement in replacements.items():
            changes[index] += replacement != row[index]
            row[index] = replacement
        transformed.append(row)
        if suppress:
            groups[tuple(row[index] for index in quasi)].append(offset)

    excluded = set()
    for offsets in groups.values():
        if len(offsets) < config.k or (
            config.l is not None and too_little_diversity(
                [transformed[offset] for offset in offsets], sensitive, config.l
            )
        ):
            excluded.update(offsets)

    candidate = [row for offset, row in enumerate(transformed) if offset not in excluded]
    return protected_columns, candidate, changes, excluded, partition


def suppressed_ranges(offsets):
    ranges = []
    for position in sorted(offset + 1 for offset in offsets):
        if ranges and position == ranges[-1][1] + 1:
            ranges[-1][1] = position
        else:
            ranges.append([position, position])
    return ranges


def protect(columns, rows, config):
    protected_columns, candidate, changes, excluded, fitted = prepare_candidate(columns, rows, config)
    metrics = assess(protected_columns, candidate) if candidate else None
    suppression = 100 * len(excluded) / len(rows)
    checks = [
        {"label": "Non-empty protected dataset", "passed": bool(candidate)},
        {"label": "Direct identifiers removed", "passed": all(c["role"] != "direct" for c in protected_columns)},
        {"label": f"Suppression at or below {config.suppression_percent:g}%", "passed": suppression <= config.suppression_percent},
        {"label": f"K at or above {config.k}", "passed": bool(metrics and metrics["minimum_k"] >= config.k)},
    ]
    if metrics and anjana_available():
        import pandas as pd
        from pycanon.anonymity import k_anonymity

        names = [column["name"] for column in protected_columns]
        quasi = [column["name"] for column in protected_columns if column["role"] == "quasi"]
        verified = int(k_anonymity(pd.DataFrame(candidate, columns=names), quasi))
        checks.append({"label": "Minimum K agrees with pyCANON", "passed": verified == metrics["minimum_k"]})
    if config.max_risk is not None:
        checks.append({"label": f"Maximum matching risk at or below {config.max_risk:.1%}",
                       "passed": bool(metrics and metrics["maximum_risk"] <= config.max_risk + 1e-12)})
    if config.l is not None:
        checks.append({"label": f"Distinct L at or above {config.l}",
                       "passed": bool(metrics and all(d["minimum_l"] >= config.l for d in metrics["disclosure"]))})
    if config.t is not None:
        checks.append({"label": f"Total variation distance at or below {config.t:g}",
                       "passed": bool(metrics and all(d["maximum_t"] <= config.t + 1e-12 for d in metrics["disclosure"]))})
    actions = [{"column": c["name"], "action": "removed", "changed_cells": len(rows)}
               for c in columns if c["role"] == "direct"]
    actions.extend({"column": column["name"], "action": "generalized" if changes[index] else "retained",
                    "changed_cells": changes[index]} for index, column in enumerate(protected_columns))

    report = {
        "input_rows": len(rows), "output_rows": len(candidate), "suppressed_rows": len(excluded),
        "suppression_percent": suppression, "checks": checks, "passed": all(c["passed"] for c in checks),
        "metrics": metrics, "actions": actions, "suppressed_ranges": suppressed_ranges(excluded),
        "fitted_columns": [column["name"] for index, column in enumerate(protected_columns) if fitted and index in fitted[1]],
    }
    return report, [column["name"] for column in protected_columns], candidate


def spreadsheet_cell(value):
    # Prefix existing apostrophes too, preserving distinct strings after escaping.
    if value.startswith("'") or (
        value.lstrip().startswith(("=", "+", "-", "@")) and not re.fullmatch(r"[+-]\d+(?:\.\d+)?", value)
    ) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def export_csv(header, rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(map(spreadsheet_cell, header))
    writer.writerows(map(spreadsheet_cell, row) for row in rows)
    return output.getvalue()
