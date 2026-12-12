export const DENVER = 'America/Denver';
const NY = 'America/New_York';

export function fmtMt(iso: string | undefined | null, withDate = true): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat('en-US', {
    timeZone: DENVER,
    ...(withDate ? { month: 'short', day: 'numeric' } : {}),
    hour: 'numeric',
    minute: '2-digit',
    timeZoneName: 'short',
  }).format(d);
}

export function relative(iso: string | undefined | null, now: number): string {
  if (!iso) return '—';
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return '—';
  const diff = Math.round((now - t) / 1000);
  const abs = Math.abs(diff);
  const unit =
    abs < 90
      ? `${abs}s`
      : abs < 5400
        ? `${Math.round(abs / 60)}m`
        : abs < 172800
          ? `${Math.round(abs / 3600)}h`
          : `${Math.round(abs / 86400)}d`;
  return diff >= 0 ? `${unit} ago` : `in ${unit}`;
}

export function ageMinutes(iso: string | undefined | null, now: number): number | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  return Number.isNaN(t) ? null : (now - t) / 60000;
}

export type EquitySession =
  | 'Pre-Market'
  | 'Regular Session'
  | 'After-Hours'
  | 'Overnight (24h)'
  | 'Closed';

interface NyParts {
  dow: number;
  minutes: number;
}

function nyParts(ms: number): NyParts {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: NY,
    weekday: 'short',
    hour: 'numeric',
    minute: 'numeric',
    hourCycle: 'h23',
  }).formatToParts(new Date(ms));
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? '';
  const dowMap: Record<string, number> = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };
  return {
    dow: dowMap[get('weekday')] ?? 0,
    minutes: Number(get('hour')) * 60 + Number(get('minute')),
  };
}

/** US equities/ETFs trade 23/5: Sun 8:00 PM ET -> Fri 8:00 PM ET (holiday calendar not modeled). */
export function equitySession(ms: number): EquitySession {
  const { dow, minutes: m } = nyParts(ms);
  if (dow === 6) return 'Closed';
  if (dow === 5 && m >= 20 * 60) return 'Closed';
  if (dow === 0 && m < 20 * 60) return 'Closed';
  if (m >= 4 * 60 && m < 9 * 60 + 30) return 'Pre-Market';
  if (m >= 9 * 60 + 30 && m < 16 * 60) return 'Regular Session';
  if (m >= 16 * 60 && m < 20 * 60) return 'After-Hours';
  return 'Overnight (24h)';
}

export function nextEquityOpen(ms: number): number {
  let t = ms;
  for (let i = 0; i < 4 * 24 * 60; i++) {
    t += 60_000;
    if (equitySession(t) !== 'Closed') return t;
  }
  return t;
}
