import type { LivePrices } from '../types/live';
import { fetchWithTimeout } from './dataSource';

export const PRICE_POLL_MS = 15_000;
export const PRICE_BACKOFF_MAX_MS = 120_000;
export const MAX_SYMBOLS = 12;
/** A browser quote counts as LIVE only while it is younger than this. */
export const LIVE_MAX_AGE_MS = 30_000;

const COINBASE = 'https://api.exchange.coinbase.com/products/';
const BASE_RE = /^[A-Z0-9]{2,10}$/;

/** 'BTC-USD' | 'btc/usd' | 'BTC' -> 'BTC' (null when it does not look like a USD crypto base). */
export function baseSymbol(raw: string): string | null {
  const s = raw.trim().toUpperCase().replace(/[-/]USD$/, '');
  return BASE_RE.test(s) ? s : null;
}

/**
 * Crypto symbols to poll: everything in live-marks crypto quotes, plus open positions written like
 * 'BTC-USD' (the desk's crypto notation; bare tickers are treated as equities and skipped).
 */
export function pricedSymbols(marksCrypto: string[], positionSymbols: string[] = []): string[] {
  const out: string[] = [];
  const add = (b: string | null) => {
    if (b && !out.includes(b) && out.length < MAX_SYMBOLS) out.push(b);
  };
  positionSymbols.filter((s) => /[-/]USD$/i.test(s.trim())).forEach((s) => add(baseSymbol(s)));
  marksCrypto.forEach((s) => add(baseSymbol(s)));
  return out;
}

export function parseTicker(body: unknown, fallbackTs: number): { price: number; ts: number } | null {
  if (typeof body !== 'object' || body === null) return null;
  const o = body as Record<string, unknown>;
  const price = typeof o.price === 'string' ? parseFloat(o.price) : typeof o.price === 'number' ? o.price : NaN;
  if (!Number.isFinite(price) || price <= 0) return null;
  const t = typeof o.time === 'string' ? Date.parse(o.time) : NaN;
  return { price, ts: Number.isFinite(t) ? t : fallbackTs };
}

export interface PriceResult {
  prices: LivePrices;
  okCount: number;
  failCount: number;
}

/** Fetch every symbol in parallel; one failure does not discard the others. */
export async function fetchPrices(symbols: string[], prev: LivePrices, now: number): Promise<PriceResult> {
  const results = await Promise.allSettled(
    symbols.map(async (s) => {
      const body = await fetchWithTimeout(`${COINBASE}${s}-USD/ticker`, 'json');
      const tick = parseTicker(body, now);
      if (!tick) throw new Error(`${s}: bad ticker payload`);
      return [s, tick] as const;
    }),
  );
  const prices: LivePrices = {};
  for (const s of symbols) if (prev[s]) prices[s] = prev[s];
  let okCount = 0;
  results.forEach((r) => {
    if (r.status === 'fulfilled') {
      prices[r.value[0]] = r.value[1];
      okCount++;
    }
  });
  return { prices, okCount, failCount: results.length - okCount };
}

/** Exponential back-off: 15s, 30s, 60s, 120s (cap) after consecutive total failures. */
export function nextDelay(consecutiveFailures: number): number {
  if (consecutiveFailures <= 0) return PRICE_POLL_MS;
  return Math.min(PRICE_BACKOFF_MAX_MS, PRICE_POLL_MS * 2 ** consecutiveFailures);
}

/** Epoch ms of the newest browser-fetched quote, or null. */
export function newestQuoteTs(prices: LivePrices): number | null {
  let best: number | null = null;
  for (const p of Object.values(prices)) if (best === null || p.ts > best) best = p.ts;
  return best;
}

export function isLive(prices: LivePrices, now: number): boolean {
  const t = newestQuoteTs(prices);
  return t !== null && now - t < LIVE_MAX_AGE_MS;
}
