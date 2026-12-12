import { useCallback, useEffect, useState } from 'react';
import bundled from '../data/dashboard_data.json';
import type { DashboardData } from '../types/dashboard';

export function useDashboardData() {
  const [data, setData] = useState<DashboardData>(bundled as DashboardData);
  const [source, setSource] = useState<'live' | 'bundled'>('bundled');
  const [loading, setLoading] = useState(true);

  const reload = useCallback(async () => {
    try {
      const res = await fetch(`./data/dashboard_data.json?ts=${Date.now()}`, { cache: 'no-store' });
      if (!res.ok) throw new Error(String(res.status));
      const json = (await res.json()) as DashboardData;
      setData(json);
      setSource('live');
    } catch {
      setSource((s) => s);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const first = setTimeout(() => void reload(), 0);
    const id = setInterval(() => void reload(), 60_000);
    return () => {
      clearTimeout(first);
      clearInterval(id);
    };
  }, [reload]);

  return { data, source, loading, reload };
}
