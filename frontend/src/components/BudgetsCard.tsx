import { Link } from "react-router";

import { shekels } from "../format";
import type { Pace } from "../money";
import { ProgressBar } from "./PaceCard";

/** Spent of budget per category. Ahead-of-pace categories come first, in pink, with a projection. */
export function BudgetsCard({ pace }: { pace: Pace }) {
  return (
    <section className="card">
      <div className="card__header">
        <h2 className="section-title">Budgets</h2>
        <span className="eyebrow">
          {pace.categories.length} {pace.categories.length === 1 ? "category" : "categories"}
        </span>
      </div>
      {pace.categories.map((c) => (
        <div key={c.id} className={"budget-row" + (c.ahead ? " budget-row--ahead" : "")}>
          <div className="budget-row__top">
            <span className="budget-row__name">{c.name}</span>
            <span className="budget-row__amounts">
              <span className="budget-row__spent">{shekels(c.spent)}</span>
              {c.budget > 0 ? ` of ${shekels(c.budget)}` : " spent"}
            </span>
          </div>
          {c.budget > 0 ? <ProgressBar spent={c.spent} budget={c.budget} /> : <span className="eyebrow">No budget yet</span>}
          {c.ahead && <span className="budget-row__note">Ahead of pace. At this rate, {shekels(c.projection)} by month end</span>}
          {!c.ahead && c.over && <span className="budget-row__note budget-row__note--over">Over budget</span>}
        </div>
      ))}
      {pace.uncategorized > 0 && (
        <Link to="/money/expenses" className="budget-row budget-row--link">
          <div className="budget-row__top">
            <span className="budget-row__name">Not sorted yet</span>
            <span className="budget-row__amounts">{shekels(pace.uncategorized)}</span>
          </div>
          <span className="eyebrow">Sort these in Expenses so your budgets add up</span>
        </Link>
      )}
      <Link to="/money/budgets" className="dashed-button">
        Edit budgets or add a category
      </Link>
      <Link to="/money/budgets?month=next" className="text-button">
        {pace.next_total !== null
          ? `Next month planned: ${shekels(pace.next_total)} from ${new Date(`${pace.next_start}T12:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" })}`
          : "Plan next month's budgets"}
      </Link>
    </section>
  );
}
