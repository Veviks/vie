import { useEffect, useState, type FormEvent } from "react";

import { ApiError } from "../api";
import { useMe } from "../auth";
import { addDays, isoDateIn, time, zonedIso } from "../format";
import { tasksApi, type Task } from "../tasks";

/** Small tasks with no time: add, tick off. Finished ones disappear the next day. */
export function TodoCard() {
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [timing, setTiming] = useState(false);
  const [dayChoice, setDayChoice] = useState<"today" | "tomorrow" | "pick">("today");
  const [pickedDay, setPickedDay] = useState("");
  const [at, setAt] = useState("09:00");
  const me = useMe();
  const today = isoDateIn(new Date(), me.timezone);

  useEffect(() => {
    tasksApi.list().then(setTasks).catch(() => setError("Couldn't load your tasks."));
  }, []);

  const fail = (err: unknown) => setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");

  const add = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return;
    setError(null);
    try {
      const day = dayChoice === "today" ? today : dayChoice === "tomorrow" ? addDays(today, 1) : pickedDay;
      const due = timing && day && at ? zonedIso(day, at, me.timezone) : null;
      const task = await tasksApi.add(text, due);
      setText("");
      setTiming(false);
      setTasks((list) => [...(list ?? []), task]);
    } catch (err) {
      fail(err);
    }
  };

  const toggle = (task: Task) => {
    const done = !task.done_at;
    const previous = tasks;
    setTasks((list) => list?.map((t) => (t.id === task.id ? { ...t, done_at: done ? new Date().toISOString() : null } : t)) ?? null);
    tasksApi
      .setDone(task.id, done)
      .then((saved) => setTasks((list) => list?.map((t) => (t.id === saved.id ? saved : t)) ?? null))
      .catch((err) => {
        setTasks(previous);
        fail(err);
      });
  };

  const remove = (task: Task) => {
    const previous = tasks;
    setTasks((list) => list?.filter((t) => t.id !== task.id) ?? null);
    tasksApi.remove(task.id).catch((err) => {
      setTasks(previous);
      fail(err);
    });
  };

  const open = tasks?.filter((t) => !t.done_at).length ?? 0;
  // Same order as the server: open tasks first, then finished ones.
  const ordered = tasks ? [...tasks.filter((t) => !t.done_at), ...tasks.filter((t) => t.done_at)] : null;

  return (
    <section className="card card--roomy">
      <div className="card__header">
        <h2 className="section-title">To do</h2>
        {tasks && tasks.length > 0 && <span className="eyebrow">{open === 0 ? "All done" : `${open} left`}</span>}
      </div>

      {ordered && ordered.length > 0 && (
        <ul className="todo-list">
          {ordered.map((task) => (
            <li key={task.id} className={"todo" + (task.done_at ? " todo--done" : "")}>
              <button
                type="button"
                role="checkbox"
                aria-checked={Boolean(task.done_at)}
                aria-label={task.text}
                className="todo__check"
                onClick={() => toggle(task)}
              >
                <span className="todo__circle" aria-hidden="true">
                  {task.done_at && (
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <path d="M20 6 9 17l-5-5" />
                    </svg>
                  )}
                </span>
                <span className="todo__label">
                  <span className="todo__text">{task.text}</span>
                  {task.due_at && (
                    <span className="todo__when">
                      <span className="tag">{whenLabel(task.due_at, me.timezone, today)}</span>
                      <span className="eyebrow">{task.in_calendar ? "In your calendar" : "Not in your calendar"}</span>
                    </span>
                  )}
                </span>
              </button>
              <button type="button" className="todo__remove" aria-label={`Remove ${task.text}`} onClick={() => remove(task)}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M18 6 6 18M6 6l12 12" />
                </svg>
              </button>
            </li>
          ))}
        </ul>
      )}

      <form className="quick-log__row" onSubmit={add}>
        <input
          className="pill-input"
          type="text"
          placeholder="Add a task"
          aria-label="Add a task"
          maxLength={200}
          enterKeyHint="done"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <button
          type="button"
          className={"icon-button icon-button--muted todo__clock" + (timing ? " todo__clock--on" : "")}
          aria-label="Give it a time"
          aria-pressed={timing}
          onClick={() => setTiming(!timing)}
        >
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <circle cx="12" cy="12" r="9" />
            <path d="M12 7v5l3 2" />
          </svg>
        </button>
        <button className="button button--primary button--compact" type="submit">
          Add
        </button>
      </form>

      {timing && (
        <div className="todo-time">
          <div className="chips" role="group" aria-label="Which day">
            {(["today", "tomorrow", "pick"] as const).map((c) => (
              <button key={c} type="button" aria-pressed={dayChoice === c} className={"filter-chip filter-chip--soft" + (dayChoice === c ? " filter-chip--on" : "")} onClick={() => setDayChoice(c)}>
                {c === "today" ? "Today" : c === "tomorrow" ? "Tomorrow" : "Pick a day"}
              </button>
            ))}
          </div>
          {dayChoice === "pick" && (
            <input className="time-input" type="date" aria-label="Day" min={today} value={pickedDay} onChange={(e) => setPickedDay(e.target.value)} />
          )}
          <label className="todo-time__at">
            <span>At</span>
            <input className="time-input" type="time" value={at} onChange={(e) => setAt(e.target.value)} />
            <span className="eyebrow">30 minutes</span>
          </label>
          <span className="eyebrow">It goes into your Google Calendar too. Without a time, it stays a simple to-do.</span>
        </div>
      )}

      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

function whenLabel(iso: string, timeZone: string, today: string): string {
  const day = isoDateIn(new Date(iso), timeZone);
  const prefix =
    day === today
      ? "Today"
      : day === addDays(today, 1)
        ? "Tomorrow"
        : new Intl.DateTimeFormat("en-US", { weekday: "short", month: "short", day: "numeric", timeZone }).format(new Date(iso));
  return `${prefix}, ${time(iso, timeZone)}`;
}
