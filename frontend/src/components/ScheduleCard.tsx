import { loginUrl } from "../api";
import type { CalendarToday } from "../calendar";
import { time } from "../format";

/** Today's Google Calendar, with the next event highlighted. */
export function ScheduleCard({ data, timeZone }: { data: CalendarToday; timeZone: string }) {
  return (
    <section className="card">
      <div className="card__header">
        <h2 className="section-title">Schedule</h2>
        <span className="eyebrow">Google Calendar</span>
      </div>

      {!data.connected && (
        <>
          <p className="body-text">Vie lost access to your calendar. Reconnect to see today's schedule here.</p>
          <a className="button button--secondary" href={`${loginUrl}?consent=true`}>
            Reconnect Google Calendar
          </a>
        </>
      )}
      {data.connected && !data.available && <p className="body-text">Can't reach Google Calendar right now.</p>}
      {data.connected && data.available && data.events.length === 0 && <p className="body-text">Nothing on your calendar today.</p>}

      {data.events.length > 0 && (
        <div className="schedule">
          {data.events.map((e) => (
            <div key={e.id} className={"schedule__row" + (e.is_next ? " schedule__row--next" : "")}>
              <span className="schedule__time">{e.all_day || !e.start ? "All day" : time(e.start, timeZone)}</span>
              <span className="schedule__text">
                <span>{e.title}</span>
              </span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
