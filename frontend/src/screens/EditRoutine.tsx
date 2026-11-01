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
        <span className="greeting__date">One tap to log them. A usual day is optional.</span>
        <h1 className="title">Saved workouts</h1>
      </div>

      {routine.error && <p className="body-text">{routine.error}</p>}
      {!routine.data && !routine.error && <PageLoader />}
      {routine.data && (
        <section className="card card--roomy">
          {items.length === 0 && <p className="body-text">Nothing here yet. Save the workouts you do often, like Lower body or Pilates, to log them in one tap.</p>}
          <div className="routine-list">
            {items.map((i) => (
              <button key={i.id} type="button" className="routine-row routine-row--edit" onClick={() => setEditing(i)}>
                <span className="routine-row__day">{i.weekday === null ? "Any day" : WEEKDAYS[i.weekday]}</span>
                <span className="routine-row__text">
                  <span className="routine-row__name">{i.workout_type}</span>
                  <span className="routine-row__detail">
                    {i.weekday !== null && i.time ? `${clock(i.time)}, ` : ""}
                    {i.duration_min} min
                    {i.exercises.length > 0 && ` · ${i.exercises.map((e) => `${e.name} ${setsLabel(e)}`).join(", ")}`}
                  </span>
                </span>
              </button>
            ))}
          </div>
          {items.length < 20 && (
            <button type="button" className="dashed-button" onClick={() => setEditing("new")}>
              Save a workout
            </button>
          )}
        </section>
      )}
      {editing && (
        <RoutineSheet
          item={editing === "new" ? null : editing}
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
