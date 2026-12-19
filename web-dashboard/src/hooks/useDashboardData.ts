import { useCallback, useRef, useState } from 'react';
import bundled from '../data/dashboard_data.json';
import { fetchData } from '../lib/dataSource';
import type { DashboardData } from '../types/dashboard';
import type { FeedOrigin } from '../types/live';
import { POLL_MS, usePoll } from './useLiveFeeds';

function looksLikeDashboard(x: unknown): x is DashboardData {
  if (typeof x !== 'object' || x === null) return false;
  const o = x as Record<string, unknown>;
  const meta = o.meta as Record<string, unknown> | null;
  return (
    typeof meta === 'object' &&
    meta !== null &&
    typeof meta.snapshotUtc === 'string' &&
    Number.isFinite(Date.parse(meta.snapshotUtc)) &&
    typeof meta.startingEquity === 'number' &&
    typeof o.kpis === 'object' &&
    o.kpis !== null &&
    Array.isArray(o.positions) &&
    Array.isArray(o.trades) &&
    Array.isArray(o.bots) &&
    typeof o.schedule === 'object' &&
    o.schedule !== null &&
    typeof o.equity === 'object' &&
    o.equity !== null
  );
}

export function useDashboardData() {
  const [data, setData] = useState<DashboardData>(bundled as DashboardData);
  const [source, setSource] = useState<'live' | 'bundled'>('bundled');
  /** Where the current data came from; null while still on the bundled copy. */
  const [origin, setOrigin] = useState<FeedOrigin | null>(null);
  const [fetchedAt, setFetchedAt] = useState<number | null>(null);
  /** Last fetch error (cleared by the next success). The bundled copy keeps rendering meanwhile. */
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const inflight = useRef(false);

  const reload = useCallback(async () => {
    if (inflight.current) return;
    inflight.current = true;
    try {
      const r = await fetchData('dashboard_data.json', Date.now());
      if (!looksLikeDashboard(r.value)) throw new Error('dashboard_data.json: unexpected shape');
      setData(r.value);
      setSource('live');
      setOrigin(r.source);
      setFetchedAt(Date.now());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      inflight.current = false;
      setLoading(false);
    }
  }, []);

  usePoll(reload, POLL_MS);

  return { data, source, loading, reload, error, origin, fetchedAt };
}
