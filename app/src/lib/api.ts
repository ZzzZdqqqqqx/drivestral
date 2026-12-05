export const API = (import.meta.env.PUBLIC_API as string) || "http://localhost:8000";

export async function get<T = any>(path: string): Promise<T> {
  const r = await fetch(API + path);
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

export async function post<T = any>(path: string, body: unknown): Promise<T> {
  const r = await fetch(API + path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

const asUtc = (ts: string) => new Date(/Z$|[+-]\d\d:\d\d$/.test(ts) ? ts : ts + "Z");

export const pct = (x: number | null | undefined, d = 0) =>
  x == null || Number.isNaN(x) ? "–" : `${(x * 100).toFixed(d)}%`;
export const signedPct = (x: number | null | undefined, d = 0) =>
  x == null || Number.isNaN(x) ? "–" : `${x > 0 ? "+" : ""}${(x * 100).toFixed(d)}%`;
export const num = (x: number | null | undefined, d = 0) =>
  x == null || Number.isNaN(x) ? "–" : x.toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d });
export const compact = (x: number | null | undefined) =>
  x == null ? "–" : x >= 10000 ? `${(x / 1000).toFixed(1)}k` : num(x);
export const hh = (ts: string) => `${String(asUtc(ts).getUTCHours()).padStart(2, "0")}:00`;
export const day = (ts: string) =>
  asUtc(ts).toLocaleDateString("en-US", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
export const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);
