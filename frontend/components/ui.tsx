import Link from "next/link";
import type { ReactNode } from "react";

export function Wordmark() {
  return <Link href="/" className="wordmark">BLACKOUT <span className="redaction" aria-hidden="true" /></Link>;
}

export function Header({ workspace = false }: { workspace?: boolean }) {
  return <header className="site-header">
    <div><Wordmark /><div className="micro">PRIVACY INTELLIGENCE SYSTEMS</div></div>
    <Link className="button secondary" href={workspace ? "/workspace" : "/workspace/new"}>{workspace ? "Workspace ↗" : "Enter system ↗"}</Link>
  </header>;
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className="ruled"><h2>{title}</h2>{children}</section>;
}

export function Metrics({ items }: { items: [string, string | number][] }) {
  return <dl className="metrics">{items.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>;
}
