import { useCallback, useEffect, useState } from 'react';
import type { LiveFeeds } from '../types/live';

const FILES: Record<keyof LiveFeeds, string> = {
  marks: 'live-marks.json',
  signals: 'signals_queue.json',
  proposals: 'proposals_queue.json',
  guard: 'guard_checks.json',
  risk: 'risk_rulings.json',
  heartbeat: 'desk_heartbeat.json',
  leaderboard: 'bot_leaderboard.json',
  ops: 'ops_dashboard_data.json',
  execution: 'execution_log.json',
};

const EMPTY: LiveFeeds = {
  marks: null,
  signals: null,
  proposals: null,
  guard: null,
  risk: null,
  heartbeat: null,
  leaderboard: null,
  ops: null,
  execution: null,
};

export const POLL_MS = 60_000;

async function getJson(file: string): Promise<unknown> {
  const res = await fetch(`./data/${file}?ts=${Date.now()}`, { cache: 'no-store' });
  if (!res.ok) throw new Error(`${file}: HTTP ${res.status}`);
  return res.json();
}

export function useLiveFeeds() {
  const [feeds, setFeeds] = useState<LiveFeeds>(EMPTY);
  const [errors, setErrors] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [fetchedAt, setFetchedAt] = useState<number | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    const keys = Object.keys(FILES) as (keyof LiveFeeds)[];
    const results = await Promise.allSettled(keys.map((k) => getJson(FILES[k])));
    const next: LiveFeeds = { ...EMPTY };
    const errs: string[] = [];
    results.forEach((r, i) => {
      const key = keys[i];
      if (r.status === 'fulfilled') {
        (next as unknown as Record<string, unknown>)[key] = r.value;
      } else {
        errs.push(String(r.reason instanceof Error ? r.reason.message : r.reason));
      }
    });
    setFeeds(next);
    setErrors(errs);
    setFetchedAt(Date.now());
    setLoading(false);
  }, []);

  useEffect(() => {
    const first = setTimeout(() => void refresh(), 0);
    const id = setInterval(() => void refresh(), POLL_MS);
    return () => {
      clearTimeout(first);
      clearInterval(id);
    };
  }, [refresh]);

  return { feeds, errors, loading, fetchedAt, refresh };
}

export function useNow(intervalMs = 15_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(id);
  }, [intervalMs]);
  return now;
}
