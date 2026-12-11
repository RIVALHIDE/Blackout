"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { api, type Dataset, mutation } from "../../../components/api";

type Benchmark = { id: string; name: string; url: string; available: boolean };

export default function RegisterDataset() {
  const [source, setSource] = useState("upload");
  const [file, setFile] = useState<File>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const router = useRouter();
  const [benchmarks, setBenchmarks] = useState<Benchmark[]>();
  const [benchmarkError, setBenchmarkError] = useState("");
  const [benchmark, setBenchmark] = useState("");
  useEffect(() => {
    if (source !== "benchmark" || benchmarks || benchmarkError) return;
    const controller = new AbortController();
    api<Benchmark[]>("benchmarks", { signal: controller.signal }).then(items => {
      setBenchmarks(items);
      setBenchmark(items.find(item => item.available)?.id ?? "");
    }).catch((err: Error) => { if (!controller.signal.aborted) setBenchmarkError(err.message); });
    return () => controller.abort();
  }, [source, benchmarks, benchmarkError]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (source === "upload" && !file) {
      setError("Choose a CSV or XLSX file.");
      return;
    }
    const form = new FormData(event.currentTarget);
    const query = new URLSearchParams({ source, filename: file?.name ?? "", purpose: String(form.get("purpose")), context: String(form.get("context")) });
    if (source === "benchmark") query.set("benchmark", benchmark);
    setBusy(true);
    setError("");
    try {
      const dataset = await api<Dataset>(`datasets/upload?${query}`, {
        method: "POST", headers: mutation, body: source === "upload" ? file : undefined,
      });
      router.push(`/workspace/${dataset.id}/inspect`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed.");
      setBusy(false);
    }
  }

  return <main className="content narrow">
    <p className="micro">02 / DATASET REGISTRATION</p><h1>Register dataset</h1>
    <form onSubmit={submit} className="register ruled">
      <fieldset disabled={busy}>
        <legend>Source type</legend>
        <div className="tabs">{[["upload", "Upload file"], ["benchmark", "Benchmark"], ["synthetic", "Synthetic healthcare"]].map(([value, label]) =>
          <button key={value} type="button" aria-pressed={source === value} onClick={() => { setSource(value); setError(""); }}>{label}</button>
        )}</div>
        {source === "upload" ? <div className="dropzone" onDragOver={event => event.preventDefault()} onDrop={event => {
          event.preventDefault(); setFile(event.dataTransfer.files[0]); setError("");
        }}><label htmlFor="dataset-file">Drop dataset here or choose a file</label><p className="micro">CSV / XLSX · UP TO 10 MB</p>
          <input id="dataset-file" type="file" accept=".csv,.xlsx" onChange={event => setFile(event.target.files?.[0])} />
          {file && <p role="status">{file.name}</p>}
        </div> : source === "benchmark" ? <div className="ruled">
          <label>Prepared benchmark<select value={benchmark} onChange={event => setBenchmark(event.target.value)}>
            <option value="" disabled>{benchmarks ? "Select a benchmark" : "Loading benchmarks…"}</option>
            {benchmarks?.map(item => <option key={item.id} value={item.id} disabled={!item.available}>{item.name}{item.available ? "" : " · local archive needed"}</option>)}
          </select></label>
          {benchmarkError && <p className="error" role="alert">{benchmarkError}</p>}
          {benchmarks && !benchmark && <p>Prepare an approved UCI archive on the server to enable registration.</p>}
        </div> : <p className="dropzone">Use a generated healthcare table with example identifiers and sensitive attributes.</p>}
        <div className="form-grid">
          <label>Dataset purpose<select name="purpose"><option value="research">Research</option><option value="machine-learning">Machine learning</option><option value="data-sharing">Data sharing</option></select></label>
          <label>Release context<select name="context"><option value="internal">Internal</option><option value="external">External</option><option value="public">Public</option></select></label>
        </div>
        {error && <p role="alert" className="error">{error}</p>}
        <button className="button" type="submit" disabled={source === "benchmark" && !benchmark}>{busy ? "Registering and scanning…" : "Register & scan →"}</button>
      </fieldset>
    </form>
  </main>;
}
