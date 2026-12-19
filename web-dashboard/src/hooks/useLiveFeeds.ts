import { useCallback, useEffect, useRef, useState } from 'react';
import {
  BOOK_REFRESH_MS,
  fetchBook,
  fetchData,
  filesToFetch,
  parseManifest,
  type Manifest,
} from '../lib/dataSource';
import { fetchPrices, nextDelay, pricedSymbols } from '../lib/livePrices';
import type {
  FeedMetaMap,
  FeedOrigin,
  LiveFeeds,
  LivePrices,
  PriceStatus,
} from '../types/live';

type FileKey = Exclude<keyof LiveFeeds, 'book'>;
const FILES: Record<FileKey, string> = {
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
  book: null,
};

/** Desk files only change when the desk pushes; the manifest is tiny, so a minute is plenty. */
export const POLL_MS = 60_000;

/**
 * Visibility-aware polling loop. Runs `task` right away, then again after its returned delay (or
 * `intervalMs`). Pauses while document.hidden and refreshes immediately when the tab becomes visible.
 */
export function usePoll(task: () => Promise<number | void>, intervalMs: number): void {
  const taskRef = useRef(task);
  useEffect(() => {
    taskRef.current = task;
  });

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let cancelled = false;
    let running = false;
    let rerun = false;

    const run = async () => {
      if (cancelled || document.hidden) return;
      if (running) {
        rerun = true;
        return;
      }
      running = true;
      let next = intervalMs;
      try {
        const r = await taskRef.current();
        if (typeof r === 'number') next = r;
      } catch {
        /* tasks report their own errors; keep polling */
      }
      running = false;
      if (cancelled || document.hidden) return;
      const delay = rerun ? 0 : next;
      rerun = false;
      timer = setTimeout(() => void run(), delay);
    };

    const onVisibility = () => {
      clearTimeout(timer);
      if (!document.hidden) void run();
    };

    timer = setTimeout(() => void run(), 0);
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      cancelled = true;
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [intervalMs]);
}

export interface LivePriceState {
  prices: LivePrices;
  status: PriceStatus;
  error: string | null;
}

/** Browser-side Coinbase ticker polling for the given base symbols (e.g. ['BTC','ETH']). */
export function useLivePrices(symbols: string[]): LivePriceState {
  const [state, setState] = useState<LivePriceState>({ prices: {}, status: 'idle', error: null });
  const pricesRef = useRef<LivePrices>({});
  const failsRef = useRef(0);
  const symKey = symbols.join(',');

  const tick = useCallback(async (): Promise<number> => {
    const list = symKey ? symKey.split(',') : [];
    if (list.length === 0) return nextDelay(0);
    const r = await fetchPrices(list, pricesRef.current, Date.now());
    pricesRef.current = r.prices;
    if (r.okCount === 0) {
      failsRef.current += 1;
      setState({ prices: r.prices, status: 'backoff', error: 'Coinbase quotes unavailable' });
    } else {
      failsRef.current = 0;
      setState({
        prices: r.prices,
        status: 'ok',
        error: r.failCount > 0 ? `${r.failCount} of ${list.length} quotes failed` : null,
      });
    }
    return nextDelay(failsRef.current);
  }, [symKey]);

  usePoll(tick, 15_000);
  return state;
}

/**
 * @param positionSymbols optional open-position symbols (e.g. data.positions.map(p => p.symbol)); those
 *   written like 'BTC-USD' are added to the live crypto quote list.
 */
export function useLiveFeeds(positionSymbols: string[] = []) {
  const [feeds, setFeeds] = useState<LiveFeeds>(EMPTY);
  const [meta, setMeta] = useState<FeedMetaMap>({});
  const [errors, setErrors] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [fetchedAt, setFetchedAt] = useState<number | null>(null);
  const [manifestAsOf, setManifestAsOf] = useState<string | null>(null);

  const feedsRef = useRef<LiveFeeds>(EMPTY);
  const metaRef = useRef<FeedMetaMap>({});
  const shasRef = useRef<Record<string, string>>({});
  const bookAtRef = useRef(0);
  const forceRef = useRef(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    const now = Date.now();
    const force = forceRef.current;
    forceRef.current = false;
    const errs: string[] = [];

    let manifest: Manifest | null = null;
    try {
      const m = await fetchData('manifest.json', now);
      manifest = parseManifest(m.value);
      if (!manifest) errs.push('manifest.json: unexpected shape');
    } catch (e) {
      errs.push(e instanceof Error ? e.message : String(e));
    }

    const keys = Object.keys(FILES) as FileKey[];
    const held = new Set(keys.filter((k) => feedsRef.current[k] !== null).map((k) => FILES[k]));
    const files = filesToFetch(
      keys.map((k) => FILES[k]),
      manifest,
      shasRef.current,
      (f) => held.has(f),
      force,
    );
    const keysToFetch = keys.filter((k) => files.includes(FILES[k]));

    const results = await Promise.allSettled(keysToFetch.map((k) => fetchData(FILES[k], now)));
    const next: LiveFeeds = { ...feedsRef.current };
    const nextMeta: FeedMetaMap = { ...metaRef.current };
    results.forEach((r, i) => {
      const key = keysToFetch[i];
      if (r.status === 'fulfilled') {
        (next as unknown as Record<string, unknown>)[key] = r.value.value;
        nextMeta[key] = { source: r.value.source as FeedOrigin, fetchedAt: Date.now() };
        // remember the sha only for a copy that really came from GitHub; a local fallback must be retried next cycle
        if (r.value.source === 'raw' && manifest?.files[FILES[key]]) shasRef.current[FILES[key]] = manifest.files[FILES[key]];
      } else {
        errs.push(String(r.reason instanceof Error ? r.reason.message : r.reason));
      }
    });

    if (force || now - bookAtRef.current >= BOOK_REFRESH_MS) {
      try {
        next.book = await fetchBook(now);
        nextMeta.book = { source: 'raw', fetchedAt: Date.now() };
        bookAtRef.current = now;
      } catch (e) {
        errs.push(e instanceof Error ? e.message : String(e));
        bookAtRef.current = now - BOOK_REFRESH_MS + 30_000; // retry in 30 s, keep the previous book
      }
    }

    feedsRef.current = next;
    metaRef.current = nextMeta;
    setFeeds(next);
    setMeta(nextMeta);
    setErrors(errs);
    if (manifest) setManifestAsOf(manifest.dataAsOfUtc);
    setFetchedAt(Date.now());
    setLoading(false);
  }, []);

  usePoll(async () => {
    await refresh();
  }, POLL_MS);

  const manualRefresh = useCallback(async () => {
    forceRef.current = true;
    await refresh();
  }, [refresh]);

  const marksCrypto = (feeds.marks?.reference_quotes?.crypto ?? []).map((q) => q.symbol);
  const symbols = pricedSymbols(marksCrypto, positionSymbols);
  const live = useLivePrices(symbols);

  return {
    feeds,
    errors,
    loading,
    fetchedAt,
    refresh: manualRefresh,
    meta,
    manifestAsOf,
    livePrices: live.prices,
    priceStatus: live.status,
    priceError: live.error,
  };
}

export function useNow(intervalMs = 15_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(id);
  }, [intervalMs]);
  return now;
}
