import { useEffect, useState } from "react";

import { getHealth, type Health } from "../api";
import { VieIcon } from "../components/VieIcon";

type BackendState = { kind: "checking" } | { kind: "ready"; health: Health } | { kind: "unreachable" };

const today = new Intl.DateTimeFormat("en-US", { weekday: "long", month: "long", day: "numeric" });

export function Home() {
  const [backend, setBackend] = useState<BackendState>({ kind: "checking" });

  useEffect(() => {
    const controller = new AbortController();
    getHealth(controller.signal)
      .then((health) => setBackend({ kind: "ready", health }))
      .catch(() => {
        if (!controller.signal.aborted) setBackend({ kind: "unreachable" });
      });
    return () => controller.abort();
  }, []);

  return (
    <>
      <header className="home-header">
        <VieIcon size={44} />
      </header>

      <div className="greeting">
        <span className="greeting__date">{today.format(new Date())}</span>
        <h1 className="title">Hi, there</h1>
      </div>

      <section className="card card--accent">
        <span className="eyebrow">From your manifesto</span>
        <p className="manifesto-line">A whole life, and you on it.</p>
      </section>

      <section className="card">
        <h2 className="section-title">Backend</h2>
        <BackendStatus state={backend} />
      </section>
    </>
  );
}

function BackendStatus({ state }: { state: BackendState }) {
  if (state.kind === "checking") {
    return <span className="status"><span className="status__dot" />Checking…</span>;
  }
  if (state.kind === "unreachable") {
    return <span className="status"><span className="status__dot status__dot--down" />Can't reach the API</span>;
  }
  const ok = state.health.database === "ok";
  return (
    <span className="status">
      <span className={"status__dot " + (ok ? "status__dot--ok" : "status__dot--down")} />
      {ok ? "API and database are up" : "API is up, database is unavailable"}
    </span>
  );
}
