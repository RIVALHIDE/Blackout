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

export default function HistoryPage() {
  const [offset, setOffset] = useState(0);
  const [history, setHistory] = useState<History>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    api<History>(`history?offset=${offset}`, { signal: controller.signal }).then(setHistory).catch((err: Error) => {
      if (!controller.signal.aborted) setError(err.message);
    });
    return () => controller.abort();
  }, [offset]);

  function turn(next: number) {
    setHistory(undefined);
    setError("");
    setOffset(next);
  }

  return <main className="content">
    <p className="micro">SYSTEM / RECORDS</p><h1>Experiment history</h1>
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
  </main>;
}
