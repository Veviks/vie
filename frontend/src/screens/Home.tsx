import { useEffect, useState } from "react";

import { getHealth, type Health } from "../api";
import { useAuth, useMe } from "../auth";

type BackendState = { kind: "checking" } | { kind: "ready"; health: Health } | { kind: "unreachable" };

const today = new Intl.DateTimeFormat("en-US", { weekday: "long", month: "long", day: "numeric" });

export function Home() {
  const me = useMe();
  const { signOut } = useAuth();
  const [backend, setBackend] = useState<BackendState>({ kind: "checking" });
  const firstName = me.name.split(" ")[0] || "there";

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
        <div className="avatar" aria-label={`Signed in as ${me.name}`}>
          {firstName[0]?.toUpperCase()}
        </div>
      </header>

      <div className="greeting">
        <span className="greeting__date">{today.format(new Date())}</span>
        <h1 className="title">Hi, {firstName}</h1>
      </div>

      <section className="card card--accent">
        <span className="eyebrow">From your manifesto</span>
        <p className="manifesto-line">A whole life, and you on it.</p>
      </section>

      <section className="card">
        <h2 className="section-title">Account</h2>
        <p className="body-text">
          Signed in as <span className="emphasis">{me.email}</span>
          {me.is_admin && " · admin"}
        </p>
        <span className="status">
          <span className={"status__dot " + (me.calendar_connected ? "status__dot--ok" : "status__dot--down")} />
          {me.calendar_connected ? "Google Calendar connected" : "Google Calendar not connected"}
        </span>
        <BackendStatus state={backend} />
        <button className="button button--secondary" onClick={() => void signOut()}>
          Sign out
        </button>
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
