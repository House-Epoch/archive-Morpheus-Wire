export type StatusTone = 'amber' | 'cyan' | 'mint' | 'red' | 'muted';

/** Layer 3 Primitive: Explicit status pill carrying text label + semantic state attribute. */
export function StatusBadge({ tone, label }: { tone: StatusTone; label: string }) {
  return (
    <span className={`st-badge is-${tone}`} data-state={tone}>
      {label}
    </span>
  );
}

/** Layer 3 Primitive: Determinate or indeterminate progress bar. */
export function ProgressMeter({
  label,
  value,
  max = 100,
}: {
  label: string;
  value?: number | null;
  max?: number;
}) {
  const determinate = typeof value === 'number' && Number.isFinite(value);
  const pct = determinate ? Math.max(0, Math.min(100, Math.round((value / max) * 100))) : 0;
  return (
    <div
      className="ed-progress"
      role="progressbar"
      aria-label={label}
      aria-valuemin={determinate ? 0 : undefined}
      aria-valuemax={determinate ? max : undefined}
      aria-valuenow={determinate ? value : undefined}
    >
      <div className="ed-bar">
        <span style={{ width: `${pct}%` }} />
      </div>
      <span className="ed-progress-text">{label}</span>
    </div>
  );
}
