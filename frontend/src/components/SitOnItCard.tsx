import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";

import { ApiError } from "../api";
import { useMe } from "../auth";
import { shekels, time } from "../format";
import { pausesApi, type Pause, type Pauses } from "../life";
import { keep } from "../kept";
import { useAsync } from "../useAsync";

export const days = (p: Pause) => (p.days_of_line ? `About ${p.days_of_line} ${p.days_of_line === 1 ? "day" : "days"} of your money. ` : "");

/** Thinking of buying something: it waits a night, and Vie asks again in the morning. */
export function SitOnItCard() {
  const me = useMe();
  const navigate = useNavigate();
  const loaded = useAsync(() => pausesApi.all(), [], "pauses");
  const [after, setAfter] = useState<Pauses | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const data = after ?? loaded.data;

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");
    } finally {
      setBusy(false);
    }
  };
  const sit = (e: FormEvent) => {
    e.preventDefault();
    if (text.trim()) void run(async () => navigate(`/sit/${(await pausesApi.add(text.trim())).id}`));
  };

  return (
    <section className="card card--accent sit-card">
      <h2 className="section-title">Thinking of buying something?</h2>
      <p className="sit-card__why">Sit on it with me first. If you still want it tomorrow, it's real.</p>
      <form className="quick-log__row" onSubmit={sit}>
        <input className="pill-input pill-input--card" type="text" aria-label="What are you thinking of buying?" placeholder="running shoes 480" maxLength={120} autoComplete="off" value={text} onChange={(e) => setText(e.target.value)} />
        <button className="button button--primary button--compact" type="submit" disabled={busy || !text.trim()}>
          Sit on it
        </button>
      </form>
      {data?.waiting.map((p) => (
        <div key={p.id} className="sit-card__row">
          <Link to={`/sit/${p.id}`}>
            <strong>
              {p.name}, {shekels(p.price)}
            </strong>
            <span>
              {days(p)}
              {new Date(p.ask_at) > new Date() ? `I'll ask at ${time(p.ask_at, me.timezone).replace(":00", "")}.` : "Do you still want it?"}
            </span>
          </Link>
          <button type="button" className="button button--small button--veil" disabled={busy} onClick={() => void run(async () => {
            const next = await pausesApi.decide(p.id, "drop");
            keep("pauses", next);
            setAfter(next);
          })}>
            Let it go
          </button>
        </div>
      ))}
      {data && data.let_go > 0 && <p className="sit-card__saved">You let go of {shekels(data.let_go)} this month.</p>}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
