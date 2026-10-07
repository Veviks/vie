import { useEffect, useRef, useState, type FormEvent } from "react";

import { ApiError } from "../api";
import { calendarApi, type AgendaItem } from "../calendar";
import { hhmm } from "../format";

type Props = {
  event: AgendaItem | null; // null = new event
  date: string; // the day it's on (or will be added to)
  timeZone: string;
  onClose: () => void;
  onSaved: () => void;
};

const dayLabel = (iso: string) =>
  new Intl.DateTimeFormat("en-US", { weekday: "long", month: "long", day: "numeric", timeZone: "UTC" }).format(new Date(`${iso}T12:00:00Z`));

/** Add or edit an event; saves to Google Calendar. */
export function EventSheet({ event, date, timeZone, onClose, onSaved }: Props) {
  const [title, setTitle] = useState(event?.title ?? "");
  const [day, setDay] = useState(date);
  const [allDay, setAllDay] = useState(event?.all_day ?? false);
  const [start, setStart] = useState(event?.start ? hhmm(event.start, timeZone) : "18:00");
  const [end, setEnd] = useState(event?.end ? hhmm(event.end, timeZone) : "19:00");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const el = dialog.current;
    el?.showModal();
    return () => el?.close();
  }, []);

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const save = (e: FormEvent) => {
    e.preventDefault();
    const body = { title, date: day, all_day: allDay, start: allDay ? null : start, end: allDay ? null : end };
    void run(() => (event ? calendarApi.changeEvent(event.id, event.calendar_id ?? "primary", body) : calendarApi.addEvent(body)));
  };

  return (
    <dialog ref={dialog} className="sheet" aria-labelledby="event-title" onCancel={onClose} onClick={(e) => e.target === dialog.current && onClose()}>
      <form className="sheet__body" onSubmit={save}>
        <span className="sheet__handle" aria-hidden="true" />
        <div className="sheet__heading">
          <h2 id="event-title" className="sheet__title">
            {event ? "Edit event" : "New event"}
          </h2>
          <span className="eyebrow">{event ? "From your Google Calendar" : `Adds to your Google Calendar on ${dayLabel(day)}`}</span>
        </div>

        <label className="field">
          <span className="field__label">What</span>
          <input className="field__input" type="text" required maxLength={200} value={title} placeholder="Pilates with Noa" onChange={(e) => setTitle(e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">Day</span>
          <input className="field__input" type="date" required value={day} onChange={(e) => setDay(e.target.value)} />
        </label>
        {!allDay && (
          <div className="field-grid field-grid--even">
            <label className="field">
              <span className="field__label">Starts</span>
              <input className="field__input" type="time" required value={start} onChange={(e) => setStart(e.target.value)} />
            </label>
            <label className="field">
              <span className="field__label">Ends</span>
              <input className="field__input" type="time" required value={end} onChange={(e) => setEnd(e.target.value)} />
            </label>
          </div>
        )}
        <div className="switch-row">
          <span className="switch-row__text">
            <span>All day</span>
          </span>
          <button type="button" role="switch" aria-checked={allDay} aria-label="All day" className="switch" onClick={() => setAllDay(!allDay)}>
            <span className="switch__knob" />
          </button>
        </div>

        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}

        <button className="button button--primary" type="submit" disabled={busy || !title.trim()}>
          {busy ? "Saving…" : "Save to Google Calendar"}
        </button>
        {event &&
          (confirmDelete ? (
            <div className="confirm-delete" role="group" aria-label="Confirm delete">
              <span>Delete this event?</span>
              <button type="button" className="text-button" onClick={() => setConfirmDelete(false)}>
                Keep it
              </button>
              <button type="button" className="text-button text-button--danger" disabled={busy} onClick={() => void run(() => calendarApi.deleteEvent(event.id, event.calendar_id ?? "primary"))}>
                Delete
              </button>
            </div>
          ) : (
            <button type="button" className="text-button text-button--danger" onClick={() => setConfirmDelete(true)}>
              Delete event
            </button>
          ))}
      </form>
    </dialog>
  );
}
