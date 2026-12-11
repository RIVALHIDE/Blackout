"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useState } from "react";
import { api, type Dataset, mutation } from "./api";
import { Metrics, Section } from "./ui";

type Budget = { queries_remaining: number; epsilon_per_query: number; epsilon_spent: number; epsilon_budget: number };
type Answer = Budget & { count: number; cached: boolean };

export default function PrivateCounts({ id }: { id: string }) {
  const [dataset, setDataset] = useState<Dataset>();
  const [budget, setBudget] = useState<Budget>();
  const [answer, setAnswer] = useState<Answer>();
  const [column, setColumn] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const route = `datasets/${id}/private-count`;

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([api<Dataset>(`datasets/${id}`, { signal: controller.signal }),
      api<Budget>(route, { signal: controller.signal })])
      .then(([nextDataset, nextBudget]) => { setDataset(nextDataset); setBudget(nextBudget); })
      .catch((err: Error) => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [id, route]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setAnswer(undefined);
    setError("");
    setBusy(true);
    try {
      const result = await api<Answer>(route, {
        method: "POST", headers: { ...mutation, "Content-Type": "application/json" },
        body: JSON.stringify({ column: column || null, value: column ? String(form.get("value")) : "" }),
      });
      setAnswer(result);
      setBudget(result);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return <main className="content">
    <p className="micro">{id}</p><h1>Private counts</h1>
    {dataset && <p>{dataset.filename}</p>}
    {budget && <Metrics items={[
      ["New queries remaining", budget.queries_remaining],
      ["Epsilon spent", budget.epsilon_spent.toFixed(3)],
      ["Epsilon per new query", budget.epsilon_per_query.toFixed(3)],
    ]} />}
    {dataset && <Section title="Count query">
      <p>Each new query adds discrete Laplace noise. An identical query returns the same noisy result and uses no additional budget.</p>
      {!dataset.confirmed ? <Link className="button" href={`/workspace/${id}/inspect`}>Confirm classifications →</Link> :
        <form onSubmit={submit}><fieldset disabled={busy}>
          <div className="form-grid">
            <label><span id="count-column">Count rows</span><select aria-labelledby="count-column" value={column} onChange={event => setColumn(event.target.value)}>
              <option value="">All rows</option>
              {dataset.columns.filter(item => item.role !== "direct").map(item => <option key={item.name} value={item.name}>{item.name} equals…</option>)}
            </select></label>
            {column && <label>Exact value<input name="value" maxLength={4096} placeholder="Leave blank to count missing values" /></label>}
          </div>
          <button className="button" type="submit">{busy ? "Counting…" : "Release noisy count →"}</button>
        </fieldset></form>}
      {answer && <p className="count-result" role="status"><strong>{answer.count.toLocaleString()}</strong> noisy count{answer.cached ? " · cached" : ""}</p>}
    </Section>}
    {error && <p className="error" role="alert">{error}</p>}
  </main>;
}
