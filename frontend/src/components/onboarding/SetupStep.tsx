import { useEffect, useState, type ReactNode } from "react";
import { useNavigate } from "react-router";

import { ApiError } from "../../api";
import { useAuth } from "../../auth";
import { clock, WEEKDAYS } from "../../body";
import { shekels } from "../../format";
import { onboardingApi, type BudgetRow, type Onboarding, type Reminders, type SetupSection, type WorkoutRow } from "../../onboarding";
import { isIOS, isStandalone, pushState, turnOn, type PushState } from "../../push";

type Props = { state: Onboarding; run: (action: () => Promise<Onboarding>) => Promise<boolean> };

const HARSH = [
  ["soft", "Soft"],
  ["direct", "Direct"],
  ["brutal", "Brutal"],
] as const;
const TONE = [
  ["gentle", "Gentle"],
  ["balanced", "Balanced"],
  ["tough_love", "Tough love"],
] as const;
const label = (pairs: readonly (readonly [string, string])[], v: string) => pairs.find(([k]) => k === v)?.[1] ?? v;
const at = (t: string) => clock(`${t}:00`);

/** Step 7: approve or change each part Vie proposes. Nothing is saved until it's approved. */
export function SetupStep({ state, run }: Props) {
  const setup = state.setup!;
  const navigate = useNavigate();
  const { refresh } = useAuth();
  const [editing, setEditing] = useState<SetupSection | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const approve = async (section: SetupSection, value?: unknown) => {
    setBusy(section);
    setError(null);
    try {
      if (await run(() => onboardingApi.approve(section, value))) setEditing(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");
    } finally {
      setBusy(null);
    }
  };

  const start = async () => {
    setBusy("start");
    setError(null);
    try {
      await run(onboardingApi.complete);
      await refresh();
      navigate("/", { replace: true });
    } catch {
      setError("Couldn't finish. Try again.");
      setBusy(null);
    }
  };

  const total = setup.budgets.reduce((n, b) => n + b.amount, 0);
  const left = (Object.keys(setup.approved) as SetupSection[]).filter((s) => !setup.approved[s]);

  return (
    <>
      <div className="greeting">
        <h1 className="title">Here's your setup</h1>
        <p className="body-text">Approve each part or change it. You can edit everything later.</p>
      </div>

      <SetupCard
        title="Monthly budgets"
        summary={total ? `${shekels(total)} across ${setup.budgets.length} categories` : `${setup.budgets.length} categories, amounts to set`}
        approved={setup.approved.budgets}
        busy={busy === "budgets"}
        editing={editing === "budgets"}
        onEdit={() => setEditing("budgets")}
        onApprove={() => void approve("budgets")}
      >
        {editing === "budgets" ? (
          <BudgetsEditor rows={setup.budgets} busy={busy === "budgets"} onCancel={() => setEditing(null)} onSave={(rows) => void approve("budgets", rows)} />
        ) : (
          <>
            <Rows rows={setup.budgets.map((b) => [b.name, b.amount ? shekels(b.amount) : "No amount yet"])} />
            <span className="setup-card__note">Based on what you told me. After 3 weeks of real spending, I'll suggest adjustments.</span>
          </>
        )}
      </SetupCard>

      <SetupCard
        title="Weekly routine"
        summary={setup.routine.length ? `${setup.routine.length} ${setup.routine.length === 1 ? "workout" : "workouts"} a week` : "No workouts yet"}
        approved={setup.approved.routine}
        busy={busy === "routine"}
        editing={editing === "routine"}
        onEdit={() => setEditing("routine")}
        onApprove={() => void approve("routine")}
      >
        {editing === "routine" ? (
          <RoutineEditor rows={setup.routine} busy={busy === "routine"} onCancel={() => setEditing(null)} onSave={(rows) => void approve("routine", rows)} />
        ) : (
          <>
            {setup.routine.length ? (
              <Rows rows={setup.routine.map((r) => [WEEKDAYS[r.weekday], `${r.workout_type}${r.time ? `, ${at(r.time)}` : ""}`])} />
            ) : (
              <span className="setup-card__note">Add workouts here, or later in Body.</span>
            )}
            {setup.replaces_routine && !setup.approved.routine && <span className="setup-card__note">Approving replaces your current routine.</span>}
          </>
        )}
      </SetupCard>

      <SetupCard
        title="Reminders"
        summary={`${setup.reminders.times.length} a day, plus smart alerts`}
        approved={setup.approved.reminders}
        busy={busy === "reminders"}
        editing={editing === "reminders"}
        onEdit={() => setEditing("reminders")}
        onApprove={() => void approve("reminders")}
      >
        {editing === "reminders" ? (
          <RemindersEditor value={setup.reminders} busy={busy === "reminders"} onCancel={() => setEditing(null)} onSave={(v) => void approve("reminders", v)} />
        ) : (
          <Rows
            rows={[
              ["Times", setup.reminders.times.map(at).join(", ") || "None"],
              ["Tone", label(TONE, setup.reminders.tone)],
              ["Money alerts", label(HARSH, setup.reminders.harshness)],
              ["Quiet hours", `${at(setup.reminders.quiet_start)} to ${at(setup.reminders.quiet_end)}`],
            ]}
          />
        )}
      </SetupCard>

      <SetupCard
        title="Pillars"
        summary="From your manifesto"
        approved={setup.approved.pillars}
        busy={busy === "pillars"}
        editing={false}
        onEdit={() => void run(onboardingApi.back)}
        onApprove={() => void approve("pillars")}
      >
        <div className="chips">
          {setup.pillars.map((p) => (
            <span key={p} className={"chip" + (p === "Love" ? " chip--accent" : p === "Body" ? " chip--soft" : " chip--plain")}>
              {p}
            </span>
          ))}
        </div>
      </SetupCard>

      <InstallCard />

      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {left.length > 0 && <p className="fine-print">Anything you don't approve stays as it is. You can set it up later.</p>}
      <button type="button" className="button button--primary" disabled={busy !== null} onClick={() => void start()}>
        {busy === "start" ? "Starting…" : "Start my app"}
      </button>
    </>
  );
}

type CardProps = {
  title: string;
  summary: string;
  approved: boolean;
  busy: boolean;
  editing: boolean;
  onEdit: () => void;
  onApprove: () => void;
  children: ReactNode;
};

function SetupCard({ title, summary, approved, busy, editing, onEdit, onApprove, children }: CardProps) {
  return (
    <section className="card setup-card">
      <div className="setup-card__head">
        <div className="setup-card__title">
          <h2 className="section-title">{title}</h2>
          <span className="eyebrow">{summary}</span>
        </div>
        {!editing && (
          <div className="setup-card__actions">
            <button type="button" className="text-button" onClick={onEdit}>
              Edit
            </button>
            <button type="button" aria-pressed={approved} aria-label={`Approve ${title.toLowerCase()}`} className={"approve" + (approved ? " approve--on" : "")} disabled={busy || approved} onClick={onApprove}>
              {approved && (
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M20 6 9 17l-5-5" />
                </svg>
              )}
              {approved ? "Approved" : busy ? "Saving…" : "Looks good"}
            </button>
          </div>
        )}
      </div>
      {children}
    </section>
  );
}

function Rows({ rows }: { rows: [string, string][] }) {
  return (
    <div className="setup-rows">
      {rows.map(([a, b], i) => (
        <div key={i} className="setup-row">
          <span>{a}</span>
          <span className="setup-row__value">{b}</span>
        </div>
      ))}
    </div>
  );
}

function EditorButtons({ busy, onCancel }: { busy: boolean; onCancel: () => void }) {
  return (
    <div className="button-row">
      <button type="submit" className="button button--dark button--small button--grow" disabled={busy}>
        {busy ? "Saving…" : "Save and approve"}
      </button>
      <button type="button" className="text-button" onClick={onCancel}>
        Cancel
      </button>
    </div>
  );
}

function BudgetsEditor({ rows, busy, onCancel, onSave }: { rows: BudgetRow[]; busy: boolean; onCancel: () => void; onSave: (rows: BudgetRow[]) => void }) {
  const [items, setItems] = useState(rows.map((r) => ({ name: r.name, amount: r.amount ? String(r.amount / 100) : "" })));
  const set = (i: number, patch: Partial<{ name: string; amount: string }>) => setItems(items.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  return (
    <form
      className="setup-edit"
      onSubmit={(e) => {
        e.preventDefault();
        onSave(items.filter((x) => x.name.trim()).map((x) => ({ name: x.name.trim(), amount: Math.round(Number(x.amount.replace(/[₪,\s]/g, "")) || 0) * 100 })));
      }}
    >
      {items.map((x, i) => (
        <div key={i} className="setup-edit__row setup-edit__row--budget">
          <input className="field__input" aria-label="Category" maxLength={40} value={x.name} onChange={(e) => set(i, { name: e.target.value })} />
          <input className="field__input" aria-label={`Budget for ${x.name}`} inputMode="numeric" placeholder="₪" value={x.amount} onChange={(e) => set(i, { amount: e.target.value })} />
          <RemoveButton label={`Remove ${x.name}`} onClick={() => setItems(items.filter((_, j) => j !== i))} />
        </div>
      ))}
      {items.length < 7 && (
        <button type="button" className="dashed-button" onClick={() => setItems([...items, { name: "", amount: "" }])}>
          Add a category
        </button>
      )}
      <EditorButtons busy={busy} onCancel={onCancel} />
    </form>
  );
}

function RoutineEditor({ rows, busy, onCancel, onSave }: { rows: WorkoutRow[]; busy: boolean; onCancel: () => void; onSave: (rows: WorkoutRow[]) => void }) {
  const [items, setItems] = useState(rows);
  const set = (i: number, patch: Partial<WorkoutRow>) => setItems(items.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const free = [0, 1, 2, 3, 4, 5, 6].find((d) => !items.some((x) => x.weekday === d));
  return (
    <form
      className="setup-edit"
      onSubmit={(e) => {
        e.preventDefault();
        onSave(items.filter((x) => x.workout_type.trim()));
      }}
    >
      {items.map((x, i) => (
        <div key={i} className="setup-edit__row setup-edit__row--workout">
          <select className="field__input" aria-label="Day" value={x.weekday} onChange={(e) => set(i, { weekday: Number(e.target.value) })}>
            {WEEKDAYS.map((d, n) => (
              <option key={d} value={n}>
                {d}
              </option>
            ))}
          </select>
          <input className="field__input" aria-label="Workout" maxLength={80} placeholder="Pilates" value={x.workout_type} onChange={(e) => set(i, { workout_type: e.target.value })} />
          <input className="field__input" aria-label="Time" type="time" value={x.time ?? ""} onChange={(e) => set(i, { time: e.target.value || null })} />
          <RemoveButton label={`Remove ${x.workout_type}`} onClick={() => setItems(items.filter((_, j) => j !== i))} />
        </div>
      ))}
      {free !== undefined && (
        <button type="button" className="dashed-button" onClick={() => setItems([...items, { weekday: free, workout_type: "", time: "18:00", duration_min: 45, exercises: [] }])}>
          Add a workout
        </button>
      )}
      <EditorButtons busy={busy} onCancel={onCancel} />
    </form>
  );
}

function RemindersEditor({ value, busy, onCancel, onSave }: { value: Reminders; busy: boolean; onCancel: () => void; onSave: (v: Reminders) => void }) {
  const [v, setV] = useState(value);
  return (
    <form
      className="setup-edit"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ ...v, times: [...new Set(v.times.filter(Boolean))].sort() });
      }}
    >
      <span className="field__label">Times</span>
      {v.times.map((t, i) => (
        <div key={i} className="setup-edit__row setup-edit__row--time">
          <input className="field__input" type="time" aria-label={`Reminder ${i + 1}`} value={t} onChange={(e) => setV({ ...v, times: v.times.map((x, j) => (j === i ? e.target.value : x)) })} />
          <RemoveButton label={`Remove reminder ${i + 1}`} onClick={() => setV({ ...v, times: v.times.filter((_, j) => j !== i) })} />
        </div>
      ))}
      {v.times.length < 6 && (
        <button type="button" className="dashed-button" onClick={() => setV({ ...v, times: [...v.times, "20:00"] })}>
          Add a time
        </button>
      )}
      <Segmented label="Tone" pairs={TONE} value={v.tone} onChange={(tone) => setV({ ...v, tone })} />
      <Segmented label="Money alerts" pairs={HARSH} value={v.harshness} onChange={(harshness) => setV({ ...v, harshness })} />
      <div className="field-grid field-grid--even">
        <label className="field">
          <span className="field__label">Quiet from</span>
          <input className="field__input" type="time" required value={v.quiet_start} onChange={(e) => setV({ ...v, quiet_start: e.target.value })} />
        </label>
        <label className="field">
          <span className="field__label">Until</span>
          <input className="field__input" type="time" required value={v.quiet_end} onChange={(e) => setV({ ...v, quiet_end: e.target.value })} />
        </label>
      </div>
      <EditorButtons busy={busy} onCancel={onCancel} />
    </form>
  );
}

function Segmented({ label: name, pairs, value, onChange }: { label: string; pairs: readonly (readonly [string, string])[]; value: string; onChange: (v: string) => void }) {
  return (
    <div className="field">
      <span className="field__label">{name}</span>
      <div className="segmented" role="radiogroup" aria-label={name}>
        {pairs.map(([k, l]) => (
          <button key={k} type="button" role="radio" aria-checked={value === k} className={"segmented__option" + (value === k ? " segmented__option--on" : "")} onClick={() => onChange(k)}>
            {l}
          </button>
        ))}
      </div>
    </div>
  );
}

function RemoveButton({ label: name, onClick }: { label: string; onClick: () => void }) {
  return (
    <button type="button" className="icon-button icon-button--muted icon-button--small" aria-label={name} onClick={onClick}>
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden="true">
        <path d="M6 6l12 12M18 6 6 18" />
      </svg>
    </button>
  );
}

/** iPhone in Safari: add to Home Screen first. Elsewhere: turn notifications on right here. */
function InstallCard() {
  const [push, setPush] = useState<PushState | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    pushState().then(setPush).catch(() => setPush("unsupported"));
  }, []);

  if (isIOS() && !isStandalone()) {
    return (
      <section className="card card--accent install-card">
        <div className="setup-card__title">
          <span className="eyebrow">Last step</span>
          <h2 className="install-card__title">Put me on your Home Screen</h2>
        </div>
        <ol className="install-steps">
          <li>
            <span className="install-steps__n">1</span>
            <span>
              Tap Share{" "}
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-label="(the square with an arrow)">
                <path d="M12 3v12" />
                <path d="m8 7 4-4 4 4" />
                <path d="M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7" />
              </svg>{" "}
              in Safari
            </span>
          </li>
          <li>
            <span className="install-steps__n">2</span>
            <span>Choose Add to Home Screen</span>
          </li>
          <li>
            <span className="install-steps__n">3</span>
            <span>Open me from there and allow notifications</span>
          </li>
        </ol>
        <span className="install-card__note">Without this, I can't send you reminders or money alerts.</span>
      </section>
    );
  }
  if (push === null || push === "unsupported") return null;
  return (
    <section className="card card--accent install-card">
      <div className="setup-card__title">
        <span className="eyebrow">Last step</span>
        <h2 className="install-card__title">{push === "on" ? "Notifications are on" : "Let me send you reminders"}</h2>
      </div>
      {push === "off" && (
        <button
          type="button"
          className="button button--dark"
          onClick={() =>
            turnOn()
              .then(setPush)
              .catch(() => setError("Couldn't turn them on. Try again in Settings."))
          }
        >
          Allow notifications
        </button>
      )}
      {push === "denied" && <span className="install-card__note">Notifications are blocked. Turn them on for Vie in your phone's Settings.</span>}
      {push === "on" && <span className="install-card__note">Reminders and money alerts will reach you here.</span>}
      {error && <span className="install-card__note">{error}</span>}
    </section>
  );
}
