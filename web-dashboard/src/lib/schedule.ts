import { DENVER } from './time';

export interface ScheduleItem {
  id: string;
  label: string;
  timesMt: string[];
  description: string;
  /** Days of week (0 = Sun) the routine runs, America/Denver calendar days. Falls back to the id-based table. */
  days?: number[];
  cron?: string;
  window?: string;
}

export interface CycleSlot {
  id: string;
  label: string;
  at: number; // epoch ms
}

/** Fallback days (0 = Sun) per routine id when the data omits days; America/Denver local calendar days. */
const DAYS: Record<string, number[]> = {
  weekday: [1, 2, 3, 4, 5],
  intraday: [1, 2, 3, 4, 5],
  overnight: [0, 1, 2, 3, 4, 5, 6],
  weekend: [0, 6],
};

function parseTime(t: string): { h: number; m: number } | null {
  const mt = /^(\d{1,2}):(\d{2})\s*(AM|PM)$/i.exec(t.trim());
  if (!mt) return null;
  let h = Number(mt[1]) % 12;
  if (mt[3].toUpperCase() === 'PM') h += 12;
  return { h, m: Number(mt[2]) };
}

interface WallParts {
  y: number;
  mo: number;
  d: number;
  h: number;
  mi: number;
}

function denverParts(ms: number): WallParts {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: DENVER,
    year: 'numeric',
    month: 'numeric',
    day: 'numeric',
    hour: 'numeric',
    minute: 'numeric',
    hourCycle: 'h23',
  }).formatToParts(new Date(ms));
  const g = (t: string) => Number(parts.find((p) => p.type === t)?.value ?? 0);
  return { y: g('year'), mo: g('month'), d: g('day'), h: g('hour'), mi: g('minute') };
}

/** Convert an America/Denver wall-clock time to epoch ms (DST-safe). */
export function denverWallToEpoch(y: number, mo: number, d: number, h: number, mi: number): number {
  const naive = Date.UTC(y, mo - 1, d, h, mi);
  let guess = naive + 7 * 3600_000;
  for (let i = 0; i < 2; i++) {
    const p = denverParts(guess);
    const shown = Date.UTC(p.y, p.mo - 1, p.d, p.h, p.mi);
    guess += naive - shown;
  }
  // Fall-back hour (e.g. 1:00 AM on the first Sunday of November) happens twice: cron fires on the first (DST) pass.
  const earlier = denverParts(guess - 3600_000);
  if (Date.UTC(earlier.y, earlier.mo - 1, earlier.d, earlier.h, earlier.mi) === naive) guess -= 3600_000;
  return guess;
}

/** Next scheduled desk cycles (all routines merged), soonest first. */
export function upcomingCycles(schedule: ScheduleItem[], now: number, count = 4): CycleSlot[] {
  const today = denverParts(now);
  const out: CycleSlot[] = [];
  const seen = new Set<string>();
  for (let off = 0; off <= 8; off++) {
    const cal = new Date(Date.UTC(today.y, today.mo - 1, today.d + off));
    const dow = cal.getUTCDay();
    for (const s of schedule) {
      if (!(s.days ?? DAYS[s.id] ?? [0, 1, 2, 3, 4, 5, 6]).includes(dow)) continue;
      for (const t of s.timesMt) {
        const tm = parseTime(t);
        if (!tm) continue;
        const at = denverWallToEpoch(cal.getUTCFullYear(), cal.getUTCMonth() + 1, cal.getUTCDate(), tm.h, tm.m);
        // a wall time inside the spring-forward gap (e.g. 2:00 AM) resolves to the next real hour: never list it twice
        const key = s.id + '|' + at;
        if (at > now && !seen.has(key)) {
          seen.add(key);
          out.push({ id: s.id, label: s.label, at });
        }
      }
    }
  }
  out.sort((a, b) => a.at - b.at);
  return out.slice(0, count);
}

export function fmtCountdown(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const p = (x: number) => String(x).padStart(2, '0');
  return h > 0 ? h + ':' + p(m) + ':' + p(s) : p(m) + ':' + p(s);
}

/**
 * Most recent scheduled desk cycle that should already have finished (scheduled time + 30 min grace <= now).
 * Null when the schedule is empty. Used to judge whether marks/heartbeats missed a cycle on the lean schedule.
 */
export function lastDueCycle(schedule: ScheduleItem[], now: number, graceMs = 30 * 60_000): number | null {
  const today = denverParts(now);
  let best: number | null = null;
  for (let off = 0; off >= -8; off--) {
    const cal = new Date(Date.UTC(today.y, today.mo - 1, today.d + off));
    const dow = cal.getUTCDay();
    for (const s of schedule) {
      if (!(s.days ?? DAYS[s.id] ?? [0, 1, 2, 3, 4, 5, 6]).includes(dow)) continue;
      for (const t of s.timesMt) {
        const tm = parseTime(t);
        if (!tm) continue;
        const at = denverWallToEpoch(cal.getUTCFullYear(), cal.getUTCMonth() + 1, cal.getUTCDate(), tm.h, tm.m);
        if (at + graceMs <= now && (best === null || at > best)) best = at;
      }
    }
  }
  return best;
}

/** Marks are stale when they predate the last due desk cycle (minus 15 min cron jitter). */
export function marksMissedCycle(schedule: ScheduleItem[], marksIso: string | null | undefined, now: number): boolean {
  if (!marksIso) return false;
  const m = Date.parse(marksIso);
  if (Number.isNaN(m)) return false;
  const due = lastDueCycle(schedule, now);
  if (due === null) return (now - m) / 60_000 > 75;
  return m < due - 15 * 60_000;
}
