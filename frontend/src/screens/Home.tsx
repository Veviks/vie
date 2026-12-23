import { useRef } from "react";
import { Link } from "react-router";

import { useMe } from "../auth";
import { Bell } from "../components/Bell";
import { CategoryBar } from "../components/CategoryBar";
import { MailCard } from "../components/MailCard";
import { DemoNote } from "../components/DemoNote";
import { ManifestoCard } from "../components/ManifestoCard";
import { QuickLog } from "../components/QuickLog";
import { ScheduleCard } from "../components/ScheduleCard";
import { TodoCard } from "../components/TodoCard";
import { shekels } from "../format";
import { bodyApi, clock, mealLabel, type BodyToday, type MealType } from "../body";
import { calendarApi } from "../calendar";
import { moneyApi } from "../money";
import { useAsync } from "../useAsync";

const today = new Intl.DateTimeFormat("en-US", {
  weekday: "long",
  month: "long",
  day: "numeric",
});

export function Home() {
  const me = useMe();
  const quickLog = useRef<HTMLInputElement>(null);
  const money = useAsync(() => moneyApi.today(), []);
  const schedule = useAsync(() => calendarApi.today(), []);
  const body = useAsync(() => bodyApi.today(), []);
  const workoutsToday = body.data ? body.data.week.find((d) => d.date === body.data!.today)?.workouts.length || (body.data.suggestion ? 1 : 0) : 0;
  const eventCount = schedule.data?.events.filter((e) => !e.all_day).length;
  const firstName = me.name.split(" ")[0] || "there";

  return (
    <>
      <header className="home-header">
        <Link to="/account" className="avatar" aria-label="Your account">
          {firstName[0]?.toUpperCase()}
        </Link>
        <div className="header-actions">
          <button type="button" className="icon-button" aria-label="Quick add" onClick={() => quickLog.current?.focus()}>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M12 5v14M5 12h14" />
            </svg>
          </button>
          <Bell />
        </div>
      </header>

      <div className="greeting">
        <span className="greeting__date">{today.format(new Date())}</span>
        <h1 className="title">Hi, {firstName}</h1>
      </div>

      {money.data && (
        <div className="stat-pills">
          {schedule.data?.connected && eventCount !== undefined && (
            <span className="stat-pill">
              <span className="stat-pill__value">{eventCount}</span>
              <span className="stat-pill__label">{eventCount === 1 ? "event" : "events"}</span>
            </span>
          )}
          {body.data && (
            <span className="stat-pill">
              <span className="stat-pill__value">{workoutsToday}</span>
              <span className="stat-pill__label">{workoutsToday === 1 ? "workout" : "workouts"}</span>
            </span>
          )}
          <span className="stat-pill">
            <span className="stat-pill__value">{shekels(money.data.today_total)}</span>
            <span className="stat-pill__label">spent</span>
          </span>
        </div>
      )}

      {me.is_demo && <DemoNote />}

      {me.needs_onboarding && (
        <Link to="/onboarding" className="card card--accent finish-setup">
          <span className="eyebrow">About 10 minutes</span>
          <span className="finish-setup__title">Finish setting up Vie</span>
          <span className="body-text body-text--on-accent">A few questions, and Vie drafts your manifesto, budgets, routine and reminders. You approve every part.</span>
        </Link>
      )}

      <ManifestoCard />

      <section className="card card--roomy">
        <div className="card__header">
          <h2 className="section-title">Money today</h2>
          <Link to="/money" className="icon-button icon-button--muted" aria-label="Open money">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="m9 18 6-6-6-6" />
            </svg>
          </Link>
        </div>
        {money.error && <p className="body-text">{money.error}</p>}
        {money.data && (
          <>
            <div className="big-number">
              <span className="big-number__value">{shekels(money.data.today_total)}</span>
              <span className="big-number__context">{shekels(money.data.week_total)} this week</span>
            </div>
            <CategoryBar items={money.data.by_category} />
          </>
        )}
        <QuickLog ref={quickLog} label="Log an expense" onLogged={money.reload} />
      </section>

      {body.data && <BodyTiles data={body.data} />}

      <TodoCard />

      <MailCard timeZone={me.timezone} />

      {schedule.data && <ScheduleCard data={schedule.data} timeZone={me.timezone} />}
    </>
  );
}

const MAIN_MEALS: MealType[] = ["breakfast", "lunch", "dinner"];

function BodyTiles({ data }: { data: BodyToday }) {
  const { suggestion, goal, done_this_week: done } = data;
  const doneToday = data.week.find((d) => d.date === data.today)?.workouts ?? [];
  const logged = new Set(data.meals.map((m) => m.meal_type));
  const value = doneToday.length ? doneToday.map((w) => w.workout_type).join(", ") : suggestion ? suggestion.workout_type : "Your way";
  const foot = doneToday.length ? "Done" : suggestion ? (suggestion.time ? clock(suggestion.time) : "Any time today") : "Log anything you do";
  return (
    <div className="tiles">
      <Link to="/body" className="tile tile--soft">
        <span className="tile__label">Workout</span>
        <span className="tile__value">{value}</span>
        <span className="tile__foot">
          <span>{foot}</span>
          {goal ? (
            <>
              <span className="tile__bars" aria-hidden="true">
                {Array.from({ length: Math.min(goal, 7) }, (_, i) => (
                  <span key={i} className={"tile__bar" + (i < done ? " tile__bar--on" : "")} />
                ))}
              </span>
              <span className="tile__detail">
                {done} of {goal} this week
              </span>
            </>
          ) : null}
        </span>
      </Link>
      <Link to="/body" className="tile">
        <span className="tile__label">Meals</span>
        <span className="tile__count">
          <strong>{MAIN_MEALS.filter((t) => logged.has(t)).length}</strong> of 3
        </span>
        <span className="tile__foot">
          {MAIN_MEALS.map((t) => (
            <span key={t} className={"tile__meal" + (logged.has(t) ? "" : " tile__meal--missing")}>
              <span className="tile__meal-dot" />
              {mealLabel(t)}
            </span>
          ))}
        </span>
      </Link>
    </div>
  );
}
