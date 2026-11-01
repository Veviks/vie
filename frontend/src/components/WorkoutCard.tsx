import { useEffect, useState } from "react";

import { ApiError } from "../api";
import { bodyApi, clock, setsLabel, type BodyToday, type RoutineItem, type WorkoutLog } from "../body";
import { WorkoutLogSheet } from "./WorkoutLogSheet";

const REST_SECONDS = 60;

type Props = {
  data: BodyToday;
  saved: RoutineItem[];
  timeZone: string;
  onChange: () => void;
};

/** Today: the usual workout if there is one (start it, or log anything else), and what's done. */
export function WorkoutCard({ data, saved, timeZone, onChange }: Props) {
  const { suggestion, body_line } = data;
  const done = data.week.find((d) => d.date === data.today)?.workouts ?? [];
  const [active, setActive] = useState(false);
  const [logging, setLogging] = useState<WorkoutLog | "new" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const finish = async () => {
    if (!suggestion) return;
    setBusy(true);
    setError(null);
    try {
      await bodyApi.logWorkout({
        date: data.today,
        routine_item_id: suggestion.id,
      });
      setActive(false);
      onChange();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");
    } finally {
      setBusy(false);
    }
  };

  let meta = "Today";
  let title = "Move your way";
  let content;
  if (suggestion) {
    meta = ["Usually today", suggestion.time ? clock(suggestion.time) : null, `${suggestion.duration_min} min`].filter(Boolean).join(", ");
    title = suggestion.workout_type;
    content = active ? (
      <WorkoutMode item={suggestion} date={data.today} busy={busy} onFinish={() => void finish()} onStop={() => setActive(false)} />
    ) : (
      <>
        {body_line && <p className="manifesto-line manifesto-line--list">{body_line}</p>}
        {suggestion.exercises.length > 0 && (
          <div className="exercise-list">
            {suggestion.exercises.map((e, i) => (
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
          <button type="button" className="button button--outline button--compact" onClick={() => setLogging("new")}>
            Something else
          </button>
        </div>
      </>
    );
  } else if (done.length > 0) {
    title = "You moved today";
    meta = "Done today";
    content = (
      <>
        {body_line && <p className="manifesto-line manifesto-line--list">{body_line}</p>}
        <div className="exercise-list">
          {done.map((w) => (
            <button key={w.id} type="button" className="exercise exercise--button" onClick={() => setLogging(w)}>
              <span className="exercise__name">{w.workout_type}</span>
              <span className="exercise__sets">{[w.duration_min ? `${w.duration_min} min` : null, w.at ? clock(w.at) : null].filter(Boolean).join(", ") || "Done"}</span>
            </button>
          ))}
        </div>
        <button type="button" className="button button--outline" onClick={() => setLogging("new")}>
          Log another
        </button>
      </>
    );
  } else {
    content = (
      <>
        <p className="body-text">{body_line ?? "No plan to keep today. If you move, log it here, whatever it was."}</p>
        <button type="button" className="button button--dark" onClick={() => setLogging("new")}>
          Log a workout
        </button>
      </>
    );
  }

  return (
    <section className="workout-card" aria-label="Today's workout">
      <div className="workout-card__meta">
        <span>{meta}</span>
      </div>
      <span className="workout-card__title">{title}</span>
      {content}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {logging && (
        <WorkoutLogSheet
          log={logging === "new" ? null : logging}
          saved={saved}
          timeZone={timeZone}
          onClose={() => setLogging(null)}
          onSaved={() => {
            setLogging(null);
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

function WorkoutMode({ item: workout, date, busy, onFinish, onStop }: { item: RoutineItem; date: string; busy: boolean; onFinish: () => void; onStop: () => void }) {
  const [done, setDone] = useProgress(`vie.workout.${date}.${workout.id}`, workout.exercises.length);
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
            <button
              key={i}
              type="button"
              className={"exercise exercise--button" + (done[i] >= e.sets ? " exercise--done" : "")}
              onClick={() => tap(i)}
              aria-label={`${e.name}, ${done[i]} of ${e.sets} sets done`}
            >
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
              localStorage.removeItem(`vie.workout.${date}.${workout.id}`);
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
