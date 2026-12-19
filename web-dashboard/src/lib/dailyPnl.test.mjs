// Run: node --experimental-strip-types --test src/lib/dailyPnl.test.mjs
// All fixtures below are made up and live only inside this test.
import test from 'node:test';
import assert from 'node:assert/strict';
import { parseCsvText } from './csv.ts';
import {
  parseBook,
  buildDailyModel,
  buildMonthGrid,
  buildCalendarSource,
  dayKey,
  openUnrealized,
  baseSymbol,
  addMonths,
} from './dailyPnl.ts';

const HEADER = 'id,batch,asset_class,symbol,side,status,opened_utc,closed_utc,entry,mark_or_exit,qty,pnl_usd,r,reason,pnl_pct,cum_pnl_usd,seq';

function row(o) {
  const d = {
    id: 'T1', batch: 'AP', asset_class: 'crypto', symbol: 'BTC-USD', side: 'long', status: 'closed',
    opened_utc: '2026-12-12T10:00:00Z', closed_utc: '', entry: '100', mark_or_exit: '101', qty: '1',
    pnl_usd: '0', r: '0', reason: 'tp', pnl_pct: '0', cum_pnl_usd: '', seq: '',
    ...o,
  };
  return [d.id, d.batch, d.asset_class, d.symbol, d.side, d.status, d.opened_utc, d.closed_utc, d.entry,
    d.mark_or_exit, d.qty, d.pnl_usd, d.r, d.reason, d.pnl_pct, d.cum_pnl_usd, d.seq].join(',');
}
const book = (...rows) => [HEADER, ...rows].join('\n') + '\n';
const NOW = Date.parse('2026-12-20T18:00:00Z'); // 11:00 MST on 2026-12-20
const OPTS = { now: NOW, startingEquity: 10000, resetUtc: '2026-12-11T23:33:43Z' };

test('empty (header-only) book: zero everything, no fake data, reconciles', () => {
  const p = parseBook(HEADER + '\n');
  assert.equal(p.trades.length, 0);
  assert.equal(p.malformed, 0);
  assert.deepEqual(p.missingColumns, []);
  const m = buildDailyModel(p.trades, OPTS);
  assert.equal(m.closedCount, 0);
  assert.equal(m.realized, 0);
  assert.equal(m.unrealized, 0);
  assert.equal(m.equity, 10000);
  assert.equal(m.bestDay, null);
  assert.equal(m.avgPerTradingDay, null);
  assert.equal(m.tradingDays, 0);
  assert.equal(m.startDay, '2026-12-11'); // reset 16:33 MST on Dec 11
  assert.equal(m.today, '2026-12-20');
  assert.equal(m.series.length, 10);
  assert.ok(m.series.every((s) => s.pnl === 0 && s.cum === 0));
  assert.equal(m.maxDrawdownUsd, 0);
  assert.equal(m.reconciliation.ok, true);
});

test('missing text or header is reported, not crashed', () => {
  assert.ok(parseBook(null).missingColumns.length > 0);
  assert.ok(parseBook('a,b\n1,2\n').missingColumns.includes('pnl_usd'));
});

test('23:59 MT and 00:01 MT land on different days (UTC dates may match)', () => {
  // MST = UTC-7. 2026-12-14 23:59 MT = 2026-12-15T06:59Z ; 2026-12-15 00:01 MT = 2026-12-15T07:01Z (same UTC date)
  const p = parseBook(book(
    row({ id: 'A', closed_utc: '2026-12-15T06:59:00Z', pnl_usd: '10.00' }),
    row({ id: 'B', closed_utc: '2026-12-15T07:01:00Z', pnl_usd: '-4.00' }),
  ));
  const m = buildDailyModel(p.trades, OPTS);
  assert.equal(m.days.get('2026-12-14').pnl, 10);
  assert.equal(m.days.get('2026-12-15').pnl, -4);
  assert.equal(m.days.size, 2);
});

test('DST boundaries: 2027-03-14 (spring forward) and 2026-11-01 (fall back)', () => {
  const z = (iso) => dayKey(Date.parse(iso), 'America/Denver');
  // 2026-11-01: MDT (UTC-6) until 02:00, then MST (UTC-7)
  assert.equal(z('2026-11-01T05:59:59Z'), '2026-10-31');
  assert.equal(z('2026-11-01T06:00:00Z'), '2026-11-01');
  assert.equal(z('2026-11-02T06:59:59Z'), '2026-11-01'); // 25-hour day ends at 07:00Z
  assert.equal(z('2026-11-02T07:00:00Z'), '2026-11-02');
  // 2027-03-14: MST (UTC-7) until 02:00, then MDT (UTC-6)
  assert.equal(z('2027-03-14T06:59:59Z'), '2027-03-13');
  assert.equal(z('2027-03-14T07:00:00Z'), '2027-03-14');
  assert.equal(z('2027-03-15T05:59:59Z'), '2027-03-14'); // 23-hour day ends at 06:00Z
  assert.equal(z('2027-03-15T06:00:00Z'), '2027-03-15');

  const p = parseBook(book(
    row({ id: 'S1', closed_utc: '2027-03-15T05:59:59Z', pnl_usd: '3.50' }),
    row({ id: 'S2', closed_utc: '2027-03-15T06:00:00Z', pnl_usd: '1.25' }),
    row({ id: 'F1', closed_utc: '2026-11-02T06:59:59Z', pnl_usd: '2.00' }),
    row({ id: 'F2', closed_utc: '2026-11-02T07:00:00Z', pnl_usd: '-1.00' }),
  ));
  const m = buildDailyModel(p.trades, { now: Date.parse('2027-03-20T12:00:00Z'), resetUtc: '2026-11-01T00:00:00Z' });
  assert.equal(m.days.get('2027-03-14').pnl, 3.5);
  assert.equal(m.days.get('2027-03-15').pnl, 1.25);
  assert.equal(m.days.get('2026-11-01').pnl, 2);
  assert.equal(m.days.get('2026-11-02').pnl, -1);
});

test('shorts and longs: pnl_usd is summed as recorded; counts and win/loss days', () => {
  const p = parseBook(book(
    row({ id: 'L1', side: 'long', closed_utc: '2026-12-12T18:00:00Z', pnl_usd: '12.40', r: '1.2' }),
    row({ id: 'S1', side: 'short', symbol: 'ETH-USD', closed_utc: '2026-12-12T20:00:00Z', pnl_usd: '-5.15', r: '-0.5' }),
    row({ id: 'S2', side: 'short', symbol: 'ETH-USD', closed_utc: '2026-12-13T20:00:00Z', pnl_usd: '-2.00' }),
    row({ id: 'L2', side: 'long', closed_utc: '2026-12-14T20:00:00Z', pnl_usd: '0' }),
  ));
  const m = buildDailyModel(p.trades, OPTS);
  const d12 = m.days.get('2026-12-12');
  assert.equal(d12.pnl, 7.25);
  assert.equal(d12.count, 2);
  assert.equal(d12.wins, 1);
  assert.equal(d12.losses, 1);
  assert.equal(m.realized, 5.25);
  assert.equal(m.winningDays, 1);
  assert.equal(m.losingDays, 1);
  assert.equal(m.flatDays, 1);
  assert.equal(m.tradingDays, 3);
  assert.equal(m.bestDay.date, '2026-12-12');
  assert.equal(m.worstDay.date, '2026-12-13');
  assert.equal(m.avgPerTradingDay, 1.75);
  assert.equal(m.equity, 10005.25);
  // daily closes: 7.25, 5.25, 5.25 ... max drawdown from the 7.25 peak
  assert.equal(m.maxDrawdownUsd, -2);
});

test('open positions never enter a day\'s realized figure; live prices drive crypto unrealized', () => {
  const p = parseBook(book(
    row({ id: 'C1', closed_utc: '2026-12-12T18:00:00Z', pnl_usd: '10', cum_pnl_usd: '10', seq: '1' }),
    row({ id: 'O1', status: 'open', closed_utc: '', symbol: 'BTC-USD', side: 'long', entry: '100', qty: '2', mark_or_exit: '101', pnl_usd: '2' }),
    row({ id: 'O2', status: 'open', closed_utc: '', symbol: 'ETH-USD', side: 'short', entry: '50', qty: '4', mark_or_exit: '49', pnl_usd: '4' }),
    row({ id: 'O3', status: 'open', closed_utc: '', asset_class: 'equity', symbol: 'SPY', side: 'long', entry: '400', qty: '1', mark_or_exit: '401', pnl_usd: '1' }),
  ));
  const live = { BTC: { price: 110, ts: NOW - 60_000 }, ETH: { price: 45, ts: NOW - 60_000 }, SPY: { price: 999, ts: NOW } };
  const m = buildDailyModel(p.trades, { ...OPTS, livePrices: live });
  assert.equal(m.realized, 10);
  assert.equal(m.days.get('2026-12-12').pnl, 10);
  assert.equal(m.days.get('2026-12-12').count, 1);
  const byId = Object.fromEntries(m.open.map((o) => [o.trade.id, o]));
  assert.equal(byId.O1.unrealized, 20); // long: (110-100)*2
  assert.equal(byId.O1.source, 'live');
  assert.equal(byId.O2.unrealized, 20); // short: (50-45)*4
  assert.equal(byId.O3.unrealized, 1); // equities use the book value, never livePrices
  assert.equal(byId.O3.source, 'book');
  assert.equal(m.unrealized, 41);
  assert.equal(m.equity, 10051);
  // stale or missing live price falls back to the book
  const stale = openUnrealized(p.trades.find((t) => t.id === 'O1'), { BTC: { price: 110, ts: NOW - 3_600_000 } }, NOW);
  assert.equal(stale.unrealized, 2);
  assert.equal(stale.source, 'book');
  assert.equal(openUnrealized(p.trades.find((t) => t.id === 'O1'), null, NOW).unrealized, 2);
  assert.equal(baseSymbol('btc/usd'), 'BTC');
  assert.equal(baseSymbol('SOL-USDT'), 'SOL');
  assert.equal(baseSymbol('SPY'), 'SPY');
});

test('CSV parsing: BOM, CRLF, quoted commas, escaped quotes, embedded newline, blank lines', () => {
  const t = parseCsvText('\ufeffa,b,c\r\n1,"x,y",3\r\n\r\n"q ""z""","line1\nline2",9\r\n');
  assert.deepEqual(t.header, ['a', 'b', 'c']);
  assert.deepEqual(t.records, [['1', 'x,y', '3'], ['q "z"', 'line1\nline2', '9']]);

  const text = '\ufeff' + [HEADER,
    row({ id: 'Q1', closed_utc: '2026-12-12T18:00:00Z', pnl_usd: '5.5', reason: '"stop, then bounce"' }),
  ].join('\r\n') + '\r\n';
  const p = parseBook(text);
  assert.equal(p.malformed, 0);
  assert.equal(p.trades.length, 1);
  assert.equal(p.trades[0].reason, 'stop, then bounce');
  assert.equal(p.trades[0].pnlUsd, 5.5);
});

test('malformed rows are skipped and counted, not silently summed', () => {
  const text = book(
    row({ id: 'OK1', closed_utc: '2026-12-12T18:00:00Z', pnl_usd: '4' }),
    'short,row,only', // wrong column count
    row({ id: 'BAD1', closed_utc: '2026-12-12T19:00:00Z', pnl_usd: 'abc' }), // non numeric pnl
    row({ id: 'BAD2', status: 'pending', pnl_usd: '1' }), // unknown status
    row({ id: 'OK2', closed_utc: '2026-12-12T20:00:00Z', pnl_usd: '-1' }),
  );
  const p = parseBook(text);
  assert.equal(p.trades.length, 2);
  assert.equal(p.malformed, 3);
  assert.equal(p.malformedDetails.length, 3);
  assert.equal(buildDailyModel(p.trades, OPTS).realized, 3);
});

test('reconciliation passes when cum_pnl_usd matches and fails when it does not', () => {
  const good = parseBook(book(
    row({ id: 'A', closed_utc: '2026-12-12T18:00:00Z', pnl_usd: '10.10', cum_pnl_usd: '10.10', seq: '1' }),
    row({ id: 'B', closed_utc: '2026-12-13T18:00:00Z', pnl_usd: '-3.05', cum_pnl_usd: '7.05', seq: '2' }),
  ));
  const ok = buildDailyModel(good.trades, OPTS).reconciliation;
  assert.equal(ok.ok, true);
  assert.equal(ok.expected, 7.05);

  // within one cent still passes
  const near = parseBook(book(row({ id: 'A', closed_utc: '2026-12-12T18:00:00Z', pnl_usd: '10', cum_pnl_usd: '10.01', seq: '1' })));
  assert.equal(buildDailyModel(near.trades, OPTS).reconciliation.ok, true);

  // ledger says 9.00 but rows sum to 7.05
  const bad = parseBook(book(
    row({ id: 'A', closed_utc: '2026-12-12T18:00:00Z', pnl_usd: '10.10', cum_pnl_usd: '10.10', seq: '1' }),
    row({ id: 'B', closed_utc: '2026-12-13T18:00:00Z', pnl_usd: '-3.05', cum_pnl_usd: '9.00', seq: '2' }),
  ));
  const r = buildDailyModel(bad.trades, OPTS).reconciliation;
  assert.equal(r.ok, false);
  assert.ok(r.issues.length >= 1);

  // a closed row with an unparseable close time cannot be placed on a day -> must fail loudly
  const undated = parseBook(book(
    row({ id: 'A', closed_utc: '2026-12-12T18:00:00Z', pnl_usd: '1' }),
    row({ id: 'U', closed_utc: 'not-a-date', pnl_usd: '2' }),
  ));
  const u = buildDailyModel(undated.trades, OPTS);
  assert.equal(u.reconciliation.ok, false);
  assert.equal(u.reconciliation.undatedClosed, 1);
  assert.equal(u.realized, 1);
});

test('latest seq decides the expected cumulative even when rows are out of order', () => {
  const p = parseBook(book(
    row({ id: 'B', closed_utc: '2026-12-13T18:00:00Z', pnl_usd: '-3', cum_pnl_usd: '7', seq: '2' }),
    row({ id: 'A', closed_utc: '2026-12-12T18:00:00Z', pnl_usd: '10', cum_pnl_usd: '10', seq: '1' }),
  ));
  const r = buildDailyModel(p.trades, OPTS).reconciliation;
  assert.equal(r.expected, 7);
  assert.equal(r.ok, true);
});

test('month grid: Monday-first, month with no trades, weekly and month totals, status of cells', () => {
  const p = parseBook(book(
    row({ id: 'A', closed_utc: '2026-12-14T18:00:00Z', pnl_usd: '10' }), // Mon Dec 14
    row({ id: 'B', closed_utc: '2026-12-16T18:00:00Z', pnl_usd: '-4' }), // Wed Dec 16
    row({ id: 'C', closed_utc: '2026-12-19T18:00:00Z', pnl_usd: '1.5' }), // Sat Dec 19
  ));
  const m = buildDailyModel(p.trades, OPTS);
  const g = buildMonthGrid(m, 2026, 12);
  // Dec 1 2026 is a Tuesday -> first row starts Mon Nov 30
  assert.equal(g.weeks[0].cells[0].date, '2026-11-30');
  assert.equal(g.weeks[0].cells[0].status, 'outside');
  assert.equal(g.weeks[0].cells[1].date, '2026-12-01');
  assert.equal(g.weeks[0].cells[1].status, 'before-reset');
  assert.equal(g.weeks[0].total, null);
  const cell = (d) => g.weeks.flatMap((w) => w.cells).find((c) => c.date === d);
  assert.equal(cell('2026-12-11').status, 'past'); // reset day
  assert.equal(cell('2026-12-14').pnl, 10);
  assert.equal(cell('2026-12-15').pnl, 0);
  assert.equal(cell('2026-12-15').count, 0);
  assert.equal(cell('2026-12-21').status, 'future');
  assert.equal(cell('2026-12-21').pnl, null);
  assert.equal(cell('2026-12-20').isToday, true);
  const wk = g.weeks.find((w) => w.cells.some((c) => c.date === '2026-12-14'));
  assert.equal(wk.total, 7.5);
  assert.equal(g.total, 7.5);
  assert.equal(g.count, 3);
  assert.equal(g.tradingDays, 3);
  assert.equal(g.weeks.reduce((s, w) => s + (w.total ?? 0), 0), g.total);

  // a month with no trades and entirely before the reset
  const nov = buildMonthGrid(m, 2026, 11);
  assert.equal(nov.total, 0);
  assert.equal(nov.count, 0);
  assert.ok(nov.weeks.every((w) => w.total === null));
  // a month in the future
  const jan = buildMonthGrid(m, 2027, 1);
  assert.equal(jan.total, 0);
  assert.ok(jan.weeks.every((w) => w.total === null));
  // a live month with no trades: zeros, not nulls
  const empty = buildDailyModel([], OPTS);
  const eg = buildMonthGrid(empty, 2026, 12);
  assert.equal(eg.total, 0);
  assert.equal(eg.weeks.flatMap((w) => w.cells).find((c) => c.date === '2026-12-15').pnl, 0);
  assert.deepEqual(addMonths(2026, 12, 1), { year: 2027, month: 1 });
  assert.deepEqual(addMonths(2026, 1, -1), { year: 2025, month: 12 });
});

test('bundled fallback: empty snapshot, and cross-check against bundled dailyPnl', () => {
  const data = {
    meta: { startingEquity: 10000, resetUtc: '2026-12-11T23:33:43Z' },
    kpis: { realizedPnl: 5 },
    trades: [{
      id: 'X', batch: 'AP', assetClass: 'crypto', symbol: 'BTC-USD', side: 'long',
      openedUtc: '2026-12-12T10:00:00Z', closedUtc: '2026-12-12T18:00:00Z',
      entry: 1, exit: 2, qty: 1, pnlUsd: 5, pnlPct: 1, r: 1, reason: 'tp', win: true,
    }],
    positions: [],
    dailyPnl: [{ date: '2026-12-12', pnlUsd: 5, trades: 1 }],
  };
  const a = buildCalendarSource(data, null, NOW);
  assert.equal(a.kind, 'bundled');
  assert.equal(a.model.reconciliation.ok, true);
  assert.deepEqual(a.bundledMismatches, []);
  const b = buildCalendarSource({ ...data, dailyPnl: [{ date: '2026-12-12', pnlUsd: 9, trades: 1 }] }, null, NOW);
  assert.equal(b.bundledMismatches.length, 1);
  const c = buildCalendarSource({ ...data, kpis: { realizedPnl: 6 } }, null, NOW);
  assert.equal(c.model.reconciliation.ok, false);
  const d = buildCalendarSource(data, HEADER + '\n', NOW); // live (empty) book wins over the bundle
  assert.equal(d.kind, 'github-book');
  assert.equal(d.model.closedCount, 0);
});

test('review fixes: unknown side, duplicate id, blank open pnl, pre-reset and far-future closes', () => {
  const text = book(
    row({ id: 'A', closed_utc: '2026-12-15T18:00:00Z', pnl_usd: '20', seq: '1', cum_pnl_usd: '20' }),
    row({ id: 'B', side: 'sell', closed_utc: '2026-12-15T19:00:00Z', pnl_usd: '5' }),          // unknown side -> malformed
    row({ id: 'A', closed_utc: '2026-12-15T20:00:00Z', pnl_usd: '20' }),                       // duplicate id -> malformed
    row({ id: 'C', status: 'open', closed_utc: '', pnl_usd: '' }),                             // open, blank pnl -> kept, 0
    row({ id: 'D', closed_utc: '2026-12-05T18:00:00Z', pnl_usd: '99' }),                       // before the reset
    row({ id: 'E', closed_utc: '9999-12-31T00:00:00Z', pnl_usd: '7' }),                        // far future
  );
  const p = parseBook(text);
  assert.equal(p.malformed, 2);
  assert.equal(p.trades.length, 4);
  const m = buildDailyModel(p.trades, OPTS);
  assert.equal(m.realized, 20, 'only trade A counts: D is pre-reset, E is not placeable');
  assert.equal(m.series.length < 40, true, 'a year-9999 close must not stretch the calendar');
  assert.equal(m.reconciliation.undatedClosed, 1);
  assert.equal(m.reconciliation.ok, false, 'an unplaceable close must trip the reconciliation warning');
  assert.equal(m.open.length, 1);
  assert.equal(m.startDay, '2026-12-11');
});
