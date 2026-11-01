import { useEffect, useRef, useState, type FormEvent } from "react";

import { ApiError } from "../api";
import { bodyApi, WEEKDAYS, type Exercise, type RoutineItem } from "../body";

type Props = {
  item: RoutineItem | null;
  onClose: () => void;
  onSaved: () => void;
};

const blank = (): Exercise => ({ name: "", sets: 3, reps: "" });

/** Add or edit a saved workout. A usual day (and time) is optional. */
export function RoutineSheet({ item, onClose, onSaved }: Props) {
  const [day, setDay] = useState<number | null>(item ? item.weekday : null);
  const [name, setName] = useState(item?.workout_type ?? "");
  const [at, setAt] = useState(item?.time?.slice(0, 5) ?? "18:00");
  const [anyTime, setAnyTime] = useState(item ? item.time === null : false);
  const [minutes, setMinutes] = useState(String(item?.duration_min ?? 45));
  const [exercises, setExercises] = useState<Exercise[]>(item?.exercises.length ? item.exercises : [blank()]);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const el = dialog.current;
    el?.showModal();
    return () => el?.close();
  }, []);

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
      weekday: day,
      workout_type: name,
      time: anyTime || day === null ? null : at,
      duration_min: Number(minutes) || 45,
      exercises: exercises.filter((x) => x.name.trim()).map((x) => ({ ...x, sets: Math.min(20, Math.max(1, x.sets || 1)) })),
    };
    void run(() => (item ? bodyApi.changeItem(item.id, body) : bodyApi.addItem(body)));
  };

  const change = (i: number, patch: Partial<Exercise>) => setExercises(exercises.map((x, j) => (j === i ? { ...x, ...patch } : x)));

  return (
    <dialog ref={dialog} className="sheet" aria-labelledby="routine-title" onCancel={onClose} onClick={(e) => e.target === dialog.current && onClose()}>
      <form className="sheet__body" onSubmit={save}>
        <span className="sheet__handle" aria-hidden="true" />
        <div className="sheet__heading">
          <h2 id="routine-title" className="sheet__title">
            {item ? "Edit saved workout" : "Save a workout"}
          </h2>
          <span className="eyebrow">Log it in one tap, any day you do it.</span>
        </div>

        <label className="field">
          <span className="field__label">Workout</span>
          <input className="field__input" type="text" required maxLength={80} value={name} placeholder="Lower body" onChange={(e) => setName(e.target.value)} />
        </label>

        <div className="field">
          <span className="field__label" id="routine-day-label">
            Usual day (optional)
          </span>
          <div className="day-picker" role="radiogroup" aria-labelledby="routine-day-label">
            {WEEKDAYS.map((d, i) => (
              <button
                key={d}
                type="button"
                role="radio"
                aria-checked={day === i}
                aria-label={d}
                className={"day-picker__day" + (day === i ? " day-picker__day--on" : "")}
                onClick={() => setDay(day === i ? null : i)}
              >
                {d.slice(0, 2)}
              </button>
            ))}
          </div>
          <span className="eyebrow">{day === null ? "Any day. Tap a day to have Vie suggest it then." : "Vie suggests it that day. Tap the day again to clear it."}</span>
        </div>

        <div className="field-grid field-grid--even">
          <label className="field">
            <span className="field__label">Time</span>
            <input className="field__input" type="time" value={at} disabled={anyTime || day === null} onChange={(e) => setAt(e.target.value)} />
          </label>
          <label className="field">
            <span className="field__label">Minutes</span>
            <input className="field__input" type="number" inputMode="numeric" min={5} max={300} required value={minutes} onChange={(e) => setMinutes(e.target.value)} />
          </label>
        </div>
        {day !== null && (
          <div className="switch-row">
            <span className="switch-row__text">
              <span>Any time that day</span>
            </span>
            <button type="button" role="switch" aria-checked={anyTime} aria-label="Any time that day" className="switch" onClick={() => setAnyTime(!anyTime)}>
              <span className="switch__knob" />
            </button>
          </div>
        )}

        <div className="field">
          <span className="field__label">Exercises (optional)</span>
          <div className="exercise-edit">
            <span className="exercise-edit__head" aria-hidden="true">
              <span>Name</span>
              <span>Sets</span>
              <span>Reps</span>
              <span />
            </span>
            {exercises.map((x, i) => (
              <div key={i} className="exercise-edit__row">
                <input className="field__input" type="text" aria-label={`Exercise ${i + 1}`} placeholder="Squats" maxLength={60} value={x.name} onChange={(e) => change(i, { name: e.target.value })} />
                <input
                  className="field__input"
                  type="number"
                  inputMode="numeric"
                  aria-label={`Sets for exercise ${i + 1}`}
                  min={1}
                  max={20}
                  value={x.sets || ""}
                  onChange={(e) => change(i, { sets: Number(e.target.value) })}
                />
                <input
                  className="field__input"
                  type="text"
                  aria-label={`Reps for exercise ${i + 1}`}
                  placeholder="12"
                  maxLength={20}
                  value={x.reps}
                  onChange={(e) => change(i, { reps: e.target.value })}
                />
                <button
                  type="button"
                  className="icon-button icon-button--muted icon-button--small"
                  aria-label={`Remove exercise ${i + 1}`}
                  onClick={() => setExercises(exercises.filter((_, j) => j !== i))}
                >
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden="true">
                    <path d="M6 6l12 12M18 6 6 18" />
                  </svg>
                </button>
              </div>
            ))}
          </div>
          {exercises.length < 20 && (
            <button type="button" className="dashed-button" onClick={() => setExercises([...exercises, blank()])}>
              Add an exercise
            </button>
          )}
        </div>

        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
        <button className="button button--primary" type="submit" disabled={busy || !name.trim()}>
          {busy ? "Saving…" : "Save"}
        </button>
        {item &&
          (confirmDelete ? (
            <div className="confirm-delete" role="group" aria-label="Confirm delete">
              <span>Remove this saved workout? Workouts you logged stay.</span>
              <button type="button" className="text-button" onClick={() => setConfirmDelete(false)}>
                Keep it
              </button>
              <button type="button" className="text-button text-button--danger" disabled={busy} onClick={() => void run(() => bodyApi.removeItem(item.id))}>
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
