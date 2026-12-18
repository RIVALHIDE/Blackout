"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, pct } from "../../../components/api";

type Run = {
  run_id: string; dataset_id: string; filename: string; method: string;
  created_at: string; passed: boolean; current: boolean | null;
  risk: number | null; utility: number | null;
};
type History = { items: Run[]; has_more: boolean };
type LinkageRun = {
  id: string; target: string; reference: string; created_at: string | null;
  passed: boolean; release_available: boolean; risk_drop: number | null;
};
type LinkageHistory = { items: LinkageRun[]; has_more: boolean };

export default function HistoryPage() {
  const [offset, setOffset] = useState(0);
  const [linkageOffset, setLinkageOffset] = useState(0);
  const [linkages, setLinkages] = useState<LinkageHistory>();
  const [linkageError, setLinkageError] = useState("");
  const [retry, setRetry] = useState(0);
  const [history, setHistory] = useState<History>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    api<History>(`history?offset=${offset}`, { signal: controller.signal }).then(setHistory).catch((err: Error) => {
      if (!controller.signal.aborted) setError(err.message);
    });
    return () => controller.abort();
  }, [offset, retry]);

  useEffect(() => {
    const controller = new AbortController();
    api<LinkageHistory>(`linkage?offset=${linkageOffset}`, { signal: controller.signal })
      .then(setLinkages).catch((err: Error) => {
        if (!controller.signal.aborted) setLinkageError(err.message);
      });
    return () => controller.abort();
  }, [linkageOffset, retry]);

  function turnLinkage(next: number) {
    setLinkages(undefined);
    setLinkageError("");
    setLinkageOffset(next);
  }

  function turn(next: number) {
    setHistory(undefined);
    setError("");
    setOffset(next);
  }

  return <main className="content">
    <p className="micro">SYSTEM / RECORDS</p><h1>Experiment history</h1>
    {(error || linkageError) && <button type="button" className="button secondary" onClick={() => {
      setError(""); setLinkageError(""); setRetry(value => value + 1);
    }}>Retry loading history</button>}
    <section className="ruled" aria-labelledby="linkage-history">
      <h2 id="linkage-history">Cross-dataset comparisons</h2>
      {linkageError && <p className="error" role="alert">{linkageError}</p>}
      {!linkages && !linkageError && <p role="status">Loading saved comparisons…</p>}
      {linkages?.items.length === 0 && <p>No saved comparisons on this page. <Link href="/workspace/linkage">Compare datasets →</Link></p>}
      {!!linkages?.items.length && <ul className="saved-run-list">{linkages.items.map(run => <li key={run.id}>
        <div>
          <Link href={`/workspace/linkage/${run.id}`}><strong>{run.target}</strong> · View results ↗</Link>
          <p>Reference: {run.reference}{run.created_at ? ` · ${new Date(run.created_at).toLocaleString()}` : ""}</p>
        </div>
        <span>{run.release_available ? "Ready to export" : run.passed ? "Export invalidated" : "Release blocked"}
          {run.risk_drop !== null ? ` · ${(-run.risk_drop * 100).toFixed(1)} pp exposure change` : ""}</span>
      </li>)}</ul>}
      {(linkageOffset > 0 || linkages?.has_more) && <div className="actions">
        <button className="button secondary" disabled={linkageOffset === 0 || !linkages} onClick={() => turnLinkage(linkageOffset - 25)}>Newer comparisons</button>
        <button className="button secondary" disabled={!linkages?.has_more} onClick={() => turnLinkage(linkageOffset + 25)}>Older comparisons</button>
      </div>}
    </section>
    <section className="ruled" aria-labelledby="protection-history">
    <h2 id="protection-history">Single-dataset protection runs</h2>
    {error && <p className="error" role="alert">{error}</p>}
    {!history && !error && <p role="status">Loading runs…</p>}
    {history?.items.length === 0 && <p>No completed runs on this page.</p>}
    {!!history?.items.length && <div className="table-scroll"><table>
      <thead><tr><th>Dataset</th><th>Completed</th><th>Method</th><th>Risk</th><th>F1 retained</th><th>Gate</th><th>Report</th></tr></thead>
      <tbody>{history.items.map(run => <tr key={run.run_id}>
        <th><Link href={`/workspace/${run.dataset_id}/inspect`}>{run.filename}</Link></th>
        <td>{new Date(run.created_at).toLocaleString()}</td>
        <td>{run.method}</td><td>{pct(run.risk)}</td><td>{pct(run.utility)}</td>
        <td>{run.passed ? "Passed" : "Blocked"}</td>
        <td>{run.current ? <Link href={`/workspace/${run.dataset_id}/reports/final`}>Current report ↗</Link> : <a href={`/api/history/${run.run_id}`}>Audit JSON ↓</a>}</td>
      </tr>)}</tbody>
    </table></div>}
    <div className="actions">
      <button className="button secondary" disabled={offset === 0 || !history} onClick={() => turn(offset - 25)}>Previous</button>
      <button className="button secondary" disabled={!history?.has_more} onClick={() => turn(offset + 25)}>Next</button>
    </div>
    </section>
  </main>;
}
