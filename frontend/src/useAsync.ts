import { useCallback, useEffect, useState } from "react";

import { useKept } from "./kept";

/** Load data on mount and whenever deps change; `reload` fetches again. With `key`, the screen opens on what it showed last time while the new answer loads. */
export function useAsync<T>(load: () => Promise<T>, deps: unknown[], key?: string) {
  const [data, setData] = useKept<T>(key);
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
