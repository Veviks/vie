import { useEffect, useState, type Dispatch, type SetStateAction } from "react";

/* What each screen last showed, in memory only. Coming back to a tab starts from it instead of
   an empty screen, while the fresh answer loads. Cleared whenever the session changes. */
const FRESH_MS = 30 * 60_000; // older than this, a loader is more honest than old numbers
const shown = new Map<string, { value: unknown; at: number }>();

export function keep(key: string, value: unknown): void {
  shown.set(key, { value, at: Date.now() });
}

export function recall<T>(key: string): T | null {
  const entry = shown.get(key);
  return entry && Date.now() - entry.at < FRESH_MS ? (entry.value as T) : null;
}

export const forgetAll = (): void => shown.clear();

/** State that's still there when the screen opens again. Without a key it's plain state. */
export function useKept<T>(key?: string): [T | null, Dispatch<SetStateAction<T | null>>] {
  const [value, setValue] = useState<T | null>(() => (key ? recall<T>(key) : null));
  useEffect(() => {
    if (key && value !== null) keep(key, value);
  }, [value]); // eslint-disable-line react-hooks/exhaustive-deps
  return [value, setValue];
}
