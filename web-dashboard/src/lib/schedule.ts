import { DENVER } from './time';

export interface ScheduleItem {
  id: string;
  label: string;
  timesMt: string[];
  description: string;
}

export interface CycleSlot {
  id: string;
  label: string;
  at: number; // epoch ms
}

/** Days of week (0 = Sun) each routine runs, in America/Denver local calendar days. */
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
  return guess;
}

/** Next scheduled desk cycles (all routines merged), soonest first. */
export function upcomingCycles(schedule: ScheduleItem[], now: number, count = 4): CycleSlot[] {
  const today = denverParts(now);
  const out: CycleSlot[] = [];
  for (let off = 0; off <= 8; off++) {
    const cal = new Date(Date.UTC(today.y, today.mo - 1, today.d + off));
    const dow = cal.getUTCDay();
    for (const s of schedule) {
      if (!(DAYS[s.id] ?? [0, 1, 2, 3, 4, 5, 6]).includes(dow)) continue;
      for (const t of s.timesMt) {
        const tm = parseTime(t);
        if (!tm) continue;
        const at = denverWallToEpoch(cal.getUTCFullYear(), cal.getUTCMonth() + 1, cal.getUTCDate(), tm.h, tm.m);
        if (at > now) out.push({ id: s.id, label: s.label, at });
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
