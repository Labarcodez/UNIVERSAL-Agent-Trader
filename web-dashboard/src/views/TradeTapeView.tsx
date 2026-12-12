import { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { GlassCard } from '../components/GlassCard';
import { PnlText } from '../components/PnlText';
import { formatPct, formatUtcShort } from '../lib/format';
import type { DashboardData, TradeRow } from '../types/dashboard';

export function TradeTapeView({ data }: { data: DashboardData }) {
  const [query, setQuery] = useState('');
  const [batch, setBatch] = useState<string>('all');
  const [wl, setWl] = useState<'all' | 'win' | 'loss'>('all');

  const batches = useMemo(
    () => Array.from(new Set(data.trades.map((t) => t.batch))).sort(),
    [data.trades],
  );

  const filtered = useMemo(() => {
    return data.trades.filter((t) => {
      if (batch !== 'all' && t.batch !== batch) return false;
      if (wl === 'win' && !t.win) return false;
      if (wl === 'loss' && t.pnlUsd >= 0) return false;
      if (query) {
        const q = query.toLowerCase();
        if (
          !t.symbol.toLowerCase().includes(q) &&
          !t.id.toLowerCase().includes(q) &&
          !t.batch.toLowerCase().includes(q)
        ) {
          return false;
        }
      }
      return true;
    });
  }, [data.trades, batch, wl, query]);

  const batchChart = data.aggregates.pnlByBatch;
  const symbolChart = [...data.aggregates.pnlBySymbol].sort(
    (a, b) => a.pnlUsd - b.pnlUsd,
  );

  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2">
        <GlassCard title="P&L by Batch" subtitle="Realized from paper-trade-book.csv">
          <BatchChart data={batchChart} />
        </GlassCard>
        <GlassCard title="P&L by Symbol" subtitle="Closed trade attribution">
          <SymbolChart data={symbolChart} />
        </GlassCard>
      </div>

      <GlassCard
        title="Trade Tape"
        subtitle={`${filtered.length} / ${data.trades.length} closed trades`}
        action={
          <TapeFilters
            query={query}
            batch={batch}
            wl={wl}
            batches={batches}
            onQuery={setQuery}
            onBatch={setBatch}
            onWl={setWl}
          />
        }
      >
        <TapeTable rows={filtered} />
      </GlassCard>
    </div>
  );
}

function BatchChart({ data }: { data: { batch: string; pnlUsd: number }[] }) {
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data}>
        <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
        <XAxis dataKey="batch" tick={{ fill: '#94a3b8', fontSize: 11 }} />
        <YAxis tick={{ fill: '#94a3b8', fontSize: 11 }} />
        <Tooltip contentStyle={tooltipStyle} />
        <Bar dataKey="pnlUsd" fill="#06b6d4" radius={[4, 4, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

function SymbolChart({ data }: { data: { symbol: string; pnlUsd: number }[] }) {
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data} layout="vertical" margin={{ left: 48 }}>
        <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
        <XAxis type="number" tick={{ fill: '#94a3b8', fontSize: 10 }} />
        <YAxis
          type="category"
          dataKey="symbol"
          width={56}
          tick={{ fill: '#94a3b8', fontSize: 10 }}
        />
        <Tooltip contentStyle={tooltipStyle} />
        <Bar dataKey="pnlUsd" fill="#10b981" radius={[0, 4, 4, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

const tooltipStyle = {
  background: '#0f1623',
  border: '1px solid #334155',
  borderRadius: 8,
};

function TapeFilters({
  query,
  batch,
  wl,
  batches,
  onQuery,
  onBatch,
  onWl,
}: {
  query: string;
  batch: string;
  wl: 'all' | 'win' | 'loss';
  batches: string[];
  onQuery: (v: string) => void;
  onBatch: (v: string) => void;
  onWl: (v: 'all' | 'win' | 'loss') => void;
}) {
  return (
    <div className="flex w-full flex-col gap-2 sm:w-auto sm:flex-row">
      <input
        value={query}
        onChange={(e) => onQuery(e.target.value)}
        placeholder="Search symbol / id"
        className="rounded-lg border border-slate-600 bg-slate-900 px-3 py-1.5 text-xs text-slate-100 outline-none focus:border-cyan-500"
      />
      <select
        value={batch}
        onChange={(e) => onBatch(e.target.value)}
        className="rounded-lg border border-slate-600 bg-slate-900 px-2 py-1.5 text-xs text-slate-100"
      >
        <option value="all">All batches</option>
        {batches.map((b) => (
          <option key={b} value={b}>
            {b}
          </option>
        ))}
      </select>
      <select
        value={wl}
        onChange={(e) => onWl(e.target.value as 'all' | 'win' | 'loss')}
        className="rounded-lg border border-slate-600 bg-slate-900 px-2 py-1.5 text-xs text-slate-100"
      >
        <option value="all">All W/L</option>
        <option value="win">Wins</option>
        <option value="loss">Losses</option>
      </select>
    </div>
  );
}

function TapeTable({ rows }: { rows: TradeRow[] }) {
  return (
    <div className="max-h-[480px] overflow-auto rounded-lg border border-slate-700/80">
      <table className="w-full min-w-[880px] text-left text-xs">
        <thead className="sticky top-0 bg-[#0f1623] text-[10px] uppercase tracking-wider text-slate-500">
          <tr>
            <th className="px-3 py-2">ID</th>
            <th className="px-3 py-2">Batch</th>
            <th className="px-3 py-2">Symbol</th>
            <th className="px-3 py-2">Side</th>
            <th className="px-3 py-2">Closed (UTC)</th>
            <th className="px-3 py-2">P&L</th>
            <th className="px-3 py-2">R</th>
            <th className="px-3 py-2">Reason</th>
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 && (
            <tr>
              <td colSpan={8} className="px-3 py-6 text-center text-slate-500">
                No closed trades since the reset · tape will populate as bots log paper trades.
              </td>
            </tr>
          )}
          {rows.map((t) => (
            <tr key={t.id} className="border-t border-slate-800/80 hover:bg-slate-900/50">
              <td className="px-3 py-2 font-medium text-slate-200">{t.id}</td>
              <td className="px-3 py-2 text-slate-400">{t.batch}</td>
              <td className="px-3 py-2 text-white">{t.symbol}</td>
              <td className="px-3 py-2 capitalize text-slate-400">{t.side}</td>
              <td className="px-3 py-2 tabular-nums text-slate-400">
                {formatUtcShort(t.closedUtc)}
              </td>
              <td className="px-3 py-2">
                <PnlText value={t.pnlUsd} />
                <span className="ml-1 tabular-nums text-slate-500">
                  ({formatPct(t.pnlPct)})
                </span>
              </td>
              <td className="px-3 py-2 tabular-nums text-slate-300">{t.r.toFixed(2)}</td>
              <td className="max-w-[200px] truncate px-3 py-2 text-slate-500" title={t.reason}>
                {t.reason}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}