import csv
import io
import re
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_WORKBOOK_BYTES = 150 * 1024 * 1024
MAX_ROWS = 50_000
MAX_COLUMNS = 100


def read_table(filename: str, payload: bytes):
    extension = Path(filename).suffix.lower()
    if extension == ".csv":
        source = io.StringIO(payload.decode("utf-8-sig"), newline="")
        return normalize(csv.reader(source, strict=True))
    if extension == ".xlsx":
        with ZipFile(io.BytesIO(payload)) as archive:
            entries = archive.infolist()
            if len(entries) > 1000 or sum(item.file_size for item in entries) > MAX_WORKBOOK_BYTES:
                raise ValueError("The expanded workbook exceeds the size limit.")
        workbook = load_workbook(io.BytesIO(payload), read_only=True, data_only=True, keep_links=False)
        try:
            sheet = workbook.worksheets[0]
            sheet.reset_dimensions()
            return normalize(sheet.values, pad_rows=True)
        finally:
            workbook.close()
    raise ValueError("Choose a CSV or XLSX file.")


def normalize(table, *, pad_rows=False):
    records = iter(table)
    header = [cell_text(value) for value in next(records, [])]
    if not 1 <= len(header) <= MAX_COLUMNS:
        raise ValueError(f"Provide between 1 and {MAX_COLUMNS} columns.")
    if not all(header) or len(set(header)) != len(header):
        raise ValueError("Column headers must be non-empty and unique.")
    rows = []
    for line, record in enumerate(records, start=2):
        if line > MAX_ROWS + 1:
            raise ValueError(f"Provide at most {MAX_ROWS:,} data rows.")
        values = [cell_text(value) for value in record]
        if not any(values):
            continue
        if pad_rows and len(values) < len(header):
            values.extend([""] * (len(header) - len(values)))
        if len(values) != len(header):
            raise ValueError(f"Row {line} has a different number of fields than the header.")
        rows.append(values)
    if not rows:
        raise ValueError("The dataset needs at least one data row.")
    return header, rows


def cell_text(value):
    return "" if value is None else str(value).strip()


def suggest_role(name):
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if slug in {"id", "name", "address", "ssn", "passport", "dob"} or set(slug.split("_")) & {
        "id", "name", "email", "phone", "ssn", "passport"
    }:
        return "direct"
    if slug in {"age", "birth_year", "birth_date", "zip", "zip_code", "postal_code", "pin_code",
                "occupation", "job", "sex", "gender", "race", "ethnicity", "city", "region",
                "state", "country", "education", "marital_status"}:
        return "quasi"
    if slug in {"diagnosis", "income", "salary", "readmitted", "condition", "treatment", "balance"}:
        return "sensitive"
    return "other"


def profile(header, rows):
    columns = []
    for name, values in zip(header, zip(*rows)):
        populated = [value for value in values if value]
        kind = "text"
        if populated and all(re.fullmatch(r"[+-]?\d+", value) for value in populated):
            kind = "integer"
        elif populated and all(re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", value) for value in populated):
            kind = "numeric"
        columns.append({
            "name": name, "type": kind, "role": suggest_role(name),
            "missing": len(rows) - len(populated), "distinct": len(set(populated)),
        })
    return columns


def suggest_primary_key(columns, row_count):
    candidates = []
    for column in columns:
        name = re.sub(r"[^a-z0-9]+", "_", column["name"].lower()).strip("_")
        if (name == "id" or name.endswith("_id")) and column["distinct"] == row_count and not column["missing"]:
            candidates.append(column["name"])
    exact = [name for name in candidates if name.lower() == "id"]
    return exact if len(exact) == 1 else candidates if len(candidates) == 1 else []


def assess(columns, rows):
    quasi = [index for index, column in enumerate(columns) if column["role"] == "quasi"]
    sensitive = [(index, column["name"]) for index, column in enumerate(columns) if column["role"] == "sensitive"]
    direct = [column["name"] for column in columns if column["role"] == "direct"]
    classes = defaultdict(list)
    if quasi:
        for row in rows:
            classes[tuple(row[index] for index in quasi)].append(row)
    counts = Counter(map(len, classes.values()))
    total = len(rows)
    minimum_k = min(counts, default=None)
    disclosure = []
    for index, name in sensitive if classes else []:
        overall = Counter(row[index] for row in rows)
        min_l = total
        max_t = 0.0
        for group in classes.values():
            local = Counter(row[index] for row in group)
            min_l = min(min_l, len(local) - ("" in local))
            local_distance = sum(abs(count / len(group) - overall[value] / total) for value, count in local.items())
            missing_mass = 1 - sum(overall[value] for value in local) / total
            max_t = max(max_t, min(1.0, (local_distance + missing_mass) / 2))
        disclosure.append({"column": name, "minimum_l": min_l, "maximum_t": max_t})

    findings = []
    if direct:
        findings.append({"severity": "critical", "title": "Direct identifiers flagged",
                         "detail": f"{len(direct)} columns are classified as direct identifiers. Review and remove them before sharing.",
                         "columns": direct})
    if not classes:
        findings.append({"severity": "review", "title": "Matching risk needs quasi-identifiers",
                         "detail": "Review column classifications to define a matching scenario.", "columns": []})
    if counts[1]:
        findings.append({"severity": "high", "title": "Unique record combinations",
                         "detail": f"{counts[1]:,} records have a quasi-identifier combination that occurs once. Consider generalization or suppression.",
                         "columns": [columns[index]["name"] for index in quasi]})
    exposed = [item["column"] for item in disclosure if item["minimum_l"] == 1]
    if exposed:
        findings.append({"severity": "high", "title": "Sensitive groups with a single observed value",
                         "detail": "At least one equivalence class has a single distinct non-missing value for each listed attribute.",
                         "columns": exposed})
    return {
        "average_risk": len(classes) / total if classes else None,
        "maximum_risk": 1 / minimum_k if minimum_k else None,
        "unique_fraction": counts[1] / total if classes else None,
        "high_risk_fraction": sum(size * count for size, count in counts.items() if size < 5) / total if classes else None,
        "minimum_k": minimum_k,
        "distribution": [{"size": size, "groups": counts[size], "records": size * counts[size]} for size in sorted(counts)],
        "disclosure": disclosure,
        "findings": findings,
    }


def synthetic_table():
    header = ["patient_id", "age", "region", "occupation", "diagnosis", "readmitted"]
    rows = []
    conditions = ["Asthma", "Migraine", "Type 2 diabetes", "Hypertension"]
    for cohort in range(48):
        age = 21 + cohort
        region = ["North", "East", "South", "West"][cohort % 4]
        occupation = ["Retail", "Education", "Administration"][cohort % 3]
        for member in range(1 + cohort % 12):
            diagnosis = conditions[(cohort + (member if cohort % 4 else 0)) % 4]
            rows.append([f"SYN-{len(rows) + 1:04d}", str(age), region, occupation, diagnosis, str(member % 3 == 0)])
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(header)
    writer.writerows(rows)
    return output.getvalue().encode()
