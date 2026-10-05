import { forwardRef, useRef, useState, type FormEvent } from "react";

import { ApiError } from "../api";
import { shekels } from "../format";
import { moneyApi, type Expense, type Reaction } from "../money";

type Props = { label: string; labelClassName?: string; onLogged: (expense: Expense) => void };

/** "coffee 18" -> logged and sorted, with a confirmation of where it went. */
export const QuickLog = forwardRef<HTMLInputElement, Props>(function QuickLog({ label, labelClassName, onLogged }, ref) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [logged, setLogged] = useState<Expense | null>(null);
  const [reaction, setReaction] = useState<Reaction | "loading" | null>(null);
  const latest = useRef<number | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const expense = await moneyApi.quickLog(text);
      setText("");
      setLogged(expense);
      onLogged(expense);
      // The reaction takes a few seconds; show the confirmation first.
      setReaction("loading");
      latest.current = expense.id;
      const isLatest = () => latest.current === expense.id;
      moneyApi
        .reaction(expense.id)
        .then((r) => isLatest() && setReaction(r))
        .catch(() => isLatest() && setReaction(null));
    } catch (err) {
      setLogged(null);
      setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="quick-log" onSubmit={submit}>
      <label htmlFor="quick-log" className={labelClassName ?? "eyebrow"}>
        {label}
      </label>
      <div className="quick-log__row">
        <input
          ref={ref}
          id="quick-log"
          className="pill-input"
          type="text"
          placeholder="coffee 18"
          autoComplete="off"
          enterKeyHint="done"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <button className="button button--primary button--compact" type="submit" disabled={busy}>
          {busy ? "Sorting…" : "Add"}
        </button>
      </div>
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {logged && !error && (
        <div className="confirmation" role="status">
          <span className="confirmation__check" aria-hidden="true">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M20 6 9 17l-5-5" />
            </svg>
          </span>
          <span className="confirmation__text">
            <span>
              {shekels(logged.amount)} {logged.name.toLowerCase()},{" "}
              {logged.category_name ? (
                <>
                  sorted into <strong>{logged.category_name}</strong>
                </>
              ) : (
                <>saved. Tap it in Expenses to sort it.</>
              )}
              {logged.category_name && logged.needs_review && " Not sure? Check it in Expenses."}
            </span>
            {reaction === "loading" && (
              <span className="confirmation__reaction confirmation__reaction--loading" aria-label="Vie is thinking">
                …
              </span>
            )}
            {reaction && reaction !== "loading" && <span className="confirmation__reaction">{reaction.text}</span>}
          </span>
        </div>
      )}
    </form>
  );
});
