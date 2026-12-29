import { useState } from "react";

import { ApiError } from "../api";
import { PageLoader } from "../components/Breath";
import { Friend } from "../components/Friend";
import { YearTalk } from "../components/YearTalk";
import { shekels } from "../format";
import { yearApi, type Year as YearData, type YearGoal } from "../life";
import { keep } from "../kept";
import { useAsync } from "../useAsync";

const MAX_GOALS = 6;
/** Goals Vie counts by itself. */
const COUNTED: Partial<Record<YearGoal["measure"], string>> = {
  workouts: "Every workout you log counts.",
  no_spend: "Every day without spending counts.",
  thing: "Tick it on Home and it counts here.",
};

/** The year: first a talk that turns into goals, then a dot for every day and how each goal is doing. */
export function Year() {
  const loaded = useAsync(() => yearApi.get(), [], "year");
  const [changed, setNow] = useState<YearData | null>(null);
  const setChanged = (next: YearData) => {
    setNow(next);
    keep("year", next);
  };
  const [talking, setTalking] = useState(false);
  const data = changed ?? loaded.data;

  if (loaded.error) return <p className="body-text">{loaded.error}</p>;
  if (!data) return <PageLoader />;
  if (talking || data.goals.length === 0) {
    return (
      <YearTalk
        year={data}
        onDone={(next) => {
          setChanged(next);
          setTalking(false);
        }}
        onLeave={data.goals.length ? () => setTalking(false) : undefined}
        onTalking={() => setTalking(true)}
      />
    );
  }

  const start = Math.ceil((Date.UTC(data.year, 0, 1) - Date.now()) / 86_400_000);
  return (
    <>
      <div className="greeting">
        <h1 className="title">Your {data.year}</h1>
        <span className="greeting__date">
          {data.day > 0 ? `Day ${data.day}. Each dot is a day, in the color of what went best.` : start <= 1 ? "It starts tomorrow. Every day will get its own dot." : `It starts in ${start} days. Every day will get its own dot.`}
        </span>
      </div>
      <div className="year-dots" role="img" aria-label={`${data.day} of ${data.days_in_year} days lived`}>
        {Array.from({ length: data.days_in_year }, (_, i) => data.days[i] ?? null).map((d, i) => (
          <span key={i} className={i + 1 === data.day ? "year-dots__today" : undefined} style={d ? { background: d === "lived" ? "var(--placeholder)" : `var(--${d}-orb)` } : undefined} />
        ))}
      </div>
      <section className="card year-goals">
        {data.goals.map((g) => (
          <GoalRow key={g.id} goal={g} onChange={setChanged} />
        ))}
      </section>
      {data.goals.length < MAX_GOALS && (
        <button type="button" className="button button--card" onClick={() => setTalking(true)}>
          Talk about another one
        </button>
      )}
    </>
  );
}

function GoalRow({ goal: g, onChange }: { goal: YearGoal; onChange: (year: YearData) => void }) {
  const [open, setOpen] = useState(false);
  const [amount, setAmount] = useState("");
  const [removing, setRemoving] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const money = g.measure === "money";
  const show = (n: number) => (money ? shekels(n) : n.toLocaleString("en-US"));

  const run = async (action: () => Promise<YearData>) => {
    setBusy(true);
    setError(null);
    try {
      onChange(await action());
      setAmount("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="year-goal">
      <button type="button" className="year-goal__top" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Friend area={g.area} level={g.level} size={66} />
        <span className="year-goal__text">
          <span className="year-goal__line">
            <strong>{g.title}</strong>
            <span>
              {show(g.done)} of {show(g.target)}
            </span>
          </span>
          <span className="progress" aria-hidden="true">
            <span className="progress__fill" style={{ width: `${Math.min(100, g.percent)}%`, background: `var(--${g.area}-bar)` }} />
          </span>
          <span className="eyebrow">{g.note}</span>
        </span>
      </button>
      {open && (
        <div className="year-goal__more">
          <p>{g.how}</p>
          {g.said && <p className="eyebrow">You said: {g.said}</p>}
          {g.measure === "count" && (
            <div className="button-row">
              <button type="button" className="button button--small button--dark" disabled={busy} onClick={() => void run(() => yearApi.progress(g.id, "1"))}>
                One more
              </button>
              {g.done > 0 && (
                <button type="button" className="button button--small button--soft" disabled={busy} onClick={() => void run(() => yearApi.progress(g.id, "1", true))}>
                  Take one back
                </button>
              )}
            </div>
          )}
          {money && (
            <form
              className="quick-log__row"
              onSubmit={(e) => {
                e.preventDefault();
                if (amount.trim()) void run(() => yearApi.progress(g.id, amount.trim()));
              }}
            >
              <input className="pill-input" inputMode="decimal" aria-label="Put aside" placeholder="₪200" value={amount} onChange={(e) => setAmount(e.target.value)} />
              <button className="button button--primary button--compact" type="submit" disabled={busy || !amount.trim()}>
                Put aside
              </button>
              {g.done > 0 && (
                <button type="button" className="text-button" disabled={busy || !amount.trim()} onClick={() => void run(() => yearApi.progress(g.id, amount.trim(), true))}>
                  Take out
                </button>
              )}
            </form>
          )}
          {COUNTED[g.measure] && <p className="eyebrow">{COUNTED[g.measure]}</p>}
          {removing ? (
            <div className="confirm-delete" role="group" aria-label="Confirm">
              <span>Let this goal go?</span>
              <button type="button" className="text-button" onClick={() => setRemoving(false)}>
                Keep it
              </button>
              <button type="button" className="text-button text-button--danger" disabled={busy} onClick={() => void run(() => yearApi.remove(g.id))}>
                Let it go
              </button>
            </div>
          ) : (
            <button type="button" className="text-button text-button--left" onClick={() => setRemoving(true)}>
              Let this goal go
            </button>
          )}
          {error && (
            <p className="notice" role="alert">
              {error}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
