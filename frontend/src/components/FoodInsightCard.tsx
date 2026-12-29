import { clock, type FoodInsights, type Plate } from "../body";

const n = (x: number) => x.toLocaleString("en-US");
const swatches = ["var(--body-bar)", "var(--money-bar)", "var(--mind-bar)"];
const VEG_GUIDE = 5;

/** Today's read (plate balance and rhythm) and the summary of last week. Numbers from code. */
export function FoodInsightCard({ data }: { data: FoodInsights }) {
  const { today, week } = data;
  if (!today.meals && !week) return null;
  return (
    <section className="card card--roomy food-insight" aria-label="Food insights">
      {today.meals > 0 && (
        <>
          <div className="card__header">
            <h2 className="section-title">Today's read</h2>
            {today.plate && today.plate.unestimated > 0 && <span className="eyebrow">{today.plate.unestimated} without an estimate</span>}
          </div>
          {today.text && <p className="food-insight__text">{today.text}</p>}
          {today.plate && <PlateView plate={today.plate} />}
          <Rhythm first={today.first_at} last={today.last_at} gap={today.longest_gap_h} />
        </>
      )}
      {week && (
        <div className="food-insight__week">
          <div className="card__header">
            <h2 className="section-title">Last 7 days</h2>
            <span className="eyebrow">{week.days_logged} of 7 days logged</span>
          </div>
          {week.text && <p className="food-insight__text">{week.text}</p>}
          <div className="food-stats">
            {week.avg_calories !== null && <Stat value={`${n(week.avg_calories)}`} label={week.target ? `kcal a day · ${week.near_target_days} days near ${n(week.target)}` : "kcal a day"} />}
            {week.avg_protein !== null && <Stat value={`${week.avg_protein} g`} label={week.protein_ref ? `protein · ${week.protein_days} days near ${week.protein_ref} g` : "protein a day"} />}
            {week.avg_veg !== null && <Stat value={`${week.avg_veg}`} label={`veg servings · 3+ on ${week.veg_days} days`} />}
            {week.avg_first && <Stat value={clock(week.avg_first).replace(":00", "")} label={`usual first meal · after 11:30 on ${week.late_start_days} days`} />}
            {week.avg_last && <Stat value={clock(week.avg_last).replace(":00", "")} label={`usual last meal · after 9 PM on ${week.late_days} days`} />}
            <Stat value={`${week.long_gap_days}`} label="days with a 5-hour gap" />
          </div>
        </div>
      )}
    </section>
  );
}

function PlateView({ plate }: { plate: Plate }) {
  const kcal = plate.protein_g * 4 + plate.carbs_g * 4 + plate.fat_g * 9;
  const parts = [
    { name: "Protein", grams: plate.protein_g, kcal: plate.protein_g * 4 },
    { name: "Carbs", grams: plate.carbs_g, kcal: plate.carbs_g * 4 },
    { name: "Fat", grams: plate.fat_g, kcal: plate.fat_g * 9 },
  ];
  return (
    <div className="food-plate">
      {kcal > 0 && (
        <>
          <div className="category-bar" aria-hidden="true">
            {parts.map((p, i) => (
              <span key={p.name} style={{ flex: p.kcal, background: swatches[i] }} />
            ))}
          </div>
          <ul className="category-legend">
            {parts.map((p, i) => (
              <li key={p.name}>
                <span className="category-legend__name">
                  <span className="dot" style={{ background: swatches[i] }} />
                  {p.name}
                </span>
                <span className="category-legend__amount">
                  {p.grams} g · {Math.round((p.kcal * 100) / kcal)}%
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      {plate.protein_ref ? <Meter label="Protein" value={`${plate.protein_g} of ~${plate.protein_ref} g`} ratio={plate.protein_g / plate.protein_ref} /> : null}
      <Meter label="Vegetables" value={`${plate.veg_servings} of ${VEG_GUIDE} servings`} ratio={plate.veg_servings / VEG_GUIDE} />
    </div>
  );
}

function Meter({ label, value, ratio }: { label: string; value: string; ratio: number }) {
  return (
    <div className="food-meter">
      <span className="food-meter__row">
        <span>{label}</span>
        <span className="food-meter__value">{value}</span>
      </span>
      <div className="progress" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(Math.min(1, ratio) * 100)}>
        <div className="progress__fill" style={{ width: `${Math.min(100, ratio * 100)}%` }} />
      </div>
    </div>
  );
}

function Rhythm({ first, last, gap }: { first: string | null; last: string | null; gap: number | null }) {
  if (!first) return null;
  const parts = [`First meal ${clock(first)}`];
  if (last && last !== first) parts.push(`latest ${clock(last)}`);
  if (gap) parts.push(`longest gap ${gap} h`);
  return <p className="eyebrow food-insight__rhythm">{parts.join(" · ")}</p>;
}

function Stat({ value, label }: { value: string; label: string }) {
  return (
    <div className="food-stat">
      <span className="food-stat__value">{value}</span>
      <span className="food-stat__label">{label}</span>
    </div>
  );
}
