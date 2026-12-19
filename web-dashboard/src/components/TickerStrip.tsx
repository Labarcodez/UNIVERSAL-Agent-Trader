import { RefreshCw } from 'lucide-react';
import type { LiveMarks } from '../types/live';
import { cryptoTick, equityTick, type Tick } from '../lib/quotes';
import { ageMinutes, fmtMt, relative } from '../lib/time';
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
}

export function TickerStrip({ marks, now, loading, onRefresh, schedule = [] }: Props) {
  const ticks: Tick[] = [
    ...(marks?.reference_quotes?.crypto ?? []).map(cryptoTick),
    ...(marks?.reference_quotes?.equity_etf ?? []).map(equityTick),
  ].filter((t): t is Tick => t !== null);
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
              <span className="text-[9px] uppercase tracking-wider text-slate-600">{t.tag}</span>
            </span>
          ))}
        </div>
        <div className="flex shrink-0 items-center gap-3 border-l border-slate-800 pl-3">
          <div className="hidden text-right sm:block">
            <p className="text-[9px] uppercase tracking-wider text-slate-500">Marks as of</p>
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
