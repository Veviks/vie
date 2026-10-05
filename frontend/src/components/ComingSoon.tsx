type Props = { title: string; milestone: number; children: string };

export function ComingSoon({ title, milestone, children }: Props) {
  return (
    <>
      <h1 className="title">{title}</h1>
      <section className="card">
        <span className="eyebrow">Coming in milestone {milestone}</span>
        <p className="body-text">{children}</p>
      </section>
    </>
  );
}
