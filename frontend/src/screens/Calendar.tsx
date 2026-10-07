import { useMemo, useState } from "react";
import { Link } from "react-router";

import { useMe } from "../auth";
import { PageLoader } from "../components/Breath";
import { calendarApi, type AgendaItem } from "../calendar";
import { CalendarPermission } from "../components/CalendarPermission";
import { CalendarsSheet } from "../components/CalendarsSheet";
import { EventSheet } from "../components/EventSheet";
import { addDays, isoDateIn, time } from "../format";
import { tasksApi } from "../tasks";
import { useAsync } from "../useAsync";

const weekday = new Intl.DateTimeFormat("en-US", { weekday: "short", timeZone: "UTC" });
const longDay = new Intl.DateTimeFormat("en-US", { weekday: "long", timeZone: "UTC" });
const monthYear = new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
const shortDate = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
const at = (iso: string) => new Date(`${iso}T12:00:00Z`);

export function Calendar() {
  const me = useMe();
  const today = isoDateIn(new Date(), me.timezone);
  const thisSunday = addDays(today, -at(today).getUTCDay());
  const [weekStart, setWeekStart] = useState(thisSunday);
  const [selected, setSelected] = useState(today);
  const [sheet, setSheet] = useState<{ event: AgendaItem | null } | null>(null);
  const [choosing, setChoosing] = useState(false);
  const week = useAsync(() => calendarApi.week(weekStart), [weekStart]);

  const day = useMemo(() => week.data?.days.find((d) => d.date === selected), [week.data, selected]);
  const events = day?.items.filter((i) => i.kind === "event").length ?? 0;
  const todos = day?.items.filter((i) => i.kind === "task").length ?? 0;

  const moveWeek = (weeks: number) => {
    const next = addDays(weekStart, weeks * 7);
    setWeekStart(next);
    setSelected(next === thisSunday ? today : next);
  };

  const toggleTask = async (item: AgendaItem) => {
    await tasksApi.setDone(Number(item.id), !item.done).catch(() => undefined);
    week.reload();
  };

  const heading = selected === today ? `Today, ${longDay.format(at(selected))}` : `${longDay.format(at(selected))}, ${shortDate.format(at(selected))}`;

  return (
    <>
      <header className="home-header">
        <Link to="/" className="icon-button" aria-label="Back">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="m15 18-6-6 6-6" />
          </svg>
        </Link>
        <div className="header-actions">
          {week.data?.connected && (
            <button type="button" className="button button--chip" onClick={() => setChoosing(true)}>
              Calendars
            </button>
          )}
        {week.data?.can_edit && (
          <button type="button" className="icon-button icon-button--dark" aria-label="Add an event" onClick={() => setSheet({ event: null })}>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M12 5v14M5 12h14" />
            </svg>
          </button>
        )}
        </div>
      </header>

      <div className="greeting">
        <span className="greeting__date">{monthYear.format(at(selected))}</span>
        <h1 className="title">Calendar</h1>
      </div>

      {week.data && !week.data.can_edit && <CalendarPermission connected={week.data.connected} />}

      <section className="card week-strip" aria-label="Week">
        <div className="week-strip__nav">
          <button type="button" className="text-button" aria-label="Previous week" onClick={() => moveWeek(-1)}>
            ‹
          </button>
          <span className="eyebrow">
            {shortDate.format(at(weekStart))} – {shortDate.format(at(addDays(weekStart, 6)))}
          </span>
          <button type="button" className="text-button" aria-label="Next week" onClick={() => moveWeek(1)}>
            ›
          </button>
        </div>
        <div className="week-strip__days">
          {Array.from({ length: 7 }, (_, i) => addDays(weekStart, i)).map((d) => {
            const has = (week.data?.days.find((x) => x.date === d)?.items.length ?? 0) > 0;
            return (
              <button
                key={d}
                type="button"
                aria-pressed={d === selected}
                aria-label={longDay.format(at(d)) + " " + shortDate.format(at(d))}
                className={"week-day" + (d === selected ? " week-day--on" : "") + (d === today ? " week-day--today" : "")}
                onClick={() => setSelected(d)}
              >
                <span className="week-day__name">{weekday.format(at(d))}</span>
                <span className="week-day__num">{at(d).getUTCDate()}</span>
                <span className={"week-day__dot" + (has ? " week-day__dot--on" : "")} />
              </button>
            );
          })}
        </div>
      </section>

      <div className="card__header card__header--plain">
        <h2 className="section-title">{heading}</h2>
        {day && (
          <span className="eyebrow">
            {events} {events === 1 ? "event" : "events"}
            {todos > 0 && `, ${todos} to-do`}
          </span>
        )}
      </div>

      {week.error && <p className="body-text">{week.error}</p>}
      {!week.data && !week.error && <PageLoader />}
      {week.data && !week.data.available && <p className="body-text">Can't reach Google Calendar right now.</p>}

      <section className={"card" + (week.data ? "" : " is-hidden")}>
        {day && day.items.length === 0 && <p className="body-text">Nothing planned. {week.data?.can_edit ? "Tap + to add something." : ""}</p>}
        <div className="schedule">
          {day?.items.map((item) => {
            const when = item.all_day || !item.start ? "All day" : time(item.start, me.timezone);
            const range = item.start && item.end && !item.all_day ? `${time(item.start, me.timezone)} – ${time(item.end, me.timezone)}` : null;
            const cls = "schedule__row" + (item.all_day ? " schedule__row--allday" : "") + (item.is_next ? " schedule__row--next" : "");
            if (item.kind === "task") {
              return (
                <div key={`t${item.id}`} className={cls}>
                  <span className="schedule__time">{when}</span>
                  <button type="button" role="checkbox" aria-checked={item.done} className={"agenda-task" + (item.done ? " agenda-task--done" : "")} onClick={() => void toggleTask(item)}>
                    <span className="todo__circle" aria-hidden="true">
                      {item.done && (
                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                          <path d="M20 6 9 17l-5-5" />
                        </svg>
                      )}
                    </span>
                    <span className="schedule__text">
                      <span className="agenda-task__title">{item.title}</span>
                      <span className="eyebrow">To do</span>
                    </span>
                  </button>
                </div>
              );
            }
            return (
              <button key={item.id} type="button" className={cls + " schedule__row--button"} disabled={!week.data?.can_edit} onClick={() => setSheet({ event: item })}>
                <span className="schedule__time">{when}</span>
                <span className="schedule__text">
                  <span className="schedule__title">
                    {item.color && <span className="calendar-dot" style={{ background: item.color }} aria-hidden="true" />}
                    {item.title}
                  </span>
                  {range && <span className="eyebrow">{item.is_next ? `Next · ${range}` : range}</span>}
                </span>
              </button>
            );
          })}
        </div>
      </section>

      {week.data?.can_edit && (
        <p className="fine-print">
          Tap an event to change it. Everything saves
          <br />
          to your Google Calendar.
        </p>
      )}

      {choosing && (
        <CalendarsSheet
          onClose={() => setChoosing(false)}
          onSaved={() => {
            setChoosing(false);
            week.reload();
          }}
        />
      )}

      {sheet && (
        <EventSheet
          event={sheet.event}
          date={selected}
          timeZone={me.timezone}
          onClose={() => setSheet(null)}
          onSaved={() => {
            setSheet(null);
            week.reload();
          }}
        />
      )}
    </>
  );
}
