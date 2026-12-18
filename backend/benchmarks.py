"""Prepare local benchmark archives or compare methods using prepared datasets."""

import argparse
import csv
import io
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

from .assessment import assess, profile, read_table
from .optimization import optimize
from .protection import ProtectionConfig
from .utility import compare_count_queries, evaluate_utility


BENCHMARKS = {
    "adult": {
        "name": "UCI Adult Census", "filename": "adult_census.csv", "target": "income",
        "url": "https://archive.ics.uci.edu/dataset/2/adult",
        "quasi": {"age", "occupation", "education", "marital_status", "race", "sex", "native_country"},
        "sensitive": {"income", "capital_gain", "capital_loss"},
    },
    "credit": {
        "name": "UCI Credit Card Default", "filename": "credit_default.csv", "target": "default_payment",
        "url": "https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients",
        "quasi": {"AGE", "SEX", "EDUCATION", "MARRIAGE"},
        "sensitive": {"LIMIT_BAL", "default_payment"},
    },
    "bank": {
        "name": "UCI Bank Marketing", "filename": "bank_marketing.csv", "target": "y",
        "url": "https://archive.ics.uci.edu/dataset/222/bank+marketing",
        "quasi": {"age", "job", "marital", "education"},
        "sensitive": {"balance", "default", "loan", "housing", "y"},
    },
}
ADULT_HEADER = [
    "age", "workclass", "fnlwgt", "education", "education_num", "marital_status", "occupation",
    "relationship", "race", "sex", "capital_gain", "capital_loss", "hours_per_week", "native_country", "income",
]


def benchmark_dir():
    return Path(os.environ.get("BLACKOUT_DATA_DIR", ".blackout")) / "benchmarks"


def benchmark_path(key):
    return benchmark_dir() / BENCHMARKS[key]["filename"]


def benchmark_profile(key, header, rows):
    columns = profile(header, rows)
    spec = BENCHMARKS[key]
    for column in columns:
        if column["name"] in spec["quasi"]:
            column["role"] = "quasi"
        elif column["name"] in spec["sensitive"]:
            column["role"] = "sensitive"
    return columns


def read_member(archive, name):
    entry = archive.getinfo(name)
    if entry.file_size > 10_000_000:
        raise ValueError(f"{name} exceeds the benchmark size limit.")
    return archive.read(entry)


def convert(key, archive):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    if key == "adult":
        writer.writerow(ADULT_HEADER)
        # Use the official training file. The application makes its own fixed split.
        source = read_member(archive, "adult.data").decode("utf-8")
        for row in csv.reader(io.StringIO(source), skipinitialspace=True):
            if row:
                writer.writerow(["" if value.strip() == "?" else value.strip() for value in row])
    elif key == "credit":
        import xlrd

        workbooks = [name for name in archive.namelist() if name.lower().endswith(".xls")]
        if len(workbooks) != 1:
            raise ValueError("Expected one legacy XLS workbook in the official credit archive.")
        workbook = xlrd.open_workbook(file_contents=read_member(archive, workbooks[0]))
        sheet = workbook.sheet_by_index(0)
        if sheet.ncols != 25 or not 3 <= sheet.nrows <= 50002:
            raise ValueError("The credit benchmark workbook has an unexpected layout.")
        labels = [str(value).strip() for value in sheet.row_values(1)]
        if labels[0] != "ID" or "AGE" not in labels or "default" not in labels[-1].lower():
            raise ValueError("The credit benchmark workbook has unexpected column headers.")
        labels[-1] = "default_payment"
        writer.writerow(labels)
        for index in range(2, sheet.nrows):
            writer.writerow([int(value) if isinstance(value, float) and value.is_integer() else value
                             for value in sheet.row_values(index)])
    else:
        if "bank.zip" in archive.namelist():
            with ZipFile(io.BytesIO(read_member(archive, "bank.zip"))) as nested:
                source = read_member(nested, "bank-full.csv")
        else:
            source = read_member(archive, "bank-full.csv")
        writer.writerows(csv.reader(io.StringIO(source.decode("utf-8")), delimiter=";"))
    payload = output.getvalue().encode("utf-8")
    header, _ = read_table(BENCHMARKS[key]["filename"], payload)
    if BENCHMARKS[key]["target"] not in header:
        raise ValueError("The benchmark is missing its classification target.")
    return payload


def prepare(key, archive_path):
    with ZipFile(archive_path) as archive:
        payload = convert(key, archive)
    destination = benchmark_path(key)
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, delete=False) as output:
        output.write(payload)
    Path(output.name).replace(destination)
    return destination


def compare(key):
    header, rows = read_table(BENCHMARKS[key]["filename"], benchmark_path(key).read_bytes())
    columns = benchmark_profile(key, header, rows)
    target = BENCHMARKS[key]["target"]
    config = ProtectionConfig(k=5, suppression_percent=10, utility_target=target, optimize=True)
    chosen, report, protected_header, candidate = optimize(columns, rows, config)
    return {
        "benchmark": key, "rows": len(rows), "target": target,
        "baseline_risk": assess(columns, rows)["average_risk"],
        "rows_retained": report["output_rows"],
        "protected_risk": (report["metrics"] or {}).get("average_risk"),
        "minimum_k": (report["metrics"] or {}).get("minimum_k"),
        "selection": report["optimization"], "final_validation": report["checks"],
        "held_out_utility": evaluate_utility(columns, rows, chosen),
        "query_error": compare_count_queries(
            header, rows, protected_header, candidate,
            {column["name"] for column in columns if column["role"] == "quasi"},
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("prepare")
    importer.add_argument("benchmark", choices=BENCHMARKS)
    importer.add_argument("archive", type=Path)
    evaluation = commands.add_parser("compare")
    evaluation.add_argument("benchmark", choices=BENCHMARKS)
    args = parser.parse_args()
    if args.command == "prepare":
        print(prepare(args.benchmark, args.archive))
    else:
        with redirect_stdout(sys.stderr):
            result = compare(args.benchmark)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
