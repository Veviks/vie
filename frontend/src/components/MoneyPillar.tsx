import { useEffect, useState } from "react";

import { manifestoApi, type Pillar } from "../manifesto";

/** The Money pillar nudge on the Money screen, when there is one today. */
export function MoneyPillar() {
  const [pillar, setPillar] = useState<Pillar | null>(null);

  useEffect(() => {
    manifestoApi
      .pillars()
      .then((list) => setPillar(list.find((p) => p.name.toLowerCase() === "money") ?? null))
      .catch(() => undefined);
  }, []);

  if (!pillar) return null;
  return (
    <section className="card card--accent">
      <span className="eyebrow">From your Money pillar</span>
      <p className="manifesto-line manifesto-line--md">{pillar.today_line}</p>
      {(pillar.reason || pillar.source_quote) && (
        <span className="pillar__caption">{pillar.reason ? `Because: ${pillar.reason}` : `From: ${pillar.source_quote}`}</span>
      )}
    </section>
  );
}
