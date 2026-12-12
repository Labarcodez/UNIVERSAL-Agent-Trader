import { Activity, Timer } from 'lucide-react';
import { useMemo } from 'react';
import { useNow } from '../hooks/useLiveFeeds';
import { cryptoTick, equityTick, n, type Tick } from '../lib/quotes';
import { fmtCountdown, upcomingCycles, type ScheduleItem } from '../lib/schedule';
import { DENVER, equitySession, fmtMt } from '../lib/time';
import type { LiveMarks } from '../types/live';

interface Props {
  marks: LiveMarks | null;
  schedule: ScheduleItem[];
}

const WATCH = ['BTC', 'ETH', 'SPY', 'QQQ'];

function fmtPx(p: number): string {
  return p.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: p < 10 ? 4 : 2 });
}

function regimeOf(ticks: Tick[]): { label: string; tone: string } {
  const ch = ticks.map((t) => t.changePct).filter((x): x is number => x !== null);
  if (ch.length < 3) return { label: 'Awaiting marks', tone: 'text-slate-400 border-slate-600/60 bg-slate-800/60' };
  const up = ch.filter((x) => x > 0).length;
  const avg = ch.reduce((a, b) => a + b, 0) / ch.length;
  if (up >= 3 && avg > 0.3) return { label: 'Risk-on', tone: 'text-emerald-300 border-emerald-500/30 bg-emerald-500/10' };
  if (up <= 1 && avg < -0.3) return { label: 'Risk-off', tone: 'text-rose-300 border-rose-500/30 bg-rose-500/10' };
  return { label: 'Mixed / range', tone: 'text-amber-300 border-amber-500/30 bg-amber-500/10' };
}

export function RegimeStrip({ marks, schedule }: Props) {
  const now = useNow(1000);
  const slots = useMemo(() => upcomingCycles(schedule, Math.floor(now / 60_000) * 60_000, 4), [schedule, now]);
  // Recompute only when the next slot passes; the memo above keys on the current minute.
  const next = slots[0];
  const following = slots.slice(1, 4);

  const rq = marks?.reference_quotes;
  const ticks: Tick[] = [
    ...(rq?.crypto ?? []).map(cryptoTick),
    ...(rq?.equity_etf ?? []).map(equityTick),
  ].filter((t): t is Tick => t !== null && WATCH.includes(t.symbol));
  const ordered = WATCH.map((s) => ticks.find((t) => t.symbol === s)).filter((t): t is Tick => !!t);
  const regime = regimeOf(ordered);
  const session = equitySession(now);
  const btcFunding = rq?.futures_funding?.rates?.find((r) => r.symbol === 'BTCUSDT');
  const fr = btcFunding ? n(btcFunding.last_funding_rate) : null;
  const remaining = next ? next.at - now : null;

  return (
    <div className="glass rounded-xl p-4">
      <div className="grid gap-4 lg:grid-cols-[minmax(260px,1fr)_2fr]">
        <div className="flex items-center gap-4 rounded-lg border border-cyan-500/20 bg-cyan-500/5 px-4 py-3">
          <Timer className="h-6 w-6 shrink-0 text-cyan-300" />
          <div className="min-w-0">
            <p className="text-[10px] uppercase tracking-wider text-slate-500">Next desk cycle</p>
            <p className="text-2xl font-semibold tabular-nums text-white">
              {remaining !== null ? fmtCountdown(remaining) : '—'}
            </p>
            <p className="truncate text-[11px] text-slate-400">
              {next ? next.label + ' · ' + fmtMt(new Date(next.at).toISOString()) : 'No cycle scheduled'}
            </p>
            {following.length > 0 && (
              <p className="mt-1 truncate text-[10px] text-slate-500">
                Then{' '}
                {following
                  .map((s) => fmtMt(new Date(s.at).toISOString(), false).replace(/ M[SD]T$/, ''))
                  .join(' · ')}{' '}
                ({DENVER.split('/')[1]})
              </p>
            )}
          </div>
        </div>

        <div>
          <div className="flex flex-wrap items-center gap-2">
            <Activity className="h-4 w-4 text-slate-400" />
            <span className="text-[10px] uppercase tracking-wider text-slate-500">Live market regime</span>
            <span className={'rounded-full border px-2.5 py-0.5 text-[11px] font-medium ' + regime.tone}>
              {regime.label}
            </span>
            <span className="rounded-full border border-slate-600/60 bg-slate-800/60 px-2.5 py-0.5 text-[11px] text-slate-300">
              Equities: {session}
            </span>
            {fr !== null && (
              <span className="rounded-full border border-slate-600/60 bg-slate-800/60 px-2.5 py-0.5 text-[11px] tabular-nums text-slate-300">
                BTC perp funding {fr >= 0 ? '+' : ''}
                {(fr * 100).toFixed(4)}% / 8h
              </span>
            )}
          </div>
          <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
            {ordered.length === 0 && <p className="col-span-4 text-xs text-slate-500">Waiting for live marks…</p>}
            {ordered.map((t) => (
              <div key={t.symbol} className="rounded-lg border border-slate-700/70 bg-slate-900/60 px-3 py-2">
                <p className="flex items-center justify-between text-[11px] text-slate-400">
                  <span className="font-semibold text-slate-200">{t.symbol}</span>
                  <span className="text-[9px] uppercase tracking-wider text-slate-600">{t.tag}</span>
                </p>
                <p className="text-base font-semibold tabular-nums text-white">{fmtPx(t.price)}</p>
                {t.changePct !== null && (
                  <p className={'text-xs tabular-nums ' + (t.changePct > 0 ? 'text-emerald-400' : t.changePct < 0 ? 'text-rose-400' : 'text-slate-400')}>
                    {t.changePct > 0 ? '+' : ''}
                    {t.changePct.toFixed(2)}%
                  </p>
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
