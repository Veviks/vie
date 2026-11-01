import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";

import { alertsApi } from "../alerts";
import { ApiError } from "../api";
import { useMe } from "../auth";
import { bodyApi, clock, WEEKDAYS, workoutLabel, type BodyToday, type RoutineItem, type WorkoutLog } from "../body";
import { PageLoader } from "../components/Breath";
import { FoodCard } from "../components/FoodCard";
import { FoodInsightCard } from "../components/FoodInsightCard";
import { WorkoutCard } from "../components/WorkoutCard";
import { WorkoutLogSheet } from "../components/WorkoutLogSheet";
import { dayLabel } from "../format";
import { useAsync } from "../useAsync";

const today = new Intl.DateTimeFormat("en-US", {
  weekday: "long",
  month: "long",
  day: "numeric",
});
const dayNum = (iso: string) => Number(iso.slice(8, 10));

export function Body() {
  const me = useMe();
  const data = useAsync(() => bodyApi.today(), []);
  const routine = useAsync(() => bodyApi.routine(), []);
  const recent = useAsync(() => bodyApi.workouts(14), []);
  const insights = useAsync(() => bodyApi.foodInsights(), []);
  const foodChanged = () => {
    data.reload();
    insights.reload();
  };
  const reload = () => {
    data.reload();
    recent.reload();
  };

  return (
    <>
      <header className="home-header">
        <span />
        <Link to="/body/routine" className="button button--chip">
          Saved workouts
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
          <WeekCard data={data.data} onChange={data.reload} />
          <WorkoutCard data={data.data} saved={routine.data} timeZone={me.timezone} onChange={reload} />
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

function WeekCard({ data, onChange }: { data: BodyToday; onChange: () => void }) {
  const [editingGoal, setEditingGoal] = useState(false);
  const { goal, done_this_week: done } = data;
  return (
    <section className="card body-week" aria-label="This week">
      <div className="card__header body-week__header">
        <h2 className="section-title">This week</h2>
        <button type="button" className="text-button" onClick={() => setEditingGoal(true)}>
          {goal ? `${done} of ${goal} workouts` : done ? `${done} ${done === 1 ? "workout" : "workouts"} · Set a goal` : "Set a weekly goal"}
        </button>
      </div>
      {goal ? (
        <div className="progress" role="progressbar" aria-label="Workouts this week" aria-valuemin={0} aria-valuemax={goal} aria-valuenow={done}>
          <div className="progress__fill" style={{ width: `${Math.min(100, (done * 100) / goal)}%` }} />
        </div>
      ) : null}
      <ol className="body-week__days">
        {data.week.map((d, i) => {
          const isToday = d.date === data.today;
          const future = d.date > data.today;
          const status = d.workouts.length ? "done" : d.usual && (future || isToday) ? "planned" : "rest";
          const label = `${WEEKDAYS[i]}: ${d.workouts.length ? d.workouts.map((w) => w.workout_type).join(", ") : d.usual && (future || isToday) ? `usually ${d.usual.workout_type}` : "nothing logged"}`;
          return (
            <li key={d.date} className={"body-day" + (isToday ? " body-day--today" : "")} aria-label={label} aria-current={isToday ? "date" : undefined}>
              <span className="body-day__name">{WEEKDAYS[i][0]}</span>
              <span className="body-day__num">{dayNum(d.date)}</span>
              <span className={`body-dot body-dot--${status}`} />
            </li>
          );
        })}
      </ol>
      <div className="body-week__legend" aria-hidden="true">
        <span>
          <span className="body-dot body-dot--done" />
          Moved
        </span>
        <span>
          <span className="body-dot body-dot--planned" />
          Usual day
        </span>
      </div>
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
    return () => el?.close();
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
