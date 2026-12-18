import Link from "next/link";
import { Header } from "../components/ui";

export default function Landing() {
  return <><Header /><main className="landing">
    <section className="hero">
      <div>
        <p className="micro hero-label">BLACKOUT / REDACTED</p>
        <h1>Data privacy.<br />Without<br />compromise.</h1>
        <p className="hero-copy">Measure identity exposure and see where your dataset needs protection before you share it.</p>
        <div className="actions"><Link className="button" href="/workspace/new">Scan one file ↗</Link><Link className="button secondary" href="/workspace/linkage">Compare datasets ↗</Link></div>
      </div>
      <figure className="specimen">
        <figcaption className="micro"><span>ILLUSTRATIVE TRANSFORMATION</span><span>01 / 01</span></figcaption>
        <table><thead><tr><th>FIELD</th><th>ORIGINAL</th><th>PROTECTED</th></tr></thead><tbody>
          <tr><th>Record ID</th><td>SYN-0048</td><td><span className="redaction wide" aria-label="Removed" /></td></tr>
          <tr><th>Age</th><td>23</td><td>20–29</td></tr>
          <tr><th>Region</th><td>North</td><td>North</td></tr>
        </tbody></table>
        <p className="micro specimen-note">SYNTHETIC RECORD / AGE GENERALIZATION</p>
      </figure>
    </section>
    <section className="method" aria-label="Privacy methodology">
      <div><h2>01 / Inspect</h2><p>Profile your data and review suggested column classifications.</p></div>
      <div><h2>02 / Measure</h2><p>Calculate matching risk from shared combinations of attributes.</p></div>
      <div><h2>03 / Document</h2><p>Review findings and save the initial assessment as a PDF.</p></div>
    </section>
  </main><footer>BLACKOUT SHIELD <span>PRIVACY IS MEASURABLE.</span></footer></>;
}
