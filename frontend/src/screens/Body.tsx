import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";

import { alertsApi } from "../alerts";
import { ApiError } from "../api";
import { useMe } from "../auth";
import { bodyApi, clock, WEEKDAYS, workoutLabel, type BodyToday, type RoutineItem, type WorkoutLog } from "../body";
import { PageLoader } from "../components/Breath";
import { FoodCard } from "../components/FoodCard";
import { FoodInsightCard } from "../components/FoodInsightCard";
import { Hero } from "../components/Hero";
import { WorkoutCard } from "../components/WorkoutCard";
import { WorkoutLogSheet } from "../components/WorkoutLogSheet";
import { dayLabel } from "../format";
import { crewApi } from "../life";
import { useLook } from "../look";
import { useAsync } from "../useAsync";
import { leave } from "../components/leave";

const today = new Intl.DateTimeFormat("en-US", {
  weekday: "long",
  month: "long",
  day: "numeric",
});
const dayNum = (iso: string) => Number(iso.slice(8, 10));

export function Body() {
  const me = useMe();
  useLook("body");
  const data = useAsync(() => bodyApi.today(), [], "body.today");
  const crew = useAsync(() => crewApi.all(), [], "crew");
  const routine = useAsync(() => bodyApi.routine(), [], "routine");
  const recent = useAsync(() => bodyApi.workouts(14), [], "workouts");
  const insights = useAsync(() => bodyApi.foodInsights(), [], "food");
  const foodChanged = () => {
    data.reload();
    insights.reload();
  };
  const reload = () => {
    data.reload();
    crew.reload();
    recent.reload();
  };

  return (
    <>
      <header className="home-header">
        <div className="greeting">
          <span className="greeting__date">{today.format(new Date())}</span>
          <h1 className="title">Body</h1>
        </div>
        <Link to="/body/routine" className="button button--chip">
          Saved workouts
        </Link>
      </header>

      {data.error && <p className="body-text">{data.error}</p>}
      {(!data.data || !routine.data) && !data.error && <PageLoader />}
      {data.data && routine.data && (
        <>
          <WeekHero data={data.data} level={crew.data?.find((c) => c.area === "body")?.level ?? 3} onChange={reload} />
          <WeekCard data={data.data} />
          <WorkoutCard data={data.data} saved={routine.data} timeZone={me.timezone} onChange={reload} />
          <SomethingElse data={data.data} onChange={reload} />
          {recent.data && recent.data.some((w) => w.date !== data.data!.today) && (
            <RecentCard logs={recent.data.filter((w) => w.date !== data.data!.today)} saved={routine.data} timeZone={me.timezone} onChange={reload} />
          )}

          <FoodCard meals={data.data.meals} calories={data.data.calories} timeZone={me.timezone} onChange={foodChanged} />
          {insights.data && <FoodInsightCard data={insights.data} />}

          {data.data.tip && data.data.suggestion && (
            <section className="card card--accent tip-card">
              <span className="eyebrow">Before your workout</span>
              <p className="tip-card__text">{data.data.tip}</p>
              <span className="eyebrow">
                Because: {data.data.suggestion.workout_type.toLowerCase()} workout
                {data.data.suggestion.time ? ` at ${clock(data.data.suggestion.time).replace(":00", "")}` : ""}
              </span>
            </section>
          )}
        </>
      )}
    </>
  );
}

function WeekHero({ data, level, onChange }: { data: BodyToday; level: number; onChange: () => void }) {
  const [editingGoal, setEditingGoal] = useState(false);
  const { goal, done_this_week: done } = data;
  const left = goal ? goal - done : 0;
  const ahead = data.week.filter((d) => d.date >= data.today).length;
  const note = !goal
    ? "Any workout counts, on any day."
    : left <= 0
      ? "You did what you said you would. Anything more is a bonus."
      : `${left} more, and ${ahead === 1 ? "today is the last day" : `${ahead} days to do it`}. Any workout counts.`;
  return (
    <Hero area="body" level={level} value={goal ? `${done} of ${goal}` : String(done)} label={(goal ?? done) === 1 ? "workout this week" : "workouts this week"} note={note}>
      <button type="button" className="text-button" onClick={() => setEditingGoal(true)}>
        {goal ? "Change my weekly goal" : "Set a weekly goal"}
      </button>
      {editingGoal && (
        <GoalSheet
          goal={goal}
          onClose={() => setEditingGoal(false)}
          onSaved={() => {
            setEditingGoal(false);
            onChange();
          }}
        />
      )}
    </Hero>
  );
}

function WeekCard({ data }: { data: BodyToday }) {
  return (
    <section className="card body-week" aria-label="This week">
      <ol className="body-week__days">
        {data.week.map((d, i) => {
          const isToday = d.date === data.today;
          const ahead = d.date >= data.today;
          const status = d.workouts.length ? "done" : d.usual && ahead ? "planned" : "rest";
          const what = d.workouts.length ? d.workouts.map((w) => w.workout_type).join(", ") : d.usual && ahead ? `usually ${d.usual.workout_type}` : "nothing logged";
          return (
            <li key={d.date} className={"body-day" + (isToday ? " body-day--today" : "")} aria-label={`${WEEKDAYS[i]}: ${what}`} aria-current={isToday ? "date" : undefined}>
              <span className="body-day__name">{WEEKDAYS[i][0]}</span>
              <span className={`body-day__num body-day__num--${status}`}>{dayNum(d.date)}</span>
            </li>
          );
        })}
      </ol>
      <p className="eyebrow body-week__legend">Full is moved, outlined is a usual day. Nothing is ever missed.</p>
    </section>
  );
}

const MOVES = ["Walk", "Run", "Yoga", "Pilates", "Swim", "Dancing"];

/** One tap logs it for today. Tapping again takes that same one back. */
function SomethingElse({ data, onChange }: { data: BodyToday; onChange: () => void }) {
  const [made, setMade] = useState<Record<string, number>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const tap = async (name: string) => {
    setBusy(true);
    setError(null);
    try {
      const { [name]: id, ...rest } = made;
      if (id !== undefined) {
        await bodyApi.removeWorkout(id);
        setMade(rest);
      } else {
        const log = await bodyApi.logWorkout({ date: data.today, workout_type: name });
        setMade({ ...made, [name]: log.id });
      }
      onChange();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card">
      <h2 className="section-title">Did something else?</h2>
      <p className="body-text">Anything counts. Tap it and it's logged.</p>
      <div className="chips">
        {MOVES.map((m) => (
          <button key={m} type="button" disabled={busy} aria-pressed={m in made} className={"filter-chip filter-chip--inset" + (m in made ? " filter-chip--moved" : "")} onClick={() => void tap(m)}>
            {m}
          </button>
        ))}
      </div>
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

function RecentCard({ logs, saved, timeZone, onChange }: { logs: WorkoutLog[]; saved: RoutineItem[]; timeZone: string; onChange: () => void }) {
  const [editing, setEditing] = useState<WorkoutLog | null>(null);
  const [all, setAll] = useState(false);
  const shown = all ? logs : logs.slice(0, 5);
  return (
    <section className="card card--roomy">
      <div className="card__header">
        <h2 className="section-title">Recent workouts</h2>
        <span className="eyebrow">Before today</span>
      </div>
      <div className="routine-list">
        {shown.map((w) => (
          <button key={w.id} type="button" className="routine-row routine-row--edit" onClick={() => setEditing(w)}>
            <span className="routine-row__day">{dayLabel(w.date, timeZone).split(",")[0].slice(0, 9)}</span>
            <span className="routine-row__text">
              <span className="routine-row__name">{workoutLabel(w)}</span>
              {w.notes && <span className="routine-row__detail">{w.notes}</span>}
            </span>
          </button>
        ))}
      </div>
      {logs.length > 5 && (
        <button type="button" className="text-button text-button--left" onClick={() => setAll(!all)}>
          {all ? "Show less" : `Show all ${logs.length}`}
        </button>
      )}
      {editing && (
        <WorkoutLogSheet
          log={editing}
          saved={saved}
          timeZone={timeZone}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            onChange();
          }}
        />
      )}
    </section>
  );
}

function GoalSheet({ goal, onClose, onSaved }: { goal: number | null; onClose: () => void; onSaved: () => void }) {
  const [value, setValue] = useState(goal ?? 3);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const el = dialog.current;
    el?.showModal();
    return () => leave(el);
  }, []);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await alertsApi.updateSettings({ weekly_workout_goal: value });
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save. Try again.");
      setBusy(false);
    }
  };

  return (
    <dialog ref={dialog} className="sheet" aria-labelledby="goal-title" onCancel={onClose} onClick={(e) => e.target === dialog.current && onClose()}>
      <div className="sheet__body">
        <span className="sheet__handle" aria-hidden="true" />
        <div className="sheet__heading">
          <h2 id="goal-title" className="sheet__title">
            Workouts a week
          </h2>
          <span className="eyebrow">Any workout counts, on any day. No fixed schedule to keep.</span>
        </div>
        <div className="goal-stepper">
          <button type="button" className="icon-button" aria-label="Fewer" disabled={value <= 1} onClick={() => setValue(value - 1)}>
            −
          </button>
          <span className="goal-stepper__value" aria-live="polite">
            {value}
          </span>
          <button type="button" className="icon-button" aria-label="More" disabled={value >= 14} onClick={() => setValue(value + 1)}>
            +
          </button>
        </div>
        <span className="eyebrow">If you track calories, Vie uses this for your activity level.</span>
        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
        <button type="button" className="button button--primary" disabled={busy} onClick={() => void save()}>
          {busy ? "Saving…" : "Save"}
        </button>
      </div>
    </dialog>
  );
}
