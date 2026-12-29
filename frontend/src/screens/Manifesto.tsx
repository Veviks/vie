import { useEffect, useState } from "react";
import { Link } from "react-router";

import { alertsApi } from "../alerts";
import { ApiError } from "../api";
import { PageLoader } from "../components/Breath";
import { Friend } from "../components/Friend";
import { PillarCard } from "../components/PillarCard";
import { RemindersCard, timeLabel } from "../components/RemindersCard";
import { manifestoApi, type Manifesto as ManifestoData, type Pillar } from "../manifesto";
import { useKept } from "../kept";
import { useAsync } from "../useAsync";

const updated = new Intl.DateTimeFormat("en-US", { month: "long", day: "numeric" });

export function Manifesto() {
  const [manifesto, setManifesto] = useKept<ManifestoData>("manifesto");
  const [text, setText] = useState(manifesto?.text ?? "");
  const [pillars, setPillars] = useKept<Pillar[]>("pillars");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const today = useAsync(() => alertsApi.remindersToday(), [], "reminders.today");

  useEffect(() => {
    manifestoApi
      .get()
      .then((m) => {
        setManifesto(m);
        setText((now) => (now === (manifesto?.text ?? "") ? m.text : now)); // never over what's being typed
        if (m.version) manifestoApi.pillars().then(setPillars).catch(() => setPillars([]));
        else setPillars([]);
      })
      .catch(() => setError("Couldn't load your manifesto."));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const words = text.split(/\s+/).filter(Boolean).length;
  const changed = manifesto !== null && text.trim() !== manifesto.text.trim();

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const saved = await manifestoApi.save(text);
      setManifesto(saved.manifesto);
      setPillars(saved.pillars);
      today.reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save. Try again.");
    } finally {
      setSaving(false);
    }
  };

  const slots = today.data ?? [];
  const sent = slots.filter((s) => s.sent).length;
  const toGo = slots.filter((s) => s.upcoming).length;
  const nextIndex = slots.findIndex((s) => s.upcoming);

  return (
    <>
      <div className="greeting">
        <span className="greeting__date">
          {manifesto?.updated_at ? `Updated ${updated.format(new Date(manifesto.updated_at))}` : "Your words, your days"}
        </span>
        <h1 className="title">My manifesto</h1>
      </div>

      {!manifesto && !error && <PageLoader />}
      <section className={"card card--roomy" + (manifesto ? "" : " is-hidden")}>
        <div className="card__header">
          <label htmlFor="manifesto-text" className="section-title">
            Write it your way
          </label>
          <span className="eyebrow">
            {words} {words === 1 ? "word" : "words"}
          </span>
        </div>
        <textarea
          id="manifesto-text"
          className="manifesto-input"
          placeholder="How do you want to live? Money, your body, your mind, the people you love. Write it the way you'd say it."
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <div className="manifesto-actions">
          <span className="eyebrow">{saving ? "Reading it and making today's pillars…" : "Vie reads this and turns it into pillars"}</span>
          <button type="button" className="button button--primary button--compact" disabled={saving || !changed || !text.trim()} onClick={() => void save()}>
            {saving ? "Saving…" : "Save"}
          </button>
        </div>
        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
      </section>

      {pillars && pillars.length > 0 && (
        <div className="pillars">
          <div className="card__header card__header--plain">
            <h2 className="section-title">Your pillars today</h2>
            <span className="eyebrow">Made from your words</span>
          </div>
          {pillars.map((p, i) => (
            <PillarCard key={p.id} pillar={p} index={i} />
          ))}
        </div>
      )}

      <Link to="/year" className="card card-link year-link">
        <span className="with-friend">
          <Friend area="work" level={4} size={58} />
          <span>
            <span className="section-title">Your year</span>
            <span className="eyebrow">What you want from it, and how far along you are</span>
          </span>
        </span>
      </Link>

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
                  <span className="eyebrow">{s.sent ? s.title : s.upcoming ? "About whatever is real for you then" : ""}</span>
                </span>
              </div>
            ))}
          </div>
        </section>
      )}
    </>
  );
}
