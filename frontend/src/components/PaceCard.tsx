import { Link } from "react-router";

import { change, shekels } from "../format";
import type { Pace } from "../money";
import { Hero } from "./Hero";

export type Period = "today" | "week" | "month";

function Bar({ spent, budget }: { spent: number; budget: number }) {
  const percent = budget > 0 ? Math.min(100, (spent / budget) * 100) : 0;
  return (
    <div className="progress" role="presentation">
      <div className={"progress__fill" + (spent > budget ? " progress__fill--over" : "")} style={{ width: `${percent}%` }} />
    </div>
  );
}

/** The big coin: what's left in the chosen period. All numbers come from the server's pace service. */
export function PaceCard({ pace, period, level }: { pace: Pace; period: Period; level: number }) {
  const spent = { today: pace.spent_today, week: pace.spent_week, month: pace.spent_month }[period];
  const when = { today: "today", week: "this week", month: "this month" }[period];

  if (!pace.has_budgets) {
    return (
      <Hero area="money" level={level} value={shekels(spent)} label={`spent ${when}`} note="Set a budget for each category, and Vie will tell you how much a day keeps you on track.">
        <Link className="button button--primary" to="/money/budgets">
          Set your budgets
        </Link>
      </Hero>
    );
  }

  const budget = { today: pace.daily_line, week: pace.week_budget, month: pace.total_budget }[period];
  const left = budget - spent;
  const aDay = pace.daily_line > 0 ? `About ${shekels(pace.daily_line)} a day keeps you on track.` : "This month's budget is used up. Nothing extra until it starts again.";
  const note = {
    today: `${shekels(spent)} spent of today's ${shekels(budget)}.`,
    week: `${shekels(spent)} spent of ${shekels(budget)}. ${aDay}`,
    month: `${shekels(spent)} spent of ${shekels(budget)}, ${pace.days_left} ${pace.days_left === 1 ? "day" : "days"} to go. ${aDay}`,
  }[period];

  return (
    <Hero area="money" level={level} value={shekels(Math.abs(left))} label={left < 0 ? `over ${when}` : `left ${when}`} note={note}>
      <Bar spent={spent} budget={budget} />
      {period === "month" && (
        <Link to="/money/history" className="text-button">
          {pace.last_cycle_same_point === null
            ? "Compare with past months"
            : pace.spent_month === pace.last_cycle_same_point
              ? "The same as at this point last month"
              : `${change(pace.spent_month - pace.last_cycle_same_point)} than at this point last month`}
        </Link>
      )}
    </Hero>
  );
}

export { Bar as ProgressBar };
