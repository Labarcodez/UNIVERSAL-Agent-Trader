import type { ReactNode } from 'react';
import { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { GlassCard } from '../components/GlassCard';
import { PnlText } from '../components/PnlText';
import { formatUsd } from '../lib/format';
import type { BotRecord, DashboardData } from '../types/dashboard';

type Filter = 'all' | 'active' | 'legacy';

function tierBadgeClass(tier: number): string {
  if (tier >= 3) return 'border-emerald-400/40 bg-emerald-500/10 text-emerald-300';
  if (tier === 2) return 'border-cyan-400/40 bg-cyan-500/10 text-cyan-200';
  if (tier === 1) return 'border-slate-500/50 bg-slate-700/30 text-slate-200';
  return 'border-rose-400/40 bg-rose-500/10 text-rose-200';
}

export function BotArena({ data }: { data: DashboardData }) {
  const [filter, setFilter] = useState<Filter>('all');

  const bots = useMemo(() => {
    if (filter === 'active') return data.bots.filter((b) => b.category === 'active');
    if (filter === 'legacy') return data.bots.filter((b) => b.category === 'legacy');
    return data.bots;
  }, [data.bots, filter]);

  const chartData = bots.map((b) => ({
    name: b.name.split(' ')[0],
    pnl: b.totalPnl,
  }));

  const pills: { id: Filter; label: string }[] = [
    { id: 'all', label: 'All' },
    { id: 'active', label: 'Active Trading Bots' },
    { id: 'legacy', label: 'Legacy Sleeves' },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        {pills.map((p) => (
          <button
            key={p.id}
            type="button"
            onClick={() => setFilter(p.id)}
            className={`rounded-full border px-4 py-1.5 text-xs font-medium transition ${
              filter === p.id
                ? 'border-cyan-500/50 bg-cyan-500/15 text-cyan-200'
                : 'border-slate-600 text-slate-400 hover:border-slate-500 hover:text-slate-200'
            }`}
          >
            {p.label}
          </button>
        ))}
      </div>

      <GlassCard title="Bot P&L Comparison" subtitle="Total realized + unrealized by desk">
        <ResponsiveContainer width="100%" height={260}>
          <BarChart data={chartData} margin={{ left: 8, right: 8 }}>
            <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
            <XAxis dataKey="name" tick={{ fill: '#94a3b8', fontSize: 10 }} />
            <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} />
            <Tooltip
              contentStyle={{
                background: '#0f1623',
                border: '1px solid #334155',
                borderRadius: 8,
              }}
              formatter={(v) => [formatUsd(Number(v ?? 0)), 'P&L']}
            />
            <Bar dataKey="pnl" radius={[4, 4, 0, 0]}>
              {chartData.map((entry) => (
                <Cell
                  key={entry.name}
                  fill={entry.pnl >= 0 ? '#10b981' : '#f43f5e'}
                />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </GlassCard>

      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {bots.map((bot) => (
          <BotCard key={bot.id} bot={bot} />
        ))}
      </div>

      <GlassCard title="Risk / Reward Tier Rules" subtitle="Desk score drives sizing multiplier">
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {data.tierRules.map((rule) => (
            <div
              key={rule.tier}
              className="rounded-lg border border-slate-700/70 bg-slate-900/50 p-3 text-xs"
            >
              <p className="font-semibold text-slate-100">
                Tier {rule.tier} · {rule.label}
              </p>
              <p className="mt-1 tabular-nums text-cyan-300">
                {rule.multiplier.toFixed(2)}x
              </p>
              <p className="mt-2 text-slate-500">
                Score ≥ {rule.minScore}
                {rule.minTrades > 0 ? ` · ${rule.minTrades}+ closed trades` : ''}
              </p>
            </div>
          ))}
        </div>
      </GlassCard>
    </div>
  );
}

function BotCard({ bot }: { bot: BotRecord }) {
  return (
    <article className="glass rounded-xl p-4">
      <header className="mb-3 flex items-start justify-between gap-2">
        <BotHeader bot={bot} />
        <span
          className={`rounded-md border px-2 py-1 text-[10px] font-medium ${tierBadgeClass(bot.tier)}`}
        >
          {bot.tierLabel} · {bot.rrMultiplier.toFixed(2)}x
        </span>
      </header>
      <BotStats bot={bot} />
      <ScoreBar score={bot.deskScore} />
    </article>
  );
}

function BotHeader({ bot }: { bot: BotRecord }) {
  return (
    <div>
      <h4 className="text-sm font-semibold tracking-wide text-white">{bot.name}</h4>
      {bot.subtitle && (
        <p className="text-[11px] text-slate-400">{bot.subtitle}</p>
      )}
      {bot.batch && (
        <p className="text-[10px] uppercase tracking-wider text-slate-500">
          Batch {bot.batch}
        </p>
      )}
    </div>
  );
}

function BotStats({ bot }: { bot: BotRecord }) {
  return (
    <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
      <Stat label="Total P&L">
        <PnlText value={bot.totalPnl} />
      </Stat>
      <Stat label="Realized / Unreal">
        <span className="tabular-nums text-slate-300">
          <PnlText value={bot.realized} /> / <PnlText value={bot.unrealized} />
        </span>
      </Stat>
      <Stat label="Win Rate">
        <span className="tabular-nums text-slate-200">
          {bot.closedTrades ? `${bot.winRate.toFixed(1)}%` : '—'}
        </span>
      </Stat>
      <Stat label="Profit Factor">
        <span className="tabular-nums text-slate-200">
          {bot.closedTrades ? bot.profitFactor.toFixed(2) : '—'}
        </span>
      </Stat>
      <Stat label="Expectancy (R)">
        <span className="tabular-nums text-slate-200">
          {bot.closedTrades ? bot.expectancyR.toFixed(2) : '—'}
        </span>
      </Stat>
      <Stat label="Closed">
        <span className="tabular-nums text-slate-200">
          {bot.closedTrades} ({bot.wins}W/{bot.losses}L)
        </span>
      </Stat>
    </dl>
  );
}

function Stat({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-slate-500">{label}</dt>
      <dd className="mt-0.5 font-medium">{children}</dd>
    </div>
  );
}

function ScoreBar({ score }: { score: number }) {
  return (
    <div className="mt-3">
      <div className="mb-1 flex justify-between text-[10px] uppercase tracking-wider text-slate-500">
        <span>Desk Score</span>
        <span className="tabular-nums text-slate-300">{score}/100</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-slate-800">
        <div
          className="h-full rounded-full bg-gradient-to-r from-cyan-500 to-emerald-400"
          style={{ width: `${score}%` }}
        />
      </div>
    </div>
  );
}