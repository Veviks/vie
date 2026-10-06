import type { Pillar } from "../manifesto";

const looks = ["pillar--accent", "pillar--card", "pillar--soft", "pillar--card"];

export function PillarCard({ pillar, index }: { pillar: Pillar; index: number }) {
  return (
    <section className={`pillar ${looks[index % looks.length]}`}>
      <span className="pillar__name">{pillar.name}</span>
      <p className="manifesto-line manifesto-line--list">{pillar.today_line}</p>
      {pillar.source_quote && <span className="pillar__caption">From: {pillar.source_quote}</span>}
      {!pillar.source_quote && pillar.reason && <span className="pillar__caption">Because: {pillar.reason}</span>}
    </section>
  );
}
