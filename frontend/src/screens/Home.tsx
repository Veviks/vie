import { useRef } from "react";
import { Link } from "react-router";

import { useMe } from "../auth";
import { Bell } from "../components/Bell";
import { CategoryBar } from "../components/CategoryBar";
import { ManifestoCard } from "../components/ManifestoCard";
import { QuickLog } from "../components/QuickLog";
import { ScheduleCard } from "../components/ScheduleCard";
import { TodoCard } from "../components/TodoCard";
import { shekels } from "../format";
import { calendarApi } from "../calendar";
import { moneyApi } from "../money";
import { useAsync } from "../useAsync";

const today = new Intl.DateTimeFormat("en-US", { weekday: "long", month: "long", day: "numeric" });

export function Home() {
  const me = useMe();
  const quickLog = useRef<HTMLInputElement>(null);
  const money = useAsync(() => moneyApi.today(), []);
  const schedule = useAsync(() => calendarApi.today(), []);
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
          <span className="stat-pill">
            <span className="stat-pill__value">{shekels(money.data.today_total)}</span>
            <span className="stat-pill__label">spent</span>
          </span>
        </div>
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

      <TodoCard />

      {schedule.data && <ScheduleCard data={schedule.data} timeZone={me.timezone} />}
    </>
  );
}
