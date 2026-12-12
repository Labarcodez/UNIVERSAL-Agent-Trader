import { RefreshCw } from 'lucide-react';
import type { CryptoQuote, EquityQuote, LiveMarks } from '../types/live';
import { ageMinutes, fmtMt, relative } from '../lib/time';

interface Tick {
  symbol: string;
  price: number;
  changePct: number | null;
  tag: string;
}

function n(v: string | undefined): number | null {
  if (v === undefined || v === '') return null;
  const x = parseFloat(v);
  return Number.isFinite(x) ? x : null;
}

function cryptoTick(q: CryptoQuote): Tick | null {
  const mark = n(q.mark);
  if (mark === null) return null;
  const prev = n(q.prev_close);
  return {
    symbol: q.symbol.replace('-USD', ''),
    price: mark,
    changePct: prev ? ((mark - prev) / prev) * 100 : null,
    tag: '24/7',
  };
}

function equityTick(q: EquityQuote): Tick | null {
  const reg = n(q.last_reg_trade);
  const ext = n(q.last_ext_trade);
  const regT = q.last_reg_trade_time ? Date.parse(q.last_reg_trade_time) : 0;
  const extT = q.last_ext_trade_time ? Date.parse(q.last_ext_trade_time) : 0;
  const useExt = ext !== null && extT > regT;
  const price = useExt ? ext : reg;
  if (price === null) return null;
  const prev = n(q.official_prior_close);
  return {
    symbol: q.symbol,
    price,
    changePct: prev ? ((price - prev) / prev) * 100 : null,
    tag: useExt ? 'EXT' : 'RTH',
  };
}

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
}

export function TickerStrip({ marks, now, loading, onRefresh }: Props) {
  const ticks: Tick[] = [
    ...(marks?.reference_quotes?.crypto ?? []).map(cryptoTick),
    ...(marks?.reference_quotes?.equity_etf ?? []).map(equityTick),
  ].filter((t): t is Tick => t !== null);
  const age = ageMinutes(marks?.as_of_utc, now);
  const stale = age !== null && age > 30;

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
