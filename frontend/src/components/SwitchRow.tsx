type Props = { label: string; hint: string; checked: boolean; disabled?: boolean; onToggle: () => void };

export function SwitchRow({ label, hint, checked, disabled, onToggle }: Props) {
  return (
    <div className="switch-row switch-row--divided">
      <span className="switch-row__text">
        <span>{label}</span>
        <span className="eyebrow">{hint}</span>
      </span>
      <button type="button" role="switch" aria-checked={checked} aria-label={label} className="switch" disabled={disabled} onClick={onToggle}>
        <span className="switch__knob" />
      </button>
    </div>
  );
}
