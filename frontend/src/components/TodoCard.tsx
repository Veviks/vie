import { useEffect, useState, type FormEvent } from "react";

import { ApiError } from "../api";
import { tasksApi, type Task } from "../tasks";

/** Small tasks with no time: add, tick off. Finished ones disappear the next day. */
export function TodoCard() {
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    tasksApi.list().then(setTasks).catch(() => setError("Couldn't load your tasks."));
  }, []);

  const fail = (err: unknown) => setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");

  const add = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return;
    setError(null);
    try {
      const task = await tasksApi.add(text);
      setText("");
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
                <span className="todo__text">{task.text}</span>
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
        <button className="button button--primary button--compact" type="submit">
          Add
        </button>
      </form>

      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
