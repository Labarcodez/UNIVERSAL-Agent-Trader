import { Globe2, ShieldCheck } from 'lucide-react';
import { equitySession, fmtMt, nextEquityOpen } from '../lib/time';
import type { DashboardData } from '../types/dashboard';

const STACK: { name: string; use: string }[] = [
  { name: 'Robinhood', use: 'Quotes · scans · options · crypto' },
  { name: 'Moomoo', use: 'Capital flow · options analytics' },
  { name: 'Perigon', use: 'Real-time news' },
  { name: 'Binance', use: 'Order books · funding' },
  { name: 'Glassnode', use: 'On-chain regime' },
  { name: 'Ordalie', use: 'SEC EDGAR · FDA' },
  { name: 'X', use: 'Social sentiment' },
  { name: 'Firecrawl', use: 'Web / filings scrape' },
];

export function StackBanner({ now, schedule }: { now: number; schedule: DashboardData['schedule'] }) {
  const session = equitySession(now);
  const closed = session === 'Closed';
  return (
    <div className="glass rounded-xl p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-[11px] font-medium uppercase tracking-wide text-emerald-300">
          <Globe2 className="h-3 w-3" />
          Spot Crypto 24/7 · Live
        </span>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-medium uppercase tracking-wide ${
            closed
              ? 'border-amber-500/30 bg-amber-500/10 text-amber-300'
              : 'border-cyan-500/30 bg-cyan-500/10 text-cyan-200'
          }`}
        >
          Equities/ETFs 23/5 · {session}
          {closed && ` · reopens ${fmtMt(new Date(nextEquityOpen(now)).toISOString())}`}
        </span>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-600/60 bg-slate-800/60 px-3 py-1 text-[11px] font-medium uppercase tracking-wide text-slate-300">
          <ShieldCheck className="h-3 w-3" />
          Paper only · all feeds read-only
        </span>
        <span className="ml-auto text-[10px] text-slate-500">
          Equity 23/5 window: Sun 8 PM ET → Fri 8 PM ET (holidays not modeled)
        </span>
      </div>

      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
        {STACK.map((s) => (
          <div key={s.name} className="rounded-lg border border-slate-700/70 bg-slate-900/60 px-2.5 py-2">
            <p className="flex items-center gap-1.5 text-xs font-semibold text-slate-100">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
              {s.name}
            </p>
            <p className="mt-0.5 text-[10px] leading-tight text-slate-500">{s.use}</p>
          </div>
        ))}
      </div>

      {schedule.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 border-t border-slate-800 pt-3 text-[11px] text-slate-400">
          {schedule.map((s) => (
            <span key={s.id}>
              <span className="font-medium text-slate-200">{s.label}:</span>{' '}
              <span className="tabular-nums">{s.window ?? s.timesMt.join(' · ') + ' MT'}</span>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
