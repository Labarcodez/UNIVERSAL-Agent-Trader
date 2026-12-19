import type { FeedOrigin } from '../types/live';

export const RAW_BASE =
  'https://raw.githubusercontent.com/Labarcodez/UNIVERSAL-Agent-Trader/main/web-dashboard/public/data/';
export const LOCAL_BASE = './data/';
export const BOOK_URL =
  'https://raw.githubusercontent.com/Labarcodez/UNIVERSAL-Agent-Trader/main/claude/paper-trade-book.csv';
/** Base URLs in priority order: fresh from GitHub first, then the copy shipped with this deploy. */
export const BASES: { url: string; origin: FeedOrigin }[] = [
  { url: RAW_BASE, origin: 'raw' },
  { url: LOCAL_BASE, origin: 'local' },
];
export const FETCH_TIMEOUT_MS = 8_000;
/** raw.githubusercontent.com serves max-age=300, so the book is not worth refetching more often. */
export const BOOK_REFRESH_MS = 5 * 60_000;

/** Coarse cache-buster: changes once a minute, so repeated loads inside a minute can share the HTTP cache. */
export function cacheBuster(now: number): number {
  return Math.floor(now / 60_000);
}

export function withBuster(url: string, now: number): string {
  return `${url}${url.includes('?') ? '&' : '?'}t=${cacheBuster(now)}`;
}

export async function fetchWithTimeout(
  url: string,
  kind: 'json' | 'text',
  timeoutMs = FETCH_TIMEOUT_MS,
): Promise<unknown> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(url, { signal: ctrl.signal });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return kind === 'json' ? await res.json() : await res.text();
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') {
      throw new Error(`timeout after ${timeoutMs / 1000}s`);
    }
    throw e;
  } finally {
    clearTimeout(timer);
  }
}

export interface Fetched<T> {
  value: T;
  source: FeedOrigin;
}

/** Try raw first, then local. Throws a combined message only when every base failed. */
export async function fetchData(file: string, now: number): Promise<Fetched<unknown>> {
  const problems: string[] = [];
  for (const base of BASES) {
    try {
      const value = await fetchWithTimeout(withBuster(base.url + file, now), 'json');
      return { value, source: base.origin };
    } catch (e) {
      problems.push(`${base.origin}: ${e instanceof Error ? e.message : String(e)}`);
    }
  }
  throw new Error(`${file}: ${problems.join('; ')}`);
}

/** The paper book lives outside public/data, so it only exists on raw. */
export async function fetchBook(now: number): Promise<string> {
  const text = await fetchWithTimeout(withBuster(BOOK_URL, now), 'text');
  if (typeof text !== 'string' || !text.includes(',')) throw new Error('paper-trade-book.csv: unexpected content');
  return text;
}

export interface Manifest {
  dataAsOfUtc: string | null;
  files: Record<string, string>;
}

export function parseManifest(x: unknown): Manifest | null {
  if (typeof x !== 'object' || x === null) return null;
  const o = x as Record<string, unknown>;
  const f = o.files;
  if (typeof f !== 'object' || f === null) return null;
  const files: Record<string, string> = {};
  for (const [k, v] of Object.entries(f)) if (typeof v === 'string') files[k] = v;
  return {
    dataAsOfUtc: typeof o.data_as_of_utc === 'string' ? o.data_as_of_utc : null,
    files,
  };
}

/**
 * Files to refetch this cycle: any wanted file whose manifest sha differs from the sha we last stored,
 * or that we hold no value for. With no manifest (null), everything is refetched.
 */
export function filesToFetch(
  wanted: string[],
  manifest: Manifest | null,
  lastShas: Record<string, string>,
  have: (file: string) => boolean,
  force = false,
): string[] {
  if (force || !manifest) return wanted;
  return wanted.filter((f) => !have(f) || manifest.files[f] === undefined || manifest.files[f] !== lastShas[f]);
}

/** Desk-data freshness bands. The desk runs on a schedule, so age is expected between runs. */
export type DeskState = 'fresh' | 'aging' | 'stale' | 'unknown';
export const FRESH_MAX_MIN = 90;
export const AGING_MAX_MIN = 6 * 60;

export function deskState(ageMin: number | null): DeskState {
  if (ageMin === null) return 'unknown';
  if (ageMin <= FRESH_MAX_MIN) return 'fresh';
  if (ageMin <= AGING_MAX_MIN) return 'aging';
  return 'stale';
}

/** Compact age such as 45s, 12m, 3h 05m, 2d 4h. */
export function fmtAge(ms: number | null): string {
  if (ms === null || !Number.isFinite(ms)) return '—';
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 90) return `${s}s`;
  const m = Math.round(s / 60);
  if (m < 90) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 48) return `${h}h ${String(m % 60).padStart(2, '0')}m`;
  return `${Math.floor(h / 24)}d ${h % 24}h`;
}
