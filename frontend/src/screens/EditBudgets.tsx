import { useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { ApiError } from "../api";
import { PageLoader } from "../components/Breath";
import { alertsApi } from "../alerts";
import { amountInput, cycleLabel, ordinal, shekels } from "../format";
import { moneyApi, type Budgets, type NextBudgets } from "../money";

const swatches = ["var(--money-bar)", "var(--love-bar)", "var(--mind-bar)", "var(--body-bar)", "var(--work-bar)", "var(--home-bar)"];

/** Typed "₪1,200" -> agorot, for the live total only. The server parses what gets saved. */
function toAgorot(text: string): number {
  const n = Number(text.replace(/[₪,\s]/g, ""));
  return Number.isFinite(n) && n > 0 ? Math.round(n * 100) : 0;
}

export function EditBudgets() {
  const [params, setParams] = useSearchParams();
  const next = params.get("month") === "next";
  const toggle = (
    <div className="segmented segmented--card" role="radiogroup" aria-label="Which month">
      {[
        [false, "This month"],
        [true, "Next month"],
      ].map(([value, label]) => (
        <button
          key={String(value)}
          type="button"
          role="radio"
          aria-checked={next === value}
          className={"segmented__option" + (next === value ? " segmented__option--on" : "")}
          onClick={() => setParams(value ? { month: "next" } : {}, { replace: true })}
        >
          {label}
        </button>
      ))}
    </div>
  );
  return next ? <NextMonthBudgets toggle={toggle} /> : <ThisMonthBudgets toggle={toggle} />;
}

function BackHeader() {
  return (
    <header className="home-header">
      <Link to="/money" className="icon-button" aria-label="Back">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="m15 18-6-6 6-6" />
        </svg>
      </Link>
    </header>
  );
}

function ThisMonthBudgets({ toggle }: { toggle: ReactNode }) {
  const navigate = useNavigate();
  const [data, setData] = useState<Budgets | null>(null);
  const [values, setValues] = useState<Record<number, string>>({});
  const [confirmed, setConfirmed] = useState<Set<number>>(new Set());
  const [showPushback, setShowPushback] = useState<Set<number>>(new Set());
  const [newName, setNewName] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [cycleDay, setCycleDay] = useState<number | null>(null);
  const [deleting, setDeleting] = useState<number | null>(null);
  const [renaming, setRenaming] = useState<{ id: number; name: string } | null>(null);

  const load = (next: Budgets) => {
    setData(next);
    setValues((old) => Object.fromEntries(next.rows.map((r) => [r.id, old[r.id] ?? (r.budget ? amountInput(r.budget) : "")])));
  };

  useEffect(() => {
    moneyApi
      .budgets()
      .then(load)
      .catch(() => setError("Couldn't load your budgets."));
    alertsApi
      .settings()
      .then((s) => setCycleDay(s.budget_cycle_day))
      .catch(() => undefined);
  }, []);

  const changeCycleDay = async (day: number) => {
    const previous = cycleDay;
    setCycleDay(day);
    try {
      await alertsApi.updateSettings({ budget_cycle_day: day });
      load(await moneyApi.budgets()); // "spent so far" now counts from the new start day
    } catch {
      setCycleDay(previous);
      setError("Couldn't change when your month starts. Try again.");
    }
  };

  if (!data) return error ? <p className="body-text">{error}</p> : <PageLoader />;

  const amounts = data.rows.map((r) => ({ row: r, amount: toAgorot(values[r.id] ?? "") }));
  const total = amounts.reduce((sum, a) => sum + a.amount, 0);
  // Raising a budget that's ahead of pace needs a second look.
  const needsPushback = (id: number) => {
    const a = amounts.find((x) => x.row.id === id)!;
    return a.row.ahead && a.amount > a.row.budget && !confirmed.has(id);
  };

  const save = async () => {
    const pending = amounts.filter((a) => needsPushback(a.row.id)).map((a) => a.row.id);
    if (pending.length) {
      setShowPushback(new Set(pending));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await moneyApi.saveBudgets(data.rows.map((r) => ({ category_id: r.id, amount: values[r.id] ?? "" })));
      navigate("/money");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const renameCategory = async () => {
    if (!renaming?.name.trim()) return;
    setError(null);
    try {
      await moneyApi.renameCategory(renaming.id, renaming.name);
      setRenaming(null);
      load(await moneyApi.budgets());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't rename that category.");
    }
  };

  const deleteCategory = async (id: number) => {
    setError(null);
    try {
      await moneyApi.deleteCategory(id);
      setDeleting(null);
      load(await moneyApi.budgets());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't delete that category.");
    }
  };

  const addCategory = async () => {
    if (!newName?.trim()) return;
    try {
      await moneyApi.createCategory(newName.trim());
      setNewName(null);
      load(await moneyApi.budgets());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't add that category.");
    }
  };

  const suggestionsLeft = data.suggestions_after_days - data.data_days;

  return (
    <>
      <BackHeader />

      <div className="greeting">
        <span className="greeting__date">Per month</span>
        <h1 className="title">Edit budgets</h1>
        <p className="body-text">
          Changes count from today.{" "}
          {suggestionsLeft > 0
            ? `Vie will suggest adjustments after three weeks of real spending (${suggestionsLeft} more ${suggestionsLeft === 1 ? "day" : "days"}).`
            : "Suggestions come from your last four weeks."}
        </p>
      </div>

      {toggle}

      {cycleDay !== null && (
        <section className="card card--compact">
          <div className="budget-edit__row">
            <span className="budget-edit__label">
              <label htmlFor="cycle-day">My month starts on the</label>
              <span className="eyebrow">For example, the day your salary comes in</span>
            </span>
            <select id="cycle-day" className="field__input cycle-select" value={cycleDay} onChange={(e) => void changeCycleDay(Number(e.target.value))}>
              {Array.from({ length: 28 }, (_, i) => i + 1).map((d) => (
                <option key={d} value={d}>
                  {ordinal(d)}
                </option>
              ))}
            </select>
          </div>
        </section>
      )}

      <section className="card card--roomy">
        <div className="big-number">
          <span className="big-number__value big-number__value--md">{shekels(total)}</span>
          <span className="big-number__context">a month</span>
        </div>
        {total > 0 && (
          <div className="category-bar category-bar--thin" aria-hidden="true">
            {amounts
              .filter((a) => a.amount > 0)
              .map((a, i) => (
                <span key={a.row.id} style={{ flex: a.amount, background: swatches[i % swatches.length] }} />
              ))}
          </div>
        )}
      </section>

      {data.rows.map((row) => {
        const id = `budget-${row.id}`;
        const pushback = showPushback.has(row.id) && needsPushback(row.id);
        return (
          <section key={row.id} className="card card--compact budget-edit">
            <div className="budget-edit__row">
              <span className="budget-edit__label">
                <label htmlFor={id}>{row.name}</label>
                <span className="eyebrow">{shekels(row.spent)} spent so far</span>
              </span>
              <span className="field__money budget-edit__input">
                <span aria-hidden="true">₪</span>
                <input
                  id={id}
                  className="field__input"
                  type="text"
                  inputMode="decimal"
                  placeholder="0"
                  value={values[row.id] ?? ""}
                  onChange={(e) => setValues({ ...values, [row.id]: e.target.value })}
                />
              </span>
            </div>
            {row.suggestion !== null && toAgorot(values[row.id] ?? "") !== row.suggestion && (
              <button type="button" className="text-button text-button--left" onClick={() => setValues({ ...values, [row.id]: amountInput(row.suggestion!) })}>
                Vie suggests {shekels(row.suggestion)} from your last four weeks. Use it
              </button>
            )}
            {deleting === row.id ? (
              <div className="confirm-box" role="group" aria-label={`Delete ${row.name}?`}>
                <span>
                  Delete {row.name}? {row.spent > 0 ? `This month's ${shekels(row.spent)} moves to Not sorted, so you can sort it again. Past months keep it.` : "Past months keep it."}
                </span>
                <div className="button-row">
                  <button type="button" className="button button--small button--danger" onClick={() => void deleteCategory(row.id)}>
                    Delete
                  </button>
                  <button type="button" className="button button--small button--outline" onClick={() => setDeleting(null)}>
                    Keep it
                  </button>
                </div>
              </div>
            ) : renaming?.id === row.id ? (
              <form
                className="rename-row"
                onSubmit={(e) => {
                  e.preventDefault();
                  void renameCategory();
                }}
              >
                <input
                  className="field__input"
                  aria-label={`New name for ${row.name}`}
                  maxLength={60}
                  autoFocus
                  onFocus={(e) => e.target.select()}
                  value={renaming.name}
                  onChange={(e) => setRenaming({ id: row.id, name: e.target.value })}
                />
                <div className="button-row">
                  <button type="submit" className="button button--small button--dark" disabled={!renaming.name.trim()}>
                    Save name
                  </button>
                  <button type="button" className="button button--small button--outline" onClick={() => setRenaming(null)}>
                    Cancel
                  </button>
                </div>
              </form>
            ) : (
              <div className="budget-edit__actions">
                <button type="button" className="text-button text-button--left" onClick={() => setRenaming({ id: row.id, name: row.name })}>
                  Rename
                </button>
                <button type="button" className="text-button text-button--danger text-button--left" onClick={() => setDeleting(row.id)}>
                  Delete category
                </button>
              </div>
            )}
            {pushback && row.pushback && (
              <div className="pushback">
                <span>{row.pushback}</span>
                <div className="button-row">
                  <button
                    type="button"
                    className="button button--small button--dark"
                    onClick={() => {
                      setValues({ ...values, [row.id]: row.budget ? amountInput(row.budget) : "" });
                      setShowPushback((s) => new Set([...s].filter((x) => x !== row.id)));
                    }}
                  >
                    Keep {shekels(row.budget)}
                  </button>
                  <button
                    type="button"
                    className="button button--small button--outline-rose"
                    onClick={() => {
                      setConfirmed((s) => new Set(s).add(row.id));
                      setShowPushback((s) => new Set([...s].filter((x) => x !== row.id)));
                    }}
                  >
                    Raise anyway
                  </button>
                </div>
              </div>
            )}
          </section>
        );
      })}

      {newName === null ? (
        <button type="button" className="dashed-button" onClick={() => setNewName("")}>
          Add a category
        </button>
      ) : (
        <section className="card card--compact">
          <div className="quick-log__row">
            <input
              className="pill-input"
              type="text"
              aria-label="New category name"
              placeholder="Name, like Beauty"
              maxLength={60}
              autoFocus
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && void addCategory()}
            />
            <button type="button" className="button button--primary button--compact" onClick={() => void addCategory()}>
              Add
            </button>
          </div>
        </section>
      )}

      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}

      <button type="button" className="button button--primary" disabled={busy} onClick={() => void save()}>
        Save budgets
      </button>
    </>
  );
}

/** Next month's budgets, set ahead. They switch in on the day next month starts. */
function NextMonthBudgets({ toggle }: { toggle: ReactNode }) {
  const navigate = useNavigate();
  const [data, setData] = useState<NextBudgets | null>(null);
  const [values, setValues] = useState<Record<number, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = (next: NextBudgets) => {
    setData(next);
    setValues(Object.fromEntries(next.rows.map((r) => [r.id, amountInput(r.planned ?? r.budget) === "0" ? "" : amountInput(r.planned ?? r.budget)])));
  };

  useEffect(() => {
    moneyApi
      .nextBudgets()
      .then(load)
      .catch(() => setError("Couldn't load next month."));
  }, []);

  if (!data) return error ? <p className="body-text">{error}</p> : <PageLoader />;

  const amounts = data.rows.map((r) => ({ row: r, amount: toAgorot(values[r.id] ?? "") }));
  const total = amounts.reduce((sum, a) => sum + a.amount, 0);
  const thisMonth = data.rows.reduce((sum, r) => sum + r.budget, 0);
  const starts = new Date(`${data.start}T12:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      navigate("/money");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save. Try again.");
      setBusy(false);
    }
  };

  return (
    <>
      <BackHeader />
      <div className="greeting">
        <span className="greeting__date">{cycleLabel(data.start, data.end)}</span>
        <h1 className="title">Plan next month</h1>
        <p className="body-text">{data.planned ? `Planned. These become your budgets on ${starts}.` : `Set them now; they become your budgets on ${starts}. This month stays as it is.`}</p>
      </div>

      {toggle}

      <section className="card card--roomy">
        <div className="big-number">
          <span className="big-number__value big-number__value--md">{shekels(total)}</span>
          <span className="big-number__context">next month</span>
        </div>
        {total !== thisMonth && (
          <span className="eyebrow">
            {shekels(Math.abs(total - thisMonth))} {total > thisMonth ? "more" : "less"} than this month's {shekels(thisMonth)}
          </span>
        )}
        {total > 0 && (
          <div className="category-bar category-bar--thin" aria-hidden="true">
            {amounts
              .filter((a) => a.amount > 0)
              .map((a, i) => (
                <span key={a.row.id} style={{ flex: a.amount, background: swatches[i % swatches.length] }} />
              ))}
          </div>
        )}
      </section>

      {data.rows.map((row) => {
        const id = `next-budget-${row.id}`;
        // This month's pace says what next month will likely need.
        const heading = row.projection > row.budget && row.projection > row.spent;
        return (
          <section key={row.id} className="card card--compact budget-edit">
            <div className="budget-edit__row">
              <span className="budget-edit__label">
                <label htmlFor={id}>{row.name}</label>
                <span className="eyebrow">
                  Now {shekels(row.budget)} · {shekels(row.spent)} spent
                  {heading ? `, heading for ${shekels(row.projection)}` : ""}
                </span>
              </span>
              <span className="field__money budget-edit__input">
                <span aria-hidden="true">₪</span>
                <input
                  id={id}
                  className="field__input"
                  type="text"
                  inputMode="decimal"
                  placeholder="0"
                  value={values[row.id] ?? ""}
                  onChange={(e) => setValues({ ...values, [row.id]: e.target.value })}
                />
              </span>
            </div>
          </section>
        );
      })}

      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}

      <button
        type="button"
        className="button button--primary"
        disabled={busy}
        onClick={() => void run(() => moneyApi.saveNextBudgets(data.rows.map((r) => ({ category_id: r.id, amount: values[r.id] ?? "" }))))}
      >
        {data.planned ? "Save the plan" : "Plan next month"}
      </button>
      {data.planned && (
        <button type="button" className="text-button text-button--danger" disabled={busy} onClick={() => void run(() => moneyApi.clearNextBudgets())}>
          Clear the plan (keep this month's budgets)
        </button>
      )}
    </>
  );
}
