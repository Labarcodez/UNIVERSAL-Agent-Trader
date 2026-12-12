import { ArrowDown, ArrowUp, ChevronDown, ChevronRight, Search } from 'lucide-react';
import { Fragment, useMemo, useState } from 'react';
import { fmtMt, relative } from '../lib/time';
import type { Json, QueueEnvelope, SignalItem } from '../types/live';
import { GlassCard } from './GlassCard';

type SortKey = 'symbol' | 'side' | 'bot' | 'tag' | 'status' | 'ttl';

function sideOf(s: SignalItem): string {
  const d = (s.direction_bias ?? '').toLowerCase();
  return d || '—';
}

function levelChips(levels: Record<string, Json> | undefined): string[] {
  if (!levels) return [];
  return Object.entries(levels)
    .filter(([, v]) => typeof v === 'number' || typeof v === 'string')
    .map(([k, v]) => `${k.replace(/_/g, ' ')} ${v}`);
}

function metricChips(m: Record<string, Json> | undefined): string[] {
  if (!m) return [];
  const out: string[] = [];
  const pick: [string, string][] = [
    ['move_pct', 'move'],
    ['ah_mid_move_pct', 'AH'],
    ['rvol', 'rvol'],
    ['spread_pct', 'spread %'],
    ['spread_bps', 'spread bps'],
  ];
  for (const [k, label] of pick) {
    const v = m[k];
    if (typeof v === 'number') out.push(`${label} ${v}`);
  }
  return out;
}

function Sel({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: string[];
}) {
  return (
    <label className="flex items-center gap-1.5 text-[11px] text-slate-400">
      {label}
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-200"
      >
        <option value="all">All</option>
        {options.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
    </label>
  );
}

const STATUS_TONE: Record<string, string> = {
  watch: 'border-cyan-500/30 bg-cyan-500/10 text-cyan-300',
  actionable: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
  consumed: 'border-slate-600 bg-slate-800 text-slate-300',
  expired: 'border-slate-700 bg-slate-900 text-slate-500',
  rejected: 'border-rose-500/30 bg-rose-500/10 text-rose-300',
};

export function SignalsPanel({ queue, now }: { queue: QueueEnvelope<SignalItem> | null; now: number }) {
  const items = useMemo(() => queue?.items ?? [], [queue]);
  const [status, setStatus] = useState('all');
  const [bot, setBot] = useState('all');
  const [side, setSide] = useState('all');
  const [cls, setCls] = useState('all');
  const [q, setQ] = useState('');
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: 'ttl', dir: 1 });
  const [open, setOpen] = useState<string | null>(null);

  const uniq = (f: (s: SignalItem) => string) => [...new Set(items.map(f))].sort();

  const rows = useMemo(() => {
    const term = q.trim().toLowerCase();
    const val = (s: SignalItem, k: SortKey): string | number => {
      switch (k) {
        case 'symbol': return s.symbol;
        case 'side': return sideOf(s);
        case 'bot': return s.source_bot;
        case 'tag': return s.news_tag ?? '';
        case 'status': return s.status;
        case 'ttl': return Date.parse(s.ttl_utc) || 0;
      }
    };
    return items
      .filter((s) => status === 'all' || s.status === status)
      .filter((s) => bot === 'all' || s.source_bot === bot)
      .filter((s) => side === 'all' || sideOf(s) === side)
      .filter((s) => cls === 'all' || s.asset_class === cls)
      .filter(
        (s) =>
          !term ||
          `${s.symbol} ${s.source_bot} ${s.notes ?? ''} ${s.news_tag ?? ''}`.toLowerCase().includes(term),
      )
      .sort((a, b) => {
        const x = val(a, sort.key);
        const y = val(b, sort.key);
        const c = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y));
        return c * sort.dir || a.symbol.localeCompare(b.symbol);
      });
  }, [items, status, bot, side, cls, q, sort]);

  const head = (key: SortKey, label: string) => (
    <th className="px-3 py-2 text-left font-medium">
      <button
        type="button"
        onClick={() => setSort((s) => (s.key === key ? { key, dir: (s.dir * -1) as 1 | -1 } : { key, dir: 1 }))}
        className="inline-flex items-center gap-1 uppercase tracking-wider hover:text-slate-200"
      >
        {label}
        {sort.key === key &&
          (sort.dir === 1 ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" />)}
      </button>
    </th>
  );

  return (
    <GlassCard
      title={`Live Signals & Market Watchlist · ${items.length} active`}
      subtitle={
        queue
          ? `signals_queue.json rev ${queue.rev ?? '—'} · updated ${fmtMt(queue.updated_utc)} by ${queue.updated_by ?? '—'}`
          : 'Waiting for signals_queue.json…'
      }
    >
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2 top-1.5 h-3.5 w-3.5 text-slate-500" />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search symbol, bot, notes…"
            className="w-56 rounded-md border border-slate-700 bg-slate-900 py-1 pl-7 pr-2 text-xs text-slate-200 placeholder:text-slate-600"
          />
        </div>
        <Sel label="Status" value={status} onChange={setStatus} options={uniq((s) => s.status)} />
        <Sel label="Bot" value={bot} onChange={setBot} options={uniq((s) => s.source_bot)} />
        <Sel label="Side" value={side} onChange={setSide} options={uniq(sideOf)} />
        <Sel label="Class" value={cls} onChange={setCls} options={uniq((s) => s.asset_class)} />
        <span className="ml-auto text-[11px] text-slate-500">
          {rows.length} of {items.length} shown
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[920px] text-xs">
          <thead className="border-b border-slate-800 text-[10px] text-slate-500">
            <tr>
              <th className="w-6" />
              {head('symbol', 'Symbol')}
              {head('side', 'Side')}
              {head('bot', 'Bot')}
              {head('tag', 'Tag')}
              {head('status', 'Status')}
              <th className="px-3 py-2 text-left font-medium uppercase tracking-wider">Entry / Trigger Notes</th>
              {head('ttl', 'TTL')}
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => {
              const isOpen = open === s.id;
              const side = sideOf(s);
              const chips = [...levelChips(s.levels).slice(0, 3), ...metricChips(s.metrics).slice(0, 3)];
              const expired = Date.parse(s.ttl_utc) < now;
              return (
                <Fragment key={s.id}>
                  <tr
                    onClick={() => setOpen(isOpen ? null : s.id)}
                    className="cursor-pointer border-b border-slate-800/70 align-top hover:bg-slate-800/30"
                  >
                    <td className="pl-2 pt-2.5 text-slate-500">
                      {isOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                    </td>
                    <td className="px-3 py-2">
                      <p className="font-semibold text-white">{s.symbol}</p>
                      <p className="text-[10px] text-slate-500">{s.asset_class}</p>
                    </td>
                    <td
                      className={`px-3 py-2 font-medium uppercase ${
                        side === 'long' ? 'text-emerald-400' : side === 'short' ? 'text-rose-400' : 'text-slate-400'
                      }`}
                    >
                      {side}
                    </td>
                    <td className="px-3 py-2 text-slate-300">{s.source_bot}</td>
                    <td className="px-3 py-2 text-slate-400">{s.news_tag ?? '—'}</td>
                    <td className="px-3 py-2">
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wide ${
                          STATUS_TONE[s.status] ?? STATUS_TONE.consumed
                        }`}
                      >
                        {s.status}
                      </span>
                    </td>
                    <td className="max-w-[520px] px-3 py-2 text-slate-400">
                      {chips.length > 0 && (
                        <p className="mb-1 flex flex-wrap gap-1">
                          {chips.map((c) => (
                            <span key={c} className="rounded bg-slate-800/80 px-1.5 py-0.5 tabular-nums text-[10px] text-slate-300">
                              {c}
                            </span>
                          ))}
                        </p>
                      )}
                      <p className={isOpen ? '' : 'line-clamp-2'}>{s.notes ?? '—'}</p>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2">
                      <p className={`tabular-nums ${expired ? 'text-rose-400' : 'text-slate-200'}`}>
                        {expired ? 'expired' : relative(s.ttl_utc, now)}
                      </p>
                      <p className="text-[10px] text-slate-500">{fmtMt(s.ttl_utc)}</p>
                    </td>
                  </tr>
                  {isOpen && (
                    <tr className="border-b border-slate-800/70 bg-slate-900/40">
                      <td />
                      <td colSpan={7} className="px-3 py-2 text-[11px] text-slate-400">
                        <span className="mr-4">ID {s.id}</span>
                        <span className="mr-4">Created {fmtMt(s.created_utc)}</span>
                        {s.profile_hint && <span className="mr-4">Profile {s.profile_hint}</span>}
                        {s.priority && <span className="mr-4">Priority {s.priority}</span>}
                        {s.session && <span>Session {s.session}</span>}
                        {(levelChips(s.levels).length > 0 || metricChips(s.metrics).length > 0) && (
                          <p className="mt-1 tabular-nums text-slate-300">
                            {[...levelChips(s.levels), ...metricChips(s.metrics)].join(' · ')}
                          </p>
                        )}
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
            {rows.length === 0 && (
              <tr>
                <td colSpan={8} className="px-3 py-6 text-center text-slate-500">
                  No signals match the current filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </GlassCard>
  );
}
