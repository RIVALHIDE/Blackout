"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useEffect, useState } from "react";
import { api, type Dataset, mutation } from "../../../components/api";

type UploadLimits = { bytes: number; rows: number; columns: number };
const mebibyte = 1024 * 1024;

function uploadFile(query: URLSearchParams, file: File, onProgress: (percent: number) => void) {
  return new Promise<Dataset>((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", `/api/datasets/upload?${query}`);
    request.responseType = "json";
    for (const [name, value] of Object.entries(mutation)) request.setRequestHeader(name, value);
    request.upload.onprogress = event => {
      if (event.lengthComputable) onProgress(Math.floor(100 * event.loaded / event.total));
    };
    request.upload.onload = () => onProgress(100);
    request.onerror = () => reject(new Error("The connection was lost during upload."));
    request.onload = () => {
      if (request.status >= 200 && request.status < 300 && request.response?.id) resolve(request.response as Dataset);
      else reject(new Error(request.response?.detail ?? (
        request.status === 413 ? "The server or its hosting proxy rejected the file size." : `Upload failed (${request.status}).`
      )));
    };
    request.send(file);
  });
}

type BatchFile = { file: File; id?: string; error?: string };
type Benchmark = { id: string; name: string; url: string; available: boolean };

export default function RegistrationPage() {
  return <Suspense fallback={<main className="content"><p role="status">Loading dataset registration…</p></main>}>
    <RegisterDataset />
  </Suspense>;
}

function RegisterDataset() {
  const [source, setSource] = useState("upload");
  const [file, setFile] = useState<File>();
  const [batch, setBatch] = useState<BatchFile[]>([]);
  const params = useSearchParams();
  const comparison = params.get("mode") === "compare";
  const automatic = comparison && params.get("manual") !== "1";
  const returnToLinkage = params.get("from") === "linkage";
  const [activeFile, setActiveFile] = useState("");
  const [limits, setLimits] = useState<UploadLimits>();
  const [progress, setProgress] = useState<number>();
  const [busy, setBusy] = useState(false);
  const [assessing, setAssessing] = useState(false);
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

  useEffect(() => {
    const request = new AbortController();
    api<UploadLimits>("upload-limits", { signal: request.signal }).then(setLimits).catch(err => {
      if (!request.signal.aborted) setError(err.message);
    });
    return () => request.abort();
  }, []);

  useEffect(() => {
    if (comparison) setSource("upload");
    else if (params.get("source") === "benchmark") setSource("benchmark");
  }, [comparison, params]);

  function fileError(next: File) {
    if (!/\.(csv|xlsx)$/i.test(next.name)) return "Choose a CSV or XLSX file.";
    if (!next.size) return "Choose a non-empty file.";
    if (limits && next.size > limits.bytes) return `Choose a file up to ${limits.bytes / mebibyte} MiB.`;
    return "";
  }

  function chooseFiles(files: FileList) {
    setError("");
    if (!files.length) return;
    if (comparison) {
      const selected = Array.from(files).filter(next => !batch.some(item =>
        item.file.name === next.name && item.file.size === next.size && item.file.lastModified === next.lastModified
      ));
      if (batch.length + selected.length > 7) {
        setError("Choose up to seven files for this assessment.");
        return;
      }
      const rejected = selected.find(next => fileError(next));
      if (rejected) {
        setError(`${rejected.name}: ${fileError(rejected)}`);
        return;
      }
      setBatch(items => [...items, ...selected.map(next => ({ file: next }))]);
      return;
    }
    if (files.length > 1) {
      setError("You dropped multiple files. Choose one file or open Compare datasets to register them together.");
      return;
    }
    const issue = fileError(files[0]);
    if (issue) setError(issue);
    else setFile(files[0]);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (comparison) {
      if (batch.length < 2) return;
      if (automatic && !form.has("synthetic")) {
        setError("Confirm that all input files contain synthetic records.");
        return;
      }
      setBusy(true);
      setError("");
      const ids: string[] = [];
      try {
        for (const [index, item] of batch.entries()) {
          if (item.id) {
            ids.push(item.id);
            continue;
          }
          setActiveFile(item.file.name);
          setProgress(undefined);
          const issue = fileError(item.file);
          try {
            if (issue) throw new Error(issue);
            const query = new URLSearchParams({ source: "upload", filename: item.file.name,
              purpose: String(form.get("purpose")), context: String(form.get("context")) });
            const dataset = await uploadFile(query, item.file, setProgress);
            ids.push(dataset.id);
            setBatch(current => current.map((entry, position) => position === index ? { file: item.file, id: dataset.id } : entry));
          } catch (err) {
            const message = err instanceof Error ? err.message : "Registration failed.";
            setBatch(current => current.map((entry, position) => position === index ? { ...entry, error: message } : entry));
          }
        }
        if (ids.length === batch.length) {
          if (automatic) {
            setAssessing(true);
            setProgress(undefined);
            const result = await api<{ id: string }>("linkage/automatic", {
              method: "POST", headers: { ...mutation, "Content-Type": "application/json" },
              body: JSON.stringify({ dataset_ids: ids, synthetic_inputs: true }),
            });
            router.push(`/workspace/linkage/${result.id}`);
          } else router.push(`/workspace/linkage?manual=1&files=${encodeURIComponent(ids.join(","))}`);
        }
        else setError("Some files could not be registered. Retry the files with errors or remove them to continue.");
      } catch (err) {
        setError(err instanceof Error ? err.message : "Automatic assessment could not finish. Retry to use the already registered files.");
      } finally {
        setBusy(false);
        setAssessing(false);
        setActiveFile("");
      }
      return;
    }
    if (source === "upload" && !file) {
      setError("Choose a CSV or XLSX file.");
      return;
    }
    if (source === "upload" && file && limits && file.size > limits.bytes) {
      setError(`Choose a file up to ${limits.bytes / mebibyte} MiB.`);
      return;
    }
    const query = new URLSearchParams({ source, filename: file?.name ?? "", purpose: String(form.get("purpose")), context: String(form.get("context")) });
    if (source === "benchmark") query.set("benchmark", benchmark);
    setBusy(true);
    setError("");
    try {
      setProgress(undefined);
      const dataset = source === "upload" && file
        ? await uploadFile(query, file, setProgress)
        : await api<Dataset>(`datasets/upload?${query}`, { method: "POST", headers: mutation });
      router.push(`/workspace/${dataset.id}/inspect${returnToLinkage ? "?from=linkage" : ""}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed.");
      setBusy(false);
    }
  }

  return <main className="content narrow">
    <p className="micro">02 / DATASET REGISTRATION</p><h1>{comparison ? "Register files for comparison" : "Register dataset"}</h1>
    <p>{automatic ? "Add two or more synthetic files. The first file is the release target. Blackout will detect compatible attributes and apply privacy protection automatically." : comparison ? "Add the synthetic target and at least one synthetic reference. Review their column classifications after upload." : "Scan one dataset for privacy risk."}</p>
    {!comparison && <div className="actions"><Link className="button secondary" href="/workspace/new?mode=compare">Compare datasets instead →</Link></div>}
    <form onSubmit={submit} className="register ruled">
      <fieldset disabled={busy}>
        <legend>Source type</legend>
        {!comparison && <div className="tabs">{[["upload", "Upload file"], ["benchmark", "Benchmark"], ["synthetic", "Synthetic healthcare"]].map(([value, label]) =>
          <button key={value} type="button" aria-pressed={source === value} onClick={() => { setSource(value); setError(""); }}>{label}</button>
        )}</div>}
        {source === "upload" ? <div className="dropzone" onDragOver={event => event.preventDefault()} onDrop={event => {
          event.preventDefault(); if (!busy) chooseFiles(event.dataTransfer.files);
        }}><label htmlFor="dataset-file">{comparison ? "Drop synthetic datasets here or choose files" : "Drop a dataset here or choose a file"}</label><p className="micro">CSV / XLSX{limits && ` · UP TO ${limits.bytes / mebibyte} MiB · ${limits.rows.toLocaleString()} ROWS · ${limits.columns} COLUMNS`}</p>
          <input id="dataset-file" type="file" accept=".csv,.xlsx" multiple={comparison} onChange={event => { if (event.target.files) chooseFiles(event.target.files); event.target.value = ""; }} />
          {!comparison && file && <p role="status">{file.name} · {(file.size / mebibyte).toFixed(2)} MiB</p>}
          {comparison && !!batch.length && <ul className="file-queue">{batch.map((item, index) => <li key={`${item.file.name}-${index}`}>
            <span>{item.file.name} · {(item.file.size / mebibyte).toFixed(2)} MiB{automatic && index === 0 ? " · Release target" : ""}{item.id ? " · Registered" : ""}</span>
            {item.error && <span className="error">{item.error}</span>}
            {automatic && index > 0 && <button type="button" className="button secondary" disabled={busy}
              onClick={() => setBatch(items => [items[index], ...items.filter((_, position) => position !== index)])}>Make release target</button>}
            <button type="button" className="button secondary" disabled={busy}
              aria-label={`Remove ${item.file.name} from comparison`} onClick={() => setBatch(items => items.filter((_, position) => position !== index))}>
              Remove from list
            </button>
          </li>)}</ul>}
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
        {automatic && <label className="linkage-confirm"><input name="synthetic" type="checkbox" required /> All selected files contain synthetic records.</label>}
        {busy && progress !== undefined && <div role="status">
          {activeFile && <p>{activeFile}</p>}
          <progress aria-label="Dataset upload progress" max={100} value={progress} />
          <span>{progress < 100 ? ` ${progress}% uploaded` : " Upload complete. Scanning dataset…"}</span>
        </div>}
        {error && <p role="alert" className="error">{error}</p>}
        {assessing && <p role="status">Detecting matching attributes, checking keys and evaluating protection policies…</p>}
        <button className="button" type="submit" disabled={comparison ? batch.length < 2 : (source === "benchmark" && !benchmark) || (source === "upload" && !file)}>
          {busy ? assessing ? "Assessing datasets…" : "Registering and scanning…" : comparison
            ? automatic ? batch.length > 0 && batch.every(item => item.id) ? "Retry automatic assessment →" : "Register & assess automatically →"
              : batch.length > 0 && batch.every(item => item.id) ? "Continue to review →" : "Register files & review →"
            : "Register & scan →"}</button>
      </fieldset>
    </form>
  </main>;
}
