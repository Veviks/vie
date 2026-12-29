import { change, cycleLabel, shekels } from "../format";
import type { MoneyWeek } from "../money";

/** The weekly insight: what stood out last week, Sunday to Saturday. Numbers from code. */
export function MoneyWeekCard({ data }: { data: MoneyWeek }) {
  return (
    <section className="card card--roomy" aria-label="Your week in money">
      <div className="card__header">
        <h2 className="section-title">Your week in money</h2>
        <span className="eyebrow">{cycleLabel(data.start, data.end)}</span>
      </div>
      <p className="food-insight__text">{data.text}</p>
      <div className="food-stats">
        <Stat value={shekels(data.spent)} label={data.usual === null ? "spent last week" : data.spent === data.usual ? "the same as your usual week" : `${change(data.spent - data.usual)} than your usual week`} />
        <Stat value={shekels(data.biggest_day_spent)} label={`${data.biggest_day}, your biggest day`} />
        {data.late_count > 0 && <Stat value={shekels(data.late_total)} label={`after 10 PM · ${data.late_count === 1 ? "once" : `${data.late_count} times`}`} />}
        {data.no_spend_days > 0 && <Stat value={`${data.no_spend_days} of 7`} label="days with no spending" />}
        {data.workout_day !== null && data.other_day !== null && (
          <>
            <Stat value={shekels(data.workout_day)} label="a typical workout day, last 4 weeks" />
            <Stat value={shekels(data.other_day)} label="a typical day without one" />
          </>
        )}
      </div>
    </section>
  );
}

function Stat({ value, label }: { value: string; label: string }) {
  return (
    <div className="food-stat">
      <span className="food-stat__value">{value}</span>
      <span className="food-stat__label">{label}</span>
    </div>
  );
}
