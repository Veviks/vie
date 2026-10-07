import { useEffect, useState } from "react";
import { Link } from "react-router";

import { ApiError } from "../api";
import { bodyApi, clock, setsLabel, type BodyToday, type Plan } from "../body";
import { SwapSheet } from "./SwapSheet";

const REST_SECONDS = 60;

type Props = { data: BodyToday; onChange: () => void };

/** Today's workout: the plan, then workout mode (tap a row per set, rest timer), then done. */
export function WorkoutCard({ data, onChange }: Props) {
  const { today, session_number, planned_this_week, body_line } = data;
  const [active, setActive] = useState(false);
  const [swapping, setSwapping] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async (action: () => Promise<Plan>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      setActive(false);
      onChange();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const workout = today.workout;
  const meta = workout
    ? ["Today", workout.time ? clock(workout.time) : null, `${workout.duration_min} min`].filter(Boolean).join(", ")
    : "Today";

  let content;
  if (workout && today.status === "planned" && active) {
    content = <WorkoutMode plan={today} busy={busy} onFinish={() => void run(bodyApi.finish)} onStop={() => setActive(false)} />;
  } else if (workout && today.status === "planned") {
    content = (
      <>
        {body_line && <p className="manifesto-line manifesto-line--list">{body_line}</p>}
        {workout.exercises.length > 0 && (
          <div className="exercise-list">
            {workout.exercises.map((e, i) => (
              <div key={i} className="exercise">
                <span>{e.name}</span>
                <span className="exercise__sets">{setsLabel(e)}</span>
              </div>
            ))}
          </div>
        )}
        <div className="button-row">
          <button type="button" className="button button--dark button--grow" onClick={() => setActive(true)}>
            Start workout
          </button>
          <button type="button" className="button button--outline button--compact" onClick={() => setSwapping(true)}>
            Swap
          </button>
        </div>
      </>
    );
  } else if (today.status === "done") {
    content = (
      <>
        <p className="body-text">Done. {body_line ?? "That one counts."}</p>
        <button type="button" className="text-button text-button--left" disabled={busy} onClick={() => void run(bodyApi.undo)}>
          Undo
        </button>
      </>
    );
  } else {
    content = (
      <>
        <p className="body-text">{today.status === "skipped" ? "Resting today. Your body counts that too." : "Nothing planned. Rest, walk, or move a workout here."}</p>
        <div className="button-row">
          {today.status === "skipped" && (
            <button type="button" className="button button--outline button--compact" disabled={busy} onClick={() => void run(bodyApi.undo)}>
              Back to plan
            </button>
          )}
          <button type="button" className="button button--outline button--compact" onClick={() => setSwapping(true)}>
            Do a workout
          </button>
        </div>
      </>
    );
  }

  const title = (today.status === "planned" || today.status === "done") && workout ? workout.workout_type : "Rest day";

  return (
    <section className="workout-card" aria-label="Today's workout">
      <div className="workout-card__meta">
        <span>{today.status === "planned" || today.status === "done" ? meta : "Today"}</span>
        {session_number && (today.status === "planned" || today.status === "done") && (
          <span>
            Session {session_number} of {planned_this_week}
          </span>
        )}
      </div>
      <span className="workout-card__title">{title}</span>
      {content}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {swapping && (
        <SwapSheet
          plan={today}
          onClose={() => setSwapping(false)}
          onSaved={() => {
            setSwapping(false);
            onChange();
          }}
        />
      )}
    </section>
  );
}

/** Progress lives on this phone only, so a reload mid-workout keeps your ticks. */
function useProgress(key: string, size: number) {
  const [done, setDone] = useState<number[]>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(key) ?? "null");
      if (Array.isArray(saved) && saved.length === size) return saved;
    } catch {
      /* private mode */
    }
    return Array(size).fill(0);
  });
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(done));
    } catch {
      /* private mode */
    }
  }, [key, done]);
  return [done, setDone] as const;
}

function WorkoutMode({ plan, busy, onFinish, onStop }: { plan: Plan; busy: boolean; onFinish: () => void; onStop: () => void }) {
  const workout = plan.workout!;
  const [done, setDone] = useProgress(`vie.workout.${plan.date}.${workout.id}`, workout.exercises.length);
  const [restUntil, setRestUntil] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (restUntil === null) return;
    const id = window.setInterval(() => {
      const t = Date.now();
      setNow(t);
      if (t >= restUntil) {
        setRestUntil(null);
        navigator.vibrate?.(200);
      }
    }, 250);
    return () => window.clearInterval(id);
  }, [restUntil]);

  const tap = (i: number) => {
    const sets = workout.exercises[i].sets;
    const next = done[i] >= sets ? 0 : done[i] + 1;
    setDone(done.map((d, j) => (j === i ? next : d)));
    if (next > 0) {
      setNow(Date.now());
      setRestUntil(Date.now() + REST_SECONDS * 1000);
    }
  };

  const left = restUntil ? Math.max(0, Math.ceil((restUntil - now) / 1000)) : 0;
  const total = workout.exercises.reduce((n, e) => n + e.sets, 0);
  const ticked = done.reduce((n, d) => n + d, 0);

  return (
    <>
      <div className="rest-timer" role="timer" aria-live="off">
        {restUntil ? (
          <>
            <span className="rest-timer__time">
              {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}
            </span>
            <span className="rest-timer__label">Rest</span>
            <button type="button" className="text-button" onClick={() => setRestUntil((r) => (r ?? Date.now()) + 30_000)}>
              +30s
            </button>
            <button type="button" className="text-button" onClick={() => setRestUntil(null)}>
              Skip
            </button>
          </>
        ) : (
          <span className="rest-timer__label">{total ? `${ticked} of ${total} sets. Tap a row when a set is done.` : "Go at your own pace."}</span>
        )}
      </div>
      {workout.exercises.length > 0 && (
        <div className="exercise-list">
          {workout.exercises.map((e, i) => (
            <button key={i} type="button" className={"exercise exercise--button" + (done[i] >= e.sets ? " exercise--done" : "")} onClick={() => tap(i)} aria-label={`${e.name}, ${done[i]} of ${e.sets} sets done`}>
              <span className="exercise__name">{e.name}</span>
              <span className="exercise__dots" aria-hidden="true">
                {Array.from({ length: e.sets }, (_, s) => (
                  <span key={s} className={"set-dot" + (s < done[i] ? " set-dot--on" : "")} />
                ))}
              </span>
              <span className="exercise__sets">{setsLabel(e)}</span>
            </button>
          ))}
        </div>
      )}
      <div className="button-row">
        <button
          type="button"
          className="button button--dark button--grow"
          disabled={busy}
          onClick={() => {
            try {
              localStorage.removeItem(`vie.workout.${plan.date}.${workout.id}`);
            } catch {
              /* private mode */
            }
            onFinish();
          }}
        >
          {busy ? "Saving…" : "Finish workout"}
        </button>
        <button type="button" className="button button--outline button--compact" onClick={onStop}>
          Pause
        </button>
      </div>
    </>
  );
}

export function NoRoutineCard() {
  return (
    <section className="workout-card">
      <span className="workout-card__meta">Your week</span>
      <span className="workout-card__title">No routine yet</span>
      <p className="body-text">Add the workouts you do each week. Vie plans your days around them and nudges you before each one.</p>
      <Link to="/body/routine" className="button button--dark">
        Set up my routine
      </Link>
    </section>
  );
}
