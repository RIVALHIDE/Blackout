"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, pct } from "./api";
import { Metrics, Section } from "./ui";

type Exposure = {
  records: number; unique: number; ambiguous: number; unmatched: number;
  unique_rate: number | null; above_threshold_rate: number | null;
};
type AutomaticAssessment = {
  status: "assessed" | "unassessed"; dataset_ids: string[]; selected_policy: string | null;
  inferred_classifications: string[]; omitted_columns: string[];
  references: { dataset: string; status: string; mappings: { target: string; reference: string }[]; joint_matches: number | null;
    identifiers?: { target: string; reference: string; matched_rows: number; protected_matches?: number }[] }[];
  candidates: { policy: string; passed: boolean; risk?: number | null; suppressed?: number; reason?: string }[];
  transformations?: { column: string; width?: number; prefix?: number; collapse?: boolean }[];
};
export type Result = {
  id: string; threshold: number; release_available: boolean;
  configuration?: unknown;
  automatic?: AutomaticAssessment;
  parameters?: { k: number; l: number | null; t: number | null; suppression_limit: number };
  pairs?: { target: string; reference: string }[];
  target: string; reference: string; baseline: Exposure; protected: Exposure;
  retained_baseline: Exposure; retained_protected: Exposure; suppressed: number;
  risk_drop: number | null; retained_risk_drop: number | null;
  reference_results?: { reference: string; columns?: string[]; baseline: Exposure; protected: Exposure }[];
  verified_unique: { before: number; after: number } | null;
  utility: { status: "measured"; original: { accuracy: number }; protected: { accuracy: number } }
    | { status: "unavailable"; reason: string } | null;
  query_error: { query: string; before: number; after: number; absolute_error: number }[];
  relationship: { joined_before: number; joined_after: number; omitted_visits: number;
    parent_key?: string[]; foreign_key?: string[]; child_primary_key?: string[]; child_dataset: string; key_only_child?: boolean } | null;
  heatmap: { columns: string[]; baseline: number | null; protected: number | null }[];
  attacker_models: { prosecutor: { baseline: Exposure; protected: Exposure }; journalist: { baseline: Exposure; protected: Exposure } };
  privacy_models: { label: string; available: boolean; passed?: boolean; suppression?: number; risk?: number | null;
    k?: number; l?: number | null; t?: number | null }[];
  dp_demo: { original: number; noisy: number; epsilon: number; absolute_error: number } | null;
  checks: { label: string; passed: boolean }[]; passed: boolean; limitations: string; key_validation: string;
};


export default function LinkageResult({ id }: { id: string }) {
  const [report, setReport] = useState<Result>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    api<Result>(`linkage/${id}`, { signal: controller.signal }).then(setReport).catch(err => {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "Could not load the saved result.");
    });
    return () => controller.abort();
  }, [id]);

  const editUrl = report?.automatic ? report.automatic.dataset_ids.length
    ? `/workspace/linkage?files=${encodeURIComponent(report.automatic.dataset_ids.join(","))}` : "/workspace/linkage?new=1"
    : report?.configuration ? `/workspace/linkage?edit=${report.id}` : "/workspace/linkage?resume=1";
  return <main className="content">
    <p className="micro">ASSESSMENT / SAVED RESULT</p>
    <h1>Linkage results</h1>
    <div className="actions">
      <Link href={editUrl}>{report?.automatic ? "Run another automatic assessment →" : report?.configuration ? "Edit this comparison →" : "Open comparison setup →"}</Link>
      <Link href="/workspace/history">Experiment history →</Link>
    </div>
    {error && <p className="error" role="alert">{error}</p>}
    {!report && !error && <p role="status">Loading saved result…</p>}
    {report?.automatic && <Section title="Automatic detection and protection">
      <p>Release target: <strong>{report.target}</strong>. {report.automatic.selected_policy && `Selected policy: ${report.automatic.selected_policy}.`}</p>
      {report.automatic.status === "unassessed" && <>
        <p className="error" role="status">No compatible non-identifier columns were detected. Cross-dataset risk could not be quantified, so the protected release is unavailable.</p>
        <div className="actions"><a className="button secondary" href={`/api/linkage/${report.id}/report`}>Report PDF ↓</a><a className="button secondary" href={`/api/linkage/${report.id}/risk`}>Per-record assessment CSV ↓</a></div>
      </>}
      <details className="result-detail" open={report.automatic.status === "unassessed" || undefined}>
        <summary>Detected relationships and matching attributes</summary>
        <div className="table-scroll"><table><thead><tr><th>Dataset</th><th>Detected outcome</th><th>Mapped columns</th><th>Exact joint matches / joins</th></tr></thead>
          <tbody>{report.automatic.references.map((reference, index) => <tr key={index}><th>{reference.dataset}</th><td>{reference.status}</td>
            <td>{reference.mappings.map(pair => `${pair.target} → ${pair.reference}`).join(", ") || "—"}</td><td>{reference.joint_matches?.toLocaleString() ?? "—"}</td></tr>)}</tbody>
        </table></div>
        {report.automatic.references.some(reference => reference.identifiers?.length) && <ul className="checklist">
          {report.automatic.references.flatMap((reference, index) => (reference.identifiers ?? []).map(identifier => <li key={`${index}-${identifier.target}-${identifier.reference}`}>
            {reference.dataset} · Shared identifier {identifier.target} → {identifier.reference}: {identifier.matched_rows.toLocaleString()} original matches{identifier.protected_matches !== undefined ? `, ${identifier.protected_matches.toLocaleString()} protected matches` : ""}.
          </li>))}
        </ul>}
        <p>Joint matches count records compatible on all mapped attributes. Risk also considers selected partial attribute combinations. Candidate matches do not establish a person's identity.</p>
        {!!report.automatic.inferred_classifications.length && <p>Detected column roles used for {report.automatic.inferred_classifications.join(", ")}.</p>}
        {!!report.automatic.omitted_columns.length && <p>Assessment capacity exceeded for: {report.automatic.omitted_columns.join(", ")}. The release is blocked.</p>}
      </details>
      {!!report.automatic.candidates.length && <details className="result-detail"><summary>Tested protection policies</summary>
        <div className="table-scroll"><table><thead><tr><th>Policy</th><th>Risk above threshold</th><th>Suppressed rows</th><th>Checks</th></tr></thead><tbody>
          {report.automatic.candidates.map(candidate => <tr key={candidate.policy}><th>{candidate.policy}{candidate.policy === report.automatic?.selected_policy ? " · selected" : ""}</th><td>{pct(candidate.risk ?? null)}</td><td>{candidate.suppressed?.toLocaleString() ?? "—"}</td><td>{candidate.passed ? "Passed" : candidate.reason ?? "Blocked"}</td></tr>)}
        </tbody></table></div>
        <p>Transformations: {report.automatic.transformations?.map(rule => `${rule.column} (${rule.collapse ? "collapsed" : rule.width ? `interval ${rule.width}` : rule.prefix ? `prefix ${rule.prefix}` : "exact"})`).join(", ") || "Exact attribute values retained."}</p>
      </details>}
    </Section>}
    {report && report.automatic?.status !== "unassessed" && <>
      <Section title="Linkage exposure">
        <p>{report.target} compared with {report.reference_results?.length ? `${report.reference_results.length} synthetic references` : report.reference}.</p>
        <Metrics items={[
          ["Risk above threshold", `${pct(report.baseline.above_threshold_rate)} → ${pct(report.protected.above_threshold_rate)}`],
          ["Rows retained", `${(report.baseline.records - report.suppressed).toLocaleString()} / ${report.baseline.records.toLocaleString()}`],
          ["Prediction accuracy", report.utility?.status === "measured"
            ? `${pct(report.utility.original.accuracy)} → ${pct(report.utility.protected.accuracy)}` : "Unavailable"],
        ]} />
        <p>Risk threshold {pct(report.threshold)} · {report.suppressed.toLocaleString()} suppressed rows. Headline rates use the original target population.</p>
        {report.retained_risk_drop !== null && <p>Exposure change among retained rows: {(-report.retained_risk_drop * 100).toFixed(1)} percentage points.</p>}
        {report.verified_unique && <p>Synthetic ground truth confirmed {report.verified_unique.before} unique matches before protection and {report.verified_unique.after} afterward.</p>}
        <h3>Release decision</h3>
        <p role="status" className={report.release_available ? "pass" : "error"}>
          {report.release_available ? "Ready to download" : report.passed
            ? "Export expired after dataset classifications changed." : `Release blocked: ${report.checks.find(check => !check.passed)?.label ?? "review the release checks"}.`}
        </p>
        <div className="actions">
          {report.release_available ? <a className="button" href={`/api/linkage/${report.id}/protected`}>
            {report.relationship ? "Download protected tables ZIP ↓" : "Download protected target CSV ↓"}
          </a> : <Link className="button" href={editUrl}>Review settings and rerun →</Link>}
          <a className="button secondary" href={`/api/linkage/${report.id}/report`}>Report PDF ↓</a>
          <a className="button secondary" href={`/api/linkage/${report.id}/risk`}>Per-record risk CSV ↓</a>
        </div>
        <details><summary>Run settings</summary>
          {report.parameters && <p>Minimum K {report.parameters.k} · Suppression limit {report.parameters.suppression_limit}%
            {report.parameters.l !== null ? ` · Minimum L ${report.parameters.l}` : ""}
            {report.parameters.t !== null ? ` · Maximum T ${report.parameters.t}` : ""}</p>}
          {report.pairs?.length ? <p>Mapped columns: {report.pairs.map(pair => `${pair.target} → ${pair.reference}`).join(", ")}.</p> : null}
        </details>
      </Section>
      <Section title="Assessment details">
        <details className="result-detail"><summary>Matching results and evidence</summary>
      {!!report.reference_results?.length && <>
        <p>Combined exposure counts each target row once, using its highest estimated risk across the reference comparisons.</p>
        <div className="mobile-result-cards">{report.reference_results.map((item, index) => <section key={index}>
          <h3>{item.reference}</h3><p>{item.baseline.unique.toLocaleString()} unique before → {item.protected.unique.toLocaleString()} after</p>
          <p>{pct(item.baseline.above_threshold_rate)} → {pct(item.protected.above_threshold_rate)} above threshold</p>
        </section>)}</div>
        <div className="table-scroll reference-results-table"><table>
          <thead><tr><th>Reference</th><th>Target columns</th><th>Unique before</th><th>Unique after</th><th>Above threshold before</th><th>Above threshold after</th></tr></thead>
          <tbody>{report.reference_results.map((item, index) => <tr key={index}>
            <th>{item.reference}</th><td>{item.columns?.join(", ") ?? "—"}</td><td>{item.baseline.unique}</td><td>{item.protected.unique}</td>
            <td>{pct(item.baseline.above_threshold_rate)}</td><td>{pct(item.protected.above_threshold_rate)}</td>
          </tr>)}</tbody>
        </table></div>
      </>}
      <div className="table-scroll"><table>
        <thead><tr><th>Population</th><th>Rows in denominator</th><th>Unique</th><th>Ambiguous</th><th>Unmatched</th><th>Above threshold</th></tr></thead>
        <tbody>{([
          ["Original population", report.baseline], ["Protected, original denominator", report.protected],
          ["Original, retained rows only", report.retained_baseline], ["Protected, retained rows only", report.retained_protected],
        ] as const).map(([label, values]) => <tr key={label}><th>{label}</th><td>{values.records}</td><td>{values.unique}</td><td>{values.ambiguous}</td><td>{values.unmatched}</td><td>{pct(values.above_threshold_rate)}</td></tr>)}</tbody>
      </table></div>
      {report.baseline.unmatched === report.baseline.records && <p>No baseline rows matched the chosen reference columns. Review the mapping and reference coverage before interpreting the result.</p>}
      {report.verified_unique && <p>Synthetic ground truth confirmed {report.verified_unique.before} unique matches before protection and {report.verified_unique.after} afterward.</p>}
      <h3>Risk by attacker assumption</h3>
      <p>Prosecutor assumes the target is in the released population and uses within-table group sizes. Journalist uses the selected external reference and counts compatible candidates.</p>
      <div className="table-scroll"><table><thead><tr><th>Assumption</th><th>Baseline above threshold</th><th>Protected above threshold</th></tr></thead>
        <tbody>{Object.entries(report.attacker_models).map(([name, result]) => <tr key={name}><th>{name}</th><td>{pct(result.baseline.above_threshold_rate)}</td><td>{pct(result.protected.above_threshold_rate)}</td></tr>)}</tbody>
      </table></div>
      <h3>Attribute combination heatmap</h3>
      <p>Each cell shows the share of unique groups by record count within that version of the target table.</p>
      <div className="table-scroll"><table><thead><tr><th>Target attributes</th><th>Baseline unique</th><th>Protected unique</th></tr></thead>
        <tbody>{report.heatmap.map(item => <tr key={JSON.stringify(item.columns)}><th>{item.columns.join(" + ")}</th>
          {[item.baseline, item.protected].map((value, index) => <td key={index} className="linkage-heat" style={{ backgroundColor: `color-mix(in srgb, var(--warning) ${(value ?? 0) * 38}%, var(--surface))` }}>{pct(value)}</td>)}
        </tr>)}</tbody>
      </table></div>
        </details>
        <details className="result-detail"><summary>Analytical utility</summary>
      {report.utility?.status === "measured" && <p>Held-out accuracy {pct(report.utility.original.accuracy)} before and {pct(report.utility.protected.accuracy)} after.</p>}
      {report.utility?.status === "unavailable" && <p>{report.utility.reason}</p>}
      <div className="table-scroll"><table><thead><tr><th>Count query</th><th>Original</th><th>Protected</th><th>Absolute error</th></tr></thead>
        <tbody>{report.query_error.map(query => <tr key={query.query}><th>{query.query}</th><td>{query.before}</td><td>{query.after}</td><td>{query.absolute_error}</td></tr>)}</tbody>
      </table></div>
      {!!report.privacy_models.length && <>
        <h3>Privacy model comparison</h3>
        <div className="table-scroll"><table><thead><tr><th>Policy</th><th>Thresholds</th><th>Average matching risk</th><th>Suppression</th><th>Checks</th></tr></thead>
          <tbody>{report.privacy_models.map(model => <tr key={model.label}><th>{model.label}</th>
            <td>{model.available ? `K ≥ ${model.k}${model.l !== null ? `, L ≥ ${model.l}` : ""}${model.t !== null ? `, T ≤ ${model.t}` : ""}` : "No sensitive attribute"}</td>
            <td>{pct(model.risk ?? null)}</td><td>{pct(model.suppression === undefined ? null : model.suppression / 100)}</td>
            <td>{model.available ? model.passed ? "Passed" : "Blocked" : "Unavailable"}</td>
          </tr>)}</tbody>
        </table></div>
        {report.dp_demo && <p>Synthetic differential privacy count · Original {report.dp_demo.original} · Noisy {report.dp_demo.noisy} · Absolute error {report.dp_demo.absolute_error} · ε {report.dp_demo.epsilon.toFixed(3)}.</p>}
      </>}
        </details>
        <details className="result-detail"><summary>Release checks and key validation</summary>
      <ul className="checklist">{report.checks.map(check => <li key={check.label}>{check.passed ? "PASS" : "FAIL"} · {check.label}</li>)}</ul>
      <h3>Primary and foreign keys</h3>
      <p>{report.key_validation}</p>
      {report.relationship && <p>{report.relationship.joined_before} parent-to-child joins before protection, {report.relationship.joined_after} after, and {report.relationship.omitted_visits} child rows omitted.</p>}
      {report.relationship?.parent_key && <p>Parent key {report.relationship.parent_key.join(", ")} · Child primary key {report.relationship.child_primary_key?.join(", ")} · Foreign key {report.relationship.foreign_key?.join(", ")}.</p>}
      {report.relationship?.key_only_child && <p>The child export contains only the declared keys.</p>}
        </details>
        <p>{report.limitations}</p>
      </Section>
    </>}
  </main>;
}
