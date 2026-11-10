import { Link } from "react-router";

import { change, cycleLabel, shekels } from "../format";
import type { Compare } from "../money";

/** This month so far against the usual by the same day, and last month's review. Numbers from code. */
export function CompareCard({ data }: { data: Compare }) {
  const { months, usual, last_month: last } = data;
  const scale = Math.max(1, ...data.categories.map((c) => Math.max(c.spent, c.usual ?? 0)));
  const versus = months === 1 ? "last month by now" : "usual by now";

  return (
    <section className="card card--roomy compare" aria-label="Against your past months">
      <div className="card__header">
        <h2 className="section-title">Against your past months</h2>
        {months > 0 && <span className="eyebrow">{months === 1 ? `Day ${data.day} · last month` : `Day ${data.day} · avg of ${months} months`}</span>}
      </div>

      {months === 0 && <p className="body-text">Once Vie has a whole month of your spending, each category here is compared with how you usually spend by the same day.</p>}

      {usual !== null && (
        <div className="compare__total">
          <span className="big-number__value big-number__value--md">{shekels(data.spent)}</span>
          <span className={"change" + (data.spent > usual ? " change--up" : data.spent < usual ? " change--down" : "")}>
            {data.spent === usual ? `The same as ${versus}` : `${change(data.spent - usual)} than ${versus} (${shekels(usual)})`}
          </span>
        </div>
      )}

      {months > 0 && data.categories.length > 0 && (
        <ul className="compare__list">
          {data.categories.map((c) => {
            const diff = c.usual === null ? null : c.spent - c.usual;
            const up = diff !== null && diff > 0;
            return (
              <li key={c.id ?? "none"} className={"compare__row" + (up ? " compare__row--up" : "")}>
                <div className="budget-row__top">
                  <span className="budget-row__name">{c.name}</span>
                  <span className="budget-row__amounts">
                    <span className="budget-row__spent">{shekels(c.spent)}</span>
                    {c.usual !== null && ` · usually ${shekels(c.usual)}`}
                  </span>
                </div>
                <div className="compare__bar" aria-hidden="true">
                  <span className="compare__fill" style={{ width: `${(c.spent / scale) * 100}%` }} />
                  {c.usual !== null && c.usual > 0 && <span className="compare__usual" style={{ left: `${(c.usual / scale) * 100}%` }} />}
                </div>
                {diff !== null && diff !== 0 && <span className={"change" + (up ? " change--up" : " change--down")}>{change(diff)} than usual</span>}
              </li>
            );
          })}
        </ul>
      )}

      {months > 0 && (
        <p className="fine-print compare__legend">
          <span className="compare__key" aria-hidden="true" /> marks your usual by today
        </p>
      )}

      {last && (
        <div className="compare__review">
          <div className="card__header">
            <h2 className="section-title">{cycleLabel(last.start, last.end)}, looking back</h2>
            <span className="eyebrow">{last.budget > 0 ? `${shekels(last.spent)} of ${shekels(last.budget)}` : shekels(last.spent)}</span>
          </div>
          {last.text && <p className="food-insight__text">{last.text}</p>}
        </div>
      )}

      <Link to="/money/history" className="text-button">
        See all past months
      </Link>
    </section>
  );
}
