import { deskState, fmtAge, type DeskState } from '../lib/dataSource';
import { isLive, newestQuoteTs } from '../lib/livePrices';
import type { LivePrices, PriceStatus } from '../types/live';

interface Props {
  livePrices: LivePrices;
  /** ISO time of the desk's last data push (manifest data_as_of_utc, else live-marks as_of_utc). */
  deskAsOf: string | null | undefined;
  now: number;
  priceStatus?: PriceStatus;
  /** true when the last desk-data fetch failed entirely (we are showing old data) */
  fetchFailed?: boolean;
  compact?: boolean;
}

const DESK_STYLE: Record<DeskState, string> = {
  fresh: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300',
  aging: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  stale: 'border-rose-500/40 bg-rose-500/10 text-rose-300',
  unknown: 'border-slate-600 bg-slate-800/60 text-slate-400',
};

export function FreshnessBadge({ livePrices, deskAsOf, now, priceStatus, fetchFailed, compact }: Props) {
  const quoteTs = newestQuoteTs(livePrices);
  const live = isLive(livePrices, now);
  const asOfMs = deskAsOf ? Date.parse(deskAsOf) : NaN;
  const deskAgeMs = Number.isNaN(asOfMs) ? null : Math.max(0, now - asOfMs);
  const state = deskState(deskAgeMs === null ? null : deskAgeMs / 60000);

  return (
    <div className="flex flex-wrap items-center gap-1.5" title="The desk runs on a schedule (about 36 cycles a week), so desk data is only as new as its last run. Crypto prices are fetched directly from Coinbase in your browser every 15 s.">
      {live ? (
        <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-emerald-300">
          <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />
          Live prices
        </span>
      ) : (
        <span className="inline-flex items-center rounded-full border border-slate-600 bg-slate-800/60 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
          {quoteTs === null
            ? priceStatus === 'backoff'
              ? 'Prices offline'
              : 'Prices pending'
            : `Prices paused · ${fmtAge(now - quoteTs)} old`}
        </span>
      )}
      <span
        className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-medium ${DESK_STYLE[state]}`}
      >
        Desk data as of {deskAgeMs === null ? '—' : `${fmtAge(deskAgeMs)} ago`}
        {state !== 'unknown' && ` · ${state}`}
      </span>
      {fetchFailed && (
        <span className="rounded-full border border-rose-500/40 bg-rose-500/10 px-2 py-0.5 text-[10px] text-rose-300">
          fetch failing, showing last good data
        </span>
      )}
      {!compact && (
        <span className="text-[10px] text-slate-500">
          The desk runs on a schedule; only crypto prices update continuously.
        </span>
      )}
    </div>
  );
}
