import { useEffect, useState } from "react";

import { moneyApi, type Harshness } from "../money";

const options: { value: Harshness; label: string }[] = [
  { value: "soft", label: "Soft" },
  { value: "direct", label: "Direct" },
  { value: "brutal", label: "Brutal" },
];

const descriptions: Record<Harshness, string> = {
  soft: "Gentle nudges after you buy something",
  direct: "Plain numbers, no cushioning",
  brutal: "Tough love is on",
};

/** The "Money alerts" card. Only harshness for now; the trigger switches come with push. */
export function HarshnessCard() {
  const [value, setValue] = useState<Harshness | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    moneyApi.harshness().then(setValue).catch(() => setError("Couldn't load your setting."));
  }, []);

  const choose = (next: Harshness) => {
    const previous = value;
    setValue(next);
    setError(null);
    moneyApi.setHarshness(next).catch(() => {
      setValue(previous);
      setError("Couldn't save that. Try again.");
    });
  };

  return (
    <section className="card card--roomy">
      <div className="card__header">
        <h2 className="section-title">Money alerts</h2>
        {value && <span className="eyebrow">{descriptions[value]}</span>}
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
              aria-checked={value === o.value}
              className={"segmented__option" + (value === o.value ? " segmented__option--on" : "")}
              onClick={() => choose(o.value)}
            >
              {o.label}
            </button>
          ))}
        </div>
      </div>
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
