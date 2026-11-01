import { useEffect, useRef, useState, type FormEvent } from "react";

import { ApiError } from "../api";
import { bodyApi, FEELINGS, feelingLabel, mealLabel, type Meal, type MealType } from "../body";
import { hhmm, isoDateIn, zonedIso } from "../format";

const TYPES: MealType[] = ["breakfast", "lunch", "dinner", "snack"];

type Props = { meal: Meal; timeZone: string; tracking?: boolean; onClose: () => void; onSaved: () => void };

/** Edit a meal: what it was, when, which meal, how it felt. */
export function MealSheet({ meal, timeZone, tracking = false, onClose, onSaved }: Props) {
  const [description, setDescription] = useState(meal.description);
  const [at, setAt] = useState(hhmm(meal.eaten_at, timeZone));
  const [calories, setCalories] = useState(meal.calories === null ? "" : String(meal.calories));
  const [type, setType] = useState<MealType>(meal.meal_type);
  const [feeling, setFeeling] = useState<string | null>(meal.feeling);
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
    void run(() =>
      bodyApi.changeMeal(meal.id, {
        description,
        meal_type: type,
        // Same day as before, at the new time.
        ...(at && at !== hhmm(meal.eaten_at, timeZone) ? { eaten_at: zonedIso(isoDateIn(new Date(meal.eaten_at), timeZone), at, timeZone) } : {}),
        // Only send calories when the user changed the number themselves.
        ...(tracking && calories.trim() !== (meal.calories === null ? "" : String(meal.calories))
          ? calories.trim()
            ? { calories: Math.round(Number(calories.replace(/[,\s]/g, ""))) }
            : { clear_calories: true }
          : {}),
        ...(feeling ? { feeling } : { clear_feeling: true }),
      }),
    );
  };

  return (
    <dialog ref={dialog} className="sheet" aria-labelledby="meal-title" onCancel={onClose} onClick={(e) => e.target === dialog.current && onClose()}>
      <form className="sheet__body" onSubmit={save}>
        <span className="sheet__handle" aria-hidden="true" />
        <div className="sheet__heading">
          <h2 id="meal-title" className="sheet__title">
            Edit meal
          </h2>
        </div>
        <label className="field">
          <span className="field__label">What you ate</span>
          <input className="field__input" type="text" required maxLength={300} value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <div className={tracking ? "field-grid field-grid--even" : undefined}>
          <label className="field">
            <span className="field__label">When you ate it</span>
            <input className="field__input" type="time" required value={at} onChange={(e) => setAt(e.target.value)} />
          </label>
          {tracking && (
            <label className="field">
              <span className="field__label">{meal.calories_source === "manual" ? "Calories" : "Calories (estimate)"}</span>
              <input className="field__input" inputMode="numeric" placeholder="kcal" value={calories} onChange={(e) => setCalories(e.target.value)} />
            </label>
          )}
        </div>
        {tracking && !calories.trim() && (
          <button
            type="button"
            className="button button--outline button--small"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const estimated = await bodyApi.estimateMeal(meal.id);
                setCalories(String(estimated.calories ?? ""));
              })
            }
          >
            Estimate calories
          </button>
        )}
        {tracking && meal.protein_g !== null && (
          <span className="eyebrow">
            About {meal.protein_g} g protein, {meal.carbs_g} g carbs, {meal.fat_g} g fat
            {meal.veg_servings ? `, ${meal.veg_servings} veg ${meal.veg_servings === 1 ? "serving" : "servings"}` : ""}
          </span>
        )}
        <div className="field">
          <span className="field__label" id="meal-type-label">
            Meal
          </span>
          <div className="segmented" role="radiogroup" aria-labelledby="meal-type-label">
            {TYPES.map((t) => (
              <button key={t} type="button" role="radio" aria-checked={type === t} className={"segmented__option" + (type === t ? " segmented__option--on" : "")} onClick={() => setType(t)}>
                {mealLabel(t)}
              </button>
            ))}
          </div>
        </div>
        <FeelingChips value={feeling} onChange={setFeeling} />
        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
        <button className="button button--primary" type="submit" disabled={busy || !description.trim()}>
          {busy ? "Saving…" : "Save"}
        </button>
        {confirmDelete ? (
          <div className="confirm-delete" role="group" aria-label="Confirm delete">
            <span>Delete this meal?</span>
            <button type="button" className="text-button" onClick={() => setConfirmDelete(false)}>
              Keep it
            </button>
            <button type="button" className="text-button text-button--danger" disabled={busy} onClick={() => void run(() => bodyApi.removeMeal(meal.id))}>
              Delete
            </button>
          </div>
        ) : (
          <button type="button" className="text-button text-button--danger" onClick={() => setConfirmDelete(true)}>
            Delete meal
          </button>
        )}
      </form>
    </dialog>
  );
}

export function FeelingChips({ value, onChange, label = "How it felt" }: { value: string | null; onChange: (v: string | null) => void; label?: string }) {
  return (
    <div className="field">
      <span className="field__label">{label}</span>
      <div className="chips">
        {FEELINGS.map((f) => (
          <button key={f} type="button" aria-pressed={value === f} className={"time-chip" + (value === f ? " time-chip--on" : "")} onClick={() => onChange(value === f ? null : f)}>
            {feelingLabel(f)}
          </button>
        ))}
      </div>
    </div>
  );
}
