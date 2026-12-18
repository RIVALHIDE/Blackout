"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { api, type Dataset, mutation, pct } from "../../../components/api";

type Pair = { target: string; reference: string; mode: string; amount: number };
type Preview = { protected: { unique: number; above_threshold_rate: number | null }; suppressed: number; passed: boolean };

type Draft = {
  mode: string; targetId: string; referenceId: string; extraReferences: string[];
  pairs: Pair[]; childId: string; keyPairs: number; k: number; step: number;
  fields: [string, string][];
  automatic?: boolean;
};
type SavedPair = { target: string; reference: string; rule: { width: number; prefix: number } };
type SavedConfiguration = {
  target_id: string | null; reference_id: string | null; pairs: SavedPair[];
  additional_references: { dataset_id: string; pairs: SavedPair[] }[];
  relationship: { child_id: string; parent_key: string[]; child_foreign_key: string[]; child_primary_key: string[] } | null;
  k: number; l: number | null; t: number | null; suppression_limit: number; risk_threshold: number;
  utility_target: string | null; synthetic_inputs: boolean; compare_models: boolean; include_visits: boolean;
};

function restoreConfiguration(config: SavedConfiguration): Draft {
  const fields: Draft["fields"] = [
    ["suppression", String(config.suppression_limit)], ["threshold", String(config.risk_threshold * 100)],
    ["diversity", config.l === null ? "" : String(config.l)],
    ["distance", config.t === null ? "" : String(config.t)],
    ["prediction", config.utility_target ?? ""],
  ];
  if (config.synthetic_inputs) fields.push(["synthetic", "on"]);
  if (config.compare_models) fields.push(["compare", "on"]);
  if (config.include_visits) fields.push(["visits", "on"]);
  const all = new Map(config.pairs.map(pair => [pair.target, pair]));
  const references = config.additional_references;
  for (const reference of references) {
    for (const pair of reference.pairs) if (!all.has(pair.target)) all.set(pair.target, { ...pair, reference: "" });
  }
  const pairs = [...all.values()].map(({ target, reference, rule }) => ({
    target, reference, mode: rule.width ? "width" : rule.prefix ? "prefix" : "exact", amount: rule.width || rule.prefix || 10,
  }));
  references.forEach(({ pairs: mappings }, index) => mappings.forEach(pair => {
    const offset = pairs.findIndex(item => item.target === pair.target);
    fields.push([`extra-${index}-${offset}`, pair.reference]);
  }));
  const relation = config.relationship;
  relation?.parent_key.forEach(value => fields.push(["parent_key", value]));
  relation?.child_foreign_key.forEach(value => fields.push(["foreign_key", value]));
  relation?.child_primary_key.forEach(value => fields.push(["child_primary_key", value]));
  return {
    mode: config.target_id ? "files" : "demo", targetId: config.target_id ?? "", referenceId: config.reference_id ?? "",
    extraReferences: references.map(reference => reference.dataset_id), pairs, childId: relation?.child_id ?? "",
    keyPairs: relation?.parent_key.length ?? 1, k: config.k, step: 3, fields, automatic: false,
  };
}

const draftKey = "blackout-linkage-draft";
const blankPair: Pair = { target: "", reference: "", mode: "exact", amount: 10 };

export default function LinkagePage() {
  const [ready, setReady] = useState(false);
  const [automatic, setAutomatic] = useState(true);
  const [step, setStep] = useState(1);
  const [savedFields, setSavedFields] = useState<[string, string][] | null>(null);
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [mode, setMode] = useState("demo");
  const [targetId, setTargetId] = useState("");
  const [referenceId, setReferenceId] = useState("");
  const [extraReferences, setExtraReferences] = useState<string[]>([]);
  const [pairs, setPairs] = useState<Pair[]>([blankPair]);
  const [childId, setChildId] = useState("");
  const [keyPairs, setKeyPairs] = useState(1);
  const [revision, setRevision] = useState(0);
  const [preview, setPreview] = useState<Preview>();
  const [previewError, setPreviewError] = useState("");
  const formRef = useRef<HTMLFormElement>(null);
  const child = datasets.find(dataset => dataset.id === childId);
  const [k, setK] = useState(5);
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const target = datasets.find(dataset => dataset.id === targetId);
  const reference = datasets.find(dataset => dataset.id === referenceId);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams(window.location.search);
    const edit = params.get("edit");
    Promise.all([
      api<Dataset[]>("datasets", { signal: controller.signal }),
      edit ? api<{ configuration?: SavedConfiguration }>(`linkage/${encodeURIComponent(edit)}`, { signal: controller.signal }) : Promise.resolve(null),
    ]).then(([items, historical]) => {
      const available = items.filter(item => item.source !== "benchmark");
      setDatasets(available);
      const eligible = new Set(available.map(item => item.id));
      const uploaded = (params.get("files") ?? "").split(",").filter(id => eligible.has(id));
      if (uploaded.length >= 2) {
        setAutomatic(!params.has("manual"));
        setMode("files");
        setTargetId(uploaded[0]);
        setReferenceId(uploaded[1]);
        setExtraReferences(uploaded.slice(2, 6));
        setChildId(uploaded[6] ?? "");
      } else if (!params.has("new")) {
        try {
          const value = sessionStorage.getItem(draftKey);
          const draft = historical?.configuration ? restoreConfiguration(historical.configuration)
            : value ? JSON.parse(value) as Draft : null;
          if (draft && [draft.targetId, draft.referenceId, draft.childId, ...draft.extraReferences]
            .every(id => !id || eligible.has(id))) {
            setMode(draft.mode);
            setAutomatic(draft.automatic ?? draft.step === 1);
            setTargetId(draft.targetId);
            setReferenceId(draft.referenceId);
            setExtraReferences(draft.extraReferences);
            setPairs(draft.pairs);
            setChildId(draft.childId);
            setKeyPairs(draft.keyPairs);
            setK(draft.k);
            setSavedFields(draft.fields);
            setStep(draft.mode === "files" && available.some(item =>
              [draft.targetId, draft.referenceId, draft.childId, ...draft.extraReferences].includes(item.id) && !item.confirmed
            ) ? 1 : draft.step);
          }
        } catch {
          // Browser storage may be unavailable.
        }
      }
      setReady(true);
    }).catch(err => { if (!controller.signal.aborted) { setError(err.message); setReady(true); } });
    return () => controller.abort();
  }, []);

  const selected = [target, reference, ...extraReferences.map(id => datasets.find(item => item.id === id)), ...(childId ? [child] : [])];
  const pending = selected.filter((item): item is Dataset => !!item && !item.confirmed);
  const haveFiles = selected.every(Boolean);
  const saved = (name: string, fallback = "") => savedFields?.find(([field]) => name === field)?.[1] ?? fallback;

  function saveDraft(fields?: FormData) {
    if (!fields && formRef.current) fields = new FormData(formRef.current);
    if (!fields) return;
    const draft: Draft = {
      mode, targetId, referenceId, extraReferences, pairs, childId, keyPairs, k, step, automatic,
      fields: Array.from(fields.entries()).filter((entry): entry is [string, string] => typeof entry[1] === "string"),
    };
    try { sessionStorage.setItem(draftKey, JSON.stringify(draft)); } catch { /* storage is optional */ }
  }

  function move(next: number) {
    setError("");
    setPreview(undefined);
    setPreviewError("");
    setStep(next);
    requestAnimationFrame(() => document.getElementById("comparison-step")?.focus());
  }

  function updatePair(index: number, update: Partial<Pair>) {
    setPairs(current => current.map((pair, offset) => offset === index ? { ...pair, ...update } : pair));
  }

  useEffect(() => {
    if (ready) saveDraft();
  }, [ready, mode, targetId, referenceId, extraReferences, pairs, childId, keyPairs, k, step, revision, automatic]);

  const config = useCallback((fields: FormData) => ({
    k, include_visits: mode === "demo" && fields.has("visits"),
    compare_models: fields.has("compare"),
    l: fields.get("diversity") ? Number(fields.get("diversity")) : null,
    t: fields.get("distance") ? Number(fields.get("distance")) : null,
    risk_threshold: Number(fields.get("threshold")) / 100,
    suppression_limit: Number(fields.get("suppression")),
    ...(mode === "files" ? {
      target_id: targetId, reference_id: referenceId, synthetic_inputs: fields.has("synthetic"),
      utility_target: String(fields.get("prediction") || "") || null,
      pairs: pairs.filter(pair => pair.reference).map(pair => ({
        target: pair.target, reference: pair.reference,
        rule: pair.mode === "width" ? { width: pair.amount } : pair.mode === "prefix" ? { prefix: pair.amount } : {},
      })),
      additional_references: extraReferences.map((dataset_id, index) => ({
        dataset_id,
        pairs: pairs.flatMap((pair, pairIndex) => {
          const reference = String(fields.get(`extra-${index}-${pairIndex}`) || "");
          return reference ? [{
            target: pair.target, reference,
            rule: pair.mode === "width" ? { width: pair.amount } : pair.mode === "prefix" ? { prefix: pair.amount } : {},
          }] : [];
        }),
      })),
      relationship: childId ? {
        child_id: childId, parent_key: fields.getAll("parent_key"),
        child_foreign_key: fields.getAll("foreign_key"), child_primary_key: fields.getAll("child_primary_key"),
      } : null,
    } : {}),
  }), [k, mode, targetId, referenceId, pairs, childId, extraReferences]);

  useEffect(() => {
    const form = formRef.current;
    if (!form || automatic || step !== 3 || busy || (mode === "files" && (!haveFiles || pending.length > 0)) || !form.checkValidity()) return;
    const request = config(new FormData(form));
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      api<Preview>("linkage/preview", {
        method: "POST", headers: { ...mutation, "Content-Type": "application/json" },
        body: JSON.stringify(request), signal: controller.signal,
      }).then(result => { setPreview(result); setPreviewError(""); })
        .catch(err => { if (!controller.signal.aborted) { setPreview(undefined); setPreviewError(err.message); } });
    }, 250);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [config, revision, keyPairs, busy, step, mode, haveFiles, pending.length, automatic]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    if (automatic) {
      if (mode === "files" && (!haveFiles || !fields.has("synthetic"))) {
        setError("Choose at least two datasets and confirm that the selected files contain synthetic records.");
        return;
      }
      saveDraft(fields);
      setBusy(true);
      setError("");
      try {
        const result = await api<{ id: string }>("linkage/automatic", {
          method: "POST", headers: { ...mutation, "Content-Type": "application/json" },
          body: JSON.stringify({ dataset_ids: mode === "files" ? [targetId, referenceId, ...extraReferences, ...(childId ? [childId] : [])] : [], synthetic_inputs: fields.has("synthetic") }),
        });
        router.push(`/workspace/linkage/${result.id}`);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Automatic assessment could not finish.");
      } finally {
        setBusy(false);
      }
      return;
    }
    const request = config(fields);
    if (step === 1) {
      if (mode === "files" && (!haveFiles || pending.length || !fields.has("synthetic"))) {
        setError("Select two or more confirmed datasets and confirm that every input is synthetic.");
        return;
      }
      move(mode === "demo" ? 3 : 2);
      return;
    }
    if (step === 2) {
      if (!request.pairs?.length || request.pairs.some(pair => !pair.target) ||
          request.additional_references?.some(reference => !reference.pairs.length || reference.pairs.some(pair => !pair.target))) {
        setError("Map at least one target column to a column in each selected reference.");
        return;
      }
      const relation = request.relationship;
      if (relation && (!relation.child_primary_key.length || relation.parent_key.some(key => !key) ||
          relation.child_foreign_key.some(key => !key))) {
        setError("Complete all ordered key mappings and select the child primary key columns.");
        return;
      }
      move(3);
      return;
    }
    if (mode === "files" && (!haveFiles || pending.length || !fields.has("synthetic"))) {
      move(1);
      setError("Review the selected datasets before running the comparison.");
      return;
    }
    const advanced = event.currentTarget.querySelector<HTMLDetailsElement>("[data-protection-options]");
    if (!event.currentTarget.checkValidity()) {
      if (advanced) advanced.open = true;
      event.currentTarget.reportValidity();
      return;
    }
    saveDraft(fields);
    setBusy(true);
    setError("");
    try {
      const result = await api<{ id: string }>("linkage", {
        method: "POST", headers: { ...mutation, "Content-Type": "application/json" },
        body: JSON.stringify(request),
      });
      router.push(`/workspace/linkage/${result.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The assessment could not finish.");
    } finally {
      setBusy(false);
    }
  }

  return <main className="content">
    <p className="micro">ASSESSMENT / SYNTHETIC DATA</p>
    <h1>Cross-dataset risk</h1>
    <div className="actions"><a href="/workspace/linkage?new=1">Start a fresh comparison →</a><Link href="/workspace/history">Saved comparisons →</Link></div>
    <ol className="comparison-steps" aria-label="Comparison progress">
      {(automatic ? ["Choose files", "Detect and protect", "Results"] : ["Choose files", "Map columns", "Protection settings", "Results"]).map((label, index) =>
        <li key={label} aria-current={(automatic ? busy ? 2 : 1 : step) === index + 1 ? "step" : undefined}>{label}</li>)}
    </ol>
    {!ready && <p role="status">Loading comparison setup…</p>}
    {ready && <form ref={formRef} onSubmit={submit} noValidate onChange={() => {
      setPreview(undefined);
      setPreviewError("");
      setRevision(current => current + 1);
    }}>
      <section className="ruled" aria-labelledby="comparison-step">
        <h2 id="comparison-step" tabIndex={-1}>{["Target and references", "Match columns across datasets", "Protection settings"][step - 1]}</h2>
        <fieldset disabled={busy}>
          <div hidden={step !== 1}>
            <label>Assessment mode<select value={automatic ? "automatic" : "manual"} onChange={event => setAutomatic(event.target.value === "automatic")}>
              <option value="automatic">Automatic detection and protection</option>
              <option value="manual">Manual configuration</option>
            </select></label>
            {automatic && <p>Blackout detects compatible attributes and key relationships, measures candidate risk, tests generalization and suppression, and validates the resulting release.</p>}
            <label>Dataset source<select value={mode} onChange={event => setMode(event.target.value)}>
              <option value="demo">Synthetic hospital and voter-list pair</option>
              <option value="files">Choose registered synthetic files</option>
            </select></label>
            <div className="actions">
              <Link className="button secondary" href={`/workspace/new?mode=compare${automatic ? "" : "&manual=1"}`}>Register multiple synthetic files →</Link>
              {mode === "files" && <Link className="button secondary" href="/workspace/new?from=linkage" onClick={() => saveDraft()}>Register another file →</Link>}
            </div>
            {mode === "demo" ? <p>The demo compares a synthetic hospital table with a voter-list reference. Age uses decade bands and postal codes use three-character prefixes.</p> : <>
              <div className="form-grid">
                <label>Target dataset<select value={targetId} onChange={event => {
                  setTargetId(event.target.value); setPairs([blankPair]); setKeyPairs(1); setSavedFields(null);
                }}>
                  <option value="">Choose a target</option>
                  {datasets.filter(item => item.id !== referenceId && item.id !== childId && !extraReferences.includes(item.id))
                    .map(item => <option key={item.id} value={item.id}>{item.filename}{item.confirmed ? " · Ready" : automatic ? " · Detected roles" : " · Needs review"}</option>)}
                </select></label>
                <label>First reference dataset<select value={referenceId} onChange={event => {
                  setReferenceId(event.target.value); setPairs(current => current.map(pair => ({ ...pair, reference: "" })));
                }}>
                  <option value="">Choose a reference</option>
                  {datasets.filter(item => item.id !== targetId && item.id !== childId && !extraReferences.includes(item.id))
                    .map(item => <option key={item.id} value={item.id}>{item.filename}{item.confirmed ? " · Ready" : automatic ? " · Detected roles" : " · Needs review"}</option>)}
                </select></label>
              </div>
              {extraReferences.map((id, index) => <div className="form-grid" key={index}>
                <label>Reference dataset {index + 2}<select value={id} onChange={event =>
                  setExtraReferences(current => current.map((value, offset) => offset === index ? event.target.value : value))}>
                  <option value="">Choose a reference</option>
                  {datasets.filter(item => item.id !== targetId && item.id !== referenceId && item.id !== childId
                    && (!extraReferences.includes(item.id) || item.id === id))
                    .map(item => <option key={item.id} value={item.id}>{item.filename}{item.confirmed ? " · Ready" : " · Needs review"}</option>)}
                </select></label>
                <button type="button" className="button secondary" onClick={() => setExtraReferences(current =>
                  current.filter((_, offset) => offset !== index))}>Remove reference {index + 2}</button>
              </div>)}
              <button type="button" className="button secondary"
                disabled={extraReferences.length >= 4 || !datasets.some(item => item.id !== targetId && item.id !== referenceId
                  && item.id !== childId && !extraReferences.includes(item.id))}
                onClick={() => setExtraReferences(current => [...current, ""])}>Add reference dataset</button>
              <details className="result-detail" open={!!childId || undefined}><summary>{automatic ? "Include another file" : "Include a related child table"}</summary>
                <label>{automatic ? "Additional dataset" : "Related child table"}<select value={childId} onChange={event => { setChildId(event.target.value); setKeyPairs(1); }}>
                  <option value="">{automatic ? "No additional file" : "Release the target table only"}</option>
                  {datasets.filter(item => item.id !== targetId && item.id !== referenceId && !extraReferences.includes(item.id))
                    .map(item => <option key={item.id} value={item.id}>{item.filename}{item.confirmed ? " · Ready" : " · Needs review"}</option>)}
                </select></label>
              </details>
              {!automatic && !!pending.length && <div className="readiness">
                <h3>Review column classifications to continue</h3>
                <ul>{pending.map(item => <li key={item.id}>
                  <Link href={`/workspace/${item.id}/inspect?from=linkage`} onClick={() => saveDraft()}>Review {item.filename} →</Link>
                </li>)}</ul>
              </div>}
              {automatic && !!pending.length && <p>Blackout will use detected column roles for {pending.length} file{pending.length === 1 ? "" : "s"} and preserve previously confirmed roles.</p>}
              <label className="linkage-confirm"><input type="checkbox" name="synthetic" defaultChecked={!!saved("synthetic")} /> All selected files contain synthetic records.</label>
            </>}
          </div>
          {!automatic && mode === "files" && target && reference && <div hidden={step !== 2}>
            <p>Choose columns with the same meaning. Each reference needs at least one mapping.</p>
            {pairs.map((pair, index) => <div className="form-grid" key={index}>
              <label>Target column {index + 1}<select value={pair.target} onChange={event => updatePair(index, { target: event.target.value, reference: "" })}>
                <option value="">Choose a column</option>
                {target.columns.filter(column => column.role !== "direct").map(column => <option key={column.name}>{column.name}</option>)}
              </select></label>
              <label>First reference column {index + 1}<select value={pair.reference} onChange={event => updatePair(index, { reference: event.target.value })}>
                <option value="">Skip this target column</option>
                {reference.columns.filter(column => column.role !== "direct").map(column => <option key={column.name}>{column.name}</option>)}
              </select></label>
              <label>Generalization {index + 1}<select value={pair.mode} onChange={event => updatePair(index, { mode: event.target.value, amount: event.target.value === "prefix" ? 3 : 10 })}>
                <option value="exact">Keep exact</option><option value="width">Numeric interval</option><option value="prefix">Text prefix</option>
              </select></label>
              {pair.mode !== "exact" && <label>{pair.mode === "prefix" ? "Prefix length" : "Interval width"}
                <input type="number" min="1" max={pair.mode === "prefix" ? 100 : 1000000} required value={pair.amount} onChange={event => updatePair(index, { amount: Number(event.target.value) })} />
              </label>}
              {pairs.length > 1 && <button type="button" className="button secondary" onClick={() => setPairs(pairs.filter((_, offset) => offset !== index))}>Remove mapping {index + 1}</button>}
            </div>)}
            <button type="button" className="button secondary" disabled={pairs.length >= 12} onClick={() => setPairs([...pairs, blankPair])}>Add column mapping</button>
            {extraReferences.map((id, index) => {
              const dataset = datasets.find(item => item.id === id);
              return dataset && <fieldset key={dataset.id}>
                <legend>{dataset.filename} mappings</legend>
                <div className="form-grid">
                  {pairs.map((pair, pairIndex) => pair.target && <label key={pair.target + ":" + pairIndex}>
                    Reference column for {pair.target}<select name={`extra-${index}-${pairIndex}`} defaultValue={saved(`extra-${index}-${pairIndex}`)}>
                      <option value="">Skip this target column</option>
                      {dataset.columns.filter(column => column.role !== "direct").map(column => <option key={column.name}>{column.name}</option>)}
                    </select>
                  </label>)}
                </div>
              </fieldset>;
            })}
            {child && <fieldset key={child.id}>
              <legend>Parent and child keys</legend>
              <p>Choose matching key columns in the same order. The export replaces their values and verifies that retained rows still join.</p>
              {Array.from({ length: keyPairs }, (_, index) => <div className="form-grid" key={index}>
                <label>Parent primary key column {index + 1}<select name="parent_key" required
                  defaultValue={savedFields?.filter(([name]) => name === "parent_key")[index]?.[1] ?? ""}>
                  <option value="">Choose a column</option>
                  {target.columns.filter(column => !pairs.some(pair => pair.target === column.name))
                    .map(column => <option key={column.name}>{column.name}</option>)}
                </select></label>
                <label>Child foreign key column {index + 1}<select name="foreign_key" required
                  defaultValue={savedFields?.filter(([name]) => name === "foreign_key")[index]?.[1] ?? ""}>
                  <option value="">Choose a column</option>
                  {child.columns.map(column => <option key={column.name}>{column.name}</option>)}
                </select></label>
              </div>)}
              <div className="actions">
                <button type="button" className="button secondary" disabled={keyPairs >= 8} onClick={() => setKeyPairs(keyPairs + 1)}>Add key column</button>
                <button type="button" className="button secondary" disabled={keyPairs <= 1} onClick={() => setKeyPairs(keyPairs - 1)}>Remove last key column</button>
              </div>
              <p>Child primary key columns</p>
              <div className="key-options">{child.columns.map(column => <label className="linkage-confirm" key={column.name}>
                <input name="child_primary_key" type="checkbox" value={column.name}
                  defaultChecked={savedFields?.some(([name, value]) => name === "child_primary_key" && value === column.name)} />
                {column.name}
              </label>)}</div>
              <p>If the child has no confirmed quasi-identifiers, its release contains only declared keys.</p>
            </fieldset>}
          </div>}
          <div hidden={automatic || step !== 3}>
            <p>Minimum K sets the smallest allowed group of records with the same matching attributes.</p>
            <label>Minimum K <output>{k}</output><input type="range" min="2" max="32" value={k} onChange={event => setK(Number(event.target.value))} /></label>
            <details className="result-detail" data-protection-options>
              <summary>Advanced privacy and utility settings</summary>
              <div className="form-grid">
                <label>Suppression limit (%)<input name="suppression" type="number" min="0" max="100" step="0.1" defaultValue={saved("suppression", "10")} required /></label>
                <label>Minimum distinct L<input name="diversity" type="number" min="2" max="50000" defaultValue={saved("diversity")} /></label>
                <label>Maximum T distance<input name="distance" type="number" min="0" max="1" step="0.01" defaultValue={saved("distance")} /></label>
                <label>Risk threshold (%)<input name="threshold" type="number" min="0" max="100" step="0.1" defaultValue={saved("threshold", "20")} required /></label>
                {mode === "files" && target && <label>Prediction target<select name="prediction" defaultValue={saved("prediction")}>
                  <option value="">Skip classification evaluation</option>
                  {target.columns.filter(column => column.role !== "direct" && !pairs.some(pair => pair.target === column.name))
                    .map(column => <option key={column.name}>{column.name}</option>)}
                </select></label>}
              </div>
              {mode === "demo" && <label className="linkage-confirm"><input name="visits" type="checkbox" defaultChecked={savedFields === null || !!saved("visits")} /> Include the related visits table in the release</label>}
              <label className="linkage-confirm"><input type="checkbox" name="compare" defaultChecked={!!saved("compare")} /> Compare privacy settings</label>
            </details>
            {preview && <p role="status">K preview · {preview.protected.unique} unique candidates · {pct(preview.protected.above_threshold_rate)} above threshold · {preview.suppressed} suppressed · {preview.passed ? "Checks passed" : "Checks blocked release"}</p>}
            {previewError && <p role="status">Preview unavailable. {previewError}</p>}
          </div>
          <div className="actions">
            {step > 1 && <button className="button secondary" type="button" onClick={() => move(mode === "demo" ? 1 : step - 1)}>Back</button>}
            <button type="submit" className="button" disabled={step === 1 && mode === "files" && (!haveFiles || (!automatic && !!pending.length))}>
              {busy ? "Comparing datasets…" : automatic ? "Run automatic assessment →" : step === 3 ? "Run linkage assessment →" : step === 2 || mode === "demo" ? "Continue to protection →" : "Continue to column mapping →"}
            </button>
          </div>
        </fieldset>
      </section>
    </form>}
    {error && <p className="error" role="alert">{error}</p>}
  </main>;
}
