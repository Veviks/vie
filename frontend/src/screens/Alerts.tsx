import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";

import { alertsApi, type Alert, type AlertKind } from "../alerts";
import { useMe } from "../auth";
import { PageLoader } from "../components/Breath";
import { NotificationsCard } from "../components/NotificationsCard";
import { VieIcon } from "../components/VieIcon";
import { dayLabel, time } from "../format";
import { useAsync } from "../useAsync";

const filters: { value: "all" | AlertKind; label: string }[] = [
  { value: "all", label: "All" },
  { value: "money", label: "Money" },
  { value: "reminders", label: "Reminders" },
  { value: "food", label: "Food" },
  { value: "insights", label: "Insights" },
];

const destinations: Record<string, string> = {
  "/": "Home",
  "/#mail": "Mail",
  "/calendar": "Calendar",
  "/money/history": "Past months",
  "/year": "your year",
  "/goodnight": "Good night",
  "/money": "Money",
  "/money/expenses": "Expenses",
  "/body": "Body",
  "/manifesto": "Manifesto",
};

const destination = (link: string) => (link.startsWith("/sit/") ? "what you're sitting on" : destinations[link]);

export function Alerts() {
  const me = useMe();
  const navigate = useNavigate();
  const [kind, setKind] = useState<"all" | AlertKind>("all");
  const inbox = useAsync(() => alertsApi.inbox(kind), [kind]);
  const [local, setLocal] = useState<Record<number, Partial<Alert>>>({});

  // Opening the inbox counts as seeing what's in it.
  useEffect(() => {
    if (inbox.data?.unread) void alertsApi.readAll();
  }, [inbox.data?.unread]);

  const answer = async (alert: Alert, feedback: "ok" | "planned") => {
    setLocal((m) => ({ ...m, [alert.id]: { feedback, wants_feedback: false } }));
    await alertsApi.feedback(alert.id, feedback).catch(() => setLocal((m) => ({ ...m, [alert.id]: {} })));
  };

  const unread = inbox.data?.unread ?? 0;

  return (
    <>
      <header className="home-header">
        <Link to="/" className="icon-button" aria-label="Back">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="m15 18-6-6 6-6" />
          </svg>
        </Link>
      </header>

      <div className="greeting">
        <span className="greeting__date">{unread ? `${unread} new` : "All caught up"}</span>
        <h1 className="title">Alerts</h1>
      </div>

      <NotificationsCard compact />

      <div className="chip-scroller" role="group" aria-label="Filter alerts">
        {filters.map((f) => (
          <button key={f.value} type="button" aria-pressed={kind === f.value} className={"filter-chip" + (kind === f.value ? " filter-chip--on" : "")} onClick={() => setKind(f.value)}>
            {f.label}
          </button>
        ))}
      </div>

      {inbox.error && <p className="body-text">{inbox.error}</p>}
      {!inbox.data && !inbox.error && <PageLoader />}
      {inbox.data && inbox.data.days.length === 0 && (
        <section className="card">
          <p className="body-text">
            {kind === "all" ? "Nothing yet. Reminders and money alerts will show up here." : "Nothing here yet."}
          </p>
        </section>
      )}

      {inbox.data?.days.map((day) => (
        <div key={day.date} className="day-group">
          <span className="day-group__header">{dayLabel(day.date, me.timezone)}</span>
          {day.alerts.map((raw) => {
            const a = { ...raw, ...local[raw.id] };
            return (
              <article key={a.id} className={"alert" + (a.read ? " alert--read" : "")}>
                <div className="alert__meta">
                  <VieIcon size={22} />
                  <span className="alert__app">VIE</span>
                  <span className="alert__time">
                    {time(a.at, me.timezone)}
                    {!a.read && <span className="unread-dot" aria-label="Unread" />}
                  </span>
                </div>
                <span className="alert__title">{a.title}</span>
                <span className="alert__body">{a.body}</span>
                {a.kind === "insights" && <span className="tag tag--pill">Insight</span>}
                {a.wants_feedback && (
                  <>
                    <div className="button-row">
                      <button className="button button--small button--dark" onClick={() => void answer(a, "ok")}>
                        OK, closing it
                      </button>
                      <button className="button button--small button--outline" onClick={() => void answer(a, "planned")}>
                        It was planned
                      </button>
                    </div>
                    <span className="eyebrow">Your answer teaches Vie when to push and when to back off.</span>
                  </>
                )}
                {a.feedback && <span className="eyebrow">{a.feedback === "ok" ? "You closed it." : "Marked as planned."}</span>}
                {a.deep_link && destination(a.deep_link) && (
                  <button className="alert__link" onClick={() => navigate(a.deep_link!)}>
                    Open {destination(a.deep_link)}
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <path d="m9 18 6-6-6-6" />
                    </svg>
                  </button>
                )}
              </article>
            );
          })}
        </div>
      ))}
    </>
  );
}
