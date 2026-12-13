/** Thin fetch/WS wrapper for backend + middleware API. */
const BASE = "";

export const REFRESH_EVENT = "xore:refresh";

export function notifyRefresh(): void {
  window.dispatchEvent(new Event(REFRESH_EVENT));
}

async function fail(path: string, method: string, res: Response): Promise<never> {
  let detail = "";
  try {
    const body = await res.json();
    const raw = body?.detail ?? body?.message;
    if (raw) detail = typeof raw === "string" ? raw : JSON.stringify(raw);
  } catch {
    /* ignore non-JSON error bodies */
  }
  throw new Error(`${method} ${path}: ${res.status}${detail ? ` ${detail}` : ""}`);
}

export async function apiGet<T>(path: string): Promise<T> {
  const res = await fetch(BASE + path);
  if (!res.ok) await fail(path, "GET", res);
  return res.json() as Promise<T>;
}

export async function apiSend<T>(path: string, method: string, body?: unknown): Promise<T> {
  const res = await fetch(BASE + path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) await fail(path, method, res);
  return res.json() as Promise<T>;
}

export function wsUrl(path: string): string {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}${path}`;
}

/** Small shared helpers for page-level state. */
export function errorMessage(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}
