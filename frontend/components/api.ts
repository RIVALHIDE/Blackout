export const roles = {
  direct: "Direct identifier",
  quasi: "Quasi-identifier",
  sensitive: "Sensitive attribute",
  other: "Other",
};

export type Role = keyof typeof roles;
export type Column = { name: string; type: string; role: Role; missing: number; distinct: number };
export type Assessment = {
  average_risk: number | null; maximum_risk: number | null; minimum_k: number | null;
  unique_fraction: number | null; high_risk_fraction: number | null;
  distribution: { size: number; groups: number; records: number }[];
  disclosure: { column: string; minimum_l: number; maximum_t: number }[];
  findings: { severity: string; title: string; detail: string; columns: string[] }[];
};
export type Dataset = {
  id: string; filename: string; rows: number; columns: Column[]; duplicate_rows: number;
  purpose: string; context: string; source: string; fingerprint: string; created_at: string;
  confirmed: boolean; assessment: Assessment; suggested_target?: string | null; anjana_available?: boolean;
  primary_key?: string[]; suggested_primary_key?: string[];
};
export type Preview = { headers: string[]; rows: (string | null)[][] };

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api/${path}`, { ...options, cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : `Workspace request failed (${response.status}).`);
  }
  return response.status === 204 ? undefined as T : response.json();
}

export const pct = (number: number | null) => number === null ? "—" : `${(number * 100).toFixed(1)}%`;
export const mutation = { "x-blackout-workspace": "1" };
