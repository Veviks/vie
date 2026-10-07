import { useState } from "react";
import { Link } from "react-router";

import { bodyApi, clock, setsLabel, WEEKDAYS, type RoutineItem } from "../body";
import { PageLoader } from "../components/Breath";
import { RoutineSheet } from "../components/RoutineSheet";
import { useAsync } from "../useAsync";

export function EditRoutine() {
  const routine = useAsync(() => bodyApi.routine(), []);
  const [editing, setEditing] = useState<RoutineItem | "new" | null>(null);
  const items = routine.data ?? [];
  const firstFree = [0, 1, 2, 3, 4, 5, 6].find((d) => !items.some((i) => i.weekday === d)) ?? 0;

  return (
    <>
      <header className="home-header">
        <Link to="/body" className="icon-button" aria-label="Back">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="m15 18-6-6 6-6" />
          </svg>
        </Link>
      </header>

      <div className="greeting">
        <span className="greeting__date">One workout a day, repeating weekly</span>
        <h1 className="title">My routine</h1>
      </div>

      {routine.error && <p className="body-text">{routine.error}</p>}
      {!routine.data && !routine.error && <PageLoader />}
      {routine.data && (
        <section className="card card--roomy">
          {items.length === 0 && <p className="body-text">Nothing here yet. Add the workouts you do each week, like Pilates on Wednesday at 7:30 PM.</p>}
          <div className="routine-list">
            {items.map((i) => (
              <button key={i.id} type="button" className="routine-row routine-row--edit" onClick={() => setEditing(i)}>
                <span className="routine-row__day">{WEEKDAYS[i.weekday]}</span>
                <span className="routine-row__text">
                  <span className="routine-row__name">{i.workout_type}</span>
                  <span className="routine-row__detail">
                    {i.time ? clock(i.time) : "Any time"}, {i.duration_min} min
                    {i.exercises.length > 0 && ` · ${i.exercises.map((e) => `${e.name} ${setsLabel(e)}`).join(", ")}`}
                  </span>
                </span>
              </button>
            ))}
          </div>
          {items.length < 7 && (
            <button type="button" className="dashed-button" onClick={() => setEditing("new")}>
              Add a workout
            </button>
          )}
        </section>
      )}
      {editing && (
        <RoutineSheet
          item={editing === "new" ? null : editing}
          weekday={firstFree}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            routine.reload();
          }}
        />
      )}
    </>
  );
}
