import { RefreshCw } from 'lucide-react';
import type { LiveMarks, LivePrices, PriceStatus } from '../types/live';
import { cryptoTick, equityTick, type Tick } from '../lib/quotes';
import { fmtAge } from '../lib/dataSource';
import { LIVE_MAX_AGE_MS } from '../lib/livePrices';
import { ageMinutes, fmtMt, relative } from '../lib/time';
import { FreshnessBadge } from './FreshnessBadge';
import { marksMissedCycle, type ScheduleItem } from '../lib/schedule';

function fmtPrice(p: number): string {
  return p >= 1000
    ? p.toLocaleString('en-US', { maximumFractionDigits: 2, minimumFractionDigits: 2 })
    : p.toFixed(p < 10 ? 4 : 2);
}

interface Props {
  marks: LiveMarks | null;
  now: number;
  loading: boolean;
  onRefresh: () => void;
  schedule?: ScheduleItem[];
  /** Browser-fetched Coinbase quotes (from useLiveFeeds). Omitted = desk marks only. */
  livePrices?: LivePrices;
  priceStatus?: PriceStatus;
  /** ISO time of the desk's last data push (manifest data_as_of_utc). Falls back to marks.as_of_utc. */
  deskAsOf?: string | null;
  fetchFailed?: boolean;
}

/** A browser quote older than this is not shown in place of the desk mark. */
const QUOTE_USE_MAX_MS = 120_000;

export function TickerStrip({
  marks,
  now,
  loading,
  onRefresh,
  schedule = [],
  livePrices = {},
  priceStatus,
  deskAsOf,
  fetchFailed,
}: Props) {
  const marksAgeMs = marks?.as_of_utc ? Math.max(0, now - Date.parse(marks.as_of_utc)) : null;
  const deskTag = `desk, ${fmtAge(Number.isNaN(marksAgeMs) ? null : marksAgeMs)}`;
  const cryptoTicks = (marks?.reference_quotes?.crypto ?? [])
    .map(cryptoTick)
    .filter((t): t is Tick => t !== null)
    .map((t): Tick => {
      const q = livePrices[t.symbol];
      if (!q || now - q.ts > QUOTE_USE_MAX_MS) return { ...t, tag: deskTag };
      const deskMark = marks?.reference_quotes?.crypto?.find((c) => c.symbol.replace('-USD', '') === t.symbol);
      const prev = deskMark?.prev_close ? parseFloat(deskMark.prev_close) : NaN;
      return {
        symbol: t.symbol,
        price: q.price,
        changePct: Number.isFinite(prev) && prev > 0 ? ((q.price - prev) / prev) * 100 : null,
        tag: now - q.ts < LIVE_MAX_AGE_MS ? 'live' : `quote, ${fmtAge(now - q.ts)}`,
      };
    });
  const known = new Set(cryptoTicks.map((t) => t.symbol));
  const extraTicks: Tick[] = Object.entries(livePrices)
    .filter(([sym, q]) => !known.has(sym) && now - q.ts <= QUOTE_USE_MAX_MS)
    .map(([sym, q]) => ({
      symbol: sym,
      price: q.price,
      changePct: null,
      tag: now - q.ts < LIVE_MAX_AGE_MS ? 'live' : `quote, ${fmtAge(now - q.ts)}`,
    }));
  const equityTicks = (marks?.reference_quotes?.equity_etf ?? [])
    .map(equityTick)
    .filter((t): t is Tick => t !== null)
    .map((t): Tick => ({ ...t, tag: `${t.tag} · ${deskTag}` }));
  const ticks: Tick[] = [...cryptoTicks, ...extraTicks, ...equityTicks];
  const age = ageMinutes(marks?.as_of_utc, now);
  // lean schedule (36 cycles/week): marks refresh once per desk cycle, so flag them stale only when they
  // predate the last due scheduled cycle (planned gaps run up to ~13 h)
  const stale = age !== null && marksMissedCycle(schedule, marks?.as_of_utc, now);

  return (
    <div className="border-b border-[var(--color-border)] bg-[#050810f2]">
      <div className="mx-auto flex max-w-[1600px] items-center gap-3 px-4 py-2">
        <div className="flex min-w-0 flex-1 items-center gap-5 overflow-x-auto whitespace-nowrap pb-0.5">
          {ticks.length === 0 && (
            <span className="text-xs text-slate-500">Waiting for live-marks.json…</span>
          )}
          {ticks.map((t) => (
            <span key={t.symbol} className="inline-flex items-baseline gap-1.5 text-xs">
              <span className="font-semibold text-slate-200">{t.symbol}</span>
              <span className="tabular-nums text-white">{fmtPrice(t.price)}</span>
              {t.changePct !== null && (
                <span
                  className={`tabular-nums ${
                    t.changePct > 0
                      ? 'text-emerald-400'
                      : t.changePct < 0
                        ? 'text-rose-400'
                        : 'text-slate-400'
                  }`}
                >
                  {t.changePct > 0 ? '+' : ''}
                  {t.changePct.toFixed(2)}%
                </span>
              )}
              <span
                className={`text-[9px] tracking-wider ${
                  t.tag === 'live' ? 'font-semibold uppercase text-emerald-400' : 'text-slate-600'
                }`}
              >
                {t.tag}
              </span>
            </span>
          ))}
        </div>
        <div className="flex shrink-0 items-center gap-3 border-l border-slate-800 pl-3">
          <div className="hidden lg:block">
            <FreshnessBadge
              compact
              livePrices={livePrices}
              deskAsOf={deskAsOf ?? marks?.as_of_utc}
              now={now}
              priceStatus={priceStatus}
              fetchFailed={fetchFailed}
            />
          </div>
          <div className="hidden text-right sm:block">
            <p className="text-[9px] uppercase tracking-wider text-slate-500">Desk marks as of</p>
            <p className={`text-[11px] tabular-nums ${stale ? 'text-amber-400' : 'text-slate-300'}`}>
              {fmtMt(marks?.as_of_utc)} · {relative(marks?.as_of_utc, now)}
            </p>
          </div>
          <button
            type="button"
            onClick={onRefresh}
            className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1.5 text-xs font-medium text-cyan-200 transition hover:bg-cyan-500/20"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>
    </div>
  );
}
