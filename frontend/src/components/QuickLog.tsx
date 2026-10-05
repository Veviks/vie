import { forwardRef, useState, type FormEvent } from "react";

import { ApiError } from "../api";
import { shekels } from "../format";
import { moneyApi, type Expense } from "../money";

type Props = { label: string; labelClassName?: string; onLogged: (expense: Expense) => void };

/** "coffee 18" -> logged and sorted, with a confirmation of where it went. */
export const QuickLog = forwardRef<HTMLInputElement, Props>(function QuickLog({ label, labelClassName, onLogged }, ref) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [logged, setLogged] = useState<Expense | null>(null);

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
          Add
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
          <span>
            {shekels(logged.amount)} {logged.name.toLowerCase()},{" "}
            {logged.category_name ? (
              <>
                sorted into <strong>{logged.category_name}</strong>
              </>
            ) : (
              <>saved. Tap it in Expenses to sort it.</>
            )}
          </span>
        </div>
      )}
    </form>
  );
});
