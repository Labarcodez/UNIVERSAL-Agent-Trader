import type { ReactNode } from 'react';
import type { DashboardKpis } from '../types/dashboard';
import { formatPct, formatUsd } from '../lib/format';
import { PnlText } from './PnlText';

function Kpi({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="glass min-w-[150px] flex-1 rounded-xl px-4 py-3">
      <p className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
        {label}
      </p>
      <div className="mt-1 text-lg font-semibold text-slate-100">{children}</div>
    </div>
  );
}

export function KpiStrip({ kpis }: { kpis: DashboardKpis }) {
  return (
    <div className="flex flex-wrap gap-2">
      <Kpi label="Paper Equity">
        <span className="tabular-nums">{formatUsd(kpis.paperEquity)}</span>
      </Kpi>
      <Kpi label="Realized P&L">
        <PnlText value={kpis.realizedPnl} className="text-lg font-semibold" />
      </Kpi>
      <Kpi label="Unrealized P&L">
        <PnlText value={kpis.unrealizedPnl} className="text-lg font-semibold" />
      </Kpi>
      <Kpi label="Total P&L">
        <span className="flex flex-wrap items-baseline gap-2">
          <PnlText value={kpis.totalPnl} className="text-lg font-semibold" />
          <span
            className={`tabular-nums text-sm ${
              kpis.totalPnlPct < 0
                ? 'text-[var(--color-rose)]'
                : 'text-[var(--color-emerald)]'
            }`}
          >
            {formatPct(kpis.totalPnlPct)}
          </span>
        </span>
      </Kpi>
      <Kpi label="Win Rate">
        <span className="tabular-nums text-base">
          {kpis.winRate.toFixed(1)}% · {kpis.wins}W/{kpis.losses}L
        </span>
      </Kpi>
      <Kpi label="Profit Factor">
        <span className="tabular-nums">
          {kpis.wins + kpis.losses === 0 ? '—' : kpis.profitFactor >= 99 ? '∞' : kpis.profitFactor.toFixed(2)}
        </span>
      </Kpi>
      <Kpi label="Open Positions">
        <span className="tabular-nums text-[var(--color-cyan)]">
          {kpis.openPositions}
        </span>
      </Kpi>
      <Kpi label="Active Bots">
        <span className="tabular-nums">
          {kpis.activeBots}
          {kpis.deskBots ? (
            <span className="text-sm text-slate-500"> / {kpis.deskBots} desk</span>
          ) : null}
        </span>
      </Kpi>
    </div>
  );
}