import { formatSignedUsd } from '../lib/format';

export function PnlText({
  value,
  className = '',
}: {
  value: number;
  className?: string;
}) {
  const tone =
    value > 0
      ? 'text-[var(--color-emerald)]'
      : value < 0
        ? 'text-[var(--color-rose)]'
        : 'text-slate-300';
  return (
    <span className={`tabular-nums ${tone} ${className}`}>
      {formatSignedUsd(value)}
    </span>
  );
}