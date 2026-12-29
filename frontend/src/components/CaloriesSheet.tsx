import { useEffect, useRef, useState } from "react";

import { alertsApi, type Settings } from "../alerts";
import { api, ApiError } from "../api";
import { SwitchRow } from "./SwitchRow";
import { leave } from "./leave";

type Props = { onClose: () => void; onSaved: () => void };

type Plan = {
  resting: number;
  workouts_per_week: number;
  activity_factor: number;
  activity_label: string;
  maintenance: number;
  adjustment: number;
  target: number;
  floored: boolean;
};

const n = (x: number) => x.toLocaleString("en-US");
const GOALS = [
  ["lose", "Lose weight"],
  ["maintain", "Maintain"],
  ["gain", "Gain"],
] as const;

/** Opt-in calorie tracking: a target Vie calculates (or the user's own number), and food alerts. */
export function CaloriesSheet({ onClose, onSaved }: Props) {
  const [s, setS] = useState<Settings | null>(null);
  const [target, setTarget] = useState("");
  const [plan, setPlan] = useState<Plan | null>(null);
  const [planError, setPlanError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const el = dialog.current;
    el?.showModal();
    alertsApi
      .settings()
      .then((loaded) => {
        setS(loaded);
        setTarget(loaded.calorie_target ? String(loaded.calorie_target) : "");
      })
      .catch(() => setError("Couldn't load your settings."));
    return () => leave(el);
  }, []);

  const calculated = s?.calorie_mode === "calculated";
  const details = s && { sex: s.sex, age: s.age, height_cm: s.height_cm, weight_kg: s.weight_kg, goal: s.goal, goal_pace: s.goal === "lose" ? (s.goal_pace ?? "gentle") : null };
  const complete = !!details && !!details.sex && !!details.age && !!details.height_cm && !!details.weight_kg && !!details.goal;

  // Recalculate as they type (code on the server does the math; nothing is saved yet).
  useEffect(() => {
    if (!calculated || !complete) {
      setPlan(null);
      return;
    }
    const timer = window.setTimeout(() => {
      api<Plan>("/api/body/calorie-plan/preview", { method: "POST", body: JSON.stringify(details) })
        .then((p) => {
          setPlan(p);
          setPlanError(null);
        })
        .catch((err) => {
          setPlan(null);
          setPlanError(err instanceof ApiError ? err.message : null);
        });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [calculated, complete, JSON.stringify(details)]); // eslint-disable-line react-hooks/exhaustive-deps

  const set = (changes: Partial<Settings>) => s && setS({ ...s, ...changes });
  const num = (v: string) => (v.trim() ? Number(v.replace(",", ".")) : null);

  const save = async () => {
    if (!s) return;
    const own = target.trim() ? Number(target.replace(/[,\s]/g, "")) : null;
    if (s.track_calories && !calculated && own !== null && (!Number.isFinite(own) || own < 800 || own > 6000)) {
      setError("Set a daily target between 800 and 6,000 kcal, or leave it empty.");
      return;
    }
    if (s.track_calories && calculated && !plan) {
      setError(planError ?? "Fill in your details so Vie can calculate your target.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await alertsApi.updateSettings({
        track_calories: s.track_calories,
        food_gap_alerts: s.food_gap_alerts,
        food_summary_alerts: s.food_summary_alerts,
        food_over_alerts: s.food_over_alerts,
        calorie_mode: s.calorie_mode,
        ...(calculated
          ? { sex: s.sex, age: s.age, height_cm: s.height_cm, weight_kg: s.weight_kg, goal: s.goal, ...(s.goal === "lose" ? { goal_pace: s.goal_pace ?? "gentle" } : {}) }
          : own !== null
            ? { calorie_target: Math.round(own) }
            : {}),
      });
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save. Try again.");
      setBusy(false);
    }
  };

  return (
    <dialog ref={dialog} className="sheet" aria-labelledby="calories-title" onCancel={onClose} onClick={(e) => e.target === dialog.current && onClose()}>
      <div className="sheet__body">
        <span className="sheet__handle" aria-hidden="true" />
        <div className="sheet__heading">
          <h2 id="calories-title" className="sheet__title">
            Calories and food alerts
          </h2>
          <span className="eyebrow">Off unless you turn it on. Estimates are rough, from what you write or a photo of your plate.</span>
        </div>

        {s && (
          <>
            <SwitchRow label="Track calories" hint="Each meal gets an estimate you can correct" checked={s.track_calories} onToggle={() => set({ track_calories: !s.track_calories })} />

            {s.track_calories && (
              <>
                <div className="field">
                  <span className="field__label" id="target-mode">
                    Daily target
                  </span>
                  <div className="segmented" role="radiogroup" aria-labelledby="target-mode">
                    {(
                      [
                        ["calculated", "Calculate for me"],
                        ["manual", "My own number"],
                      ] as const
                    ).map(([mode, label]) => (
                      <button key={mode} type="button" role="radio" aria-checked={s.calorie_mode === mode} className={"segmented__option" + (s.calorie_mode === mode ? " segmented__option--on" : "")} onClick={() => set({ calorie_mode: mode })}>
                        {label}
                      </button>
                    ))}
                  </div>
                </div>

                {calculated ? (
                  <>
                    <div className="field">
                      <span className="field__label" id="goal-label">
                        Your goal
                      </span>
                      <div className="segmented" role="radiogroup" aria-labelledby="goal-label">
                        {GOALS.map(([g, label]) => (
                          <button key={g} type="button" role="radio" aria-checked={s.goal === g} className={"segmented__option" + (s.goal === g ? " segmented__option--on" : "")} onClick={() => set({ goal: g })}>
                            {label}
                          </button>
                        ))}
                      </div>
                    </div>
                    {s.goal === "lose" && (
                      <div className="field">
                        <span className="field__label" id="pace-label">
                          How fast
                        </span>
                        <div className="segmented" role="radiogroup" aria-labelledby="pace-label">
                          {(
                            [
                              ["gentle", "Gentle"],
                              ["steady", "Steady"],
                            ] as const
                          ).map(([p, label]) => (
                            <button key={p} type="button" role="radio" aria-checked={(s.goal_pace ?? "gentle") === p} className={"segmented__option" + ((s.goal_pace ?? "gentle") === p ? " segmented__option--on" : "")} onClick={() => set({ goal_pace: p })}>
                              {label}
                            </button>
                          ))}
                        </div>
                        <span className="eyebrow">Gentle is about 0.25 kg a week, steady about 0.5 kg.</span>
                      </div>
                    )}
                    <div className="field">
                      <span className="field__label" id="sex-label">
                        For the formula
                      </span>
                      <div className="segmented" role="radiogroup" aria-labelledby="sex-label">
                        {(
                          [
                            ["female", "Female"],
                            ["male", "Male"],
                          ] as const
                        ).map(([v, label]) => (
                          <button key={v} type="button" role="radio" aria-checked={s.sex === v} className={"segmented__option" + (s.sex === v ? " segmented__option--on" : "")} onClick={() => set({ sex: v })}>
                            {label}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="calorie-details">
                      <label className="field">
                        <span className="field__label">Age</span>
                        <input className="field__input" inputMode="numeric" value={s.age ?? ""} onChange={(e) => set({ age: num(e.target.value) })} />
                      </label>
                      <label className="field">
                        <span className="field__label">Height (cm)</span>
                        <input className="field__input" inputMode="numeric" value={s.height_cm ?? ""} onChange={(e) => set({ height_cm: num(e.target.value) })} />
                      </label>
                      <label className="field">
                        <span className="field__label">Weight (kg)</span>
                        <input className="field__input" inputMode="decimal" value={s.weight_kg ?? ""} onChange={(e) => set({ weight_kg: num(e.target.value) })} />
                      </label>
                    </div>

                    {plan && (
                      <div className="calorie-plan" role="status">
                        <span className="calorie-plan__target">{n(plan.target)} kcal a day</span>
                        <span className="calorie-plan__row">
                          <span>At rest</span>
                          <span>{n(plan.resting)}</span>
                        </span>
                        <span className="calorie-plan__row">
                          <span>
                            Your routine: {plan.workouts_per_week} {plan.workouts_per_week === 1 ? "workout" : "workouts"} a week ({plan.activity_label}, ×{plan.activity_factor})
                          </span>
                          <span>{n(plan.maintenance)}</span>
                        </span>
                        {plan.adjustment !== 0 && (
                          <span className="calorie-plan__row">
                            <span>Your goal</span>
                            <span>{plan.adjustment > 0 ? `+${n(plan.adjustment)}` : `−${n(-plan.adjustment)}`}</span>
                          </span>
                        )}
                        {plan.floored && <span className="calorie-plan__note">Raised to a safe minimum. Going lower isn't something to do without a dietitian.</span>}
                        <span className="calorie-plan__note">It updates by itself when your routine or details change.</span>
                      </div>
                    )}
                    {planError && <p className="notice">{planError}</p>}
                  </>
                ) : (
                  <label className="field">
                    <span className="field__label">Your daily target</span>
                    <input className="field__input" inputMode="numeric" placeholder="1,800" value={target} onChange={(e) => setTarget(e.target.value)} />
                  </label>
                )}

                <div className="switch-list">
                  <span className="field__label">Calorie alerts</span>
                  <SwitchRow label="Evening summary" hint="Around 8:30 PM: today against your target" checked={s.food_summary_alerts} onToggle={() => set({ food_summary_alerts: !s.food_summary_alerts })} />
                  <SwitchRow label="Over target" hint="Once a day, when a meal takes you well over" checked={s.food_over_alerts} onToggle={() => set({ food_over_alerts: !s.food_over_alerts })} />
                </div>
                <p className="fine-print">This is a standard estimate (Mifflin–St Jeor), not medical advice. A dietitian can tailor it to you. Vie never calls food good or bad.</p>
              </>
            )}
            <SwitchRow
              label="Meal reminders"
              hint="Around 10:30, 1:15 and 7:30 if you haven't logged a real meal yet. A coffee doesn't count."
              checked={s.food_gap_alerts}
              onToggle={() => set({ food_gap_alerts: !s.food_gap_alerts })}
            />
          </>
        )}

        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
        <button type="button" className="button button--primary" disabled={busy || !s} onClick={() => void save()}>
          {busy ? "Saving…" : "Save"}
        </button>
      </div>
    </dialog>
  );
}
