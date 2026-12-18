import Link from "next/link";
import adult from "../../../../docs/adult-benchmark.json";
import bank from "../../../../docs/bank-benchmark.json";
import credit from "../../../../docs/credit-benchmark.json";
import { pct } from "../../../components/api";
import { Section } from "../../../components/ui";

const benchmarks = [
  { name: "Adult Census", data: adult },
  { name: "Bank Marketing", data: bank },
  { name: "Credit Card Default", data: credit },
];

export default function BenchmarkDashboard() {
  return <main className="content">
    <p className="micro">UCI / BENCHMARK RESULTS</p>
    <h1>Benchmark dashboard</h1>
    <p>Measured from standalone protection runs with K ≥ 5, suppression ≤ 10%, and a separate seeded test split.</p>
    <div className="actions"><Link className="button secondary" href="/workspace/new?source=benchmark">Register a benchmark →</Link></div>
    <Section title="Privacy and held-out accuracy">
      <div className="table-scroll"><table>
        <thead><tr><th>Dataset</th><th>Rows retained</th><th>Matching risk before → after</th><th>Accuracy before → after</th><th>Minimum K</th></tr></thead>
        <tbody>{benchmarks.map(({ name, data }) => <tr key={name}>
          <th>{name}</th><td>{data.rows_retained.toLocaleString()} / {data.rows.toLocaleString()}</td>
          <td>{pct(data.baseline_risk)} → {pct(data.protected_risk)}</td>
          <td>{pct(data.held_out_utility.original.accuracy)} → {pct(data.held_out_utility.protected.accuracy)}</td>
          <td>{data.minimum_k}</td>
        </tr>)}</tbody>
      </table></div>
    </Section>
    {benchmarks.map(({ name, data }) => <Section key={name} title={name}>
      <p>Selected {data.selection.candidates.find(candidate => candidate.id === data.selection.selected_id)?.label ?? "No passing configuration"}.</p>
      <h3>Privacy and utility candidates</h3>
      <div className="table-scroll"><table><thead><tr><th>Candidate</th><th>Average matching risk</th><th>Validation F1</th><th>Changed QID cells</th><th>Suppression</th></tr></thead>
        <tbody>{data.selection.candidates.map(candidate => <tr key={candidate.id}>
          <th>{candidate.label}{candidate.id === data.selection.selected_id && " · selected"}</th>
          <td>{pct(candidate.risk)}</td><td>{pct(candidate.validation_f1)}</td><td>{pct(candidate.loss)}</td>
          <td>{candidate.suppression_percent === null ? "—" : pct(candidate.suppression_percent / 100)}</td>
        </tr>)}</tbody>
      </table></div>
      <details>
        <summary>Aggregate query errors</summary>
        <div className="table-scroll"><table><thead><tr><th>Query</th><th>Original</th><th>Protected</th><th>Absolute error</th></tr></thead>
          <tbody>{data.query_error.map(row => <tr key={row.query}><th>{row.query}</th><td>{row.before.toLocaleString()}</td><td>{row.after.toLocaleString()}</td><td>{row.absolute_error.toLocaleString()}</td></tr>)}</tbody>
        </table></div>
      </details>
    </Section>)}
  </main>;
}
