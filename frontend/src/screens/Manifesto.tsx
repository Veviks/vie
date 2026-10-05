import { alertsApi } from "../alerts";
import { RemindersCard, timeLabel } from "../components/RemindersCard";
import { useAsync } from "../useAsync";

export function Manifesto() {
  const today = useAsync(() => alertsApi.remindersToday(), []);
  const slots = today.data ?? [];
  const sent = slots.filter((s) => s.sent).length;
  const toGo = slots.filter((s) => s.upcoming).length;
  const nextIndex = slots.findIndex((s) => s.upcoming);

  return (
    <>
      <div className="greeting">
        <span className="greeting__date">Your words, your days</span>
        <h1 className="title">My manifesto</h1>
      </div>

      <section className="card">
        <span className="eyebrow">Coming in milestone 7</span>
        <p className="body-text">Write it your way, and Vie turns it into pillars for each day. Reminders will speak from them.</p>
      </section>

      <RemindersCard onChange={today.reload} />

      {slots.length > 0 && (
        <section className="card">
          <div className="card__header">
            <h2 className="section-title">Today</h2>
            <span className="eyebrow">
              {sent} sent, {toGo} to go
            </span>
          </div>
          <div className="schedule">
            {slots.map((s, i) => (
              <div key={s.at} className={"schedule__row" + (i === nextIndex ? " schedule__row--next" : "")}>
                <span className="schedule__time">{timeLabel(s.at)}</span>
                <span className="schedule__text">
                  <span>{s.sent ? s.body : i === nextIndex ? "Next reminder" : s.upcoming ? "Reminder" : "Not sent today"}</span>
                  {s.sent && <span className="eyebrow">{s.title}</span>}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}
    </>
  );
}
