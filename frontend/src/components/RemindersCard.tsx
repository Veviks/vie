import { useEffect, useState } from "react";

import { alertsApi, type Settings, type Tone } from "../alerts";

const SUGGESTED = ["08:00:00", "13:00:00", "18:00:00", "21:30:00"];
const tones: { value: Tone; label: string }[] = [
  { value: "gentle", label: "Gentle" },
  { value: "balanced", label: "Balanced" },
  { value: "tough_love", label: "Tough love" },
];

export function timeLabel(hhmmss: string): string {
  const [h, m] = hhmmss.split(":").map(Number);
  return new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", timeZone: "UTC" }).format(new Date(Date.UTC(2000, 0, 1, h, m)));
}

const normalize = (t: string) => (t.length === 5 ? `${t}:00` : t);

/** Reminder times (toggle chips + add), tone, and the smart switches. Saves as you go. */
export function RemindersCard({ onChange }: { onChange?: () => void }) {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    alertsApi.settings().then(setSettings).catch(() => setError("Couldn't load your reminders."));
  }, []);

  if (!settings) return error ? <p className="body-text">{error}</p> : null;

  const save = (changes: Partial<Settings>) => {
    const previous = settings;
    setSettings({ ...settings, ...changes });
    setError(null);
    alertsApi
      .updateSettings(changes)
      .then((saved) => {
        setSettings(saved);
        onChange?.();
      })
      .catch(() => {
        setSettings(previous);
        setError("Couldn't save that. Try again.");
      });
  };

  const on = new Set(settings.reminder_times.map(normalize));
  const chips = [...new Set([...SUGGESTED, ...on])].sort();
  const toggle = (t: string) => {
    const next = new Set(on);
    if (next.has(t)) next.delete(t);
    else next.add(t);
    save({ reminder_times: [...next].sort() });
  };

  return (
    <section className="card card--roomy">
      <div className="card__header">
        <h2 className="section-title">Reminders</h2>
        <span className="eyebrow">{on.size === 0 ? "Off" : `${on.size} a day`}</span>
      </div>

      <div className="field">
        <span className="field__label">Times</span>
        <div className="chips">
          {chips.map((t) => (
            <button key={t} type="button" aria-pressed={on.has(t)} className={"time-chip" + (on.has(t) ? " time-chip--on" : "")} onClick={() => toggle(t)}>
              {timeLabel(t)}
            </button>
          ))}
          {adding ? (
            <input
              className="time-input"
              type="time"
              aria-label="New reminder time"
              autoFocus
              onBlur={() => setAdding(false)}
              onChange={(e) => {
                if (!e.target.value) return;
                setAdding(false);
                save({ reminder_times: [...new Set([...on, normalize(e.target.value)])].sort() });
              }}
            />
          ) : (
            <button type="button" className="icon-button icon-button--muted icon-button--small" aria-label="Add a time" onClick={() => setAdding(true)}>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M12 5v14M5 12h14" />
              </svg>
            </button>
          )}
        </div>
      </div>

      <div className="field">
        <span className="field__label" id="tone-label">
          Tone
        </span>
        <div className="segmented segmented--soft" role="radiogroup" aria-labelledby="tone-label">
          {tones.map((t) => (
            <button
              key={t.value}
              type="button"
              role="radio"
              aria-checked={settings.reminder_tone === t.value}
              className={"segmented__option" + (settings.reminder_tone === t.value ? " segmented__option--on" : "")}
              onClick={() => save({ reminder_tone: t.value })}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      <div className="switch-list">
        <SwitchRow
          label="Before workouts"
          hint="Timed from your Google Calendar. Coming soon."
          checked={settings.smart_before_workouts}
          onToggle={() => save({ smart_before_workouts: !settings.smart_before_workouts })}
        />
        <SwitchRow
          label="After I log spending"
          hint="A Money line when cash goes out"
          checked={settings.smart_after_purchase}
          onToggle={() => save({ smart_after_purchase: !settings.smart_after_purchase })}
        />
      </div>

      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

function SwitchRow({ label, hint, checked, onToggle }: { label: string; hint: string; checked: boolean; onToggle: () => void }) {
  return (
    <div className="switch-row switch-row--divided">
      <span className="switch-row__text">
        <span>{label}</span>
        <span className="eyebrow">{hint}</span>
      </span>
      <button type="button" role="switch" aria-checked={checked} aria-label={label} className="switch" onClick={onToggle}>
        <span className="switch__knob" />
      </button>
    </div>
  );
}
