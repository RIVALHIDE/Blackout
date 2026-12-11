"use client";

import { type FormEvent, useEffect, useState } from "react";
import { api, mutation } from "./api";
import { Section } from "./ui";

type Organization = { id: string; name: string; administrator: boolean };
type WorkspaceState = { active: string; organizations: Organization[] };
type Invite = { code: string; expires_at: number };

export function ActiveWorkspace() {
  const [name, setName] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    api<WorkspaceState>("workspaces", { signal: controller.signal }).then(current => {
      setName(current.organizations.find(item => item.id === current.active)?.name ?? "Personal workspace");
    }).catch(() => {});
    return () => controller.abort();
  }, []);
  return name ? <p className="sidebar-workspace-name">{name}</p> : null;
}

export function WorkspaceSettings() {
  const [state, setState] = useState<WorkspaceState>();
  const [invite, setInvite] = useState<Invite>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    api<WorkspaceState>("workspaces", { signal: controller.signal }).then(setState).catch((err: Error) => {
      if (!controller.signal.aborted) setError(err.message);
    });
    return () => controller.abort();
  }, []);

  async function send(path: string, body?: object, redirect = true) {
    setBusy(true);
    setError("");
    try {
      const result = await api<Invite>(path, {
        method: "POST", headers: { ...mutation, "Content-Type": "application/json" },
        body: body ? JSON.stringify(body) : undefined,
      });
      if (redirect) window.location.assign("/workspace");
      else {
        setInvite(result);
        setBusy(false);
      }
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send("workspaces", { name: String(new FormData(event.currentTarget).get("name")) });
  }

  function join(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send("workspaces/join", { code: String(new FormData(event.currentTarget).get("code")).trim() });
  }

  return <Section title="Workspace access">
    {error && <p role="alert" className="error">{error}</p>}
    {state && <>
      <div className="table-scroll"><table><thead><tr><th>Workspace</th><th>Access</th></tr></thead>
        <tbody>{[{ id: "personal", name: "Personal workspace", administrator: false }, ...state.organizations].map(item =>
          <tr key={item.id}><th>{item.name}{item.id === state.active && " · Active"}</th>
            <td><div className="actions">
              {item.id !== state.active && <button disabled={busy} className="button secondary" onClick={() => send(`workspaces/${item.id}/activate`)}>Switch workspace</button>}
              {item.administrator && <button disabled={busy} className="button secondary" onClick={() => send(`workspaces/${item.id}/invites`, undefined, false)}>Generate invite</button>}
            </div></td>
          </tr>
        )}</tbody>
      </table></div>
      {invite && <label className="invite-code">Single-use invite, expires at {new Date(invite.expires_at * 1000).toLocaleTimeString()}
        <input readOnly value={invite.code} onFocus={event => event.target.select()} /></label>}
      <p>Members can inspect, run protection on, and delete datasets in the shared workspace.</p>
      <div className="form-grid">
        <form onSubmit={create}><fieldset disabled={busy}>
          <label>New workspace name<input name="name" required maxLength={80} /></label>
          <button className="button" type="submit">Create workspace</button>
        </fieldset></form>
        <form onSubmit={join}><fieldset disabled={busy}>
          <label>Invite code<input name="code" required maxLength={120} /></label>
          <button className="button secondary" type="submit">Join workspace</button>
        </fieldset></form>
      </div>
    </>}
    {!state && !error && <p role="status">Loading workspaces…</p>}
  </Section>;
}
