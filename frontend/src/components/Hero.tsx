import type { ReactNode } from "react";

import { Friend } from "./Friend";

type Props = { area: "money" | "body"; level: number; value: string; label: string; note: string; children?: ReactNode };

/** The top of Money and Body: the friend on its big coin, one number, and one line about it. */
export function Hero({ area, level, value, label, note, children }: Props) {
  return (
    <section className="hero">
      <div className={`hero__coin hero__coin--${area}`}>
        <Friend area={area} level={level} size={170} />
      </div>
      <div className="hero__text" aria-live="polite">
        <span className="hero__value">{value}</span>
        <span className="hero__label">{label}</span>
        <p>{note}</p>
      </div>
      {children}
    </section>
  );
}
