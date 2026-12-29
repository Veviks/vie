const TINTS = ["love", "mind", "money", "body"] as const;

/** A round tick with a little face: waiting, then happy when it's done. */
export function TickFace({ done, tint = 0, size = 32 }: { done: boolean; tint?: number | (typeof TINTS)[number]; size?: number }) {
  const area = typeof tint === "number" ? TINTS[tint % TINTS.length] : tint;
  return (
    <svg className={"tick-face" + (done ? " tick-face--done" : "")} width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <circle cx="16" cy="16" r="14" strokeWidth="2" style={{ stroke: `var(--${area}-bar)`, fill: done ? `var(--${area}-mid)` : "var(--cards)" }} />
      {done ? (
        <g className="tick-face__line tick-face__line--done">
          <path d="M8.5 14.5q2-3 4 0M19.5 14.5q2-3 4 0" />
          <path d="M11.5 19q4.5 5 9 0" />
        </g>
      ) : (
        <g className="tick-face__line" style={{ stroke: `var(--${area}-bar)` }}>
          <path d="M11 14.5v.1M21 14.5v.1" strokeWidth="3" />
          <path d="M14 20h4" />
        </g>
      )}
    </svg>
  );
}
