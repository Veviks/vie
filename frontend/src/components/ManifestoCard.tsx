import { useEffect, useState } from "react";
import { Link } from "react-router";

import { recall } from "../kept";
import { manifestoApi, type Pillar } from "../manifesto";

/** Home: today's top pillar line, with "I'm on it" and "Open manifesto". */
export function ManifestoCard() {
  const [pillar, setPillar] = useState<Pillar | null | undefined>(() => recall<Pillar[]>("pillars")?.[0]);

  useEffect(() => {
    manifestoApi
      .pillars()
      .then((list) => setPillar(list[0] ?? null))
      .catch(() => setPillar(null));
  }, []);

  if (pillar === undefined) return <section className="card card--accent card--placeholder" aria-busy="true" />;

  if (pillar === null) {
    return (
      <section className="card card--accent">
        <span className="eyebrow">Your manifesto</span>
        <p className="manifesto-line">A whole life, and you on it.</p>
        <div className="button-row">
          <Link to="/manifesto" className="button button--small button--dark">
            Write your manifesto
          </Link>
        </div>
      </section>
    );
  }

  const commit = () => {
    setPillar({ ...pillar, committed: true });
    void manifestoApi.commit(pillar.id).catch(() => setPillar({ ...pillar, committed: false }));
  };

  return (
    <section className="card card--accent">
      <div className="card__header">
        <span className="eyebrow">From your {pillar.name} pillar</span>
      </div>
      <p className="manifesto-line">{pillar.today_line}</p>
      <div className="button-row">
        <button type="button" className="button button--small button--dark" disabled={pillar.committed} onClick={commit}>
          {pillar.committed ? "You're on it" : "I'm on it"}
        </button>
        <Link to="/manifesto" className="button button--small button--veil">
          Open manifesto
        </Link>
      </div>
    </section>
  );
}
