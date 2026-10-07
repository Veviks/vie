import { useEffect, useState } from "react";
import { Link } from "react-router";

import { useMe } from "../auth";
import { PageLoader } from "../components/Breath";
import { EditExpenseSheet } from "../components/EditExpenseSheet";
import { ExpenseRow } from "../components/ExpenseRow";
import { cycleLabel, dayLabel, monthName, shekels } from "../format";
import { moneyApi, type Expense } from "../money";
import { useAsync } from "../useAsync";

export function Expenses() {
  const me = useMe();
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [categoryId, setCategoryId] = useState<number | null>(null);
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<Expense | null>(null);
  const categories = useAsync(() => moneyApi.categories(), []);
  const month = useAsync(() => moneyApi.month({ offset, search: query, categoryId }), [offset, query, categoryId]);

  // Search as you type, without a request per keystroke.
  useEffect(() => {
    const timer = setTimeout(() => setQuery(search), 250);
    return () => clearTimeout(timer);
  }, [search]);

  const now = new Date();
  const filtered = Boolean(query.trim()) || categoryId !== null;

  return (
    <>
      <header className="home-header">
        <Link to="/money" className="icon-button" aria-label="Back">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="m15 18-6-6 6-6" />
          </svg>
        </Link>
      </header>

      <div className="greeting">
        <div className="month-nav">
          <button
            type="button"
            className="icon-button icon-button--small"
            aria-label="Previous month"
            disabled={!month.data?.has_earlier}
            onClick={() => setOffset(offset + 1)}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="m15 18-6-6 6-6" />
            </svg>
          </button>
          <span className="greeting__date">
            {month.data ? cycleLabel(month.data.start, month.data.end) : monthName(now.getFullYear(), now.getMonth() + 1)}
            {offset === 0 && " · this month"}
          </span>
          <button
            type="button"
            className="icon-button icon-button--small"
            aria-label="Next month"
            disabled={offset === 0}
            onClick={() => setOffset(offset - 1)}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="m9 18 6-6-6-6" />
            </svg>
          </button>
        </div>
        <h1 className="title">Expenses</h1>
      </div>

      {month.data && (
        <div className="big-number">
          <span className="big-number__value big-number__value--md">{shekels(month.data.total)}</span>
          <span className="big-number__context">
            in {month.data.count} {month.data.count === 1 ? "expense" : "expenses"}
          </span>
        </div>
      )}

      <div className="search">
        <svg className="search__icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <circle cx="11" cy="11" r="7" />
          <path d="m20 20-3.5-3.5" />
        </svg>
        <input className="pill-input pill-input--card search__input" type="search" placeholder="Search expenses" aria-label="Search expenses" value={search} onChange={(e) => setSearch(e.target.value)} />
      </div>

      <div className="chip-scroller" role="group" aria-label="Filter by category">
        <button type="button" aria-pressed={categoryId === null} className={"filter-chip" + (categoryId === null ? " filter-chip--on" : "")} onClick={() => setCategoryId(null)}>
          All
        </button>
        {categories.data?.map((c) => (
          <button key={c.id} type="button" aria-pressed={categoryId === c.id} className={"filter-chip" + (categoryId === c.id ? " filter-chip--on" : "")} onClick={() => setCategoryId(c.id)}>
            {c.name}
          </button>
        ))}
      </div>

      {month.error && <p className="body-text">{month.error}</p>}
      {!month.data && !month.error && <PageLoader />}
      {month.data && month.data.days.length === 0 && (
        <section className="card">
          <p className="body-text">{filtered ? "Nothing matches that this month." : "No expenses yet this month. Log one from Home or Money."}</p>
        </section>
      )}
      {month.data?.days.map((day) => (
        <div key={day.date} className="day-group">
          <div className="day-group__header">
            <span>{dayLabel(day.date, me.timezone)}</span>
            <span>{shekels(day.total)}</span>
          </div>
          <section className="card card--list expense-list">
            {day.expenses.map((e) => (
              <ExpenseRow key={e.id} expense={e} timeZone={me.timezone} onOpen={setEditing} />
            ))}
          </section>
        </div>
      ))}

      {month.data && month.data.count > 0 && (
        <p className="fine-print">
          Tap any expense to edit it or move it.
          <br />
          "Check" means Vie wasn't sure where it belongs.
        </p>
      )}

      {editing && categories.data && (
        <EditExpenseSheet
          expense={editing}
          categories={categories.data}
          timeZone={me.timezone}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            month.reload();
          }}
          onCategoryAdded={categories.reload}
        />
      )}
    </>
  );
}
