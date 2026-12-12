import { useEffect, useState } from 'react';
import { AlertTriangle, Shield } from 'lucide-react';
import { GlassCard } from '../components/GlassCard';
import { PnlText } from '../components/PnlText';
import { formatUtcShort } from '../lib/format';
import type { DashboardData, Position } from '../types/dashboard';

export function PositionsView({ data }: { data: DashboardData }) {
  return (
    <div className="space-y-4">
      <GlassCard title="Open Position Radar" subtitle="Live paper marks · Robinhood long-only">
        <PositionGrid positions={data.positions} />
      </GlassCard>

      <GlassCard title="Intraday Watchlist" subtitle="Equity + spot crypto surveillance">
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {data.watchlist.map((w) => (
            <div
              key={w.symbol}
              className="rounded-lg border border-slate-700/80 bg-slate-900/40 p-3"
            >
              <div className="flex items-center justify-between">
                <p className="text-sm font-semibold text-white">{w.symbol}</p>
                <span
                  className={`text-[10px] uppercase tracking-wider ${
                    w.status === 'active'
                      ? 'text-[var(--color-cyan)]'
                      : 'text-[var(--color-amber)]'
                  }`}
                >
                  {w.status}
                </span>
              </div>
              <p className="mt-1 text-xs text-slate-400">{w.thesis}</p>
              <p className="mt-2 tabular-nums text-xs text-slate-200">{w.trigger}</p>
            </div>
          ))}
        </div>
      </GlassCard>

      <GlassCard
        title="Small-Capital Live Readiness"
        subtitle={`${data.riskPolicy.capitalBand} · risk_policy ${data.riskPolicy.version}`}
      >
        <div className="rounded-xl border border-amber-500/30 bg-amber-500/5 p-4">
          <div className="mb-3 flex items-center gap-2 text-amber-200">
            <Shield className="h-4 w-4" />
            <span className="text-sm font-semibold">Execution Guard Panel</span>
          </div>
          <ul className="space-y-2 text-sm text-slate-300">
            {data.riskPolicy.rules.map((rule) => (
              <li key={rule} className="flex gap-2">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                {rule}
              </li>
            ))}
          </ul>
        </div>
      </GlassCard>
    </div>
  );
}

function PositionGrid({ positions }: { positions: Position[] }) {
  if (!positions.length) {
    return <p className="text-sm text-slate-400">No open positions · flat book, fresh $10,000.00 paper start.</p>;
  }
  return (
    <div className="grid gap-3 lg:grid-cols-3">
      {positions.map((p) => (
        <PositionCard key={p.id} position={p} />
      ))}
    </div>
  );
}

function PositionCard({ position: p }: { position: Position }) {
  const [remaining, setRemaining] = useState('');

  useEffect(() => {
    function tick() {
      const target = p.timeStopUtc ? new Date(p.timeStopUtc).getTime() : NaN;
      if (!Number.isFinite(target)) {
        setRemaining('Session rules (no 24h clock)');
        return;
      }
      const ms = target - Date.now();
      if (ms <= 0) {
        setRemaining('Time stop due');
        return;
      }
      const h = Math.floor(ms / 3_600_000);
      const m = Math.floor((ms % 3_600_000) / 60_000);
      setRemaining(`${h}h ${m}m`);
    }
    tick();
    const id = window.setInterval(tick, 30_000);
    return () => window.clearInterval(id);
  }, [p.timeStopUtc]);

  // progress = how far the mark has travelled from entry toward TP1 (works for longs and shorts)
  const toTp1 = p.entry - p.tp1;
  const progress =
    toTp1 !== 0 && Number.isFinite(p.mark)
      ? Math.min(100, Math.max(0, ((p.entry - p.mark) / toTp1) * 100))
      : 0;

  return (
    <article className="rounded-xl border border-cyan-500/25 bg-slate-900/50 p-4">
      <header className="flex items-start justify-between gap-2">
        <div>
          <p className="text-[10px] uppercase tracking-wider text-slate-500">{p.id}</p>
          <h4 className="text-lg font-semibold text-white">{p.symbol}</h4>
          <p className="text-xs text-slate-400">
            {p.side.toUpperCase()} · {p.batch}
          </p>
        </div>
        <div className="text-right">
          <PnlText value={p.unrealizedPnl} className="text-base font-semibold" />
          <p className="tabular-nums text-xs text-slate-500">{p.pnlPct.toFixed(2)}%</p>
        </div>
      </header>

      <div className="mt-4">
        <div className="mb-1 flex justify-between text-[10px] text-slate-500">
          <span>TP1 {p.tp1.toFixed(4)}</span>
          <span>Stop {p.stop.toFixed(4)}</span>
        </div>
        <StopToTpBar progress={progress} entry={p.entry} mark={p.mark} />
      </div>

      <dl className="mt-3 grid grid-cols-2 gap-2 text-xs">
        <div>
          <dt className="text-slate-500">Entry</dt>
          <dd className="tabular-nums text-slate-200">{p.entry.toFixed(4)}</dd>
        </div>
        <div>
          <dt className="text-slate-500">Mark</dt>
          <dd className="tabular-nums text-cyan-300">{p.mark.toFixed(4)}</dd>
        </div>
        <div className="col-span-2">
          <dt className="text-slate-500">Time stop</dt>
          <dd className="text-amber-300">{remaining}</dd>
        </div>
      </dl>
      <p className="mt-2 text-[10px] leading-snug text-slate-500">
        Opened {formatUtcShort(p.openedUtc)}
      </p>
    </article>
  );
}

function StopToTpBar({
  progress,
  entry,
  mark,
}: {
  progress: number;
  entry: number;
  mark: number;
}) {
  return (
    <div className="relative h-2 rounded-full bg-slate-800">
      <div
        className="absolute inset-y-0 left-0 rounded-full bg-gradient-to-r from-emerald-500/70 to-cyan-500/40"
        style={{ width: `${progress}%` }}
      />
      <span
        className="absolute top-1/2 h-3 w-3 -translate-y-1/2 rounded-full border-2 border-white bg-cyan-400 shadow"
        style={{ left: `calc(${progress}% - 6px)` }}
        title={`Mark ${mark}`}
      />
      <span
        className="absolute left-1/2 top-0 h-full w-px -translate-x-1/2 bg-slate-600"
        title={`Entry ${entry}`}
      />
    </div>
  );
}