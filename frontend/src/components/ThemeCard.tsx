import { useEffect, useState } from "react";

import { alertsApi } from "../alerts";
import { applyPalette, PALETTES, savedPalette, type Palette } from "../theme";

/** Pick the app's colors. Applies instantly; saved to your account so every device matches. */
export function ThemeCard() {
  const [current, setCurrent] = useState<Palette>(savedPalette);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    alertsApi
      .settings()
      .then((s) => setCurrent(s.palette))
      .catch(() => undefined);
  }, []);

  const choose = (palette: Palette) => {
    const previous = current;
    setCurrent(palette);
    applyPalette(palette);
    setError(null);
    alertsApi.updateSettings({ palette }).catch(() => {
      setCurrent(previous);
      applyPalette(previous);
      setError("Couldn't save your theme. Try again.");
    });
  };

  return (
    <section className="card card--roomy">
      <div className="card__header">
        <h2 className="section-title">Theme</h2>
        <span className="eyebrow">{PALETTES.find((p) => p.id === current)?.name}</span>
      </div>
      <div className="themes" role="radiogroup" aria-label="Theme">
        {PALETTES.map((p) => {
          const [bg, card, accent, text] = p.swatch;
          return (
            <button key={p.id} type="button" role="radio" aria-checked={current === p.id} className={"theme" + (current === p.id ? " theme--on" : "")} onClick={() => choose(p.id)}>
              <span className="theme__preview" style={{ background: bg }} aria-hidden="true">
                <span className="theme__card" style={{ background: card }}>
                  <span className="theme__line" style={{ background: text }} />
                  <span className="theme__chip" style={{ background: accent }} />
                </span>
              </span>
              <span className="theme__name">{p.name}</span>
              <span className="theme__hint">{p.hint}</span>
            </button>
          );
        })}
      </div>
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
