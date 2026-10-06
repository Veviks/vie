import { Link } from "react-router";

import { change, shekels } from "../format";
import type { Pace } from "../money";

export type Period = "today" | "week" | "month";

function Bar({ spent, budget }: { spent: number; budget: number }) {
  const percent = budget > 0 ? Math.min(100, (spent / budget) * 100) : 0;
  return (
    <div className="progress" role="presentation">
      <div className={"progress__fill" + (spent > budget ? " progress__fill--over" : "")} style={{ width: `${percent}%` }} />
    </div>
  );
}

/** The overview for the chosen period. All numbers come from the server's pace service. */
export function PaceCard({ pace, period }: { pace: Pace; period: Period }) {
  const spent = { today: pace.spent_today, week: pace.spent_week, month: pace.spent_month }[period];
  const label = { today: "Spent today", week: "Spent this week", month: "Spent this month" }[period];

  if (!pace.has_budgets) {
    return (
      <section className="card card--roomy">
        <span className="eyebrow">{label}</span>
        <span className="big-number__value">{shekels(spent)}</span>
        <p className="body-text">Set a budget for each category, and Vie will tell you how much a day keeps you on track.</p>
        <Link to="/money/history" className="alert__link">
          Compare with past months
        </Link>
        <Link className="button button--primary" to="/money/budgets">
          Set your budgets
        </Link>
      </section>
    );
  }

  const budget = { today: pace.daily_line, week: pace.week_budget, month: pace.total_budget }[period];
  const left = budget - spent;

  return (
    <section className="card card--roomy">
      <span className="eyebrow">{label}</span>
      <div className="big-number">
        <span className="big-number__value">{shekels(spent)}</span>
        <span className="big-number__context">
          of {shekels(budget)}
          {period === "today" && " today's line"}
        </span>
      </div>
      <Bar spent={spent} budget={budget} />
      <div className="pace-row">
        <span className={left < 0 ? "over-text" : undefined}>{left < 0 ? `${shekels(-left)} over` : `${shekels(left)} left`}</span>
        {period === "month" && (
          <span className="eyebrow">
            {pace.days_left} {pace.days_left === 1 ? "day" : "days"} to go
          </span>
        )}
      </div>
      {period === "month" && pace.last_cycle_same_point !== null && (
        <span className="eyebrow">
          {pace.spent_month === pace.last_cycle_same_point
            ? "The same as at this point last month"
            : `${change(pace.spent_month - pace.last_cycle_same_point)} than at this point last month`}
        </span>
      )}
      {period !== "today" && (
        <div className="daily-line">
          {pace.daily_line > 0
            ? `About ${shekels(pace.daily_line)} a day keeps you on track.`
            : "This month's budget is used up. Nothing extra until it starts again."}
        </div>
      )}
      {period === "month" && (
        <Link to="/money/history" className="alert__link">
          Compare with past months
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="m9 18 6-6-6-6" />
          </svg>
        </Link>
      )}
    </section>
  );
}

export { Bar as ProgressBar };
