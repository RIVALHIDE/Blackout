"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, type Dataset, pct } from "../../components/api";
import { Metrics, Section } from "../../components/ui";

export default function Workspace() {
  const [datasets, setDatasets] = useState<Dataset[]>();
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  useEffect(() => {
    const request = new AbortController();
    api<Dataset[]>("datasets", { signal: request.signal }).then(setDatasets).catch((err: Error) => {
      if (!request.signal.aborted) setError(err.message);
    });
    return () => request.abort();
  }, []);
  const filtered = datasets?.filter(dataset => `${dataset.filename} ${dataset.id}`.toLowerCase().includes(search.trim().toLowerCase()));

  return <main className="content">
    <div className="title-row"><div><p className="micro">01 / WORKSPACE</p><h1>Privacy workspace</h1></div><div className="actions"><Link className="button" href="/workspace/new">Scan one file</Link><Link className="button secondary" href="/workspace/linkage">Compare datasets</Link></div></div>
    {error && <p className="error" role="alert">{error}</p>}
    {datasets && <Metrics items={[["Datasets", datasets.length], ["Classifications confirmed", datasets.filter(d => d.confirmed).length], ["Review required", datasets.filter(d => !d.confirmed).length]]} />}
    <Section title="Registered datasets">
      {datasets && datasets.length > 0 && <label className="search">Search datasets<input value={search} onChange={event => setSearch(event.target.value)} placeholder="Filename or dataset ID" /></label>}
      {!datasets && !error && <p role="status">Loading workspace…</p>}
      {filtered?.length === 0 && <p>{datasets?.length ? "No datasets match your search." : "Register a file or start with the synthetic healthcare dataset."}</p>}
      {!!filtered?.length && <div className="table-scroll"><table><thead><tr><th>Dataset</th><th>Source</th><th>Matching risk</th><th>Classification</th></tr></thead>
        <tbody>{filtered.map(dataset => <tr key={dataset.id}><th><Link href={`/workspace/${dataset.id}/inspect`}>{dataset.filename} ↗</Link><small>{dataset.id}</small></th><td>{dataset.source}</td><td>{pct(dataset.assessment.average_risk)}</td><td>{dataset.confirmed ? "Confirmed" : "Review required"}</td></tr>)}</tbody>
      </table></div>}
    </Section>
  </main>;
}
