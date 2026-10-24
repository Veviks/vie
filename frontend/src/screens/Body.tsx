import { Link } from "react-router";

import { useMe } from "../auth";
import { bodyApi, clock, WEEKDAYS, type BodyToday, type Plan } from "../body";
import { PageLoader } from "../components/Breath";
import { FoodCard } from "../components/FoodCard";
import { NoRoutineCard, WorkoutCard } from "../components/WorkoutCard";
import { useAsync } from "../useAsync";

const today = new Intl.DateTimeFormat("en-US", { weekday: "long", month: "long", day: "numeric" });
const dayNum = (iso: string) => Number(iso.slice(8, 10));

export function Body() {
  const me = useMe();
  const data = useAsync(() => bodyApi.today(), []);
  const routine = useAsync(() => bodyApi.routine(), []);

  return (
    <>
      <header className="home-header">
        <span />
        <Link to="/body/routine" className="button button--chip">
          Edit routine
        </Link>
      </header>

      <div className="greeting">
        <span className="greeting__date">{today.format(new Date())}</span>
        <h1 className="title">Body</h1>
      </div>

      {data.error && <p className="body-text">{data.error}</p>}
      {(!data.data || !routine.data) && !data.error && <PageLoader />}
      {data.data && routine.data && (
        <>
          <WeekCard data={data.data} />
          {routine.data.length === 0 && data.data.today.status === "rest" ? <NoRoutineCard /> : <WorkoutCard data={data.data} onChange={data.reload} />}

          {routine.data.length > 0 && (
            <section className="card card--roomy">
              <div className="card__header">
                <h2 className="section-title">My routine</h2>
                <span className="eyebrow">{routine.data.length} a week</span>
              </div>
              <div className="routine-list">
                {routine.data.map((i) => (
                  <Link key={i.id} to="/body/routine" className="routine-row">
                    <span className="routine-row__day">{WEEKDAYS[i.weekday]}</span>
                    <span className="routine-row__name">{i.workout_type}</span>
                    <span className="routine-row__time">{i.time ? clock(i.time) : "Any time"}</span>
                  </Link>
                ))}
              </div>
            </section>
          )}

          <FoodCard meals={data.data.meals} calories={data.data.calories} timeZone={me.timezone} onChange={data.reload} />

          {data.data.tip && data.data.today.workout && (
            <section className="card card--accent tip-card">
              <span className="eyebrow">Before your workout</span>
              <p className="tip-card__text">{data.data.tip}</p>
              <span className="eyebrow">
                Because: {data.data.today.workout.workout_type.toLowerCase()} workout
                {data.data.today.workout.time ? ` at ${clock(data.data.today.workout.time).replace(":00", "")}` : ""}
              </span>
            </section>
          )}
        </>
      )}
    </>
  );
}

const DOT: Record<Plan["status"], string> = { done: "done", planned: "planned", skipped: "rest", rest: "rest" };

function WeekCard({ data }: { data: BodyToday }) {
  return (
    <section className="card body-week" aria-label="This week">
      <div className="card__header body-week__header">
        <h2 className="section-title">This week</h2>
        <span className="eyebrow">{data.planned_this_week ? `${data.done_this_week} of ${data.planned_this_week} done` : "No workouts planned"}</span>
      </div>
      <ol className="body-week__days">
        {data.week.map((p, i) => {
          const isToday = p.date === data.today.date;
          const label = `${WEEKDAYS[i]}: ${p.status === "rest" || p.status === "skipped" ? "rest" : `${p.workout?.workout_type}, ${p.status}`}`;
          return (
            <li key={p.date} className={"body-day" + (isToday ? " body-day--today" : "")} aria-label={label} aria-current={isToday ? "date" : undefined}>
              <span className="body-day__name">{WEEKDAYS[i][0]}</span>
              <span className="body-day__num">{dayNum(p.date)}</span>
              <span className={`body-dot body-dot--${DOT[p.status]}`} />
            </li>
          );
        })}
      </ol>
      <div className="body-week__legend" aria-hidden="true">
        <span>
          <span className="body-dot body-dot--done" />
          Done
        </span>
        <span>
          <span className="body-dot body-dot--planned" />
          Planned
        </span>
        <span>
          <span className="body-dot body-dot--rest" />
          Rest
        </span>
      </div>
    </section>
  );
}
