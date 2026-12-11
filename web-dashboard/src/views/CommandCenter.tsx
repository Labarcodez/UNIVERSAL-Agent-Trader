import type { ReactElement } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { GlassCard } from '../components/GlassCard';
import { KpiStrip } from '../components/KpiStrip';
import { TripwireGauge } from '../components/TripwireGauge';
import { formatUsd } from '../lib/format';
import type { DashboardData } from '../types/dashboard';

const chartTooltipStyle = {
  background: '#0f1623',
  border: '1px solid #334155',
  borderRadius: 8,
  fontSize: 12,
};

export function CommandCenter({ data }: { data: DashboardData }) {
  const curve = data.equity.curve.map((p, i) => ({
    ...p,
    label: p.closedUtc?.slice(5, 16) || String(i),
  }));

  return (
    <div className="space-y-4">
      {data.meta.status && (
        <p className="rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-3 py-2 text-xs text-cyan-200">
          {data.meta.status}
          {data.meta.resetUtc ? ` · reset ${data.meta.resetUtc.slice(0, 10)}` : ''}
        </p>
      )}
      {data.meta.note && (
        <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
          {data.meta.note}
        </p>
      )}
      <KpiStrip kpis={data.kpis} />

      <div className="grid gap-4 lg:grid-cols-2">
        <GlassCard
          title="Cumulative Equity Curve"
          subtitle={`Start ${formatUsd(data.meta.startingEquity)} · peak ${formatUsd(data.equity.peak)}`}
        >
          <ChartFrame height={280}>
            <AreaChart data={curve}>
              <defs>
                <linearGradient id="eqFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#06b6d4" stopOpacity={0.45} />
                  <stop offset="100%" stopColor="#06b6d4" stopOpacity={0.02} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
              <XAxis dataKey="label" tick={{ fill: '#64748b', fontSize: 10 }} />
              <YAxis
                domain={['auto', 'auto']}
                tick={{ fill: '#64748b', fontSize: 10 }}
                tickFormatter={(v) => `$${(v / 1000).toFixed(1)}k`}
              />
              <Tooltip
                contentStyle={chartTooltipStyle}
                formatter={(v) => [formatUsd(Number(v ?? 0)), 'Equity']}
              />
              <Area
                type="monotone"
                dataKey="equity"
                stroke="#06b6d4"
                strokeWidth={2}
                fill="url(#eqFill)"
              />
            </AreaChart>
          </ChartFrame>
        </GlassCard>

        <GlassCard
          title="Underwater Drawdown"
          subtitle={`Max DD ${formatUsd(data.equity.maxDrawdown)} (${data.equity.maxDrawdownPct.toFixed(2)}%)`}
        >
          <ChartFrame height={280}>
            <AreaChart data={curve}>
              <defs>
                <linearGradient id="ddFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#f43f5e" stopOpacity={0.35} />
                  <stop offset="100%" stopColor="#f43f5e" stopOpacity={0.05} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
              <XAxis dataKey="label" tick={{ fill: '#64748b', fontSize: 10 }} />
              <YAxis tick={{ fill: '#64748b', fontSize: 10 }} />
              <Tooltip
                contentStyle={chartTooltipStyle}
                formatter={(v) => [formatUsd(Number(v ?? 0)), 'Drawdown']}
              />
              <Area
                type="monotone"
                dataKey="drawdown"
                stroke="#f43f5e"
                strokeWidth={2}
                fill="url(#ddFill)"
              />
            </AreaChart>
          </ChartFrame>
        </GlassCard>
      </div>

      <GlassCard title="Risk Tripwire Gauges" subtitle="Desk halt thresholds vs live book">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <TripwireGauge
            label="Daily Halt"
            current={data.tripwires.dailyHalt.currentPct}
            limit={data.tripwires.dailyHalt.limitPct}
            unit="%"
          />
          <TripwireGauge
            label="5-Day Window"
            current={data.tripwires.fiveDay.currentPct}
            limit={data.tripwires.fiveDay.limitPct}
            unit="%"
          />
          <TripwireGauge
            label="Peak-to-Trough"
            current={data.tripwires.peakToTrough.currentPct}
            limit={data.tripwires.peakToTrough.limitPct}
            unit="%"
          />
          <TripwireGauge
            label="Open Risk"
            current={data.tripwires.openRisk.currentUsd}
            limit={data.tripwires.openRisk.limitUsd}
            unit="$"
          />
        </div>
      </GlassCard>
    </div>
  );
}

function ChartFrame({
  height,
  children,
}: {
  height: number;
  children: ReactElement;
}) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      {children}
    </ResponsiveContainer>
  );
}