type Props = { size?: number };

/** The circle and dot. The stroke gets bolder as the icon gets smaller. */
export function VieIcon({ size = 120 }: Props) {
  const stroke = size >= 160 ? 1.2 : size >= 100 ? 1.4 : size >= 50 ? 2 : size >= 30 ? 2.6 : 3.2;
  const dot = size >= 160 ? 3 : size >= 100 ? 3.2 : size >= 50 ? 3.6 : size >= 30 ? 4 : 4.4;
  return (
    <div className="vie-icon" style={{ width: size, height: size, borderRadius: size * 0.225 }}>
      <svg width={size * 0.64} height={size * 0.64} viewBox="0 0 48 48" fill="none" aria-hidden="true">
        <circle cx="24" cy="24" r="15" stroke="currentColor" strokeWidth={stroke} />
        <circle cx="34.6" cy="13.4" r={dot} fill="currentColor" />
      </svg>
    </div>
  );
}
