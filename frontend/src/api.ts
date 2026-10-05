const API_URL = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export type Health = { status: "ok" | "degraded"; database: "ok" | "unavailable" };

export async function getHealth(signal?: AbortSignal): Promise<Health> {
  const response = await fetch(`${API_URL}/api/health`, { signal });
  if (!response.ok && response.status !== 503) {
    throw new Error(`Health check failed with ${response.status}`);
  }
  return (await response.json()) as Health;
}
