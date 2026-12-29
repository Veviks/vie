import { Link } from "react-router";
import { PageLoader } from "../components/Breath";

import { change, cycleLabel, shekels } from "../format";
import { moneyApi } from "../money";
import { useAsync } from "../useAsync";

function ChangeText({ value, versus }: { value: number | null; versus: string }) {
  if (value === null) return null;
  const cls = value > 0 ? "change change--up" : value < 0 ? "change change--down" : "change";
  return (
    <span className={cls}>
      {value === 0 ? `The same as ${versus}` : `${change(value)} than ${versus}`}
    </span>
  );
}

/** Past budget months, each compared with the one before. */
export function History() {
  const history = useAsync(() => moneyApi.history(), [], "history");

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
        <span className="greeting__date">How your months compare</span>
        <h1 className="title">Past months</h1>
      </div>

      {history.error && <p className="body-text">{history.error}</p>}
      {!history.data && !history.error && <PageLoader />}
      {history.data && history.data.months.length === 0 && (
        <section className="card">
          <p className="body-text">Nothing to compare yet. Once you've logged expenses for a whole month, it shows up here.</p>
        </section>
      )}
      {history.data && history.data.months.length === 1 && (
        <p className="fine-print">Your first full month will appear here once it ends, compared with this one.</p>
      )}

      {history.data?.months.map((m) => (
        <section key={m.start} className={"card card--roomy" + (m.current ? " card--current" : "")}>
          <div className="card__header">
            <h2 className="section-title">{cycleLabel(m.start, m.end)}</h2>
            {m.current && <span className="eyebrow">So far</span>}
          </div>
          <div className="big-number">
            <span className="big-number__value big-number__value--md">{shekels(m.total)}</span>
          </div>
          <ChangeText value={m.change} versus={m.current ? "at this point last month" : "the month before"} />
          {m.budget !== null && m.budget > 0 && (
            <span className="fine-print">
              {m.total <= m.budget ? `${shekels(m.budget - m.total)} under` : `${shekels(m.total - m.budget)} over`} its {shekels(m.budget)} budget
            </span>
          )}
          {m.review && <p className="food-insight__text">{m.review}</p>}
          <ul className="history-list">
            {m.categories.map((c) => (
              <li key={c.name}>
                <span>{c.name}</span>
                <span className="history-list__amounts">
                  <span>{shekels(c.spent)}</span>
                  {c.change !== null && c.change !== 0 && (
                    <span className={c.change > 0 ? "change change--up" : "change change--down"}>
                      {c.change > 0 ? "+" : "−"}
                      {shekels(Math.abs(c.change))}
                    </span>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}
