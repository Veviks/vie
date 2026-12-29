import { useEffect, useState } from "react";

import { alertsApi, type Settings } from "../alerts";
import { clock } from "../body";
import { moneyApi, type RiskyHours } from "../money";
import { SwitchRow } from "./SwitchRow";
import { useKept } from "../kept";

type Harshness = Settings["money_harshness"];

const options: { value: Harshness; label: string }[] = [
  { value: "soft", label: "Soft" },
  { value: "direct", label: "Direct" },
  { value: "brutal", label: "Brutal" },
];

const descriptions: Record<Harshness, string> = {
  soft: "Gentle nudges",
  direct: "Plain numbers",
  brutal: "Tough love is on",
};

function lateHint(hours: RiskyHours | null): string {
  if (!hours) return "In the hours when you tend to buy";
  if (hours.start) {
    const from = clock(hours.start).replace(":00", "");
    return hours.learned ? `After ${from}, learned from when you buy` : `After ${from} for now. Vie is learning your hours`;
  }
  return hours.learned ? "You rarely buy late. Vie keeps watching" : "Vie needs about three weeks to learn your hours";
}

/** Harshness and the money alert triggers. Saves as you tap. */
export function MoneyAlertsCard() {
  const [settings, setSettings] = useKept<Settings>("settings");
  const [error, setError] = useState<string | null>(null);
  const [hours, setHours] = useKept<RiskyHours>("risky");

  useEffect(() => {
    alertsApi.settings().then((fresh) => setSettings((now) => (now === settings ? fresh : now))).catch(() => setError("Couldn't load your settings."));
    moneyApi.riskyHours().then(setHours).catch(() => undefined);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (!settings) return error ? <p className="body-text">{error}</p> : null;

  const save = (changes: Partial<Settings>) => {
    const previous = settings;
    setSettings({ ...settings, ...changes });
    setError(null);
    alertsApi.updateSettings(changes).catch(() => {
      setSettings(previous);
      setError("Couldn't save that. Try again.");
    });
  };

  return (
    <section className="card card--roomy">
      <div className="card__header">
        <h2 className="section-title">Money alerts</h2>
        <span className="eyebrow">{descriptions[settings.money_harshness]}</span>
      </div>
      <div className="field">
        <span className="field__label" id="harshness-label">
          How harsh
        </span>
        <div className="segmented" role="radiogroup" aria-labelledby="harshness-label">
          {options.map((o) => (
            <button
              key={o.value}
              type="button"
              role="radio"
              aria-checked={settings.money_harshness === o.value}
              className={"segmented__option" + (settings.money_harshness === o.value ? " segmented__option--on" : "")}
              onClick={() => save({ money_harshness: o.value })}
            >
              {o.label}
            </button>
          ))}
        </div>
      </div>
      <div className="switch-list">
        <SwitchRow
          label="Every purchase I log"
          hint="An instant reaction with today's total"
          checked={settings.smart_after_purchase}
          onToggle={() => save({ smart_after_purchase: !settings.smart_after_purchase })}
        />
        <SwitchRow
          label="Category ahead of pace"
          hint="Before it goes over, not after"
          checked={settings.smart_ahead_of_pace}
          onToggle={() => save({ smart_ahead_of_pace: !settings.smart_ahead_of_pace })}
        />
        <SwitchRow
          label="Late-night spending"
          hint={lateHint(hours)}
          checked={settings.smart_late_night}
          onToggle={() => save({ smart_late_night: !settings.smart_late_night })}
        />
        <SwitchRow
          label="Month review"
          hint="How last month went, on the new month's first morning"
          checked={settings.smart_month_review}
          onToggle={() => save({ smart_month_review: !settings.smart_month_review })}
        />
        <SwitchRow
          label="Weekly insight"
          hint="Your money and food patterns, every Sunday"
          checked={settings.smart_weekly_insight}
          onToggle={() => save({ smart_weekly_insight: !settings.smart_weekly_insight })}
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
