import { useEffect, useRef, useState } from "react";

import { ApiError } from "../api";
import { calendarApi, type CalendarChoice } from "../calendar";
import { leave } from "./leave";

/** Choose which Google calendars Vie reads, and where new events go. */
export function CalendarsSheet({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [choice, setChoice] = useState<CalendarChoice | null>(null);
  const [read, setRead] = useState<Set<string>>(new Set());
  const [write, setWrite] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const el = dialog.current;
    el?.showModal();
    calendarApi
      .calendars()
      .then((c) => {
        setChoice(c);
        setRead(new Set(c.calendars.filter((x) => x.selected).map((x) => x.id)));
        setWrite(c.calendars.find((x) => x.receives_new)?.id ?? c.calendars[0]?.id ?? "primary");
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Couldn't load your calendars."));
    return () => leave(el);
  }, []);

  const toggle = (id: string) => {
    const next = new Set(read);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setRead(next);
  };

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await calendarApi.chooseCalendars([...read], write);
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const writable = choice?.calendars.filter((c) => c.writable) ?? [];

  return (
    <dialog ref={dialog} className="sheet" aria-labelledby="calendars-title" onCancel={onClose} onClick={(e) => e.target === dialog.current && onClose()}>
      <div className="sheet__body">
        <span className="sheet__handle" aria-hidden="true" />
        <div className="sheet__heading">
          <h2 id="calendars-title" className="sheet__title">
            Calendars
          </h2>
          <span className="eyebrow">Vie shows events from the ones you tick, on Home, here, and in your reminders.</span>
        </div>

        {!choice && !error && <p className="body-text">Loading your calendars…</p>}

        {choice && (
          <div className="field">
            <span className="field__label">Show events from</span>
            <ul className="calendar-list">
              {choice.calendars.map((c) => (
                <li key={c.id}>
                  <button type="button" role="checkbox" aria-checked={read.has(c.id)} className="calendar-option" onClick={() => toggle(c.id)}>
                    <span className={"calendar-option__box" + (read.has(c.id) ? " calendar-option__box--on" : "")} aria-hidden="true">
                      {read.has(c.id) && (
                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
                          <path d="M20 6 9 17l-5-5" />
                        </svg>
                      )}
                    </span>
                    <span className="calendar-dot" style={{ background: c.color ?? "var(--accent)" }} aria-hidden="true" />
                    <span className="calendar-option__name">{c.primary ? `${c.name} (main)` : c.name}</span>
                  </button>
                </li>
              ))}
            </ul>
            {!choice.can_list && <span className="eyebrow">Only your main calendar is available until Vie can list your others.</span>}
          </div>
        )}

        {writable.length > 1 && (
          <label className="field">
            <span className="field__label">New events and to-dos with a time go to</span>
            <select className="field__input" value={write} onChange={(e) => setWrite(e.target.value)}>
              {writable.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.primary ? `${c.name} (main)` : c.name}
                </option>
              ))}
            </select>
          </label>
        )}

        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}

        <button type="button" className="button button--primary" disabled={busy || !choice || read.size === 0} onClick={() => void save()}>
          {busy ? "Saving…" : "Save"}
        </button>
      </div>
    </dialog>
  );
}
