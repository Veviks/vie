import { useEffect, useRef, useState } from "react";

import { ApiError } from "../api";
import { bodyApi, clock, WEEKDAYS, type Plan, type RoutineItem } from "../body";

type Props = { plan: Plan; onClose: () => void; onSaved: () => void };

/** Do another workout from the routine today, or rest. */
export function SwapSheet({ plan, onClose, onSaved }: Props) {
  const [items, setItems] = useState<RoutineItem[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const el = dialog.current;
    el?.showModal();
    bodyApi.routine().then(setItems).catch(() => setError("Couldn't load your routine."));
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

  const others = (items ?? []).filter((i) => i.id !== plan.workout?.id || plan.status !== "planned");

  return (
    <dialog ref={dialog} className="sheet" aria-labelledby="swap-title" onCancel={onClose} onClick={(e) => e.target === dialog.current && onClose()}>
      <div className="sheet__body">
        <span className="sheet__handle" aria-hidden="true" />
        <div className="sheet__heading">
          <h2 id="swap-title" className="sheet__title">
            {plan.status === "planned" ? "Swap today's workout" : "Do a workout today"}
          </h2>
          <span className="eyebrow">Pick one from your routine. Your plan for other days stays the same.</span>
        </div>
        <div className="option-list">
          {others.map((i) => (
            <button key={i.id} type="button" className="option" disabled={busy} onClick={() => void run(() => bodyApi.swap(i.id))}>
              <span className="option__name">{i.workout_type}</span>
              <span className="option__meta">
                {WEEKDAYS[i.weekday]}
                {i.time ? `, ${clock(i.time)}` : ""}, {i.duration_min} min
              </span>
            </button>
          ))}
          {items && others.length === 0 && <p className="body-text">Your routine has just this one workout. Add more in Edit routine.</p>}
        </div>
        {plan.status === "planned" && (
          <button type="button" className="button button--outline" disabled={busy} onClick={() => void run(bodyApi.skip)}>
            Rest today instead
          </button>
        )}
        {plan.swapped && (
          <button type="button" className="text-button" disabled={busy} onClick={() => void run(bodyApi.undo)}>
            Back to the plan
          </button>
        )}
        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
      </div>
    </dialog>
  );
}
