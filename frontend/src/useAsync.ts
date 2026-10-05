import { useCallback, useEffect, useState } from "react";

/** Load data on mount and whenever deps change; `reload` fetches again. */
export function useAsync<T>(load: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(load, deps);

  const reload = useCallback(() => {
    run()
      .then((value) => {
        setData(value);
        setError(null);
      })
      .catch(() => setError("Couldn't load this. Pull to refresh or try again."));
  }, [run]);

  useEffect(reload, [reload]);
  return { data, error, reload };
}
