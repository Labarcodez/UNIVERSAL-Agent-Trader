const usd = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export function formatUsd(value: number): string {
  return usd.format(value);
}

export function formatSignedUsd(value: number): string {
  const abs = usd.format(Math.abs(value));
  if (value > 0) return `+${abs}`;
  if (value < 0) return `-${abs.replace('-', '')}`;
  return usd.format(0);
}

export function formatPct(value: number, digits = 2): string {
  const sign = value > 0 ? '+' : value < 0 ? '' : '';
  return `${sign}${value.toFixed(digits)}%`;
}

export function formatUtcShort(iso: string): string {
  try {
    return new Date(iso).toISOString().replace('T', ' ').slice(0, 16) + 'Z';
  } catch {
    return iso;
  }
}

export function pnlTone(value: number): 'profit' | 'loss' | 'flat' {
  if (value > 0) return 'profit';
  if (value < 0) return 'loss';
  return 'flat';
}