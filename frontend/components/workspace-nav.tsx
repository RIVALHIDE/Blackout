"use client";

import Link from "next/link";
import { ActiveWorkspace } from "./workspace-settings";
import { usePathname } from "next/navigation";

function Links({ close }: { close?: () => void }) {
  const pathname = usePathname();
  const dataset = pathname.match(/^\/workspace\/(BLK-[A-F0-9]+)\//)?.[1];
  const base = `/workspace/${dataset}`;
  const groups = [
    { name: "Workspace", links: [["Overview", "/workspace"], ["Register dataset", "/workspace/new"], ["Cross-dataset risk", "/workspace/linkage"], ["Benchmark dashboard", "/workspace/benchmarks"]] },
    ...(dataset ? [
      { name: "Assessment", links: [["Inspector", `${base}/inspect`], ["Risk intelligence", `${base}/risk`], ["Initial report", `${base}/reports/initial`]] },
      { name: "Protection", links: [["Protection studio", `${base}/protect`], ["Execution monitor", `${base}/execution`], ["Optimization lab", `${base}/optimize`], ["Private counts", `${base}/aggregates`]] },
      { name: "Audit", links: [["Transformation audit", `${base}/audit`], ["Final report", `${base}/reports/final`], ["Release gate", `${base}/release`]] },
    ] : []),
    { name: "System", links: [["Experiment history", "/workspace/history"], ["Settings", "/workspace/settings"]] },
  ];
  return <nav aria-label="Workspace navigation">{groups.map(({ name, links }) => <div key={name}>
    <p className="micro">{name}</p>
    {links.map(([label, href]) => <Link key={href} href={href} onClick={close} aria-current={pathname === href ? "page" : undefined}>{label}</Link>)}
  </div>)}</nav>;
}

export default function WorkspaceNav() {
  return <aside className="workspace-sidebar">
    <div className="sidebar-desktop"><ActiveWorkspace /><Links /></div>
    <details className="sidebar-mobile">
      <summary className="micro">Workspace navigation</summary>
      <ActiveWorkspace /><Links close={() => document.querySelector(".sidebar-mobile")?.removeAttribute("open")} />
    </details>
  </aside>;
}
