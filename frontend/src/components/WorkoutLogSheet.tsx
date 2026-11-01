import { useEffect, useRef, useState, type FormEvent } from "react";

import { ApiError } from "../api";
import { bodyApi, type RoutineItem, type WorkoutLog } from "../body";
import { addDays, todayIn } from "../format";

type Props = {
  log: WorkoutLog | null; // null = a new one
  saved: RoutineItem[];
  timeZone: string;
  onClose: () => void;
  onSaved: () => void;
};

/** Log any workout: one tap from a saved one, or typed freely. Any day, any time, any length. */
export function WorkoutLogSheet({ log, saved, timeZone, onClose, onSaved }: Props) {
  const today = todayIn(timeZone);
  const [from, setFrom] = useState<number | null>(log?.routine_item_id ?? null);
  const [name, setName] = useState(log?.workout_type ?? "");
  const [day, setDay] = useState(log?.date ?? today);
  const [timed, setTimed] = useState(!!log?.at);
  const [at, setAt] = useState(log?.at?.slice(0, 5) ?? "18:00");
  const [minutes, setMinutes] = useState(log?.duration_min ? String(log.duration_min) : "");
  const [notes, setNotes] = useState(log?.notes ?? "");
  const [picking, setPicking] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const el = dialog.current;
    el?.showModal();
    return () => el?.close();
  }, []);

  const pick = (item: RoutineItem) => {
    setFrom(item.id);
    setName(item.workout_type);
    setMinutes(String(item.duration_min));
  };

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");
      setBusy(false);
    }
  };

  const save = (e: FormEvent) => {
    e.preventDefault();
    const body = {
      date: day,
      workout_type: name.trim(),
      at: timed ? at : null,
      duration_min: minutes.trim() ? Number(minutes) : null,
      notes: notes.trim() || null,
    };
    const chosen = saved.find((s) => s.id === from && s.workout_type === body.workout_type);
    void run(() =>
      log
        ? bodyApi.changeWorkout(log.id, body)
        : bodyApi.logWorkout({
            ...body,
            ...(chosen ? { routine_item_id: chosen.id } : {}),
          }),
    );
  };

  const days: [string, string][] = [
    [today, "Today"],
    [addDays(today, -1), "Yesterday"],
  ];
  const otherDay = !days.some(([d]) => d === day);

  return (
    <dialog ref={dialog} className="sheet" aria-labelledby="workout-log-title" onCancel={onClose} onClick={(e) => e.target === dialog.current && onClose()}>
      <form className="sheet__body" onSubmit={save}>
        <span className="sheet__handle" aria-hidden="true" />
        <div className="sheet__heading">
          <h2 id="workout-log-title" className="sheet__title">
            {log ? "Edit workout" : "Log a workout"}
          </h2>
          <span className="eyebrow">Anything you did counts toward your week.</span>
        </div>

        {!log && saved.length > 0 && (
          <div className="field">
            <span className="field__label">Your saved workouts</span>
            <div className="chips">
              {saved.map((s) => (
                <button key={s.id} type="button" aria-pressed={from === s.id} className={"filter-chip filter-chip--inset" + (from === s.id ? " filter-chip--on" : "")} onClick={() => pick(s)}>
                  {s.workout_type}
                </button>
              ))}
            </div>
          </div>
        )}

        <label className="field">
          <span className="field__label">What you did</span>
          <input className="field__input" type="text" required maxLength={80} value={name} placeholder="Pilates, a run, lower body…" onChange={(e) => setName(e.target.value)} />
        </label>

        <div className="field">
          <span className="field__label" id="workout-day-label">
            When
          </span>
          <div className="chips" role="radiogroup" aria-labelledby="workout-day-label">
            {days.map(([d, label]) => (
              <button key={d} type="button" role="radio" aria-checked={day === d} className={"filter-chip filter-chip--inset" + (day === d ? " filter-chip--on" : "")} onClick={() => setDay(d)}>
                {label}
              </button>
            ))}
            {otherDay || picking ? (
              <input
                className={"time-input" + (otherDay ? " time-input--on" : "")}
                type="date"
                aria-label="Another day"
                max={today}
                min={addDays(today, -60)}
                value={day}
                onChange={(e) => e.target.value && setDay(e.target.value)}
              />
            ) : (
              <button type="button" className="filter-chip filter-chip--inset" onClick={() => setPicking(true)}>
                Another day
              </button>
            )}
          </div>
        </div>

        <div className="field-grid field-grid--even">
          <label className="field">
            <span className="field__label">Minutes (optional)</span>
            <input className="field__input" type="number" inputMode="numeric" min={5} max={300} placeholder="45" value={minutes} onChange={(e) => setMinutes(e.target.value)} />
          </label>
          <label className="field">
            <span className="field__label">Time (optional)</span>
            <input
              className="field__input"
              type="time"
              value={timed ? at : ""}
              onChange={(e) => {
                setAt(e.target.value);
                setTimed(!!e.target.value);
              }}
            />
          </label>
        </div>

        <label className="field">
          <span className="field__label">Notes (optional)</span>
          <input className="field__input" type="text" maxLength={300} value={notes} placeholder="Felt strong, new PR on squats" onChange={(e) => setNotes(e.target.value)} />
        </label>

        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
        <button className="button button--primary" type="submit" disabled={busy || !name.trim()}>
          {busy ? "Saving…" : log ? "Save" : "Log it"}
        </button>
        {log &&
          (confirmDelete ? (
            <div className="confirm-delete" role="group" aria-label="Confirm delete">
              <span>Remove this workout?</span>
              <button type="button" className="text-button" onClick={() => setConfirmDelete(false)}>
                Keep it
              </button>
              <button type="button" className="text-button text-button--danger" disabled={busy} onClick={() => void run(() => bodyApi.removeWorkout(log.id))}>
                Remove
              </button>
            </div>
          ) : (
            <button type="button" className="text-button text-button--danger" onClick={() => setConfirmDelete(true)}>
              Remove workout
            </button>
          ))}
      </form>
    </dialog>
  );
}
