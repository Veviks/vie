import { useEffect, useRef, useState } from "react";

import { clock } from "../body";
import { fromMinutes } from "./TimeField";

export type Moment = { hour: number; text: string };

const FROM = 6;
const TO = 24;
const BACK_AFTER = 4000;
const say = (hour: number) => clock(fromMinutes(Math.min(1439, Math.round(hour * 60))));

type Props = { hour: number; moments: Moment[]; onMove: (hour: number | null) => void };

/** The day as a line: dots for what happened and what's coming. Drag along it to look around; it comes back to now. */
export function DayLine({ hour, moments, onMove }: Props) {
  const [at, setAt] = useState<number | null>(null);
  const back = useRef(0);
  const shown = at ?? hour;
  const spot = (h: number) => `${(Math.max(0, Math.min(1, (h - FROM) / (TO - FROM))) * 100).toFixed(1)}%`;

  useEffect(() => () => window.clearTimeout(back.current), []);

  const move = (next: number) => {
    setAt(next);
    onMove(next);
    window.clearTimeout(back.current);
    back.current = window.setTimeout(() => {
      setAt(null);
      onMove(null);
    }, BACK_AFTER);
  };

  const here = at === null ? null : [...moments].sort((a, b) => Math.abs(a.hour - shown) - Math.abs(b.hour - shown)).find((m) => Math.abs(m.hour - shown) <= 0.5);
  const next = moments.filter((m) => m.hour > shown).sort((a, b) => a.hour - b.hour)[0];
  const text = here ? `${say(here.hour)}  ·  ${here.text}` : `${say(shown)}  ·  ${next ? `Next: ${next.text} at ${say(next.hour)}` : "Nothing left on the list"}`;

  return (
    <div className="day-line">
      <span className="day-line__line" aria-hidden="true" />
      {moments.map((m, i) => (
        <span key={i} className={"day-line__dot" + (m.hour <= shown ? " day-line__dot--past" : "")} style={{ left: spot(m.hour) }} aria-hidden="true" />
      ))}
      <input type="range" min={FROM} max={TO} step={0.25} value={Math.max(FROM, shown)} aria-label="Look through your day" aria-valuetext={text} onChange={(e) => move(Number(e.target.value))} />
      <span className="day-line__now" style={{ left: spot(shown) }} aria-hidden="true" />
      <span className="day-line__text">{text}</span>
    </div>
  );
}
