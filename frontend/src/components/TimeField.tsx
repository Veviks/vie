import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";

import { clock } from "../body";

type Props = {
  label: string;
  value: string; // "18:00", or "" when nothing is picked
  onChange: (value: string) => void;
  /** For an end time: the list starts after this and says how long each choice is. */
  after?: string;
  /** Quick answers above the list, like "Just now". */
  quick?: { label: string; value: string }[];
  onClear?: () => void; // an optional time can be taken away again
  bare?: boolean; // the label is only read out, not shown
  startOpen?: boolean;
  disabled?: boolean;
  onCard?: boolean; // on a gray panel, where the field itself is white
};

export const minutes = (t: string) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5));
export const fromMinutes = (n: number) => `${String(Math.floor(n / 60)).padStart(2, "0")}:${String(n % 60).padStart(2, "0")}`;
const LAST = 23 * 60 + 55; // an event stays inside its day

/** "45 min", "1 h", "1 h 30" */
export function lasts(n: number): string {
  const h = Math.floor(n / 60);
  const m = n % 60;
  return h ? `${h} h${m ? ` ${m}` : ""}` : `${m} min`;
}

/** The end for a new start: the event keeps its length, as far as the day allows. */
export const endFor = (start: string, length: number) => fromMinutes(Math.min(LAST, minutes(start) + Math.max(5, length)));

function choices(value: string, after?: string): number[] {
  const list: number[] = [];
  if (after) {
    const from = minutes(after);
    // Every quarter of an hour for the first two hours, then every half.
    for (let n = 15; from + n <= LAST; n += n < 120 ? 15 : 30) list.push(from + n);
    if (from + 15 > LAST || !list.includes(LAST)) list.push(LAST);
  } else {
    for (let n = 0; n < 24 * 60; n += 15) list.push(n);
  }
  if (value && !list.includes(minutes(value)) && (!after || minutes(value) > minutes(after))) list.push(minutes(value));
  return list.sort((a, b) => a - b);
}

/** A time you pick from a list, already scrolled to where you are. "Another time" takes any minute. */
export function TimeField({ label, value, onChange, after, quick, onClear, bare, startOpen = false, disabled, onCard }: Props) {
  const [open, setOpen] = useState(startOpen);
  const [typing, setTyping] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const id = useId();
  const options = open ? choices(value, after) : [];
  const start = after ? minutes(after) : 0;

  useEffect(() => {
    if (!open) return;
    const el = list.current?.querySelector<HTMLElement>("[data-here]") ?? list.current?.querySelector<HTMLElement>("button");
    if (el && list.current) list.current.scrollTop = el.offsetTop - list.current.clientHeight / 2 + el.clientHeight / 2;
    el?.focus({ preventScroll: true });
    box.current?.querySelector(".time-list")?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    const away = (e: PointerEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);

  const pick = (next: string) => {
    onChange(next);
    setOpen(false);
    button.current?.focus({ preventScroll: true });
  };

  const keys = (e: KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault(); // closes the list, not the sheet around it
      e.stopPropagation();
      setOpen(false);
      button.current?.focus();
    }
    const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const all = [...(list.current?.querySelectorAll("button") ?? [])];
    all[all.indexOf(document.activeElement as HTMLButtonElement) + step]?.focus();
  };

  return (
    <div className="field time-field" ref={box}>
      <span className={bare ? "visually-hidden" : "field__label"} id={id}>
        {label}
      </span>
      {typing ? (
        <input className="field__input" type="time" autoFocus aria-labelledby={id} value={value} onChange={(e) => e.target.value && onChange(e.target.value)} onBlur={() => setTyping(false)} />
      ) : (
        <button
          ref={button}
          type="button"
          className={"field__input time-field__button" + (open ? " time-field__button--open" : "") + (onCard ? " time-field__button--card" : "")}
          aria-haspopup="listbox"
          aria-expanded={open}
          aria-label={`${label}, ${value ? clock(value) : "not set"}`}
          disabled={disabled}
          onClick={() => setOpen(!open)}
        >
          {value ? clock(value) : "Pick a time"}
        </button>
      )}
      {open && (
        <div className="time-list" onKeyDown={keys}>
          {quick && quick.length > 0 && (
            <div className="time-list__quick">
              {quick.map((q) => (
                <button key={q.label} type="button" className="time-list__chip" onClick={() => pick(q.value)}>
                  {q.label}
                </button>
              ))}
            </div>
          )}
          <ul ref={list} className="time-list__times" role="listbox" aria-labelledby={id}>
            {options.map((n) => {
              const on = Boolean(value) && n === minutes(value);
              // Nothing picked yet: open the list at a sensible hour instead of midnight.
              const here = on || (!value && n === 9 * 60);
              return (
                <li key={n} role="presentation">
                  <button type="button" role="option" aria-selected={on} data-here={here || undefined} className={"time-list__time" + (on ? " time-list__time--on" : "")} onClick={() => pick(fromMinutes(n))}>
                    {clock(fromMinutes(n))}
                    {after && <span className="time-list__length">{lasts(n - start)}</span>}
                  </button>
                </li>
              );
            })}
          </ul>
          {onClear && value && (
            <button
              type="button"
              className="time-list__other"
              onClick={() => {
                onClear();
                setOpen(false);
              }}
            >
              No time
            </button>
          )}
          <button
            type="button"
            className="time-list__other"
            onClick={() => {
              setOpen(false);
              setTyping(true);
            }}
          >
            Another time
          </button>
        </div>
      )}
    </div>
  );
}
