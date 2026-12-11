import { useEffect, useState } from 'react';
import bundled from '../data/dashboard_data.json';
import type { DashboardData } from '../types/dashboard';

export function useDashboardData() {
  const [data, setData] = useState<DashboardData>(bundled as DashboardData);
  const [source, setSource] = useState<'live' | 'bundled'>('bundled');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const res = await fetch(`./data/dashboard_data.json?ts=${Date.now()}`);
        if (!res.ok) throw new Error(String(res.status));
        const json = (await res.json()) as DashboardData;
        if (!cancelled) {
          setData(json);
          setSource('live');
        }
      } catch {
        if (!cancelled) setSource('bundled');
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  return { data, source, loading };
}