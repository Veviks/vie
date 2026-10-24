import { useState, type FormEvent } from "react";

import { ApiError } from "../api";
import { bodyApi, feelingLabel, mealLabel, type Meal, type MealType } from "../body";
import { addDays, hhmm, time, todayIn, zonedIso } from "../format";
import { FeelingChips, MealSheet } from "./MealSheet";

const MAIN: MealType[] = ["breakfast", "lunch", "dinner"];

type Props = { meals: Meal[]; timeZone: string; onChange: () => void };

/** Meals in free text with a feeling tag and when they were eaten. No calories or weight. */
export function FoodCard({ meals, timeZone, onChange }: Props) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [justLogged, setJustLogged] = useState<Meal | null>(null);
  const [editing, setEditing] = useState<Meal | null>(null);
  const [timing, setTiming] = useState(false);
  const [at, setAt] = useState(() => hhmm(new Date().toISOString(), timeZone));

  /** The picked time today, or last night if that's still ahead of now. */
  const pickedTime = () => {
    const today = todayIn(timeZone);
    const iso = zonedIso(today, at, timeZone);
    return new Date(iso) > new Date() ? zonedIso(addDays(today, -1), at, timeZone) : iso;
  };

  const logged = new Set(meals.map((m) => m.meal_type));
  const missing = MAIN.filter((t) => !logged.has(t));
  const mainCount = MAIN.length - missing.length;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const meal = await bodyApi.addMeal(text, timing && at ? pickedTime() : undefined);
      setText("");
      setTiming(false);
      setJustLogged(meal);
      onChange();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const setFeeling = (feeling: string | null) => {
    if (!justLogged) return;
    const meal = { ...justLogged, feeling };
    setJustLogged(meal);
    bodyApi
      .changeMeal(meal.id, feeling ? { feeling } : { clear_feeling: true })
      .then(onChange)
      .catch(() => setError("Couldn't save that. Try again."));
  };

  return (
    <section className="card card--roomy">
      <div className="card__header">
        <h2 className="section-title">Food today</h2>
        <span className="eyebrow">
          {mainCount} of 3 meals
        </span>
      </div>
      <div className="meal-list">
        {meals.map((m) => (
          <button key={m.id} type="button" className="meal" onClick={() => setEditing(m)}>
            <span className="meal__text">
              <span>{mealLabel(m.meal_type)}</span>
              <span className="meal__detail">
                {m.description}, {time(m.eaten_at, timeZone)}
              </span>
            </span>
            {m.feeling && <span className={"meal__feeling" + (m.feeling === "energized" ? " meal__feeling--accent" : "")}>{feelingLabel(m.feeling)}</span>}
          </button>
        ))}
        {missing.map((t) => (
          <label key={t} htmlFor="meal-input" className="meal meal--missing">
            <span className="meal__text">
              <span>{mealLabel(t)}</span>
              <span className="meal__detail">Not logged yet</span>
            </span>
          </label>
        ))}
      </div>

      <form className="quick-log" onSubmit={submit}>
        <label htmlFor="meal-input" className="eyebrow">
          Log a meal
        </label>
        <div className="quick-log__row">
          <input id="meal-input" className="pill-input" type="text" placeholder="pasta with tuna" autoComplete="off" enterKeyHint="done" maxLength={300} value={text} onChange={(e) => setText(e.target.value)} />
          <button
            type="button"
            className={"icon-button icon-button--muted todo__clock" + (timing ? " todo__clock--on" : "")}
            aria-label="When you ate it"
            aria-pressed={timing}
            onClick={() => {
              if (!timing) setAt(hhmm(new Date().toISOString(), timeZone));
              setTiming(!timing);
            }}
          >
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <circle cx="12" cy="12" r="9" />
              <path d="M12 7v5l3 2" />
            </svg>
          </button>
          <button className="button button--primary button--compact" type="submit" disabled={busy || !text.trim()}>
            {busy ? "Adding…" : "Add"}
          </button>
        </div>
        {timing ? (
          <label className="todo-time__at">
            <span>Ate at</span>
            <input className="time-input" type="time" value={at} onChange={(e) => setAt(e.target.value)} />
            {new Date(zonedIso(todayIn(timeZone), at || "00:00", timeZone)) > new Date() && <span className="eyebrow">Last night</span>}
          </label>
        ) : (
          <span className="eyebrow">Ate earlier? Tap the clock, or write it: "at 10 eggs".</span>
        )}
      </form>
      {justLogged && <FeelingChips label={`${mealLabel(justLogged.meal_type)} logged. How did it feel?`} value={justLogged.feeling} onChange={setFeeling} />}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {editing && (
        <MealSheet
          meal={editing}
          timeZone={timeZone}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            setJustLogged(null);
            onChange();
          }}
        />
      )}
    </section>
  );
}
