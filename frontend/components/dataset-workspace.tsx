"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Dataset, mutation, pct, type Preview, type Role, roles } from "./api";
import { Metrics, Section } from "./ui";

type View = "inspect" | "risk" | "report";

function Profile({ dataset, onSave }: { dataset: Dataset; onSave: (dataset: Dataset) => void }) {
  const [draft, setDraft] = useState<Record<string, Role>>({});
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  const base = `datasets/${dataset.id}`;

  async function save() {
    setBusy(true);
    setMessage("");
    setError("");
    try {
      const selected = Object.fromEntries(dataset.columns.map(column => [
        column.name, Object.hasOwn(draft, column.name) ? draft[column.name] : column.role,
      ]));
      onSave(await api<Dataset>(`${base}/classification`, {
        method: "PATCH", headers: { ...mutation, "Content-Type": "application/json" },
        body: JSON.stringify({ roles: selected }),
      }));
      setDraft({});
      setMessage("Classification confirmed. The assessment has been recalculated.");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!window.confirm(`Delete ${dataset.filename} and its assessment from this workspace?`)) return;
    setBusy(true);
    setError("");
    try {
      await api(base, { method: "DELETE", headers: mutation });
      router.push("/workspace");
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return <>
    <Section title="Column classification">
      <p>Review the suggested roles. The matching-risk calculation uses the columns marked as quasi-identifiers.</p>
      <div className="table-scroll"><table><thead><tr><th>Column</th><th>Type</th><th>Distinct</th><th>Missing</th><th>Role</th></tr></thead>
        <tbody>{dataset.columns.map(column => <tr key={column.name}><th>{column.name}</th><td>{column.type}</td><td>{column.distinct}</td><td>{column.missing}</td>
          <td><select disabled={busy} aria-label={`Role for ${column.name}`} value={Object.hasOwn(draft, column.name) ? draft[column.name] : column.role}
            onChange={event => setDraft({ ...draft, [column.name]: event.target.value as Role })}>
            {Object.entries(roles).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select></td>
        </tr>)}</tbody>
      </table></div>
      <div className="actions">
        <button className="button" disabled={busy} onClick={save}>Confirm classification</button>
        <Link className="button secondary" href={`/workspace/${dataset.id}/risk`}>View risk →</Link>
      </div>
      {message && <p role="status">{message}</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </Section>
    <PreviewTable key={JSON.stringify(dataset.columns.map(column => column.role))} dataset={dataset} />
    <Section title="Dataset storage"><button className="button secondary" disabled={busy} onClick={remove}>Delete dataset</button></Section>
  </>;
}

function PreviewTable({ dataset }: { dataset: Dataset }) {
  const [preview, setPreview] = useState<Preview>();
  const [error, setError] = useState("");
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState(false);
  const limit = 12;
  useEffect(() => {
    if (!open) return;
    const request = new AbortController();
    api<Preview>(`datasets/${dataset.id}/preview?offset=${offset}&limit=${limit}`, { signal: request.signal })
      .then(setPreview).catch((err: Error) => { if (!request.signal.aborted) setError(err.message); });
    return () => request.abort();
  }, [dataset, offset, open]);

  return <Section title="Data preview">
    <p>{dataset.duplicate_rows.toLocaleString()} duplicate rows. Direct identifiers are redacted in the preview.</p>
    <button className="button secondary" aria-expanded={open} onClick={() => { setOpen(!open); setPreview(undefined); setError(""); }}>{open ? "Close preview" : "Open preview"}</button>
    {open && error && <p className="error" role="alert">{error}</p>}
    {open && !preview && !error && <p role="status">Loading preview…</p>}
    {open && preview && <><div className="table-scroll"><table><thead><tr>{preview.headers.map(name => <th key={name}>{name}</th>)}</tr></thead>
      <tbody>{preview.rows.map((row, index) => <tr key={offset + index}>{row.map((value, column) =>
        <td key={preview.headers[column]}>{value === null ? <span className="redaction wide" aria-label="Redacted" /> : value || "—"}</td>)}</tr>)}</tbody>
    </table></div><div className="actions">
      <button className="button secondary" disabled={offset === 0} onClick={() => { setPreview(undefined); setOffset(offset - limit); }}>Previous</button>
      <span className="micro">{offset + 1}–{offset + preview.rows.length} / {dataset.rows}</span>
      <button className="button secondary" disabled={offset + limit >= dataset.rows} onClick={() => { setPreview(undefined); setOffset(offset + limit); }}>Next</button>
    </div></>}
  </Section>;
}

function Risk({ dataset }: { dataset: Dataset }) {
  const result = dataset.assessment;
  const largest = Math.max(...result.distribution.map(item => item.records), 1);
  return <>
    <Metrics items={[["Average matching risk", pct(result.average_risk)], ["Maximum matching risk", pct(result.maximum_risk)], ["Minimum K", result.minimum_k ?? "—"]]} />
    <Section title="Privacy findings">
      {result.findings.length === 0 && <p>The configured checks produced no findings.</p>}
      {result.findings.map(finding => <details className="finding" key={finding.title} open>
        <summary><span className={`severity ${finding.severity}`}>{finding.severity}</span>{finding.title}</summary>
        <p>{finding.detail}</p>{finding.columns.length > 0 && <p className="micro">{finding.columns.join(" / ")}</p>}
      </details>)}
    </Section>
    <Section title="Record distinguishability">
      <p>{pct(result.unique_fraction)} unique records · {pct(result.high_risk_fraction)} in groups smaller than 5</p>
      <p className="micro">CLASS SIZE / RECORD COUNT</p>
      {result.distribution.map(({ size, groups, records }) => <div className="bar-row" key={size}>
        <span>{size}</span><meter value={records} max={largest} aria-label={`Records in classes of size ${size}`} /><span>{records} / {groups} groups</span>
      </div>)}
    </Section>
    {result.disclosure.length > 0 && <Section title="Sensitive attribute disclosure">
      <div className="table-scroll"><table><thead><tr><th>Column</th><th>Minimum distinct L</th><th>Maximum distance (T)</th></tr></thead><tbody>
        {result.disclosure.map(item => <tr key={item.column}><th>{item.column}</th><td>{item.minimum_l}</td><td>{pct(item.maximum_t)}</td></tr>)}
      </tbody></table></div>
      <p>T uses total variation distance on categorical values. Missing values are excluded from distinct L and treated as a category for T.</p>
    </Section>}
  </>;
}

export default function DatasetWorkspace({ id, view }: { id: string; view: View }) {
  const [dataset, setDataset] = useState<Dataset>();
  const [error, setError] = useState("");
  const root = `/workspace/${id}`;
  const titles = { inspect: "Dataset inspector", risk: "Privacy risk intelligence", report: "Initial privacy assessment" };
  useEffect(() => {
    const request = new AbortController();
    api<Dataset>(`datasets/${id}`, { signal: request.signal }).then(setDataset).catch((err: Error) => {
      if (!request.signal.aborted) setError(err.message);
    });
    return () => request.abort();
  }, [id]);
  return <main className={`content ${view === "report" ? "document" : ""}`}>
    <nav className="workflow" aria-label="Dataset workflow">
      <Link href="/workspace/new">01 Register</Link>
      {([["inspect", "02 Inspect", "inspect"], ["risk", "03 Assess", "risk"], ["report", "04 Report", "reports/initial"]] as const)
        .map(([key, label, path]) => <Link aria-current={key === view ? "page" : undefined} key={key} href={`${root}/${path}`}>{label}</Link>)}
      <Link href={`${root}/protect`}>05 Protect</Link>
      <Link href={`${root}/reports/final`}>06 Final report</Link>
    </nav>
    <div className="title-row">
      <div><p className="micro">{view === "report" ? "REPORT 01 / CONFIDENTIAL" : id}</p>
        <h1>{titles[view]}</h1>{dataset && <p className="dataset-name">{dataset.filename}</p>}</div>
      {view === "risk" && dataset && <Link className="button" href={`${root}/reports/initial`}>View initial report →</Link>}
      {view === "report" && dataset && <a className="button print-control" href={`/api/datasets/${id}/reports/initial`}>Download PDF ↓</a>}
    </div>
    {error && <p className="error" role="alert">{error}</p>}
    {!dataset && !error && <p role="status">Loading dataset…</p>}
    {dataset && view === "inspect" && <>
      <Metrics items={[["Records", dataset.rows.toLocaleString()], ["Columns", dataset.columns.length], ["Source", dataset.source]]} />
      <Profile dataset={dataset} onSave={setDataset} />
    </>}
    {dataset && view !== "inspect" && <>
      {view === "report" && <Section title="Dataset and assessment scope">
        <p>{dataset.rows.toLocaleString()} records · {dataset.columns.length} columns · {dataset.duplicate_rows} duplicate rows · {dataset.columns.reduce((sum, column) => sum + column.missing, 0)} missing cells</p>
        <p>{dataset.confirmed ? "Column classifications confirmed." : "Preliminary assessment. Review the suggested classifications."} Purpose: {dataset.purpose.replace(/-/g, " ")}. Release context: {dataset.context}.</p>
        <p className="micro fingerprint">{dataset.id} / {dataset.source} / SHA-256 {dataset.fingerprint}</p>
      </Section>}
      <Risk dataset={dataset} />
      {view === "report" && <><Section title="Column profile">
        <div className="table-scroll"><table><thead><tr><th>Column</th><th>Role</th><th>Distinct</th><th>Missing</th></tr></thead>
          <tbody>{dataset.columns.map(column => <tr key={column.name}><th>{column.name}</th><td>{roles[column.role]}</td><td>{column.distinct}</td><td>{column.missing}</td></tr>)}</tbody>
        </table></div>
      </Section><Section title="Assumptions and sharing limitations">
        <p>Matching risk is estimated as the reciprocal of the equivalence-class size within this dataset. The estimate depends on the selected attributes. Missing quasi-identifier values are grouped together.</p>
        <p>Before sharing or migrating data, review what identifying information recipients could combine with it and who can access the destination. This assessment measures the registered dataset and leaves external linkage and destination controls unmeasured.</p>
      </Section></>}
    </>}
  </main>;
}
