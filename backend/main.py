import csv
import hashlib
import io
import json
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter, time
from typing import Literal
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .assessment import MAX_COLUMNS, MAX_ROWS, MAX_UPLOAD_BYTES, assess, profile, read_table, suggest_primary_key, synthetic_table
from .automatic_linkage import InputTable, automatic_assessment
from .benchmarks import BENCHMARKS, benchmark_path, benchmark_profile
from .linkage import DEMO_PAIRS, LinkageConfig, assess_linkage, synthetic_pair
from .optimization import optimize
from .private_counts import EPSILON, QUERY_LIMIT, noisy_count
from .protection import ProtectionConfig, anjana_available, export_csv, protect
from .reporting import linkage_pdf, pdf_report
from .relationships import preserve_primary_key, validate_primary_key
from .utility import enforce_utility_requirement, evaluate_utility

@asynccontextmanager
async def lifespan(_app):
    with closing(connect()) as database, database:
        database.execute("""
            UPDATE protection_jobs SET status = 'interrupted', stage = 'Server restarted'
            WHERE status IN ('queued', 'running')
        """)
    yield


app = FastAPI(title="Blackout Shield", lifespan=lifespan)

# Configure CORS for production deployment
ALLOWED_ORIGINS = os.environ.get("ALLOWED_ORIGINS", "").split(",") if os.environ.get("ALLOWED_ORIGINS") else ["http://127.0.0.1:3000", "http://localhost:3000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

COOKIE = "blackout_workspace"
ACTIVE_WORKSPACE_COOKIE = "blackout_active_workspace"
DATA_DIR = Path(os.environ.get("BLACKOUT_DATA_DIR", ".blackout"))
DATA_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)


def connect():
    connection = sqlite3.connect(DATA_DIR / "workspace.sqlite3")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA secure_delete = ON")
    return connection


with closing(connect()) as database, database:
    database.execute("""
        CREATE TABLE IF NOT EXISTS datasets (
            id TEXT PRIMARY KEY,
            owner TEXT NOT NULL,
            summary TEXT NOT NULL,
            payload BLOB NOT NULL
        )
    """)
    database.execute("""
        CREATE TABLE IF NOT EXISTS linkage_assessments (
            id TEXT PRIMARY KEY,
            owner TEXT NOT NULL,
            target_id TEXT REFERENCES datasets(id) ON DELETE CASCADE,
            reference_id TEXT REFERENCES datasets(id) ON DELETE CASCADE,
            report TEXT NOT NULL,
            rows_csv TEXT NOT NULL,
            protected_csv TEXT
        )
    """)
    database.execute("""
        CREATE TABLE IF NOT EXISTS linkage_visit_releases (
            assessment_id TEXT PRIMARY KEY REFERENCES linkage_assessments(id) ON DELETE CASCADE,
            visits_csv TEXT NOT NULL
        )
    """)
    database.execute("""
        CREATE TABLE IF NOT EXISTS linkage_child_inputs (
            assessment_id TEXT PRIMARY KEY REFERENCES linkage_assessments(id) ON DELETE CASCADE,
            dataset_id TEXT NOT NULL REFERENCES datasets(id) ON DELETE CASCADE
        )
    """)
    database.execute("""
        CREATE TRIGGER IF NOT EXISTS delete_child_linkage_assessment
        BEFORE DELETE ON datasets
        BEGIN
            DELETE FROM linkage_assessments
            WHERE id IN (SELECT assessment_id FROM linkage_child_inputs WHERE dataset_id = OLD.id);
        END
    """)
    database.execute("""
        CREATE TABLE IF NOT EXISTS linkage_reference_inputs (
            assessment_id TEXT NOT NULL REFERENCES linkage_assessments(id) ON DELETE CASCADE,
            dataset_id TEXT NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
            PRIMARY KEY (assessment_id, dataset_id)
        )
    """)
    database.execute("""
        CREATE TRIGGER IF NOT EXISTS delete_additional_reference_assessment
        BEFORE DELETE ON datasets
        BEGIN
            DELETE FROM linkage_assessments
            WHERE id IN (SELECT assessment_id FROM linkage_reference_inputs WHERE dataset_id = OLD.id);
        END
    """)
    database.execute("CREATE INDEX IF NOT EXISTS datasets_owner ON datasets(owner)")
    database.execute("""
        CREATE TABLE IF NOT EXISTS protection_runs (
            dataset_id TEXT PRIMARY KEY REFERENCES datasets(id) ON DELETE CASCADE,
            report TEXT NOT NULL,
            protected_csv TEXT
        )
    """)
    database.execute("""
        CREATE TABLE IF NOT EXISTS protection_jobs (
            dataset_id TEXT PRIMARY KEY REFERENCES datasets(id) ON DELETE CASCADE,
            id TEXT NOT NULL,
            status TEXT NOT NULL,
            stage TEXT NOT NULL,
            error TEXT
        )
    """)
    database.execute("""
        CREATE TABLE IF NOT EXISTS protection_events (
            dataset_id TEXT NOT NULL REFERENCES protection_jobs(dataset_id) ON DELETE CASCADE,
            stage TEXT NOT NULL,
            recorded_at TEXT NOT NULL
        )
    """)
    database.execute("""
        CREATE TABLE IF NOT EXISTS protection_history (
            run_id TEXT PRIMARY KEY,
            dataset_id TEXT NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
            report TEXT NOT NULL
        )
    """)
    database.execute("CREATE INDEX IF NOT EXISTS history_dataset ON protection_history(dataset_id)")
    database.execute("""
        INSERT OR IGNORE INTO protection_history
        SELECT json_extract(report, '$.id'), dataset_id, report FROM protection_runs
    """)
    database.execute("""
        CREATE TABLE IF NOT EXISTS private_count_budget (
            owner TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            query_hash TEXT NOT NULL,
            answer INTEGER NOT NULL,
            PRIMARY KEY (owner, fingerprint, query_hash)
        )
    """)
    database.execute("""
        CREATE TABLE IF NOT EXISTS organizations (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            administrator TEXT NOT NULL
        )
    """)
    database.execute("""
        CREATE TABLE IF NOT EXISTS workspace_members (
            workspace TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            member TEXT NOT NULL,
            PRIMARY KEY (workspace, member)
        )
    """)
    database.execute("""
        CREATE TABLE IF NOT EXISTS workspace_invites (
            token_hash TEXT PRIMARY KEY,
            workspace TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            expires_at INTEGER NOT NULL
        )
    """)


class WorkspaceName(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class InviteCode(BaseModel):
    code: str = Field(min_length=20, max_length=120)


class CountQuery(BaseModel):
    column: str | None = Field(default=None, max_length=65535)
    value: str = Field(default="", max_length=4096)


class Classification(BaseModel):
    roles: dict[str, Literal["direct", "quasi", "sensitive", "other"]]
    primary_key: list[str] | None = Field(default=None, max_length=8)


class AutomaticLinkageRequest(BaseModel):
    dataset_ids: list[str] = Field(default_factory=list, max_length=7)
    synthetic_inputs: bool = False


def browser_identity(request):
    token = request.cookies.get(COOKIE, "")
    return hashlib.sha256(token.encode()).hexdigest() if token else None


def set_identity(response, request):
    token = secrets.token_urlsafe(32)
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https")
    return hashlib.sha256(token.encode()).hexdigest()


def workspace_owner(request):
    member = browser_identity(request)
    selected = request.cookies.get(ACTIVE_WORKSPACE_COOKIE)
    if member and selected:
        with closing(connect()) as database:
            accessible = database.execute(
                "SELECT 1 FROM workspace_members WHERE workspace = ? AND member = ?", (selected, member),
            ).fetchone()
        if accessible:
            return selected
    return member


def select_workspace(response, request, selected):
    if selected == "personal":
        response.delete_cookie(ACTIVE_WORKSPACE_COOKIE)
    else:
        response.set_cookie(ACTIVE_WORKSPACE_COOKIE, selected, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https")


@app.middleware("http")
async def protect_responses(request: Request, call_next):
    if request.method in {"POST", "PATCH", "DELETE"} and request.headers.get("x-blackout-workspace") != "1":
        return Response(status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


def load_dataset(dataset_id, request):
    return load_owned_dataset(dataset_id, workspace_owner(request))


def load_owned_dataset(dataset_id, owner):
    with closing(connect()) as database:
        row = database.execute(
            "SELECT summary, payload FROM datasets WHERE id = ? AND owner = ?",
            (dataset_id, owner),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Dataset not found in this workspace.")
    return json.loads(row["summary"]), row["payload"]


@app.get("/api/datasets")
def list_datasets(request: Request, response: Response):
    owner = workspace_owner(request)
    if not owner:
        set_identity(response, request)
        return []
    with closing(connect()) as database:
        records = database.execute(
            "SELECT summary FROM datasets WHERE owner = ? ORDER BY rowid DESC", (owner,)
        ).fetchall()
    return [json.loads(record["summary"]) for record in records]


def register(filename, source, purpose, context, payload, owner, benchmark=None):
    try:
        header, rows = read_table(filename, payload)
    except UnicodeDecodeError as exc:
        raise HTTPException(422, "Save the CSV as UTF-8 and upload it again.") from exc
    except (csv.Error, BadZipFile, InvalidFileException, ParseError, DefusedXmlException, IndexError, KeyError, TypeError):
        raise HTTPException(422, "The file could not be read as a valid CSV or XLSX dataset.") from None
    except ValueError as exc:
        # Workbook parsing errors can include original cell values.
        detail = str(exc) if str(exc).startswith(("Provide ", "Column headers ", "Row ", "The dataset ", "Choose ", "The expanded ")) else "The dataset could not be parsed."
        raise HTTPException(422, detail) from None
    columns = benchmark_profile(benchmark, header, rows) if benchmark else profile(header, rows)
    summary = {
        "id": f"BLK-{secrets.token_hex(6).upper()}", "filename": filename, "source": source,
        "purpose": purpose, "context": context, "rows": len(rows), "columns": columns,
        "duplicate_rows": len(rows) - len(set(map(tuple, rows))),
        "fingerprint": hashlib.sha256(payload).hexdigest(),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "confirmed": False, "assessment": assess(columns, rows),
        "benchmark": benchmark, "suggested_target": BENCHMARKS[benchmark]["target"] if benchmark else None,
    }
    with closing(connect()) as database, database:
        database.execute("INSERT INTO datasets VALUES (?, ?, ?, ?)",
                         (summary["id"], owner, json.dumps(summary), payload))
    return summary


@app.get("/api/benchmarks")
def list_benchmarks():
    return [{"id": key, "name": item["name"], "url": item["url"], "available": benchmark_path(key).is_file()}
            for key, item in BENCHMARKS.items()]


@app.get("/api/upload-limits")
def upload_limits():
    return {"bytes": MAX_UPLOAD_BYTES, "rows": MAX_ROWS, "columns": MAX_COLUMNS}


@app.post("/api/datasets/upload", status_code=201)
async def upload(
    request: Request,
    response: Response,
    source: Literal["upload", "synthetic", "benchmark"],
    purpose: Literal["research", "machine-learning", "data-sharing"],
    context: Literal["internal", "external", "public"],
    filename: str = Query(default="", max_length=255),
    benchmark: Literal["adult", "bank", "credit"] | None = None,
):
    owner = workspace_owner(request)
    token = None
    if not owner:
        token = secrets.token_urlsafe(32)
        owner = hashlib.sha256(token.encode()).hexdigest()
    if source == "synthetic":
        filename = "synthetic_health.csv"
        payload = synthetic_table()
    elif source == "benchmark":
        if benchmark is None:
            raise HTTPException(422, "Select a benchmark.")
        path = benchmark_path(benchmark)
        if not path.is_file():
            raise HTTPException(404, "Prepare this benchmark on the server before registering it.")
        filename = path.name
        payload = await run_in_threadpool(path.read_bytes)
    else:
        filename = Path(filename.replace(chr(92), "/")).name
        if Path(filename).suffix.lower() not in {".csv", ".xlsx"}:
            raise HTTPException(422, "Choose a CSV or XLSX file.")
        declared_size = request.headers.get("content-length", "")
        if declared_size.isdecimal() and int(declared_size) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"Choose a file up to {MAX_UPLOAD_BYTES // (1024 * 1024)} MiB.")
        data = bytearray()
        try:
            async for chunk in request.stream():
                if len(data) + len(chunk) > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, f"Choose a file up to {MAX_UPLOAD_BYTES // (1024 * 1024)} MiB.")
                data.extend(chunk)
        except ClientDisconnect:
            raise HTTPException(400, "The upload ended before the entire file arrived.") from None
        if declared_size.isdecimal() and len(data) != int(declared_size):
            raise HTTPException(400, "The upload ended before the entire file arrived.")
        payload = bytes(data)
    dataset = await run_in_threadpool(register, filename, source, purpose, context, payload, owner, benchmark if source == "benchmark" else None)
    if token:
        response.set_cookie(COOKIE, token, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https")
    return dataset


@app.get("/api/datasets/{dataset_id}")
def dataset_details(dataset_id: str, request: Request):
    summary, _ = load_dataset(dataset_id, request)
    return {**summary, "anjana_available": anjana_available(),
            "suggested_primary_key": suggest_primary_key(summary["columns"], summary["rows"])}


@app.get("/api/datasets/{dataset_id}/preview")
def preview(dataset_id: str, request: Request, offset: int = Query(0, ge=0), limit: int = Query(12, ge=1, le=50)):
    summary, payload = load_dataset(dataset_id, request)
    header, rows = read_table(summary["filename"], payload)
    hidden = [column["role"] == "direct" for column in summary["columns"]]
    return {"headers": header, "rows": [
        [None if redact else value for value, redact in zip(row, hidden)]
        for row in rows[offset:offset + limit]
    ]}


@app.patch("/api/datasets/{dataset_id}/classification")
def update_classification(dataset_id: str, body: Classification, request: Request):
    owner = workspace_owner(request)
    summary, payload = load_owned_dataset(dataset_id, owner)
    if set(body.roles) != {column["name"] for column in summary["columns"]}:
        raise HTTPException(422, "Provide a role for every column.")
    suggested = suggest_primary_key(summary["columns"], summary["rows"])
    primary_key = body.primary_key if body.primary_key is not None else summary.get("primary_key", suggested)
    roles = {**body.roles, **{name: "direct" for name in primary_key}}
    if summary["confirmed"] and summary.get("primary_key", None if suggested else []) == primary_key and all(
        column["role"] == roles[column["name"]] for column in summary["columns"]
    ):
        return summary
    original = json.dumps(summary)
    header, rows = read_table(summary["filename"], payload)
    if primary_key:
        try:
            validate_primary_key(header, rows, primary_key)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
    for column in summary["columns"]:
        column["role"] = roles[column["name"]]
    summary["primary_key"] = primary_key
    summary["confirmed"] = True
    summary["assessment"] = assess(summary["columns"], rows)
    with closing(connect()) as database, database:
        updated = database.execute("UPDATE datasets SET summary = ? WHERE id = ? AND owner = ? AND summary = ?",
                                   (json.dumps(summary), dataset_id, owner, original))
        if not updated.rowcount:
            raise HTTPException(409, "The dataset changed. Reload it before saving classifications.")
        database.execute("DELETE FROM protection_runs WHERE dataset_id = ?", (dataset_id,))
        database.execute("DELETE FROM protection_jobs WHERE dataset_id = ?", (dataset_id,))
        database.execute("""
            UPDATE linkage_assessments SET protected_csv = NULL
            WHERE target_id = ? OR reference_id = ?
                OR id IN (SELECT assessment_id FROM linkage_child_inputs WHERE dataset_id = ?)
                OR id IN (SELECT assessment_id FROM linkage_reference_inputs WHERE dataset_id = ?)
        """, (dataset_id, dataset_id, dataset_id, dataset_id))
    return summary


@app.delete("/api/datasets/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: str, request: Request):
    with closing(connect()) as database, database:
        deleted = database.execute("DELETE FROM datasets WHERE id = ? AND owner = ?",
                                   (dataset_id, workspace_owner(request)))
        if not deleted.rowcount:
            raise HTTPException(404, "Dataset not found in this workspace.")


@app.post("/api/datasets/{dataset_id}/protection")
def run_protection(dataset_id: str, config: ProtectionConfig, request: Request):
    return execute_protection(dataset_id, config, workspace_owner(request))


def transition_job(dataset_id, job_id, status, stage, error=None):
    if job_id is not None:
        with closing(connect()) as database, database:
            updated = database.execute(
                "UPDATE protection_jobs SET status = ?, stage = ?, error = ? WHERE dataset_id = ? AND id = ?",
                (status, stage, error, dataset_id, job_id),
            )
            if updated.rowcount:
                add_event(database, dataset_id, stage)


def add_event(database, dataset_id, stage):
    database.execute("INSERT INTO protection_events VALUES (?, ?, ?)",
                     (dataset_id, stage, datetime.now(timezone.utc).isoformat()))


def job_events(database, dataset_id):
    return [dict(row) for row in database.execute(
        "SELECT stage, recorded_at FROM protection_events WHERE dataset_id = ? ORDER BY rowid", (dataset_id,)
    )]


def execute_protection(dataset_id, config, owner, job_id=None):
    summary, payload = load_owned_dataset(dataset_id, owner)
    if not summary["confirmed"]:
        raise HTTPException(409, "Confirm column classifications before running protection.")
    transition_job(dataset_id, job_id, "running", "Reading dataset")
    original_header, rows = read_table(summary["filename"], payload)
    primary_key = summary.get("primary_key", suggest_primary_key(summary["columns"], summary["rows"]))
    columns = [{**column, "role": "direct"} if column["name"] in primary_key else column for column in summary["columns"]]
    started = perf_counter()
    if config.min_utility_retention is not None and not config.utility_target:
        raise HTTPException(422, "Select a prediction target to require utility retention.")
    try:
        if primary_key:
            validate_primary_key(original_header, rows, primary_key)
        transition_job(dataset_id, job_id, "running", "Comparing candidates" if config.optimize else "Applying protection")
        if config.optimize:
            config, report, header, candidate = optimize(columns, rows, config)
        else:
            report, header, candidate = protect(columns, rows, config)
        if config.utility_target:
            transition_job(dataset_id, job_id, "running", "Evaluating held-out utility")
        report["utility"] = evaluate_utility(columns, rows, config)
        if primary_key:
            header, candidate = preserve_primary_key(original_header, rows, header, candidate, primary_key, report)
        else:
            report["primary_key"] = None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    enforce_utility_requirement(report, config.min_utility_retention)
    report.update({
        "duration_seconds": perf_counter() - started,
        "id": secrets.token_hex(12),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "parameters": {
            "k": config.k, "l": config.l, "t": config.t,
            "method": config.method, "partition_scale": config.partition_scale,
            "max_risk": config.max_risk, "min_utility_retention": config.min_utility_retention,
            "suppression_percent": config.suppression_percent,
            "generalizations": [
                {"column": name, "width": rule.width, "prefix": rule.prefix, "collapse": rule.collapse,
                 "mapped_categories": len(rule.categories)}
                for name, rule in config.generalizations.items()
            ],
        },
    })
    transition_job(dataset_id, job_id, "running", "Saving validation and audit")
    protected_csv = export_csv(header, candidate) if report["passed"] else None
    with closing(connect()) as database, database:
        database.execute("BEGIN IMMEDIATE")
        current = database.execute("SELECT summary FROM datasets WHERE id = ? AND owner = ?",
                                   (dataset_id, owner)).fetchone()
        if not current or json.loads(current["summary"]) != summary:
            raise HTTPException(409, "The dataset or its classifications changed. Reload and retry.")
        job = database.execute("SELECT id, status FROM protection_jobs WHERE dataset_id = ?", (dataset_id,)).fetchone()
        if job_id is not None and (job is None or job["id"] != job_id):
            raise HTTPException(409, "This execution was replaced or invalidated.")
        if job_id is None and job and job["status"] in ("queued", "running"):
            raise HTTPException(409, "A background protection run is already active.")
        if job_id is not None:
            add_event(database, dataset_id, "Validation complete")
            report["events"] = job_events(database, dataset_id)
        database.execute("""
            INSERT INTO protection_runs VALUES (?, ?, ?)
            ON CONFLICT(dataset_id) DO UPDATE SET report = excluded.report, protected_csv = excluded.protected_csv
        """, (dataset_id, json.dumps(report), protected_csv))
        database.execute("INSERT INTO protection_history VALUES (?, ?, ?)",
                         (report["id"], dataset_id, json.dumps(report)))
        if job_id is not None:
            database.execute("UPDATE protection_jobs SET status = 'complete', stage = 'Validation complete' WHERE id = ?", (job_id,))
    return report


def execute_job(dataset_id, config, owner, job_id):
    try:
        execute_protection(dataset_id, config, owner, job_id)
    except HTTPException as exc:
        transition_job(dataset_id, job_id, "failed", "Execution failed", str(exc.detail))
    except Exception:
        transition_job(dataset_id, job_id, "failed", "Execution failed", "The protection run could not finish.")


@app.post("/api/datasets/{dataset_id}/jobs", status_code=202)
def submit_job(dataset_id: str, config: ProtectionConfig, request: Request, background: BackgroundTasks):
    owner = workspace_owner(request)
    job_id = secrets.token_hex(12)
    with closing(connect()) as database, database:
        database.execute("BEGIN IMMEDIATE")
        dataset = database.execute("SELECT summary FROM datasets WHERE id = ? AND owner = ?",
                                   (dataset_id, owner)).fetchone()
        if dataset is None:
            raise HTTPException(404, "Dataset not found in this workspace.")
        if not json.loads(dataset["summary"])["confirmed"]:
            raise HTTPException(409, "Confirm column classifications before running protection.")
        prior = database.execute("SELECT status FROM protection_jobs WHERE dataset_id = ?", (dataset_id,)).fetchone()
        if prior and prior["status"] in ("queued", "running"):
            raise HTTPException(409, "A protection run is already active.")
        database.execute("""
            INSERT INTO protection_jobs VALUES (?, ?, 'queued', 'Queued', NULL)
            ON CONFLICT(dataset_id) DO UPDATE SET id = excluded.id, status = 'queued', stage = 'Queued', error = NULL
        """, (dataset_id, job_id))
        database.execute("DELETE FROM protection_events WHERE dataset_id = ?", (dataset_id,))
        add_event(database, dataset_id, "Queued")
        events = job_events(database, dataset_id)
    background.add_task(execute_job, dataset_id, config, owner, job_id)
    return {"id": job_id, "status": "queued", "stage": "Queued", "error": None, "events": events}


@app.get("/api/datasets/{dataset_id}/jobs")
def job_details(dataset_id: str, request: Request):
    with closing(connect()) as database:
        row = database.execute("""
            SELECT j.id, j.status, j.stage, j.error FROM datasets d
            LEFT JOIN protection_jobs j ON j.dataset_id = d.id WHERE d.id = ? AND d.owner = ?
        """, (dataset_id, workspace_owner(request))).fetchone()
        if row is None:
            raise HTTPException(404, "Dataset not found in this workspace.")
        return {**dict(row), "events": job_events(database, dataset_id)} if row["id"] else None


def load_protection(dataset_id, request, *, include_export=False):
    fields = "p.report, p.protected_csv" if include_export else "p.report"
    with closing(connect()) as database:
        row = database.execute(f"""
            SELECT {fields} FROM datasets d LEFT JOIN protection_runs p ON p.dataset_id = d.id
            WHERE d.id = ? AND d.owner = ?
        """, (dataset_id, workspace_owner(request))).fetchone()
    if row is None:
        raise HTTPException(404, "Dataset not found in this workspace.")
    return row


@app.get("/api/datasets/{dataset_id}/protection")
def protection_report(dataset_id: str, request: Request):
    report = load_protection(dataset_id, request)["report"]
    return json.loads(report) if report else None


@app.get("/api/datasets/{dataset_id}/release/{run_id}")
def download_protected(dataset_id: str, run_id: str, request: Request):
    row = load_protection(dataset_id, request, include_export=True)
    report = json.loads(row["report"]) if row["report"] else None
    if not report or report["id"] != run_id or not report["passed"] or row["protected_csv"] is None:
        raise HTTPException(409, "Protected export requires a current passing run.")
    return Response(row["protected_csv"], media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{dataset_id}-protected.csv"'})


@app.get("/api/datasets/{dataset_id}/exports/{kind}")
def export_report(dataset_id: str, kind: Literal["audit", "summary"], request: Request):
    saved = load_protection(dataset_id, request)["report"]
    if not saved:
        raise HTTPException(409, "Run protection before exporting audit material.")
    report = json.loads(saved)
    if kind == "audit":
        content = {"dataset_id": dataset_id, "protection": report}
    else:
        metrics = report["metrics"] or {}
        content = {
            "release_passed": report["passed"], "records_retained": report["output_rows"],
            "suppression_percent": report["suppression_percent"],
            "minimum_k": metrics.get("minimum_k"), "average_matching_risk": metrics.get("average_risk"),
            "maximum_matching_risk": metrics.get("maximum_risk"), "checks": report["checks"],
            "primary_key": report.get("primary_key"),
            "method_note": "Results apply to selected variables and configured thresholds.",
        }
    return Response(json.dumps(content, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{dataset_id}-{kind}.json"'})


@app.get("/api/datasets/{dataset_id}/reports/{kind}")
def download_pdf(dataset_id: str, kind: Literal["initial", "final"], request: Request):
    # Read the dataset summary and latest run together so the report uses a consistent snapshot.
    with closing(connect()) as database:
        row = database.execute("""
            SELECT d.summary, p.report FROM datasets d LEFT JOIN protection_runs p ON p.dataset_id = d.id
            WHERE d.id = ? AND d.owner = ?
        """, (dataset_id, workspace_owner(request))).fetchone()
    if row is None:
        raise HTTPException(404, "Dataset not found in this workspace.")
    if kind == "final" and not row["report"]:
        raise HTTPException(409, "Run protection before downloading a final report.")
    report = json.loads(row["report"]) if kind == "final" else None
    return Response(pdf_report(json.loads(row["summary"]), report), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{dataset_id}-{kind}.pdf"'})



@app.get("/api/history")
def run_history(request: Request, offset: int = Query(0, ge=0, le=1_000_000)):
    with closing(connect()) as database:
        rows = database.execute("""
            SELECT d.id AS dataset_id, json_extract(d.summary, '$.filename') AS filename, h.run_id,
                   json_extract(h.report, '$.created_at') AS created_at,
                   coalesce(json_extract(h.report, '$.parameters.method'), 'fixed') AS method,
                   json_extract(h.report, '$.passed') AS passed,
                   json_extract(h.report, '$.metrics.average_risk') AS risk,
                   json_extract(h.report, '$.utility.f1_retention') AS utility,
                   json_extract(h.report, '$.id') = json_extract(p.report, '$.id') AS current
            FROM protection_history h JOIN datasets d ON h.dataset_id = d.id
            LEFT JOIN protection_runs p ON d.id = p.dataset_id
            WHERE d.owner = ? ORDER BY h.rowid DESC LIMIT 26 OFFSET ?
        """, (workspace_owner(request), offset)).fetchall()
    return {"items": [dict(row) for row in rows[:25]], "has_more": len(rows) > 25}


@app.get("/api/history/{run_id}")
def archived_run(run_id: str, request: Request):
    with closing(connect()) as database:
        row = database.execute("""
            SELECT h.dataset_id, h.report FROM protection_history h JOIN datasets d ON h.dataset_id = d.id
            WHERE h.run_id = ? AND d.owner = ?
        """, (run_id, workspace_owner(request))).fetchone()
    if row is None:
        raise HTTPException(404, "Run not found in this workspace.")
    return Response(json.dumps({"dataset_id": row["dataset_id"], "protection": json.loads(row["report"])}, indent=2),
                    media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{row["dataset_id"]}-run.json"'})


def count_budget(database, owner, fingerprint):
    spent = database.execute(
        "SELECT count(*) FROM private_count_budget WHERE owner = ? AND fingerprint = ?",
        (owner, fingerprint),
    ).fetchone()[0]
    return {"queries_remaining": QUERY_LIMIT - spent, "epsilon_per_query": EPSILON,
            "epsilon_spent": spent * EPSILON, "epsilon_budget": QUERY_LIMIT * EPSILON}


@app.get("/api/datasets/{dataset_id}/private-count")
def private_count_status(dataset_id: str, request: Request):
    owner = workspace_owner(request)
    with closing(connect()) as database:
        dataset = database.execute("SELECT summary FROM datasets WHERE id = ? AND owner = ?",
                                   (dataset_id, owner)).fetchone()
        if dataset is None:
            raise HTTPException(404, "Dataset not found in this workspace.")
        return count_budget(database, owner, json.loads(dataset["summary"])["fingerprint"])


@app.post("/api/datasets/{dataset_id}/private-count")
def query_private_count(dataset_id: str, query: CountQuery, request: Request):
    owner = workspace_owner(request)
    summary, payload = load_owned_dataset(dataset_id, owner)
    if not summary["confirmed"]:
        raise HTTPException(409, "Confirm classifications before running a private count.")
    if query.column is None and query.value:
        raise HTTPException(422, "Select a column to count matching rows.")
    if query.column is not None and not any(
        column["name"] == query.column and column["role"] != "direct" for column in summary["columns"]
    ):
        raise HTTPException(422, "Select a classified non-identifier column.")
    fingerprint = summary["fingerprint"]
    query_hash = hashlib.sha256(query.model_dump_json().encode()).hexdigest()
    with closing(connect()) as database, database:
        database.execute("BEGIN IMMEDIATE")
        current = database.execute("SELECT summary FROM datasets WHERE id = ? AND owner = ?",
                                   (dataset_id, owner)).fetchone()
        if current is None or json.loads(current["summary"]) != summary:
            raise HTTPException(409, "The dataset or its classifications changed. Reload and retry.")
        key = (owner, fingerprint, query_hash)
        cached = database.execute(
            "SELECT answer FROM private_count_budget WHERE owner = ? AND fingerprint = ? AND query_hash = ?",
            key,
        ).fetchone()
        budget = count_budget(database, owner, fingerprint)
        if cached is not None:
            return {**budget, "count": cached["answer"], "cached": True}
        if not budget["queries_remaining"]:
            raise HTTPException(429, "This dataset has used its private count budget.")
        if query.column is None:
            exact = summary["rows"]
        else:
            header, rows = read_table(summary["filename"], payload)
            index = header.index(query.column)
            exact = sum(row[index] == query.value for row in rows)
        answer = noisy_count(exact)
        database.execute("INSERT INTO private_count_budget VALUES (?, ?, ?, ?)", (*key, answer))
        return {**count_budget(database, owner, fingerprint), "count": answer, "cached": False}



@app.get("/api/workspaces")
def workspaces(request: Request):
    member = browser_identity(request)
    if not member:
        return {"active": "personal", "organizations": []}
    with closing(connect()) as database:
        rows = database.execute("""
            SELECT o.id, o.name, o.administrator = ? AS administrator FROM organizations o
            JOIN workspace_members m ON m.workspace = o.id WHERE m.member = ? ORDER BY o.name, o.id
        """, (member, member)).fetchall()
    active = workspace_owner(request)
    return {"active": "personal" if active == member else active, "organizations": [dict(row) for row in rows]}


@app.post("/api/workspaces", status_code=201)
def create_workspace(body: WorkspaceName, request: Request, response: Response):
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Enter a workspace name.")
    member = browser_identity(request) or set_identity(response, request)
    workspace = f"org-{secrets.token_hex(16)}"
    with closing(connect()) as database, database:
        database.execute("INSERT INTO organizations VALUES (?, ?, ?)", (workspace, name, member))
        database.execute("INSERT INTO workspace_members VALUES (?, ?)", (workspace, member))
    select_workspace(response, request, workspace)
    return {"id": workspace, "name": name}


@app.post("/api/workspaces/{workspace}/activate")
def activate_workspace(workspace: str, request: Request, response: Response):
    member = browser_identity(request)
    if workspace != "personal":
        with closing(connect()) as database:
            allowed = database.execute(
                "SELECT 1 FROM workspace_members WHERE workspace = ? AND member = ?", (workspace, member)
            ).fetchone()
        if not allowed:
            raise HTTPException(404, "Workspace not found.")
    select_workspace(response, request, workspace)
    return {"active": workspace}


@app.post("/api/workspaces/{workspace}/invites", status_code=201)
def create_workspace_invite(workspace: str, request: Request):
    member = browser_identity(request)
    code = secrets.token_urlsafe(32)
    expires = int(time()) + 3600
    with closing(connect()) as database, database:
        permitted = database.execute("SELECT 1 FROM organizations WHERE id = ? AND administrator = ?",
                                     (workspace, member)).fetchone()
        if not permitted:
            raise HTTPException(404, "Workspace not found.")
        database.execute("DELETE FROM workspace_invites WHERE expires_at <= ?", (int(time()),))
        database.execute("INSERT INTO workspace_invites VALUES (?, ?, ?)",
                         (hashlib.sha256(code.encode()).hexdigest(), workspace, expires))
    return {"code": code, "expires_at": expires}


@app.post("/api/workspaces/join")
def join_workspace(body: InviteCode, request: Request, response: Response):
    member = browser_identity(request)
    code = hashlib.sha256(body.code.strip().encode()).hexdigest()
    with closing(connect()) as database, database:
        database.execute("BEGIN IMMEDIATE")
        invitation = database.execute(
            "SELECT workspace FROM workspace_invites WHERE token_hash = ? AND expires_at > ?", (code, int(time()))
        ).fetchone()
        if invitation is None:
            raise HTTPException(404, "This invite is invalid, expired, or already used.")
        member = member or set_identity(response, request)
        workspace = invitation["workspace"]
        database.execute("INSERT OR IGNORE INTO workspace_members VALUES (?, ?)", (workspace, member))
        database.execute("DELETE FROM workspace_invites WHERE token_hash = ?", (code,))
    select_workspace(response, request, workspace)
    return {"active": workspace}



def linkage_inputs(config, request, response, *, ensure_owner=True):
    child = None
    additional = []
    child_name = "visits.csv"
    owner = workspace_owner(request)
    columns = None
    original_summaries = ()
    primary_key = ["patient_id"]
    if config.target_id is None and config.reference_id is None:
        if config.additional_references:
            raise HTTPException(422, "Choose a registered target and first reference before adding references.")
        if config.relationship:
            raise HTTPException(422, "Use the built-in visits option for the synthetic demo.")
        if ensure_owner:
            owner = owner or set_identity(response, request)
        target, reference, truth = synthetic_pair()
        config = config.model_copy(update={"pairs": DEMO_PAIRS, "utility_target": "diagnosis"})
        target_name, reference_name = "Synthetic hospital", "Synthetic voter-list reference"
    else:
        if not config.target_id or not config.reference_id or config.target_id == config.reference_id:
            raise HTTPException(422, "Choose two different registered datasets.")
        if not config.synthetic_inputs:
            raise HTTPException(422, "Confirm that both linkage inputs are synthetic.")
        target_summary, target_payload = load_owned_dataset(config.target_id, owner)
        reference_summary, reference_payload = load_owned_dataset(config.reference_id, owner)
        primary_key = target_summary.get("primary_key", suggest_primary_key(target_summary["columns"], target_summary["rows"]))
        if not target_summary["confirmed"] or not reference_summary["confirmed"]:
            raise HTTPException(409, "Confirm the column classifications for both datasets first.")
        columns = target_summary["columns"], reference_summary["columns"]
        original_summaries = (target_summary, reference_summary)
        if target_summary["source"] == "benchmark" or reference_summary["source"] == "benchmark":
            raise HTTPException(422, "Use synthetic inputs for linkage and run benchmarks separately.")
        target_name, reference_name = target_summary["filename"], reference_summary["filename"]
        target = read_table(target_name, target_payload)
        reference = read_table(reference_name, reference_payload)
        truth = None
        input_ids = {config.target_id, config.reference_id}
        for entry in config.additional_references:
            if entry.dataset_id in input_ids:
                raise HTTPException(422, "Every target and reference dataset must be different.")
            input_ids.add(entry.dataset_id)
            summary, payload = load_owned_dataset(entry.dataset_id, owner)
            if summary["source"] == "benchmark" or not summary["confirmed"]:
                raise HTTPException(422, "Choose a confirmed synthetic dataset for each reference.")
            name = summary["filename"]
            additional.append((name, read_table(name, payload), entry.pairs, summary["columns"]))
            original_summaries += (summary,)
        if config.relationship:
            child_id = config.relationship.child_id
            if child_id in input_ids:
                raise HTTPException(422, "Choose a separate synthetic child dataset.")
            child_summary, child_payload = load_owned_dataset(child_id, owner)
            if child_summary["source"] == "benchmark" or not child_summary["confirmed"]:
                raise HTTPException(422, "Choose a confirmed synthetic child dataset.")
            child = (*read_table(child_summary["filename"], child_payload), child_summary["columns"])
            child_name = child_summary["filename"]
            original_summaries += (child_summary,)
    return owner, target, reference, truth, config, columns, original_summaries, target_name, reference_name, child, child_name, additional, primary_key


@app.post("/api/linkage/preview")
def preview_linkage(config: LinkageConfig, request: Request, response: Response):
    _, target, reference, truth, config, columns, _, _, _, child, _, additional, primary_key = linkage_inputs(config, request, response, ensure_owner=False)
    try:
        return assess_linkage(target, reference, config, truth, columns=columns, child=child, preview=True, additional=additional, primary_key=primary_key)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.post("/api/linkage", status_code=201)
def run_linkage(config: LinkageConfig, request: Request, response: Response):
    owner, target, reference, truth, config, columns, original_summaries, target_name, reference_name, child, child_name, additional, primary_key = linkage_inputs(config, request, response)
    try:
        report, rows, header, protected, visits = assess_linkage(target, reference, config, truth, columns=columns, child=child, additional=additional, primary_key=primary_key)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return save_linkage_result(owner, config, report, rows, header, protected, visits, original_summaries,
                               target_name, reference_name, child_name)


@app.post("/api/linkage/automatic", status_code=201)
def run_automatic_linkage(body: AutomaticLinkageRequest, request: Request, response: Response):
    owner = workspace_owner(request)
    summaries = []
    inputs = []
    truth = None
    if not body.dataset_ids:
        owner = owner or set_identity(response, request)
        target, reference, truth = synthetic_pair()
        inputs = [InputTable(None, "Synthetic hospital", target, profile(*target), ["patient_id"], True, "diagnosis"),
                  InputTable(None, "Synthetic voter-list reference", reference, profile(*reference), [], True)]
    else:
        if not body.synthetic_inputs:
            raise HTTPException(422, "Confirm that all uploaded linkage inputs contain synthetic records.")
        if len(body.dataset_ids) < 2 or len(set(body.dataset_ids)) != len(body.dataset_ids):
            raise HTTPException(422, "Choose at least two different datasets.")
        for dataset_id in body.dataset_ids:
            summary, payload = load_owned_dataset(dataset_id, owner)
            if summary["source"] == "benchmark":
                raise HTTPException(422, "Use synthetic files for linkage and run approved benchmarks separately.")
            table = read_table(summary["filename"], payload)
            primary_key = summary.get("primary_key", suggest_primary_key(summary["columns"], summary["rows"]))
            inputs.append(InputTable(dataset_id, summary["filename"], table, summary["columns"], primary_key,
                                     summary["confirmed"], summary.get("suggested_target")))
            summaries.append(summary)
    try:
        config, report, rows, header, protected, visits, reference_name, child_name = automatic_assessment(inputs[0], inputs[1:], demo_truth=truth)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return save_linkage_result(owner, config, report, rows, header, protected, visits, summaries,
                               inputs[0].name, reference_name, child_name)


def save_linkage_result(owner, config, report, rows, header, protected, visits, original_summaries,
                        target_name, reference_name, child_name):
    report.update({
        "id": secrets.token_hex(12), "target": target_name, "reference": reference_name,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "parameters": {"k": config.k, "l": config.l, "t": config.t, "suppression_limit": config.suppression_limit},
        "release_available": report["passed"],
    })
    all_pairs = [*config.pairs, *(pair for source in config.additional_references for pair in source.pairs)]
    if "automatic" not in report and all(not pair.rule.categories and not pair.rule.collapse for pair in all_pairs):
        report["configuration"] = config.model_dump()
    if report["reference_results"]:
        report["reference_results"][0]["reference"] = reference_name
    if report["relationship"]:
        report["relationship"]["child_dataset"] = child_name
    audit_header = ["target_row", "baseline_candidates", "protected_candidates", "baseline_risk", "protected_risk", "status", "changed_columns"]
    with closing(connect()) as database, database:
        database.execute("BEGIN IMMEDIATE")
        for summary in original_summaries:
            current = database.execute(
                "SELECT summary FROM datasets WHERE id = ? AND owner = ?", (summary["id"], owner)
            ).fetchone()
            if not current or json.loads(current["summary"]) != summary:
                raise HTTPException(409, "A selected dataset changed. Run the assessment again.")
        database.execute("INSERT INTO linkage_assessments VALUES (?, ?, ?, ?, ?, ?, ?)", (
            report["id"], owner, config.target_id, config.reference_id, json.dumps(report),
            export_csv(audit_header, rows), export_csv(header, protected) if report["passed"] else None,
        ))
        recorded_ids = {config.target_id, config.reference_id, config.relationship.child_id if config.relationship else None}
        database.executemany(
            "INSERT INTO linkage_reference_inputs VALUES (?, ?)",
            [(report["id"], summary["id"]) for summary in original_summaries if summary["id"] not in recorded_ids],
        )
        if config.relationship:
            database.execute("INSERT INTO linkage_child_inputs VALUES (?, ?)",
                             (report["id"], config.relationship.child_id))
        if visits is not None and report["passed"]:
            database.execute("INSERT INTO linkage_visit_releases VALUES (?, ?)",
                             (report["id"], export_csv(*visits)))
    return report


@app.get("/api/linkage")
def linkage_history(request: Request, offset: int = Query(0, ge=0, le=1_000_000)):
    with closing(connect()) as database:
        rows = database.execute("""
            SELECT id, json_extract(report, '$.target') AS target,
                   json_extract(report, '$.reference') AS reference,
                   json_extract(report, '$.created_at') AS created_at,
                   json_extract(report, '$.passed') AS passed,
                   json_extract(report, '$.risk_drop') AS risk_drop,
                   protected_csv IS NOT NULL AS release_available
            FROM linkage_assessments WHERE owner = ? ORDER BY rowid DESC LIMIT 26 OFFSET ?
        """, (workspace_owner(request), offset)).fetchall()
    return {"items": [dict(row) for row in rows[:25]], "has_more": len(rows) > 25}


@app.get("/api/linkage/{assessment_id}")
def linkage_details(assessment_id: str, request: Request):
    with closing(connect()) as database:
        row = database.execute("""
            SELECT report, protected_csv IS NOT NULL AS release_available
            FROM linkage_assessments WHERE id = ? AND owner = ?
        """, (assessment_id, workspace_owner(request))).fetchone()
    if row is None:
        raise HTTPException(404, "This saved assessment is unavailable in the current workspace.")
    return {**json.loads(row["report"]), "release_available": bool(row["release_available"])}


@app.get("/api/linkage/{assessment_id}/{kind}")
def export_linkage(assessment_id: str, kind: Literal["report", "risk", "protected"], request: Request):
    with closing(connect()) as database:
        result = database.execute("""
            SELECT a.report, a.rows_csv, a.protected_csv, v.visits_csv FROM linkage_assessments a
            LEFT JOIN linkage_visit_releases v ON v.assessment_id = a.id
            WHERE a.id = ? AND a.owner = ?
        """, (assessment_id, workspace_owner(request))).fetchone()
    if result is None:
        raise HTTPException(404, "Assessment not found in this workspace.")
    if kind == "protected" and result["protected_csv"] is None:
        raise HTTPException(409, "The assessment did not pass its protection checks.")
    if kind == "report":
        body, media, suffix = linkage_pdf(json.loads(result["report"])), "application/pdf", "pdf"
    elif kind == "protected" and result["visits_csv"] is not None:
        archive = io.BytesIO()
        with ZipFile(archive, "w") as package:
            relation = json.loads(result["report"])["relationship"]
            package.writestr("parent.csv" if "parent_key" in relation else "hospital.csv", result["protected_csv"])
            package.writestr("child.csv" if "parent_key" in relation else "visits.csv", result["visits_csv"])
        body, media, suffix = archive.getvalue(), "application/zip", "zip"
    else:
        body, media, suffix = result["rows_csv" if kind == "risk" else "protected_csv"], "text/csv", "csv"
    return Response(body, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="blackout-{assessment_id}-{kind}.{suffix}"',
    })
