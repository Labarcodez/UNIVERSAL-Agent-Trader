interface GaugeProps {
  label: string;
  current: number;
  limit: number;
  unit: '%' | '$';
}

export function TripwireGauge({ label, current, limit, unit }: GaugeProps) {
  const absLimit = Math.abs(limit);
  const absCurrent = Math.abs(current);
  const fill = absLimit > 0 ? Math.min(100, (absCurrent / absLimit) * 100) : 0;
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