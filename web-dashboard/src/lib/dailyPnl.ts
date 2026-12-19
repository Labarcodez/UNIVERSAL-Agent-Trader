/**
 * Pure (React-free) logic for the Profit Calendar.
 *
 * Semantics:
 *  - Daily REALIZED P&L = sum of pnl_usd over status=closed rows, grouped by the calendar date of
 *    closed_utc in the America/Denver time zone (Intl-based, DST-correct, no manual offsets).
 *  - pnl_usd is treated as net of costs, exactly as recorded in the book.
 *  - Open positions are UNREALIZED and are never merged into a day's realized figure.
 *  - Nothing is ever fabricated: an empty book yields $0.00 days and zero trades.
 */
import { parseCsvText } from './csv.ts';
import type { DashboardData } from '../types/dashboard.ts';
import type { LivePrices } from '../types/live.ts';

export const MT_ZONE = 'America/Denver';
export const CENT = 0.01;
/** Live prices older than this are ignored and the book's own pnl_usd is used instead. */
export const LIVE_PRICE_MAX_AGE_MS = 15 * 60 * 1000;

export const REQUIRED_COLUMNS = ['id', 'symbol', 'side', 'status', 'closed_utc', 'pnl_usd'] as const;

export interface BookTrade {
  id: string;
  batch: string;
  assetClass: string;
  symbol: string;
  side: string;
  status: 'open' | 'closed';
  openedUtc: string;
  closedUtc: string;
  /** epoch ms of closedUtc, null when missing or unparseable */
  closedMs: number | null;
  entry: number;
  exit: number;
  qty: number;
  pnlUsd: number;
  r: number | null;
  reason: string;
  pnlPct: number | null;
  cumPnlUsd: number | null;
  seq: number | null;
  /** physical line of the source file (1-based), 0 when the row did not come from CSV text */
  line: number;
}

export interface MalformedRow {
  line: number;
  reason: string;
}

export interface ParsedBook {
  trades: BookTrade[];
  malformed: number;
  malformedDetails: MalformedRow[];
  missingColumns: string[];
  totalRecords: number;
  unterminatedQuote: boolean;
}

export function round2(n: number): number {
  // symmetric half-away-from-zero rounding with a tiny epsilon so 1.005-style binary noise rounds as a human expects
  return (Math.sign(n) * Math.round(Math.abs(n) * 100 + 1e-7)) / 100 || 0;
}

function toNum(s: string | undefined): number {
  if (s === undefined) return NaN;
  const t = s.trim();
  if (t === '') return NaN;
  return Number(t);
}

function optNum(s: string | undefined): number | null {
  const n = toNum(s);
  return Number.isFinite(n) ? n : null;
}

/** ISO-8601 timestamp to epoch ms. A timestamp with no zone designator is read as UTC. Date-only strings are rejected. */
export function parseUtcMs(s: string | undefined | null): number | null {
  if (!s) return null;
  const t = s.trim();
  if (!/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(t)) return null;
  const iso = t.replace(' ', 'T');
  const hasZone = /(Z|[+-]\d{2}:?\d{2})$/i.test(iso);
  const ms = Date.parse(hasZone ? iso : `${iso}Z`);
  return Number.isFinite(ms) ? ms : null;
}

const MAX_DETAILS = 25;

export function parseBook(text: string | null | undefined): ParsedBook {
  const out: ParsedBook = {
    trades: [],
    malformed: 0,
    malformedDetails: [],
    missingColumns: [],
    totalRecords: 0,
    unterminatedQuote: false,
  };
  if (text == null || text.trim() === '') {
    out.missingColumns = [...REQUIRED_COLUMNS];
    return out;
  }
  const table = parseCsvText(text);
  out.unterminatedQuote = table.unterminatedQuote;
  const idx: Record<string, number> = {};
  table.header.forEach((h, i) => {
    idx[h.toLowerCase()] = i;
  });
  out.missingColumns = REQUIRED_COLUMNS.filter((c) => idx[c] === undefined);
  out.totalRecords = table.records.length;
  if (out.missingColumns.length > 0) return out;

  const bad = (line: number, reason: string) => {
    out.malformed += 1;
    if (out.malformedDetails.length < MAX_DETAILS) out.malformedDetails.push({ line, reason });
  };
  const cell = (rec: string[], name: string) => (idx[name] === undefined ? '' : (rec[idx[name]] ?? '').trim());
  const seenIds = new Set<string>();

  table.records.forEach((rec, i) => {
    const line = table.lineNumbers[i] ?? 0;
    if (rec.length !== table.header.length) {
      bad(line, `expected ${table.header.length} columns, found ${rec.length}`);
      return;
    }
    const status = cell(rec, 'status').toLowerCase();
    if (status !== 'open' && status !== 'closed') {
      bad(line, `unknown status "${cell(rec, 'status')}"`);
      return;
    }
    const sideRaw = cell(rec, 'side').toLowerCase();
    if (sideRaw !== 'long' && sideRaw !== 'short') {
      bad(line, `unknown side "${cell(rec, 'side')}" (expected long or short)`);
      return;
    }
    const idRaw = cell(rec, 'id');
    if (idRaw !== '') {
      if (seenIds.has(idRaw)) {
        bad(line, `duplicate id "${idRaw}"`);
        return;
      }
      seenIds.add(idRaw);
    }
    // an open row may carry no pnl yet; a closed row must
    const pnl = status === 'open' && cell(rec, 'pnl_usd') === '' ? 0 : toNum(rec[idx['pnl_usd']]);
    if (!Number.isFinite(pnl)) {
      bad(line, 'pnl_usd is not a number');
      return;
    }
    const closedUtc = cell(rec, 'closed_utc');
    out.trades.push({
      id: cell(rec, 'id'),
      batch: cell(rec, 'batch'),
      assetClass: cell(rec, 'asset_class').toLowerCase(),
      symbol: cell(rec, 'symbol'),
      side: cell(rec, 'side').toLowerCase(),
      status,
      openedUtc: cell(rec, 'opened_utc'),
      closedUtc,
      closedMs: parseUtcMs(closedUtc),
      entry: toNum(rec[idx['entry']]),
      exit: toNum(rec[idx['mark_or_exit']]),
      qty: toNum(rec[idx['qty']]),
      pnlUsd: pnl,
      r: optNum(rec[idx['r']]),
      reason: cell(rec, 'reason'),
      pnlPct: optNum(rec[idx['pnl_pct']]),
      cumPnlUsd: optNum(rec[idx['cum_pnl_usd']]),
      seq: optNum(rec[idx['seq']]),
      line,
    });
  });
  return out;
}

/* ------------------------------------------------------------------ dates */

const dayFmtCache = new Map<string, Intl.DateTimeFormat>();

/** Calendar date YYYY-MM-DD of an instant in the given IANA zone (DST handled by Intl). */
export function dayKey(ms: number, timeZone: string = MT_ZONE): string {
  let f = dayFmtCache.get(timeZone);
  if (!f) {
    f = new Intl.DateTimeFormat('en-US', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    });
    dayFmtCache.set(timeZone, f);
  }
  let y = '';
  let m = '';
  let d = '';
  for (const p of f.formatToParts(new Date(ms))) {
    if (p.type === 'year') y = p.value;
    else if (p.type === 'month') m = p.value;
    else if (p.type === 'day') d = p.value;
  }
  return `${y.padStart(4, '0')}-${m}-${d}`;
}

function parseDay(key: string): { y: number; m: number; d: number } {
  const [y, m, d] = key.split('-').map(Number);
  return { y, m, d };
}

/** Civil-date arithmetic (UTC based, so unaffected by DST). */
export function addDays(key: string, n: number): string {
  const { y, m, d } = parseDay(key);
  return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
}

/** 0 = Monday ... 6 = Sunday */
export function weekdayMon0(key: string): number {
  const { y, m, d } = parseDay(key);
  return (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7;
}

export function monthKey(key: string): string {
  return key.slice(0, 7);
}

export function daysInMonth(year: number, month1: number): number {
  return new Date(Date.UTC(year, month1, 0)).getUTCDate();
}

export function addMonths(year: number, month1: number, n: number): { year: number; month: number } {
  const idx = year * 12 + (month1 - 1) + n;
  return { year: Math.floor(idx / 12), month: (idx % 12) + 1 };
}

/* ------------------------------------------------------------------ model */

export interface DayAgg {
  date: string;
  pnl: number;
  count: number;
  wins: number;
  losses: number;
  flat: number;
  trades: BookTrade[];
}

export interface SeriesPoint {
  date: string;
  pnl: number;
  count: number;
  cum: number;
  equity: number;
}

export interface OpenPosition {
  trade: BookTrade;
  unrealized: number;
  source: 'live' | 'book';
  livePrice: number | null;
  priceTs: number | null;
}

export interface Reconciliation {
  ok: boolean;
  sumDaily: number;
  sumClosed: number;
  /** last cum_pnl_usd in the book (or the bundled snapshot's realized P&L), null when unavailable */
  expected: number | null;
  expectedLabel: string;
  undatedClosed: number;
  issues: string[];
}

export interface DailyModel {
  timeZone: string;
  startDay: string;
  endDay: string;
  today: string;
  startingEquity: number;
  days: Map<string, DayAgg>;
  series: SeriesPoint[];
  closedCount: number;
  realized: number;
  open: OpenPosition[];
  unrealized: number;
  equity: number;
  bestDay: DayAgg | null;
  worstDay: DayAgg | null;
  winningDays: number;
  losingDays: number;
  flatDays: number;
  /** days that had at least one closed trade */
  tradingDays: number;
  /** calendar days from startDay through endDay */
  elapsedDays: number;
  avgPerTradingDay: number | null;
  avgPerElapsedDay: number | null;
  maxDrawdownUsd: number;
  maxDrawdownPct: number;
  reconciliation: Reconciliation;
}

export interface BuildOptions {
  now: number;
  timeZone?: string;
  startingEquity?: number;
  /** reset instant; days before its Denver date are shown as 'before reset' */
  resetUtc?: string | null;
  livePrices?: LivePrices | null;
  /** for the bundled-snapshot fallback, where cum_pnl_usd is unavailable */
  expectedRealized?: number | null;
  expectedLabel?: string;
  maxLiveAgeMs?: number;
}

/** 'BTC-USD' | 'btc/usd' | 'BTCUSD' -> 'BTC' */
export function baseSymbol(symbol: string): string {
  const s = symbol.trim().toUpperCase();
  const m = s.match(/^([A-Z0-9]+?)[-/_ ]?(USDT|USDC|USD)$/);
  return m ? m[1] : s;
}

export function isCryptoTrade(t: Pick<BookTrade, 'assetClass' | 'symbol'>): boolean {
  if (t.assetClass) return t.assetClass === 'crypto';
  return /[-/](USD|USDT|USDC)$/i.test(t.symbol);
}

export function openUnrealized(
  t: BookTrade,
  livePrices: LivePrices | null | undefined,
  now: number,
  maxAge: number = LIVE_PRICE_MAX_AGE_MS,
): OpenPosition {
  const fallback: OpenPosition = { trade: t, unrealized: t.pnlUsd, source: 'book', livePrice: null, priceTs: null };
  if (!livePrices || !isCryptoTrade(t)) return fallback;
  const q = livePrices[baseSymbol(t.symbol)];
  if (!q || !Number.isFinite(q.price) || q.price <= 0 || !Number.isFinite(q.ts)) return fallback;
  if (now - q.ts > maxAge) return fallback;
  if (!Number.isFinite(t.entry) || !Number.isFinite(t.qty) || t.entry <= 0 || t.qty <= 0) return fallback;
  const sign = t.side === 'short' ? -1 : 1;
  return {
    trade: t,
    unrealized: round2((q.price - t.entry) * t.qty * sign),
    source: 'live',
    livePrice: q.price,
    priceTs: q.ts,
  };
}

export function buildDailyModel(trades: BookTrade[], opts: BuildOptions): DailyModel {
  const tz = opts.timeZone ?? MT_ZONE;
  const startingEquity = opts.startingEquity ?? 10_000;
  const today = dayKey(opts.now, tz);

  const closed = trades.filter((t) => t.status === 'closed');
  const openRows = trades.filter((t) => t.status === 'open');

  const days = new Map<string, DayAgg>();
  let undated = 0;
  let sumClosedRaw = 0;
  let sumDailyRaw = 0;
  const resetMs = opts.resetUtc ? parseUtcMs(opts.resetUtc) : null;
  let preReset = 0;
  for (const t of closed) {
    // history from before the current reset belongs to an earlier book and is not part of this calendar
    if (resetMs !== null && t.closedMs !== null && t.closedMs < resetMs) {
      preReset += 1;
      continue;
    }
    sumClosedRaw += t.pnlUsd;
    // a close date more than a day ahead of the clock is a data error; it must not stretch the calendar
    if (t.closedMs === null || t.closedMs > opts.now + 86_400_000) {
      undated += 1;
      continue;
    }
    const k = dayKey(t.closedMs, tz);
    let agg = days.get(k);
    if (!agg) {
      agg = { date: k, pnl: 0, count: 0, wins: 0, losses: 0, flat: 0, trades: [] };
      days.set(k, agg);
    }
    agg.pnl += t.pnlUsd;
    agg.count += 1;
    if (round2(t.pnlUsd) > 0) agg.wins += 1;
    else if (round2(t.pnlUsd) < 0) agg.losses += 1;
    else agg.flat += 1;
    agg.trades.push(t);
    sumDailyRaw += t.pnlUsd;
  }
  for (const agg of days.values()) {
    agg.pnl = round2(agg.pnl);
    agg.trades.sort((a, b) => (a.closedMs ?? 0) - (b.closedMs ?? 0) || (a.seq ?? 0) - (b.seq ?? 0));
  }

  const keys = [...days.keys()].sort();
  const resetDay = opts.resetUtc ? (parseUtcMs(opts.resetUtc) !== null ? dayKey(parseUtcMs(opts.resetUtc) as number, tz) : null) : null;
  let startDay = resetDay ?? keys[0] ?? today;
  if (keys[0] && keys[0] < startDay) startDay = keys[0];
  let endDay = today;
  if (keys.length && keys[keys.length - 1] > endDay) endDay = keys[keys.length - 1];
  if (endDay < startDay) endDay = startDay;

  // continuous day-by-day series (zero days included) -> cumulative, equity, drawdown on daily closes
  const series: SeriesPoint[] = [];
  let cum = 0;
  let peak = startingEquity;
  let maxDdUsd = 0;
  let maxDdPct = 0;
  let elapsed = 0;
  for (let d = startDay; d <= endDay; d = addDays(d, 1)) {
    const a = days.get(d);
    const pnl = a ? a.pnl : 0;
    cum = round2(cum + pnl);
    const equity = round2(startingEquity + cum);
    if (equity > peak) peak = equity;
    const dd = round2(equity - peak);
    if (dd < maxDdUsd) {
      maxDdUsd = dd;
      maxDdPct = peak > 0 ? (dd / peak) * 100 : 0;
    }
    series.push({ date: d, pnl, count: a ? a.count : 0, cum, equity });
    elapsed += 1;
  }

  const aggs = [...days.values()];
  let best: DayAgg | null = null;
  let worst: DayAgg | null = null;
  let winD = 0;
  let loseD = 0;
  let flatD = 0;
  for (const a of aggs) {
    if (!best || a.pnl > best.pnl) best = a;
    if (!worst || a.pnl < worst.pnl) worst = a;
    if (a.pnl > 0) winD += 1;
    else if (a.pnl < 0) loseD += 1;
    else flatD += 1;
  }

  const realized = round2(sumDailyRaw);
  const open = openRows.map((t) => openUnrealized(t, opts.livePrices, opts.now, opts.maxLiveAgeMs));
  const unrealized = round2(open.reduce((s, p) => s + p.unrealized, 0));

  // reconciliation: daily sum == closed sum == last cum_pnl_usd (or snapshot realized), within one cent
  let expected: number | null = null;
  let expectedLabel = 'last cum_pnl_usd';
  if (opts.expectedRealized !== undefined && opts.expectedRealized !== null) {
    expected = opts.expectedRealized;
    expectedLabel = opts.expectedLabel ?? 'snapshot realized P&L';
  } else {
    const withCum = closed.filter((t) => t.cumPnlUsd !== null);
    if (withCum.length) {
      // highest seq wins; ties/absent seq fall back to file order (later row wins)
      let last = withCum[0];
      for (const t of withCum) {
        if ((t.seq ?? -Infinity) >= (last.seq ?? -Infinity)) last = t;
      }
      expected = last.cumPnlUsd;
    }
  }
  const issues: string[] = [];
  const tol = CENT + 1e-9;
  if (preReset > 0) issues.push(`${preReset} closed row(s) closed before the reset were left out`);
  if (undated > 0) issues.push(`${undated} closed row(s) have no valid closed_utc (or one more than a day in the future) and cannot be placed on a day`);
  if (Math.abs(sumDailyRaw - sumClosedRaw) > tol) {
    issues.push(`daily total ${fmt2(sumDailyRaw)} differs from closed-row total ${fmt2(sumClosedRaw)}`);
  }
  if (expected !== null && Math.abs(sumDailyRaw - expected) > tol) {
    issues.push(`daily total ${fmt2(sumDailyRaw)} differs from ${expectedLabel} ${fmt2(expected)}`);
  }
  const reconciliation: Reconciliation = {
    ok: issues.length === 0,
    sumDaily: round2(sumDailyRaw),
    sumClosed: round2(sumClosedRaw),
    expected: expected === null ? null : round2(expected),
    expectedLabel,
    undatedClosed: undated,
    issues,
  };

  return {
    timeZone: tz,
    startDay,
    endDay,
    today,
    startingEquity,
    days,
    series,
    closedCount: closed.length,
    realized,
    open,
    unrealized,
    equity: round2(startingEquity + realized + unrealized),
    bestDay: best,
    worstDay: worst,
    winningDays: winD,
    losingDays: loseD,
    flatDays: flatD,
    tradingDays: aggs.length,
    elapsedDays: elapsed,
    avgPerTradingDay: aggs.length ? round2(realized / aggs.length) : null,
    avgPerElapsedDay: elapsed ? round2(realized / elapsed) : null,
    maxDrawdownUsd: maxDdUsd,
    maxDrawdownPct: round2(maxDdPct),
    reconciliation,
  };
}

function fmt2(n: number): string {
  return (n < 0 ? '-$' : '$') + Math.abs(n).toFixed(2);
}

/* ------------------------------------------------------------ month grid */

export type CellStatus = 'outside' | 'before-reset' | 'future' | 'past';

export interface GridCell {
  date: string;
  dayOfMonth: number;
  status: CellStatus;
  isToday: boolean;
  /** realized P&L for the day; null when the day is outside the month, before the reset or in the future */
  pnl: number | null;
  count: number;
}

export interface GridWeek {
  cells: GridCell[];
  /** realized total of the in-month, live days of this week; null when none of them is live */
  total: number | null;
  count: number;
}

export interface MonthGrid {
  year: number;
  month: number;
  weeks: GridWeek[];
  total: number;
  count: number;
  tradingDays: number;
}

/** Monday-first month grid. Weekly totals only cover the days that belong to the displayed month. */
export function buildMonthGrid(model: DailyModel, year: number, month1: number): MonthGrid {
  const first = `${String(year).padStart(4, '0')}-${String(month1).padStart(2, '0')}-01`;
  const dim = daysInMonth(year, month1);
  const gridStart = addDays(first, -weekdayMon0(first));
  const totalCells = Math.ceil((weekdayMon0(first) + dim) / 7) * 7;
  const weeks: GridWeek[] = [];
  let monthTotalRaw = 0;
  let monthCount = 0;
  let monthTrading = 0;
  for (let w = 0; w < totalCells / 7; w++) {
    const cells: GridCell[] = [];
    let wTotalRaw = 0;
    let wLive = 0;
    let wCount = 0;
    for (let i = 0; i < 7; i++) {
      const date = addDays(gridStart, w * 7 + i);
      const inMonth = monthKey(date) === first.slice(0, 7);
      let status: CellStatus;
      if (!inMonth) status = 'outside';
      else if (date < model.startDay) status = 'before-reset';
      else if (date > model.today && !model.days.has(date)) status = 'future';
      else status = 'past';
      const agg = model.days.get(date);
      const live = status === 'past';
      const pnl = live ? (agg ? agg.pnl : 0) : null;
      const count = live && agg ? agg.count : 0;
      if (live) {
        wTotalRaw += pnl as number;
        wLive += 1;
        wCount += count;
        if (count > 0) monthTrading += 1;
      }
      cells.push({
        date,
        dayOfMonth: Number(date.slice(8, 10)),
        status,
        isToday: date === model.today,
        pnl,
        count,
      });
    }
    monthTotalRaw += wTotalRaw;
    monthCount += wCount;
    weeks.push({ cells, total: wLive ? round2(wTotalRaw) : null, count: wCount });
  }
  return { year, month: month1, weeks, total: round2(monthTotalRaw), count: monthCount, tradingDays: monthTrading };
}

/* ------------------------------------------------------- source adapters */

/** Offline fallback: rebuild book-shaped rows from the bundled dashboard snapshot (closed trades + open positions). */
export function tradesFromDashboard(data: DashboardData): BookTrade[] {
  const out: BookTrade[] = [];
  for (const t of data.trades) {
    out.push({
      id: t.id,
      batch: t.batch,
      assetClass: (t.assetClass ?? '').toLowerCase(),
      symbol: t.symbol,
      side: (t.side ?? '').toLowerCase(),
      status: 'closed',
      openedUtc: t.openedUtc,
      closedUtc: t.closedUtc,
      closedMs: parseUtcMs(t.closedUtc),
      entry: t.entry,
      exit: t.exit,
      qty: t.qty,
      pnlUsd: t.pnlUsd,
      r: Number.isFinite(t.r) ? t.r : null,
      reason: t.reason,
      pnlPct: Number.isFinite(t.pnlPct) ? t.pnlPct : null,
      cumPnlUsd: null,
      seq: null,
      line: 0,
    });
  }
  for (const p of data.positions) {
    out.push({
      id: p.id,
      batch: p.batch,
      assetClass: '',
      symbol: p.symbol,
      side: (p.side ?? '').toLowerCase(),
      status: 'open',
      openedUtc: p.openedUtc,
      closedUtc: '',
      closedMs: null,
      entry: p.entry,
      exit: p.mark,
      qty: p.qty,
      pnlUsd: p.unrealizedPnl,
      r: null,
      reason: p.note,
      pnlPct: p.pnlPct,
      cumPnlUsd: null,
      seq: null,
      line: 0,
    });
  }
  return out;
}

export interface CalendarSource {
  kind: 'github-book' | 'bundled';
  book: ParsedBook | null;
  model: DailyModel;
  /** bundled `dailyPnl` points that disagree with the recomputed days (fallback cross-check) */
  bundledMismatches: string[];
}

/** Choose the live book (raw CSV text) when present, else the bundled snapshot, and build the model. */
export function buildCalendarSource(
  data: DashboardData,
  bookText: string | null | undefined,
  now: number,
  livePrices?: LivePrices | null,
): CalendarSource {
  const startingEquity = data.meta.startingEquity;
  const resetUtc = data.meta.resetUtc ?? null;
  if (typeof bookText === 'string') {
    const book = parseBook(bookText);
    const model = buildDailyModel(book.trades, { now, startingEquity, resetUtc, livePrices });
    return { kind: 'github-book', book, model, bundledMismatches: [] };
  }
  const trades = tradesFromDashboard(data);
  const model = buildDailyModel(trades, {
    now,
    startingEquity,
    resetUtc,
    livePrices,
    expectedRealized: data.kpis.realizedPnl,
    expectedLabel: 'bundled snapshot realized P&L',
  });
  const mismatches: string[] = [];
  if (data.dailyPnl) {
    const seen = new Set<string>();
    for (const p of data.dailyPnl) {
      seen.add(p.date);
      const mine = model.days.get(p.date)?.pnl ?? 0;
      if (Math.abs(mine - p.pnlUsd) > CENT + 1e-9) mismatches.push(`${p.date}: bundled ${fmt2(p.pnlUsd)} vs recomputed ${fmt2(mine)}`);
    }
    for (const [d, a] of model.days) {
      if (!seen.has(d) && Math.abs(a.pnl) > CENT) mismatches.push(`${d}: recomputed ${fmt2(a.pnl)} missing from bundled dailyPnl`);
    }
  }
  return { kind: 'bundled', book: null, model, bundledMismatches: mismatches };
}
