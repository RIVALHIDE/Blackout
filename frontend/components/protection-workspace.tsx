"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useState } from "react";
import { api, type Assessment, type Dataset, mutation, pct } from "./api";
import { Metrics, Section } from "./ui";

type Scores = {
  accuracy: number; balanced_accuracy: number; precision: number;
  recall: number; f1: number; roc_auc: number | null;
};
type Utility = { target: string; model: "logistic" | "forest"; seed: number } & (
  { status: "unavailable"; reason: string } |
  {
    status: "measured"; original: Scores; protected: Scores; f1_retention: number | null;
    train_rows: number; test_rows: number; protected_train_rows: number; suppressed_train_rows: number;
    unlabeled_rows: number; classes_dropped: number; training_class_shift: number;
  }
);

type ExecutionEvent = { stage: string; recorded_at: string };

type Job = {
  id: string; status: "queued" | "running" | "complete" | "failed" | "interrupted";
  stage: string; error: string | null; events: ExecutionEvent[];
};

type View = "protect" | "execution" | "optimize" | "audit" | "release" | "final";

type Candidate = {
  id: number; label: string; passed: boolean; pareto: boolean; risk: number | null;
  loss: number | null; suppression_percent: number | null; validation_f1: number | null;
  failures: string[];
};
type Search = { candidates: Candidate[]; selected_id: number | null };

type Run = {
  id: string;
  created_at: string;
  duration_seconds?: number;
  events?: ExecutionEvent[];
  passed: boolean;
  input_rows: number;
  output_rows: number;
  suppressed_rows: number;
  suppressed_ranges?: [number, number][];
  suppression_percent: number;
  metrics: Assessment | null;
  utility?: Utility | null;
  optimization?: Search;
  checks: { label: string; passed: boolean }[];
  primary_key?: { columns: string[]; input_valid: boolean; output_valid: boolean; values_replaced: boolean; retained_rows: number } | null;
  actions: { column: string; action: string; changed_cells: number }[];
  parameters: {
    method?: "fixed" | "adaptive" | "anjana"; partition_scale?: number; k: number; l: number | null; t: number | null; suppression_percent: number;
    generalizations: { column: string; width: number; prefix?: number; collapse: boolean; mapped_categories: number }[];
  };
};

type RuleInput = { mode: string; width: string; mapping: string };
const unchanged: RuleInput = { mode: "retain", width: "10", mapping: "" };

function ProtectionForm({ dataset, onStart, running }: { dataset: Dataset; onStart: (job: Job) => void; running: boolean }) {
  const [method, setMethod] = useState("fixed");
  const [rules, setRules] = useState<Record<string, RuleInput>>({});
  const [submitting, setSubmitting] = useState(false);
  const busy = submitting || running;
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setSubmitting(true);
    setError("");
    try {
      const generalizations = Object.fromEntries((method === "fixed" || method === "anjana" ? Object.entries(rules) : []).flatMap<[string, { width: number } | { prefix: number } | { collapse: boolean } | { categories: object }]>(([name, rule]) => {
        if (rule.mode === "interval") return [[name, { width: Number(rule.width) }]];
        if (rule.mode === "prefix") return [[name, { prefix: Number(rule.width) }]];
        if (rule.mode === "collapse") return [[name, { collapse: true }]];
        if (rule.mode === "mapping") {
          let categories: unknown;
          try { categories = JSON.parse(rule.mapping); } catch { throw new Error(`Enter a valid JSON category map for ${name}.`); }
          if (!categories || typeof categories !== "object" || Array.isArray(categories) ||
            !Object.keys(categories).length || !Object.values(categories).every(value => typeof value === "string")) {
            throw new Error(`Provide at least one category replacement for ${name}, with text keys and values.`);
          }
          return [[name, { categories }]];
        }
        return [];
      }));
      const job = await api<Job>(`datasets/${dataset.id}/jobs`, {
        method: "POST",
        headers: { ...mutation, "Content-Type": "application/json" },
        body: JSON.stringify({
          method: method === "optimize" ? "fixed" : method,
          partition_scale: Number(form.get("partition_scale") ?? 1),
          optimize: method === "optimize",
          k: Number(form.get("k")),
          l: form.get("l") ? Number(form.get("l")) : null,
          t: form.get("t") ? Number(form.get("t")) : null,
          max_risk: form.get("max_risk") ? Number(form.get("max_risk")) / 100 : null,
          min_utility_retention: form.get("min_utility_retention") ? Number(form.get("min_utility_retention")) / 100 : null,
          suppression_percent: Number(form.get("suppression")),
          utility_target: form.get("utility_target") || null,
          utility_model: form.get("utility_model"),
          generalizations,
        }),
      });
      onStart(job);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  const primaryKey = dataset.primary_key ?? dataset.suggested_primary_key ?? [];
  const quasi = dataset.columns.filter(column => column.role === "quasi" && !primaryKey.includes(column.name));
  const targets = dataset.columns.filter(column => (column.role === "sensitive" || column.role === "other") && !primaryKey.includes(column.name));
  const hasSensitive = dataset.columns.some(column => column.role === "sensitive" && !primaryKey.includes(column.name));
  if (!dataset.confirmed || !quasi.length) {
    return <Section title="Classification required"><p>Confirm the dataset classifications and select at least one quasi-identifier to run protection.</p>
      <Link className="button" href={`/workspace/${dataset.id}/inspect`}>Review classifications →</Link></Section>;
  }
  return <Section title="Privacy configuration">
    <p>Direct identifiers are removed and primary key values are replaced. Groups that fail K or L are suppressed, then the release gate validates the remaining records.</p>
    {!!primaryKey.length && <p>Primary key to preserve: <strong>{primaryKey.join(", ")}</strong>. <Link href={`/workspace/${dataset.id}/inspect`}>Review key declaration →</Link></p>}
    <form id="protection-settings" onSubmit={submit}>
      <fieldset disabled={busy}>
        <legend>Protection strategy</legend>
        <div className="form-grid">
          <label><span id="protection-method">Method</span><select aria-labelledby="protection-method" value={method} onChange={event => setMethod(event.target.value)}>
            <option value="fixed">Fixed generalization</option>
            {dataset.anjana_available && <option value="anjana">ANJANA hierarchical generalization</option>}
            <option value="adaptive">Adaptive partitioning</option>
            <option value="optimize">Search and apply recommendation</option>
          </select></label>
          {method === "adaptive" && <label>Partition size multiplier
            <input name="partition_scale" type="number" min="1" max="8" defaultValue="1" required />
          </label>}
        </div>
      </fieldset>
      <fieldset disabled={busy}>
        <legend>Release thresholds</legend>
        <div className="form-grid">
          <label>Minimum K<input name="k" type="number" min="2" max="50000" defaultValue="5" required /></label>
          <label>Suppression limit (%)<input name="suppression" type="number" min="0" max="100" step="0.1" defaultValue="10" required /></label>
          <label>Maximum matching risk (%)<input name="max_risk" type="number" min="0" max="100" step="0.1" /></label>
          {hasSensitive && <>
            <label>Minimum distinct L (optional)<input name="l" type="number" min="2" max="50000" /></label>
            <label>Maximum T distance (optional)<input name="t" type="number" min="0" max="1" step="0.01" /></label>
          </>}
        </div>
      </fieldset>
      {(method === "fixed" || method === "anjana") && <fieldset disabled={busy}>
        <legend>Quasi-identifier generalization</legend>
        {quasi.map(column => {
          const rule = Object.hasOwn(rules, column.name) ? rules[column.name] : unchanged;
          function update(changes: Partial<RuleInput>) {
            setRules(previous => ({ ...previous, [column.name]: { ...rule, ...changes } }));
          }
          return <div className="form-grid" key={column.name}>
            <label>{column.name}<select value={rule.mode} onChange={event => update({ mode: event.target.value, width: event.target.value === "prefix" ? "3" : "10" })}>
              <option value="retain">{method === "anjana" ? "Automatic hierarchy" : "Keep values"}</option>
              {column.type !== "text" && <option value="interval">Numeric intervals</option>}
              <option value="prefix">Text prefix</option>
              <option value="mapping">Category mapping</option>
              <option value="collapse">Replace all with *</option>
            </select></label>
            {rule.mode === "interval" && <label>Interval width for {column.name}
              <input type="number" min="1" max="1000000" required value={rule.width} onChange={event => update({ width: event.target.value })} /></label>}
            {rule.mode === "prefix" && <label>Prefix length for {column.name}
              <input type="number" min="1" max="100" required value={rule.width} onChange={event => update({ width: event.target.value })} /></label>}
            {rule.mode === "mapping" && <label>Category map for {column.name}
              <textarea required value={rule.mapping} placeholder={'{"North": "Region A", "East": "Region A"}'}
                onChange={event => update({ mapping: event.target.value })} /></label>}
          </div>;
        })}
      </fieldset>}
      <fieldset disabled={busy}>
        <legend>ML utility evaluation</legend>
        <div className="form-grid">
          <label><span id="prediction-target">Prediction target</span><select aria-labelledby="prediction-target" name="utility_target" defaultValue={targets.some(column => column.name === dataset.suggested_target) ? dataset.suggested_target ?? "" : ""}>
            <option value="">Skip utility evaluation</option>
            {targets.map(column => <option key={column.name} value={column.name}>{column.name}</option>)}
          </select></label>
          <label>Minimum F1 retention (%)<input name="min_utility_retention" type="number" min="0" max="100" step="0.1" /></label>
          <label><span id="utility-model">Classification model</span><select aria-labelledby="utility-model" name="utility_model">
            <option value="logistic">Logistic regression</option>
            <option value="forest">Random forest</option>
          </select></label>
        </div>
        <button className="button" type="submit">{busy ? "Running protection and validation…" : "Run protection →"}</button>
      </fieldset>
    </form>
    {error && <p className="error" role="alert">{error}</p>}
  </Section>;
}

function ExecutionTimeline({ events }: { events: ExecutionEvent[] }) {
  return <ol className="checklist">{events.map(event => <li key={event.recorded_at}>
    <time className="micro" dateTime={event.recorded_at}>{new Date(event.recorded_at).toLocaleTimeString()}</time>
    {" · "}{event.stage}
  </li>)}</ol>;
}

const scoreLabels: [keyof Scores, string][] = [
  ["f1", "Macro F1"], ["accuracy", "Accuracy"], ["balanced_accuracy", "Balanced accuracy"],
  ["precision", "Macro precision"], ["recall", "Macro recall"], ["roc_auc", "ROC AUC"],
];

function UtilityReport({ utility }: { utility: Utility }) {
  const model = utility.model === "forest" ? "Random forest" : "Logistic regression";
  return <Section title="ML utility evaluation">
    <p>{model} · Target: {utility.target} · Seed {utility.seed}</p>
    {utility.status === "unavailable" ? <p>{utility.reason}</p> : <>
      <Metrics items={[
        ["Baseline macro F1", pct(utility.original.f1)],
        ["Protected macro F1", pct(utility.protected.f1)],
        ["F1 retained", pct(utility.f1_retention)],
      ]} />
      <div className="table-scroll"><table><thead><tr><th>Metric</th><th>Baseline</th><th>Protected</th></tr></thead>
        <tbody>{scoreLabels.map(([key, label]) => <tr key={key}><th>{label}</th><td>{pct(utility.original[key])}</td><td>{pct(utility.protected[key])}</td></tr>)}</tbody>
      </table></div>
      <p>Both models were scored on the same {utility.test_rows.toLocaleString()} held-out records. Test rows were generalized for the protected model. Suppression applied only to training, which went from {utility.train_rows.toLocaleString()} to {utility.protected_train_rows.toLocaleString()} labeled rows.</p>
      <p>{utility.unlabeled_rows.toLocaleString()} rows had missing labels. Training lost {utility.classes_dropped} classes, with a class distribution shift of {pct(utility.training_class_shift)} by total variation distance.</p>
    </>}
  </Section>;
}

function OptimizationReport({ search }: { search: Search }) {
  const [focused, setFocused] = useState<number>();
  const points = search.candidates.filter(candidate => candidate.passed && candidate.risk !== null);
  const maxRisk = Math.max(0.05, ...points.map(candidate => candidate.risk ?? 0));
  const usesF1 = points.some(candidate => candidate.validation_f1 !== null);
  const plotted = points.filter(candidate => !usesF1 || candidate.validation_f1 !== null);
  return <Section title="Optimization lab">
    <p>{search.selected_id === null
      ? "No candidate met the configured privacy requirements."
      : "The selected run prioritizes validation F1 where measured, then fewer changed quasi-identifier cells, less suppression, and lower matching risk."}</p>
    {plotted.length > 0 && <figure className="tradeoff">
      <figcaption className="micro">{usesF1 ? "Validation F1" : "Quasi-identifier cells retained"} × matching risk</figcaption>
      <div className="tradeoff-plot">
        {plotted.map(candidate => {
          const utility = usesF1 ? candidate.validation_f1 ?? 0 : 1 - (candidate.loss ?? 0);
          return <button type="button" key={candidate.id}
            aria-label={`${candidate.label}, ${pct(candidate.risk)} risk, ${pct(utility)} utility`}
            aria-pressed={focused === candidate.id}
            className={candidate.pareto ? "frontier" : ""}
            style={{ left: `${7 + 86 * (candidate.risk ?? 0) / maxRisk}%`, bottom: `${7 + 86 * utility}%` }}
            onClick={() => setFocused(candidate.id)}>{candidate.id}</button>;
        })}
      </div>
      <div className="micro tradeoff-axis"><span>0% risk</span><span>{pct(maxRisk)} risk</span></div>
    </figure>}
    <div className="table-scroll"><table><thead><tr><th>Candidate</th><th>Risk</th><th>Changed QID cells</th><th>Suppression</th><th>Validation F1</th><th>Status</th></tr></thead>
      <tbody>{search.candidates.map(candidate => <tr key={candidate.id} className={focused === candidate.id ? "focused-candidate" : undefined}>
        <th>{candidate.id}. {candidate.label}</th><td>{pct(candidate.risk)}</td><td>{pct(candidate.loss)}</td>
        <td>{pct(candidate.suppression_percent === null ? null : candidate.suppression_percent / 100)}</td><td>{pct(candidate.validation_f1)}</td>
        <td>{candidate.id === search.selected_id ? "Selected" : candidate.pareto ? "Pareto frontier" : candidate.passed ? "Valid" : <details><summary>Rejected</summary>{candidate.failures.join(" · ")}</details>}</td>
      </tr>)}</tbody>
    </table></div>
  </Section>;
}

export default function ProtectionWorkspace({ id, view = "protect" }: { id: string; view?: View }) {
  const [dataset, setDataset] = useState<Dataset>();
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const activeJob = job?.status === "queued" || job?.status === "running";
  const final = view === "final";
  const full = final || view === "protect";
  const title = {
    protect: "Protection studio", execution: "Execution monitor", optimize: "Optimization lab",
    audit: "Transformation audit", release: "Release gate", final: "Final privacy validation",
  }[view];
  const base = `/workspace/${id}`;
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api<Dataset>(`datasets/${id}`, { signal: controller.signal }),
      api<Job | null>(`datasets/${id}/jobs`, { signal: controller.signal }),
    ]).then(async ([nextDataset, nextJob]) => {
      const nextRun = await api<Run | null>(`datasets/${id}/protection`, { signal: controller.signal });
      setDataset(nextDataset);
      setJob(nextJob);
      setRun(nextRun);
    }).catch((err: Error) => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [id]);

  useEffect(() => {
    if (!activeJob) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const current = await api<Job | null>(`datasets/${id}/jobs`, { signal: controller.signal });
        if (current?.status === "complete" || !current) {
          setRun(await api<Run | null>(`datasets/${id}/protection`, { signal: controller.signal }));
        }
        setJob(current);
        if (current?.status === "queued" || current?.status === "running") timer = setTimeout(poll, 750);
      } catch (err) {
        if (!controller.signal.aborted) {
          setError((err as Error).message);
          timer = setTimeout(poll, 2000);
        }
      }
    }
    timer = setTimeout(poll, 350);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [activeJob, id]);

  return <main className={`content ${final ? "document" : ""}`}>
    <div className="title-row">
      <div><p className="micro">{final ? "REPORT 02 / CONFIDENTIAL" : id}</p>
        <h1>{title}</h1>
        {dataset && <p className="dataset-name">{dataset.filename}</p>}
      </div>
      {final && run && <a className="button print-control" href={`/api/datasets/${id}/reports/final`}>Download PDF ↓</a>}
    </div>
    {error && <p className="error" role="alert">{error}</p>}
    {!dataset && !error && <p role="status">Loading workspace…</p>}
    {run && (full || view === "release") && <Section title="Release gate">
        <p role="status">{activeJob ? "A new run is in progress. These checks apply to the previous run."
          : run.passed ? "Ready to download the protected CSV."
          : `Release blocked: ${run.checks.find(check => !check.passed)?.label ?? "review the release checks"}.`}</p>
        <ul className="checklist">{run.checks.map(check => <li key={check.label}>
          <strong className={check.passed ? "pass" : "error"}>{check.passed ? "PASS" : "FAIL"}</strong> {check.label}
        </li>)}</ul>
        <div className="actions print-control">
          {run.passed && !activeJob && <a className="button" href={`/api/datasets/${id}/release/${run.id}`}>Download protected CSV ↓</a>}
          <a className="button secondary" href={`/api/datasets/${id}/exports/audit`}>Internal audit ↓</a>
          <a className="button secondary" href={`/api/datasets/${id}/exports/summary`}>Shareable summary ↓</a>
          {!run.passed && !activeJob && <Link className="button" href={`${base}/protect#protection-settings`}>Adjust protection settings →</Link>}
          {!final && <Link className="button secondary" href={`${base}/reports/final`}>View final report →</Link>}
        </div>
      </Section>}
    {dataset && view === "protect" && <ProtectionForm dataset={dataset} onStart={setJob} running={activeJob} />}
    {dataset && (view === "execution" || (view === "protect" && job)) && <Section title="Latest execution">
      <p role="status">{job?.stage ?? "No background run has been started."}</p>
      {job && view === "execution" && <ExecutionTimeline events={job.events} />}
      {job?.error && <p className="error" role="alert">{job.error}</p>}
      {view === "protect" && <Link href={`${base}/execution`}>Open execution monitor →</Link>}
      {view === "execution" && job?.status === "complete" && <Link href={`${base}/reports/final`}>View final report →</Link>}
    </Section>}
    {dataset && !run && !activeJob && view !== "execution" && view !== "protect" && <p>Run protection to generate validation and audit results. <Link href={`${base}/protect`}>Open Protection Studio →</Link></p>}
    {dataset && run && view !== "execution" && <>
      {full &&
      <Metrics items={[
        ["Input records", run.input_rows.toLocaleString()],
        ["Protected records", run.output_rows.toLocaleString()],
        ["Suppression", pct(run.suppression_percent / 100)],
      ]} />}
      {full && <Section title="Privacy measurements">
        <Metrics items={[
          ["Baseline matching risk", pct(dataset.assessment.average_risk)],
          ["Protected matching risk", pct(run.metrics?.average_risk ?? null)],
          ["Protected minimum K", run.metrics?.minimum_k ?? "—"],
        ]} />
        <p className="micro">RUN {run.id} / {run.created_at}{run.duration_seconds !== undefined ? ` / ${run.duration_seconds.toFixed(2)} S` : ""}</p>
        <p>{run.parameters.method === "adaptive" ? `Adaptive partitioning · size multiplier ${run.parameters.partition_scale}` : run.parameters.method === "anjana" ? "ANJANA hierarchical generalization" : "Fixed generalization"}</p>
        <p>Thresholds: K ≥ {run.parameters.k}{run.parameters.l !== null ? `, L ≥ ${run.parameters.l}` : ""}{run.parameters.t !== null ? `, T ≤ ${run.parameters.t}` : ""}, suppression ≤ {run.parameters.suppression_percent}%.</p>
        <p>L counts distinct non-missing values. T compares each protected group with the overall distribution of the retained records using total variation distance. These checks depend on the confirmed classifications and selected thresholds.</p>
        {!!run.metrics?.disclosure.length && <div className="table-scroll"><table><thead><tr><th>Attribute</th><th>Minimum L</th><th>Maximum T</th></tr></thead>
          <tbody>{run.metrics.disclosure.map(item => <tr key={item.column}><th>{item.column}</th><td>{item.minimum_l}</td><td>{pct(item.maximum_t)}</td></tr>)}</tbody>
        </table></div>}
      </Section>}
      {view === "optimize" && !run.optimization && <p>Select “Search and apply recommendation” in the Protection Studio to compare candidates.</p>}
      {(full || view === "optimize") && run.optimization && <OptimizationReport key={run.id} search={run.optimization} />}
      {full && run.utility && <UtilityReport utility={run.utility} />}
      {(full || view === "audit") && <Section title="Transformation audit">
        {run.events && <ExecutionTimeline events={run.events} />}
        {run.primary_key ? <p>Primary key: <strong>{run.primary_key.columns.join(", ")}</strong>. {run.primary_key.retained_rows.toLocaleString()} retained records received replacement keys. {run.primary_key.output_valid && run.primary_key.values_replaced ? "Key uniqueness and replacement checks passed." : "Key validation failed."}</p>
          : <p>{run.primary_key === undefined ? "Primary key preservation was unavailable for this run. Run protection again with the updated key declaration." : "No primary key was declared for this run."}</p>}
        {final && <p>Foreign key and join checks are available in Cross-dataset risk for related-table releases.</p>}
        <p>{run.suppressed_rows.toLocaleString()} rows suppressed. Generalization counts changes before suppression. Primary key replacement counts retained records.</p>
        {!!run.suppressed_ranges?.length && <details>
          <summary>Suppressed positions in the registered dataset</summary>
          <p className="row-positions">{run.suppressed_ranges.slice(0, 100).map(([start, end]) => start === end ? start : `${start}–${end}`).join(", ")}</p>
          {run.suppressed_ranges.length > 100 && <p>The internal audit download contains the full list.</p>}
        </details>}
        <div className="table-scroll"><table><thead><tr><th>Column</th><th>Action</th><th>Changed cells</th><th>Configuration</th></tr></thead>
          <tbody>{run.actions.map(action => {
            const rule = run.parameters.generalizations.find(item => item.column === action.column);
            const setting = action.action === "pseudonymized" ? "Unique replacement key" : rule?.width ? `Width ${rule.width}` : rule?.prefix ? `Prefix ${rule.prefix}` : rule?.collapse ? "Replaced with *" : rule?.mapped_categories ? `${rule.mapped_categories} category mappings` : "—";
            return <tr key={action.column}><th>{action.column}</th><td>{action.action}</td><td>{action.changed_cells.toLocaleString()}</td><td>{setting}</td></tr>;
          })}</tbody>
        </table></div>
      </Section>}
    </>}
  </main>;
}
