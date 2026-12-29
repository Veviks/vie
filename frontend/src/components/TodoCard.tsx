import { useEffect, useState, type FormEvent } from "react";

import { ApiError } from "../api";
import { useMe } from "../auth";
import { addDays, isoDateIn, time, zonedIso } from "../format";
import { keep, recall, useKept } from "../kept";
import { listsApi, tasksApi, type Task, type TaskList } from "../tasks";
import { Grow } from "./Grow";
import { TickFace } from "./TickFace";
import { TimeField } from "./TimeField";

const ACTIVE_KEY = "vie.todoList";

function savedList(): number | null {
  try {
    return Number(localStorage.getItem(ACTIVE_KEY)) || null;
  } catch {
    return null;
  }
}

/** Named to-do lists: add, tick off, switch lists. Finished tasks disappear the next day. */
export function TodoCard({ version }: { version: number }) {
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [timing, setTiming] = useState(false);
  const [dayChoice, setDayChoice] = useState<"today" | "tomorrow" | "pick">("today");
  const [pickedDay, setPickedDay] = useState("");
  const [at, setAt] = useState("09:00");
  const me = useMe();
  const today = isoDateIn(new Date(), me.timezone);

  const [lists, setLists] = useKept<TaskList[]>("lists");
  const [activeId, setActiveId] = useState<number | null>(savedList);
  const [managing, setManaging] = useState<"new" | "rename" | "delete" | null>(null);
  const [listName, setListName] = useState("");

  useEffect(() => {
    listsApi
      .all()
      .then(setLists)
      .catch(() => setError("Couldn't load your lists."));
  }, [version]); // eslint-disable-line react-hooks/exhaustive-deps

  // The list on screen: the last one used, if it still exists.
  const active = lists?.find((l) => l.id === activeId) ?? lists?.[0] ?? null;
  const [tasks, setTasks] = useState<Task[] | null>(() => (active ? recall<Task[]>(`tasks.${active.id}`) : null));

  useEffect(() => {
    if (!active) return;
    let current = true;
    const before = recall<Task[]>(`tasks.${active.id}`);
    setTasks(before);
    tasksApi
      .list(active.id)
      // A tick made while this was loading wins over the older answer.
      .then((fresh) => current && setTasks((now) => (now === before ? fresh : now)))
      .catch(() => current && setError("Couldn't load your tasks."));
    return () => {
      current = false;
    };
  }, [active?.id, version]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (active && tasks) keep(`tasks.${active.id}`, tasks);
  }, [tasks]); // eslint-disable-line react-hooks/exhaustive-deps

  const choose = (id: number) => {
    setActiveId(id);
    setManaging(null);
    try {
      localStorage.setItem(ACTIVE_KEY, String(id));
    } catch {
      /* private mode */
    }
  };

  const saveList = async (event: FormEvent) => {
    event.preventDefault();
    if (!listName.trim() || !active) return;
    setError(null);
    try {
      if (managing === "new") {
        const next = await listsApi.create(listName);
        setLists(next);
        const created = next.find((l) => l.name.toLowerCase() === listName.trim().replace(/\s+/g, " ").toLowerCase());
        if (created) choose(created.id);
      } else {
        setLists(await listsApi.rename(active.id, listName));
      }
      setManaging(null);
    } catch (err) {
      fail(err);
    }
  };

  const deleteList = async () => {
    if (!active) return;
    setError(null);
    try {
      const next = await listsApi.remove(active.id);
      setLists(next);
      choose(next[0].id);
    } catch (err) {
      fail(err);
    }
  };

  // Keep the counts on the list chips in step with ticks and new tasks.
  const bump = (by: number) => setLists((all) => all?.map((l) => (l.id === active?.id ? { ...l, open_count: Math.max(0, l.open_count + by) } : l)) ?? null);

  const fail = (err: unknown) => setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");

  const add = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return;
    setError(null);
    try {
      const day = dayChoice === "today" ? today : dayChoice === "tomorrow" ? addDays(today, 1) : pickedDay;
      const due = timing && day && at ? zonedIso(day, at, me.timezone) : null;
      const task = await tasksApi.add(text, due, active?.id);
      setText("");
      setTiming(false);
      setTasks((list) => [...(list ?? []), task]);
      bump(1);
    } catch (err) {
      fail(err);
    }
  };

  const toggle = (task: Task) => {
    const done = !task.done_at;
    const previous = tasks;
    bump(done ? -1 : 1);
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
    if (!task.done_at) bump(-1);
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
        <h2 className="section-title">{active?.name ?? "To do"}</h2>
        <span className="todo-head">
          {tasks && tasks.length > 0 && <span className="eyebrow">{open === 0 ? "All done" : `${open} left`}</span>}
          {active && (
            <button
              type="button"
              className="icon-button icon-button--muted icon-button--small"
              aria-label={`Rename or delete ${active.name}`}
              aria-pressed={managing === "rename" || managing === "delete"}
              onClick={() => {
                setListName(active.name);
                setManaging(managing === "rename" || managing === "delete" ? null : "rename");
              }}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M12 20h9" />
                <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" />
              </svg>
            </button>
          )}
        </span>
      </div>

      {lists && (
        <div className="chip-scroller todo-lists" role="tablist" aria-label="Your lists">
          {lists.map((l) => (
            <button
              key={l.id}
              type="button"
              role="tab"
              aria-selected={l.id === active?.id}
              className={"filter-chip filter-chip--inset filter-chip--list" + (l.id === active?.id ? " filter-chip--on" : "")}
              onClick={() => choose(l.id)}
            >
              {l.name}
              {l.open_count > 0 && <span className="todo-lists__count">{l.open_count}</span>}
            </button>
          ))}
          <button
            type="button"
            className="filter-chip filter-chip--inset todo-lists__new"
            aria-pressed={managing === "new"}
            onClick={() => {
              setListName("");
              setManaging(managing === "new" ? null : "new");
            }}
          >
            + New list
          </button>
        </div>
      )}

      <Grow className="todo-body">
        {(managing === "new" || managing === "rename") && (
          <form className="list-manage" onSubmit={saveList}>
            <input
              className="pill-input"
              type="text"
              autoFocus
              maxLength={40}
              placeholder={managing === "new" ? "Work, Personal, Groceries…" : "List name"}
              aria-label="List name"
              value={listName}
              onChange={(e) => setListName(e.target.value)}
            />
            <button className="button button--dark button--compact" type="submit" disabled={!listName.trim()}>
              {managing === "new" ? "Create" : "Save"}
            </button>
            {managing === "rename" && lists && lists.length > 1 && (
              <button type="button" className="text-button text-button--danger" onClick={() => setManaging("delete")}>
                Delete list
              </button>
            )}
          </form>
        )}
        {managing === "delete" && active && (
          <div className="confirm-delete" role="group" aria-label="Confirm delete">
            <span>
              Delete "{active.name}"{active.open_count ? ` and its ${active.open_count} open ${active.open_count === 1 ? "task" : "tasks"}` : ""}?
            </span>
            <button type="button" className="text-button" onClick={() => setManaging(null)}>
              Keep it
            </button>
            <button type="button" className="text-button text-button--danger" onClick={() => void deleteList()}>
              Delete
            </button>
          </div>
        )}

        {ordered && ordered.length > 0 && (
          <ul className="todo-list">
            {ordered.map((task) => (
              <li key={task.id} className={"todo" + (task.done_at ? " todo--done" : "")}>
                <button type="button" role="checkbox" aria-checked={Boolean(task.done_at)} aria-label={task.text} className="todo__check" onClick={() => toggle(task)}>
                  <TickFace done={Boolean(task.done_at)} tint={task.id} />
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
          <input className="pill-input" type="text" placeholder="Add a task" aria-label="Add a task" maxLength={200} enterKeyHint="done" value={text} onChange={(e) => setText(e.target.value)} />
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
            {dayChoice === "pick" && <input className="time-input" type="date" aria-label="Day" min={today} value={pickedDay} onChange={(e) => setPickedDay(e.target.value)} />}
            <TimeField label="At" value={at} onChange={setAt} onCard />
            <span className="eyebrow">Vie reminds you then, and it goes into your Google Calendar for 30 minutes. Without a time, it stays a simple to-do.</span>
          </div>
        )}

        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
      </Grow>
    </section>
  );
}

function whenLabel(iso: string, timeZone: string, today: string): string {
  const day = isoDateIn(new Date(iso), timeZone);
  const prefix =
    day === today ? "Today" : day === addDays(today, 1) ? "Tomorrow" : new Intl.DateTimeFormat("en-US", { weekday: "short", month: "short", day: "numeric", timeZone }).format(new Date(iso));
  return `${prefix}, ${time(iso, timeZone)}`;
}
