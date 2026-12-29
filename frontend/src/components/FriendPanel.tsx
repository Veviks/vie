import { useState, type FormEvent } from "react";
import { Link } from "react-router";

import { ApiError } from "../api";
import { crewApi, type Crew } from "../life";
import { TickFace } from "./TickFace";

const IDEAS = { mind: ["Twenty pages", "Ten quiet minutes", "Phone away at ten"], love: ["Call mom", "Text a friend", "Dinner without phones"] };

/** What the picked friend needs: small things for Mind and Love, the way to the full screen for Money and Body. */
export function FriendPanel({ friend, onCrew }: { friend: Crew; onCrew: (crew: Crew[]) => void }) {
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);

  if (friend.area === "money" || friend.area === "body") {
    return (
      <Link className="button friend-panel__open" to={`/${friend.area}`}>
        {friend.empty ? (friend.area === "money" ? "Set your budgets" : "Open Body") : `Open ${friend.area === "money" ? "Money" : "Body"}`}
      </Link>
    );
  }
  const area = friend.area;

  const run = async (action: () => Promise<Crew[]>) => {
    setError(null);
    try {
      onCrew(await action());
      return true;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save that. Try again.");
      return false;
    }
  };
  const add = async (what: string) => {
    if (what.trim() && (await run(() => crewApi.add(area, what.trim())))) {
      setName("");
      setAdding(false);
    }
  };
  const ideas = IDEAS[area].filter((i) => !friend.things.some((t) => t.name.toLowerCase() === i.toLowerCase()));

  return (
    <section className="card friend-panel" aria-label="Small things for today">
      <div className="card__header">
        <h2 className="section-title">Small things</h2>
        {friend.things.length > 0 && (
          <button type="button" className="text-button" onClick={() => setEditing(!editing)}>
            {editing ? "Done" : "Edit"}
          </button>
        )}
      </div>
      {friend.things.map((t) => (
        <div key={t.id} className={"todo" + (t.done ? " todo--done" : "")}>
          <button type="button" role="checkbox" aria-checked={t.done} className="todo__check" onClick={() => void run(() => crewApi.tick(t.id, !t.done))}>
            <TickFace done={t.done} tint={area} />
            <span className="todo__text">{t.name}</span>
          </button>
          {editing && (
            <button type="button" className="text-button text-button--danger" aria-label={`Remove ${t.name}`} onClick={() => void run(() => crewApi.remove(t.id).then(crewApi.all))}>
              Remove
            </button>
          )}
        </div>
      ))}
      {(adding || friend.things.length === 0) && (
        <>
          <div className="chips">
            {ideas.map((i) => (
              <button key={i} type="button" className="filter-chip filter-chip--inset" onClick={() => void add(i)}>
                {i}
              </button>
            ))}
          </div>
          <form
            className="quick-log__row"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              void add(name);
            }}
          >
            <input className="pill-input" type="text" maxLength={40} aria-label="A small thing" placeholder={area === "mind" ? "Something that helps your head" : "Someone, and what you'll do"} value={name} onChange={(e) => setName(e.target.value)} />
            <button className="button button--primary button--compact" type="submit" disabled={!name.trim()}>
              Add
            </button>
          </form>
        </>
      )}
      {!adding && friend.things.length > 0 && (
        <button type="button" className="text-button text-button--left" onClick={() => setAdding(true)}>
          Add another
        </button>
      )}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
