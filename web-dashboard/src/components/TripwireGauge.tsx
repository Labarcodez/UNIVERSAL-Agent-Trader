interface GaugeProps {
  label: string;
  current: number;
  limit: number;
  unit: '%' | '$';
}

export function TripwireGauge({ label, current, limit, unit }: GaugeProps) {
  const absLimit = Math.abs(limit);
  const absCurrent = Math.abs(current);
  // A loss limit (negative) only fills on losses: +1.5% of profit must not light up the -1.0% daily-halt gauge.
  const used = limit < 0 ? Math.max(0, -current) : Math.max(0, current);
  const fill = absLimit > 0 && Number.isFinite(used) ? Math.min(100, (used / absLimit) * 100) : 0;
  const hot = fill >= 80;
  const tone = hot ? 'var(--color-amber)' : 'var(--color-cyan)';

  const display =
    unit === '%'
      ? `${current.toFixed(2)}% / ${limit.toFixed(2)}%`
      : `$${absCurrent.toFixed(0)} / $${absLimit.toFixed(0)}`;

  return (
    <div className="rounded-lg border border-slate-700/80 bg-slate-900/40 p-3">
      <div className="mb-2 flex items-center justify-between text-xs text-slate-400">
        <span>{label}</span>
        <span className="tabular-nums text-slate-200">{display}</span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-slate-800">
        <div
          className="h-full rounded-full transition-all duration-700"
          style={{ width: `${fill}%`, background: tone }}
        />
      </div>
    </div>
  );
}