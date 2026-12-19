import { useEffect, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent, ReactNode } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { CheckCircle2, ChevronLeft, ChevronRight, TriangleAlert } from 'lucide-react';
import { GlassCard } from '../components/GlassCard';
import { PnlText } from '../components/PnlText';
import { formatSignedUsd, formatUsd } from '../lib/format';
import { DENVER, fmtMt } from '../lib/time';
import {
  addDays,
  addMonths,
  buildCalendarSource,
  buildMonthGrid,
  daysInMonth,
  weekdayMon0,
} from '../lib/dailyPnl';
import type { DailyModel, GridCell, OpenPosition } from '../lib/dailyPnl';
import type { DashboardData } from '../types/dashboard';
import type { LiveFeeds, LivePrices } from '../types/live';

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const GRID_COLS = 'grid-cols-[repeat(7,minmax(0,1fr))_minmax(5.5rem,0.9fr)]';

const monthLabelFmt = new Intl.DateTimeFormat('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' });
const dayLongFmt = new Intl.DateTimeFormat('en-US', {
  weekday: 'long',
  month: 'long',
  day: 'numeric',
  year: 'numeric',
  timeZone: 'UTC',
});
const dayShortFmt = new Intl.DateTimeFormat('en-US', {
  weekday: 'short',
  month: 'short',
  day: 'numeric',
  timeZone: 'UTC',
});

function dayDate(key: string): Date {
  return new Date(`${key}T12:00:00Z`);
}

function monthOf(key: string): { year: number; month: number } {
  return { year: Number(key.slice(0, 4)), month: Number(key.slice(5, 7)) };
}

function shiftMonthKeepDay(key: string, n: number): string {
  const { year, month } = monthOf(key);
  const next = addMonths(year, month, n);
  const day = Math.min(Number(key.slice(8, 10)), daysInMonth(next.year, next.month));
  return `${String(next.year).padStart(4, '0')}-${String(next.month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
}

function Kpi({ label, sub, children }: { label: string; sub?: ReactNode; children: ReactNode }) {
  return (
    <div className="glass min-w-[140px] flex-1 rounded-xl px-4 py-3">
      <p className="text-[10px] font-medium uppercase tracking-wider text-slate-500">{label}</p>
      <div className="mt-1 text-lg font-semibold text-slate-100">{children}</div>
      {sub && <p className="mt-0.5 text-[10px] leading-snug text-slate-500">{sub}</p>}
    </div>
  );
}

function cellTone(c: GridCell): string {
  if (c.status === 'past') {
    if ((c.pnl ?? 0) > 0) return 'border-emerald-500/40 bg-emerald-500/10 hover:bg-emerald-500/20';
    if ((c.pnl ?? 0) < 0) return 'border-rose-500/40 bg-rose-500/10 hover:bg-rose-500/20';
    return 'border-slate-700/80 bg-slate-800/40 hover:bg-slate-800/70';
  }
  return 'border-dashed border-slate-800 bg-slate-900/30 hover:bg-slate-900/60';
}

function cellLabel(c: GridCell): string {
  const d = dayShortFmt.format(dayDate(c.date));
  if (c.status === 'before-reset') return `${d}: before the paper-book reset, no data`;
  if (c.status === 'future') return `${d}: future day`;
  const pnl = formatSignedUsd(c.pnl ?? 0);
  const n = c.count === 0 ? 'no closed trades' : `${c.count} closed ${c.count === 1 ? 'trade' : 'trades'}`;
  const kind = (c.pnl ?? 0) > 0 ? 'profit' : (c.pnl ?? 0) < 0 ? 'loss' : 'flat';
  return `${d}: realized ${pnl} (${kind}), ${n}`;
}

function DayCell({
  cell,
  selected,
  tabbable,
  openUnrealized,
  onSelect,
  onKey,
}: {
  cell: GridCell;
  selected: boolean;
  tabbable: boolean;
  openUnrealized: number | null;
  onSelect: (d: string) => void;
  onKey: (e: KeyboardEvent<HTMLButtonElement>, d: string) => void;
}) {
  if (cell.status === 'outside') {
    return <div role="gridcell" aria-hidden="true" className="min-h-[74px] rounded-lg bg-transparent" />;
  }
  const live = cell.status === 'past';
  const pnl = cell.pnl ?? 0;
  const pnlTone = pnl > 0 ? 'text-[var(--color-emerald)]' : pnl < 0 ? 'text-[var(--color-rose)]' : 'text-slate-300';
  return (
    <div role="gridcell" aria-selected={selected}>
      <button
        type="button"
        data-date={cell.date}
        tabIndex={tabbable ? 0 : -1}
        aria-label={cellLabel(cell)}
        aria-current={cell.isToday ? 'date' : undefined}
        onClick={() => onSelect(cell.date)}
        onKeyDown={(e) => onKey(e, cell.date)}
        className={`flex min-h-[74px] w-full flex-col justify-between rounded-lg border p-1.5 text-left outline-none transition-colors focus-visible:ring-2 focus-visible:ring-cyan-400 ${cellTone(cell)} ${
          selected ? 'ring-2 ring-amber-400/80' : cell.isToday ? 'ring-1 ring-cyan-400/70' : ''
        }`}
      >
        <span className="flex items-center justify-between text-[10px] text-slate-400">
          <span className={cell.isToday ? 'font-bold text-cyan-300' : ''}>{cell.dayOfMonth}</span>
          {cell.isToday && <span className="text-[9px] uppercase tracking-wide text-cyan-300">today</span>}
        </span>
        {live ? (
          <span className={`tabular-nums text-[13px] font-semibold leading-tight ${pnlTone}`}>{formatSignedUsd(pnl)}</span>
        ) : (
          <span className="text-[11px] text-slate-600" aria-hidden="true">
            {cell.status === 'future' ? '' : '—'}
          </span>
        )}
        <span className="flex flex-col text-[9px] leading-tight text-slate-500">
          {live && <span>{cell.count === 0 ? 'no trades' : `${cell.count} ${cell.count === 1 ? 'trade' : 'trades'}`}</span>}
          {cell.isToday && openUnrealized !== null && (
            <span className="text-amber-300">
              open {formatSignedUsd(openUnrealized)} <span className="text-amber-400/70">unrl.</span>
            </span>
          )}
        </span>
      </button>
    </div>
  );
}

function CumChart({ model }: { model: DailyModel }) {
  const pts = model.series.map((s) => ({ date: s.date.slice(5), cum: s.cum, pnl: s.pnl }));
  const last = pts.length ? pts[pts.length - 1].cum : 0;
  const allZero = pts.every((p) => p.cum === 0);
  const color = last < 0 ? '#f43f5e' : '#10b981';
  return (
    <div role="img" aria-label={`Cumulative realized P&L by day, now ${formatSignedUsd(last)}`}>
      <ResponsiveContainer width="100%" height={200}>
        <AreaChart data={pts}>
          <defs>
            <linearGradient id="calCum" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={color} stopOpacity={0.35} />
              <stop offset="100%" stopColor={color} stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
          <XAxis dataKey="date" tick={{ fill: '#94a3b8', fontSize: 10 }} minTickGap={16} />
          <YAxis
            tick={{ fill: '#94a3b8', fontSize: 10 }}
            width={56}
            domain={allZero ? [-1, 1] : ['auto', 'auto']}
            tickFormatter={(v) => formatUsd(Number(v))}
          />
          <ReferenceLine y={0} stroke="#475569" />
          <Tooltip
            contentStyle={{ background: '#0f1623', border: '1px solid #334155', borderRadius: 8 }}
            formatter={(v, name) => [formatSignedUsd(Number(v ?? 0)), name === 'cum' ? 'Cumulative realized' : 'Day']}
          />
          <Area type="monotone" dataKey="cum" stroke={color} fill="url(#calCum)" strokeWidth={2} isAnimationActive={false} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

function OpenTable({ rows }: { rows: OpenPosition[] }) {
  return (
    <div className="overflow-auto rounded-lg border border-slate-700/80">
      <table className="w-full min-w-[560px] text-left text-xs">
        <caption className="sr-only">Open positions (unrealized)</caption>
        <thead className="bg-[#0f1623] text-[10px] uppercase tracking-wider text-slate-500">
          <tr>
            <th scope="col" className="px-3 py-2">Symbol</th>
            <th scope="col" className="px-3 py-2">Side</th>
            <th scope="col" className="px-3 py-2">Bot / batch</th>
            <th scope="col" className="px-3 py-2">Entry</th>
            <th scope="col" className="px-3 py-2">Unrealized</th>
            <th scope="col" className="px-3 py-2">Basis</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((p) => (
            <tr key={p.trade.id} className="border-t border-slate-800/80">
              <td className="px-3 py-2 text-white">{p.trade.symbol}</td>
              <td className="px-3 py-2 capitalize text-slate-400">{p.trade.side}</td>
              <td className="px-3 py-2 text-slate-400">{p.trade.batch}</td>
              <td className="px-3 py-2 tabular-nums text-slate-300">{Number.isFinite(p.trade.entry) ? p.trade.entry : '—'}</td>
              <td className="px-3 py-2"><PnlText value={p.unrealized} /></td>
              <td className="px-3 py-2 text-slate-500">
                {p.source === 'live' ? `live price ${p.livePrice}` : 'book mark'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function CalendarView({
  data,
  feeds,
  now,
  livePrices,
}: {
  data: DashboardData;
  feeds: LiveFeeds;
  now: number;
  livePrices?: LivePrices;
}) {
  // the clock ticks every second; the calendar only needs minute resolution
  const nowMin = Math.floor(now / 60_000) * 60_000;
  const src = useMemo(
    () => buildCalendarSource(data, feeds.book, nowMin, livePrices),
    [data, feeds.book, nowMin, livePrices],
  );
  const model = src.model;

  const [view, setView] = useState<{ year: number; month: number }>(() => monthOf(model.today));
  const [selected, setSelected] = useState<string>(model.today);
  const focusPending = useRef(false);
  const gridRef = useRef<HTMLDivElement>(null);

  const grid = useMemo(() => buildMonthGrid(model, view.year, view.month), [model, view.year, view.month]);

  const selectedInView = selected.slice(0, 7) === `${String(view.year).padStart(4, '0')}-${String(view.month).padStart(2, '0')}`;
  const tabDate = selectedInView
    ? selected
    : `${String(view.year).padStart(4, '0')}-${String(view.month).padStart(2, '0')}-01`;

  useEffect(() => {
    if (!focusPending.current) return;
    focusPending.current = false;
    gridRef.current?.querySelector<HTMLButtonElement>(`button[data-date="${selected}"]`)?.focus();
  }, [selected, view]);

  const goTo = (date: string, focus: boolean) => {
    setSelected(date);
    setView(monthOf(date));
    focusPending.current = focus;
  };

  const onKey = (e: KeyboardEvent<HTMLButtonElement>, date: string) => {
    let target: string | null = null;
    switch (e.key) {
      case 'ArrowLeft': target = addDays(date, -1); break;
      case 'ArrowRight': target = addDays(date, 1); break;
      case 'ArrowUp': target = addDays(date, -7); break;
      case 'ArrowDown': target = addDays(date, 7); break;
      case 'Home': target = addDays(date, -weekdayMon0(date)); break;
      case 'End': target = addDays(date, 6 - weekdayMon0(date)); break;
      case 'PageUp': target = shiftMonthKeepDay(date, -1); break;
      case 'PageDown': target = shiftMonthKeepDay(date, 1); break;
      default: return;
    }
    e.preventDefault();
    goTo(target, true);
  };

  const todayOpen = model.open.length > 0 ? model.unrealized : null;
  const book = src.book;
  const rec = model.reconciliation;
  const selAgg = model.days.get(selected);
  const selStatus =
    selected < model.startDay ? 'before-reset' : selected > model.today && !selAgg ? 'future' : 'past';
  const resetLabel = data.meta.resetUtc ? fmtMt(data.meta.resetUtc) : model.startDay;

  const botName = (batch: string): string | null => {
    for (const b of data.bots) {
      const list = (b as { batches?: string[] }).batches;
      if (list?.includes(batch) || b.batch === batch) return b.name;
    }
    return null;
  };

  return (
    <div className="space-y-4">
      {/* source / honesty strip */}
      <div className="glass rounded-xl px-4 py-3 text-xs text-slate-400">
        <p>
          <span className="font-medium text-slate-200">
            {src.kind === 'github-book' ? 'Book from GitHub main (cached by GitHub up to 5 min)' : 'Bundled snapshot (offline fallback)'}
          </span>
          {' · '}
          {model.closedCount} closed / {model.open.length} open
          {book && (
            <>
              {' · '}
              <span className={book.malformed > 0 ? 'font-medium text-amber-300' : ''}>
                {book.malformed} malformed row{book.malformed === 1 ? '' : 's'} skipped
              </span>
            </>
          )}
          {' · '}days are America/Denver calendar days · P&amp;L is net of costs as recorded in the book · start equity{' '}
          {formatUsd(model.startingEquity)}
        </p>
        {src.kind === 'bundled' && (
          <p className="mt-1 text-slate-500">Live book not loaded yet (or the fetch failed): showing the data bundled with this deploy.</p>
        )}
        {book && book.missingColumns.length > 0 && (
          <p className="mt-1 text-amber-300">
            Book is missing required column(s): {book.missingColumns.join(', ')}. No trades could be read.
          </p>
        )}
        {book?.unterminatedQuote && <p className="mt-1 text-amber-300">The book ends inside an open quote; its last row was not trusted.</p>}
        {book && book.malformedDetails.length > 0 && (
          <details className="mt-1 text-slate-500">
            <summary className="cursor-pointer text-amber-300/90">Which rows were skipped</summary>
            <ul className="mt-1 list-disc pl-5">
              {book.malformedDetails.map((m) => (
                <li key={`${m.line}-${m.reason}`}>line {m.line}: {m.reason}</li>
              ))}
            </ul>
          </details>
        )}
        {model.closedCount === 0 && (
          <p className="mt-1 text-slate-300">
            No closed trades yet since the reset ({resetLabel}). Every day shows $0.00 until a paper trade closes.
          </p>
        )}
      </div>

      {/* KPI strip */}
      <div className="flex flex-wrap gap-2">
        <Kpi label="Total realized">
          <PnlText value={model.realized} className="text-lg font-semibold" />
        </Kpi>
        <Kpi
          label="Unrealized (open)"
          sub={
            model.open.length === 0
              ? 'no open positions'
              : `${model.open.length} open · ${model.open.some((o) => o.source === 'live') ? 'live prices' : 'book marks'}`
          }
        >
          <PnlText value={model.unrealized} className="text-lg font-semibold" />
        </Kpi>
        <Kpi label="Paper equity" sub="start + realized + unrealized">
          <span className="tabular-nums">{formatUsd(model.equity)}</span>
        </Kpi>
        <Kpi label="Best day" sub={model.bestDay ? dayShortFmt.format(dayDate(model.bestDay.date)) : 'no closed trades'}>
          {model.bestDay ? <PnlText value={model.bestDay.pnl} className="text-lg font-semibold" /> : <span className="text-slate-500">—</span>}
        </Kpi>
        <Kpi label="Worst day" sub={model.worstDay ? dayShortFmt.format(dayDate(model.worstDay.date)) : 'no closed trades'}>
          {model.worstDay ? <PnlText value={model.worstDay.pnl} className="text-lg font-semibold" /> : <span className="text-slate-500">—</span>}
        </Kpi>
        <Kpi label="Win / lose / flat days" sub={`${model.tradingDays} trading days of ${model.elapsedDays} elapsed`}>
          <span className="tabular-nums text-base">
            <span className="text-[var(--color-emerald)]">{model.winningDays}W</span>
            {' / '}
            <span className="text-[var(--color-rose)]">{model.losingDays}L</span>
            {' / '}
            <span className="text-slate-300">{model.flatDays}F</span>
          </span>
        </Kpi>
        <Kpi
          label="Avg per trading day"
          sub={model.avgPerElapsedDay === null ? undefined : `${formatSignedUsd(model.avgPerElapsedDay)} per calendar day`}
        >
          {model.avgPerTradingDay === null ? (
            <span className="text-slate-500">—</span>
          ) : (
            <PnlText value={model.avgPerTradingDay} className="text-lg font-semibold" />
          )}
        </Kpi>
        <Kpi label="Max drawdown" sub="daily closes, realized only">
          <span className={`tabular-nums ${model.maxDrawdownUsd < 0 ? 'text-[var(--color-rose)]' : 'text-slate-300'}`}>
            {model.maxDrawdownUsd < 0 ? `-${formatUsd(Math.abs(model.maxDrawdownUsd))}` : formatUsd(0)}
            <span className="ml-1.5 text-xs">({model.maxDrawdownPct.toFixed(2)}%)</span>
          </span>
        </Kpi>
      </div>

      {/* reconciliation */}
      <div
        role={rec.ok ? 'status' : 'alert'}
        className={`flex items-start gap-2 rounded-xl border px-4 py-2.5 text-xs ${
          rec.ok ? 'border-emerald-500/30 bg-emerald-500/5 text-emerald-200' : 'border-amber-500/50 bg-amber-500/10 text-amber-200'
        }`}
      >
        {rec.ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" /> : <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />}
        <div>
          {rec.ok ? (
            <p>
              <span className="font-semibold">Reconciled.</span> Sum of daily realized {formatSignedUsd(rec.sumDaily)} = sum of closed rows{' '}
              {formatSignedUsd(rec.sumClosed)}
              {rec.expected !== null ? ` = ${rec.expectedLabel} ${formatSignedUsd(rec.expected)}` : ' (the book has no cum_pnl_usd to compare)'} (within 1 cent).
            </p>
          ) : (
            <>
              <p className="font-semibold">Reconciliation FAILED. Do not trust these totals until the book is checked.</p>
              <ul className="mt-1 list-disc pl-5">
                {rec.issues.map((i) => (
                  <li key={i}>{i}</li>
                ))}
              </ul>
            </>
          )}
          {src.bundledMismatches.length > 0 && (
            <ul className="mt-1 list-disc pl-5 text-amber-200">
              {src.bundledMismatches.map((m) => (
                <li key={m}>Bundled dailyPnl disagrees: {m}</li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        {/* month grid */}
        <GlassCard
          title={monthLabelFmt.format(new Date(Date.UTC(view.year, view.month - 1, 1)))}
          subtitle={`Realized P&L by day (Mountain Time) · month ${formatSignedUsd(grid.total)} · ${grid.count} closed ${grid.count === 1 ? 'trade' : 'trades'}`}
          action={
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                aria-label="Previous month"
                onClick={() => setView((v) => addMonths(v.year, v.month, -1))}
                className="rounded-lg border border-slate-600 bg-slate-900 p-1.5 text-slate-200 hover:border-cyan-500 focus-visible:ring-2 focus-visible:ring-cyan-400"
              >
                <ChevronLeft className="h-4 w-4" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => goTo(model.today, false)}
                className="rounded-lg border border-slate-600 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 hover:border-cyan-500 focus-visible:ring-2 focus-visible:ring-cyan-400"
              >
                Today
              </button>
              <button
                type="button"
                aria-label="Next month"
                onClick={() => setView((v) => addMonths(v.year, v.month, 1))}
                className="rounded-lg border border-slate-600 bg-slate-900 p-1.5 text-slate-200 hover:border-cyan-500 focus-visible:ring-2 focus-visible:ring-cyan-400"
              >
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          }
        >
          <div className="overflow-x-auto">
            <div
              ref={gridRef}
              role="grid"
              aria-label={`Profit calendar, ${monthLabelFmt.format(new Date(Date.UTC(view.year, view.month - 1, 1)))}. Arrow keys move between days, Page Up and Page Down change month.`}
              className="min-w-[620px] space-y-1"
            >
              <div role="row" className={`grid ${GRID_COLS} gap-1`}>
                {WEEKDAYS.map((w) => (
                  <div key={w} role="columnheader" className="px-1 pb-1 text-center text-[10px] font-medium uppercase tracking-wider text-slate-500">
                    {w}
                  </div>
                ))}
                <div role="columnheader" className="px-1 pb-1 text-center text-[10px] font-medium uppercase tracking-wider text-slate-500">
                  Week
                </div>
              </div>
              {grid.weeks.map((w) => (
                <div role="row" key={w.cells[0].date} className={`grid ${GRID_COLS} gap-1`}>
                  {w.cells.map((c) => (
                    <DayCell
                      key={c.date}
                      cell={c}
                      selected={c.date === selected}
                      tabbable={c.date === tabDate}
                      openUnrealized={todayOpen}
                      onSelect={(d) => goTo(d, false)}
                      onKey={onKey}
                    />
                  ))}
                  <div
                    role="gridcell"
                    aria-label={w.total === null ? 'Week total: no data' : `Week total ${formatSignedUsd(w.total)}, ${w.count} trades`}
                    className="flex min-h-[74px] flex-col items-center justify-center rounded-lg border border-slate-800 bg-slate-900/50 p-1.5 text-center"
                  >
                    {w.total === null ? (
                      <span className="text-[11px] text-slate-600">—</span>
                    ) : (
                      <>
                        <PnlText value={w.total} className="text-[13px] font-semibold" />
                        <span className="text-[9px] text-slate-500">{w.count} {w.count === 1 ? 'trade' : 'trades'}</span>
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/80 pt-3 text-xs">
            <span className="text-slate-400">
              Month total <PnlText value={grid.total} className="ml-1 text-sm font-semibold" />
              <span className="ml-2 text-slate-500">{grid.tradingDays} trading {grid.tradingDays === 1 ? 'day' : 'days'}</span>
            </span>
            <span className="text-[10px] text-slate-500">
              Weekly totals count only days inside this month. Greyed days are before the reset or in the future. Open P&amp;L is never included.
            </span>
          </div>
        </GlassCard>

        {/* cumulative chart */}
        <GlassCard
          title="Cumulative realized P&L"
          subtitle={`By day since ${model.startDay} · excludes open positions`}
        >
          <CumChart model={model} />
          {model.closedCount === 0 && <p className="mt-2 text-xs text-slate-500">Flat at $0.00: no closed trades yet.</p>}
        </GlassCard>
      </div>

      {/* day detail */}
      <GlassCard
        title={dayLongFmt.format(dayDate(selected))}
        subtitle={
          selStatus === 'before-reset'
            ? `Before the paper-book reset (${resetLabel}): no data`
            : selStatus === 'future'
              ? 'Future day: nothing to show yet'
              : `Realized ${formatSignedUsd(selAgg?.pnl ?? 0)} · ${selAgg?.count ?? 0} closed ${selAgg?.count === 1 ? 'trade' : 'trades'}${selAgg ? ` · ${selAgg.wins}W ${selAgg.losses}L ${selAgg.flat}F` : ''}`
        }
      >
        {selStatus === 'past' && !selAgg && (
          <p className="text-sm text-slate-400">
            {model.closedCount === 0 ? 'No closed trades yet.' : 'No closed trades on this day.'} Realized P&amp;L: $0.00.
          </p>
        )}
        {selAgg && (
          <div className="overflow-auto rounded-lg border border-slate-700/80">
            <table className="w-full min-w-[720px] text-left text-xs">
              <caption className="sr-only">Closed trades on {selected}</caption>
              <thead className="bg-[#0f1623] text-[10px] uppercase tracking-wider text-slate-500">
                <tr>
                  <th scope="col" className="px-3 py-2">Closed (MT)</th>
                  <th scope="col" className="px-3 py-2">Symbol</th>
                  <th scope="col" className="px-3 py-2">Side</th>
                  <th scope="col" className="px-3 py-2">Bot / batch</th>
                  <th scope="col" className="px-3 py-2">R</th>
                  <th scope="col" className="px-3 py-2">P&amp;L</th>
                  <th scope="col" className="px-3 py-2">Reason</th>
                </tr>
              </thead>
              <tbody>
                {selAgg.trades.map((t, i) => {
                  const bot = botName(t.batch);
                  return (
                    <tr key={`${t.id}-${i}`} className="border-t border-slate-800/80 hover:bg-slate-900/50">
                      <td className="px-3 py-2 text-slate-400">{fmtMt(t.closedUtc, false)}</td>
                      <td className="px-3 py-2 text-white">{t.symbol}</td>
                      <td className="px-3 py-2 capitalize text-slate-400">{t.side}</td>
                      <td className="px-3 py-2 text-slate-400">{bot ? `${bot} · ${t.batch}` : t.batch || '—'}</td>
                      <td className="px-3 py-2 tabular-nums text-slate-300">{t.r === null ? '—' : t.r.toFixed(2)}</td>
                      <td className="px-3 py-2"><PnlText value={t.pnlUsd} /></td>
                      <td className="max-w-[320px] truncate px-3 py-2 text-slate-500" title={t.reason}>{t.reason || '—'}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {selected === model.today && model.open.length > 0 && (
          <div className="mt-4">
            <h4 className="mb-2 text-xs font-semibold text-slate-200">
              Open positions · unrealized {formatSignedUsd(model.unrealized)} (not part of any day's realized total)
            </h4>
            <OpenTable rows={model.open} />
          </div>
        )}
        <p className="mt-3 text-[10px] text-slate-600">Time zone {DENVER}. Daily realized = sum of pnl_usd of closed rows, grouped by close date in Mountain Time.</p>
      </GlassCard>
    </div>
  );
}
