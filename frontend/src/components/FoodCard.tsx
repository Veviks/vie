import { useRef, useState, type ChangeEvent, type FormEvent } from "react";

import { ApiError } from "../api";
import { bodyApi, feelingLabel, kcal, mealLabel, photoForUpload, photoTakenAt, type CaloriesToday, type Meal, type MealType } from "../body";
import { CaloriesSheet } from "./CaloriesSheet";
import { addDays, hhmm, time, todayIn, zonedIso } from "../format";
import { FeelingChips, MealSheet } from "./MealSheet";
import { TimeField } from "./TimeField";

const MAIN: MealType[] = ["breakfast", "lunch", "dinner"];

type Props = { meals: Meal[]; calories: CaloriesToday; timeZone: string; onChange: () => void };

/** Meals in free text with a feeling tag and when they were eaten. Calories only if turned on. */
export function FoodCard({ meals, calories, timeZone, onChange }: Props) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [justLogged, setJustLogged] = useState<Meal | null>(null);
  const [editing, setEditing] = useState<Meal | null>(null);
  const [timing, setTiming] = useState(false);
  const [at, setAt] = useState(() => hhmm(new Date().toISOString(), timeZone));
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [reading, setReading] = useState(false);
  const photo = useRef<HTMLInputElement>(null);
  const tracking = calories.tracking;

  /** The picked time today, or last night if that's still ahead of now. */
  const pickedTime = () => {
    const today = todayIn(timeZone);
    const iso = zonedIso(today, at, timeZone);
    return new Date(iso) > new Date() ? zonedIso(addDays(today, -1), at, timeZone) : iso;
  };

  const ago = (minutes: number) => hhmm(new Date(Date.now() - minutes * 60_000).toISOString(), timeZone);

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

  const fromPhoto = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || reading) return;
    setReading(true);
    setError(null);
    try {
      let when = timing && at ? pickedTime() : undefined;
      if (!when) {
        // A photo from the library: it was eaten when the photo was taken (if that was today or yesterday).
        const taken = await photoTakenAt(file);
        const iso = taken && zonedIso(taken.date, taken.time, timeZone);
        const age = iso ? Date.now() - new Date(iso).getTime() : 0;
        if (iso && age > 15 * 60_000 && age < 2 * 86_400_000) when = iso;
      }
      const { data, type } = await photoForUpload(file);
      const meal = await bodyApi.addMealPhoto(data, type, when);
      setTiming(false);
      setJustLogged(meal);
      onChange();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't read that photo. Type what you ate instead.");
    } finally {
      setReading(false);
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
          {tracking ? `${calories.eaten.toLocaleString("en-US")}${calories.target ? ` of ${calories.target.toLocaleString("en-US")}` : ""} kcal` : `${mainCount} of 3 meals`}
        </span>
      </div>
      {tracking && calories.target && (
        <div className="progress" role="progressbar" aria-label="Calories today" aria-valuemin={0} aria-valuemax={calories.target} aria-valuenow={calories.eaten}>
          <div className={"progress__fill" + (calories.eaten > calories.target * 1.1 ? " progress__fill--over" : "")} style={{ width: `${Math.min(100, (calories.eaten * 100) / calories.target)}%` }} />
        </div>
      )}
      <div className="meal-list">
        {meals.map((m) => (
          <button key={m.id} type="button" className="meal" onClick={() => setEditing(m)}>
            <span className="meal__text">
              <span>{mealLabel(m.meal_type)}</span>
              <span className="meal__detail">
                {m.description}, {time(m.eaten_at, timeZone)}
                {tracking && kcal(m) && <span className="meal__kcal"> · {kcal(m)}</span>}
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
          <button className="button button--primary button--compact" type="submit" disabled={busy || reading || !text.trim()}>
            {busy ? "Adding…" : "Add"}
          </button>
        </div>
        <div className="meal-tools">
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
            {tracking && (
              <>
                <button type="button" className="icon-button icon-button--muted" aria-label="Photo of your plate, new or from your library" disabled={reading} onClick={() => photo.current?.click()}>
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M4 8h3l2-3h6l2 3h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1Z" />
                    <circle cx="12" cy="13" r="3.5" />
                  </svg>
                </button>
                <input ref={photo} type="file" accept="image/*" hidden onChange={(e) => void fromPhoto(e)} />
              </>
            )}
          {!timing && <span className="eyebrow">Ate earlier? Tap the clock, or write "at 10 eggs".</span>}
        </div>
        {reading && (
          <span className="eyebrow" role="status">
            Looking at your plate…
          </span>
        )}
        {timing && (
          <>
            <TimeField
              startOpen
              label="When you ate it"
              value={at}
              onChange={setAt}
              quick={[
                { label: "Just now", value: ago(0) },
                { label: "Half an hour ago", value: ago(30) },
                { label: "An hour ago", value: ago(60) },
              ]}
            />
            {new Date(zonedIso(todayIn(timeZone), at, timeZone)) > new Date() && <span className="eyebrow">That's still ahead today, so Vie counts it as yesterday.</span>}
          </>
        )}
      </form>
      {justLogged && (
        <FeelingChips
          label={`${mealLabel(justLogged.meal_type)} logged${tracking && kcal(justLogged) ? ` (${justLogged.description}, ${kcal(justLogged)}; tap it to correct)` : ""}. How did it feel?`}
          value={justLogged.feeling}
          onChange={setFeeling}
        />
      )}
      <button type="button" className="text-button text-button--left food-settings" onClick={() => setSettingsOpen(true)}>
        {tracking ? "Calories and food alerts" : "Track calories and food alerts"}
      </button>
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {editing && (
        <MealSheet
          meal={editing}
          timeZone={timeZone}
          tracking={tracking}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            setJustLogged(null);
            onChange();
          }}
        />
      )}
      {settingsOpen && (
        <CaloriesSheet
          onClose={() => setSettingsOpen(false)}
          onSaved={() => {
            setSettingsOpen(false);
            onChange();
          }}
        />
      )}
    </section>
  );
}
