import { forgetAll } from "./kept";

export const API_URL = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

const TOKEN_KEY = "vie.session";

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null): void {
  forgetAll(); // nothing one person saw may show for the next
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // Storage blocked (private mode): the session lasts until the tab closes.
  }
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body) headers.set("Content-Type", "application/json");

  const response = await fetch(`${API_URL}${path}`, { ...init, headers });
  if (response.status === 401) setToken(null);
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { message?: string };
    throw new ApiError(response.status, body.message ?? "Something went wrong.");
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

/** Tell the admin a screen crashed: which one, the error's type and its place in the code. Never its message. */
export function reportCrash(error: unknown): void {
  if (!import.meta.env.PROD || !getToken()) return;
  const known = error instanceof Error;
  const where = (known && error.stack?.match(/[\w.-]+\.js:\d+:\d+/)?.[0]) || "";
  const body = JSON.stringify({ path: window.location.pathname.slice(0, 200), error: known ? error.name.slice(0, 80) : "Error", where });
  void api("/api/problems/screen", { method: "POST", body }).catch(() => undefined);
}

export const loginUrl = `${API_URL}/api/auth/login`;

/** A new demo account in the visitor's own timezone; returns its session token. */
export async function startDemo(): Promise<string> {
  const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const demo = await api<{ token: string }>("/api/auth/demo", { method: "POST", body: JSON.stringify({ timezone }) });
  return demo.token;
}

export type Me = {
  id: number;
  email: string;
  name: string;
  is_admin: boolean;
  timezone: string;
  needs_onboarding: boolean;
  calendar_connected: boolean;
  /** A throwaway account with made-up data, opened with "Try the demo". */
  is_demo: boolean;
};

export type Health = { status: "ok" | "degraded"; database: "ok" | "unavailable" };

export async function getHealth(signal?: AbortSignal): Promise<Health> {
  const response = await fetch(`${API_URL}/api/health`, { signal });
  if (!response.ok && response.status !== 503) {
    throw new Error(`Health check failed with ${response.status}`);
  }
  return (await response.json()) as Health;
}
