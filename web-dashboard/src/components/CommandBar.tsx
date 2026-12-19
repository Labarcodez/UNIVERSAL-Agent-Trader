import { Activity, Radio } from 'lucide-react';
import type { DashboardData, TabId } from '../types/dashboard';
import { formatUsd } from '../lib/format';

const TABS: { id: TabId; label: string }[] = [
  { id: 'live', label: 'Live Desk' },
  { id: 'command', label: 'Command Center' },
  { id: 'bots', label: 'Bot P&L Arena' },
  { id: 'pipeline', label: '12-Bot Pipeline' },
  { id: 'positions', label: 'Positions & Watchlist' },
  { id: 'tape', label: 'Trade Tape' },
  { id: 'calendar', label: 'Profit Calendar' },
];

interface CommandBarProps {
  data: DashboardData;
  source: 'live' | 'bundled';
  tab: TabId;
  onTab: (tab: TabId) => void;
}

export function CommandBar({ data, source, tab, onTab }: CommandBarProps) {
  return (
    <header className="relative border-b border-[var(--color-border)] bg-[#070b14ee] backdrop-blur-md">
      <div className="mx-auto flex max-w-[1600px] flex-col gap-3 px-4 py-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2">
            <Activity className="h-5 w-5 text-[var(--color-cyan)]" />
            <div>
              <p className="text-xs font-medium uppercase tracking-[0.2em] text-slate-400">
                J.A.R.V.I.S Terminal
              </p>
              <p className="text-sm font-semibold text-white">Paper Desk</p>
            </div>
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-[11px] font-medium uppercase tracking-wide text-cyan-300">
            <Radio className="h-3 w-3 animate-pulse" />
            Paper Trading Only · Robinhood Full-Market
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-4">
          <div className="text-right">
            <p className="text-[10px] uppercase tracking-wider text-slate-500">
              Paper Equity
            </p>
            <p className="tabular-nums text-lg font-semibold text-white">
              {formatUsd(data.kpis.paperEquity)}
            </p>
          </div>
          <div className="hidden text-right sm:block">
            <p className="text-[10px] uppercase tracking-wider text-slate-500">
              Data
            </p>
            <p className="text-xs text-slate-400">
              {source === 'live' ? 'Desk snapshot' : 'Bundled copy'} ·{' '}
              {new Date(data.meta.snapshotUtc).toISOString().slice(0, 19)}Z
            </p>
          </div>
        </div>
      </div>

      <nav className="mx-auto flex max-w-[1600px] gap-1 overflow-x-auto px-2 pb-2">
        {TABS.map((t) => {
          const active = tab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => onTab(t.id)}
              className={`whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium transition ${
                active
                  ? 'border border-cyan-500/40 bg-cyan-500/15 text-cyan-200'
                  : 'border border-transparent text-slate-400 hover:bg-slate-800/60 hover:text-slate-200'
              }`}
            >
              {t.label}
            </button>
          );
        })}
      </nav>
    </header>
  );
}