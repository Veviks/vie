/** The Vie icon, breathing. Used as the loader everywhere. */
export function Breath({ size = 44, label = "Loading" }: { size?: number; label?: string }) {
  return (
    <span className="breath" role="status" aria-label={label} style={{ width: size, height: size, borderRadius: size * 0.23 }}>
      <svg width={size * 0.62} height={size * 0.62} viewBox="0 0 48 48" fill="none" aria-hidden="true">
        <circle className="breath__ring" cx="24" cy="24" r="15" stroke="currentColor" strokeWidth={size < 40 ? 2.6 : 1.8} />
        <circle className="breath__dot" cx="34.6" cy="13.4" r={size < 40 ? 4 : 3.4} fill="currentColor" />
      </svg>
    </span>
  );
}

/** Centered loader for a screen whose main content hasn't arrived yet. */
export function PageLoader() {
  return (
    <div className="page-loader">
      <Breath size={52} />
    </div>
  );
}
