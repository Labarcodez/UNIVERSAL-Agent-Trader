/**
 * Generates public/data/dashboard_data.json from claude/paper-trade-book.csv.
 * Run: node scripts/generate-dashboard-data.mjs
 */
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(__dirname, '../..');
const CSV_PATH = join(ROOT, 'claude/paper-trade-book.csv');
const OUT_DIR = join(__dirname, '../public/data');
const OUT_PATH = join(OUT_DIR, 'dashboard_data.json');
const BUNDLE_PATH = join(__dirname, '../src/data/dashboard_data.json');

const STARTING_EQUITY = 10_000;

function parseCsv(text) {
  const lines = text.trim().split('\n');
  const header = lines[0].split(',');
  const rows = [];
  for (let i = 1; i < lines.length; i++) {
    const line = lines[i];
    const cells = [];
    let cur = '';
    let inQuotes = false;
    for (let j = 0; j < line.length; j++) {
      const ch = line[j];
      if (ch === '"') {
        inQuotes = !inQuotes;
        continue;
      }
      if (ch === ',' && !inQuotes) {
        cells.push(cur);
        cur = '';
        continue;
      }
      cur += ch;
    }
    cells.push(cur);
    const row = {};
    header.forEach((h, idx) => {
      row[h] = cells[idx] ?? '';
    });
    rows.push(row);
  }
  return rows;
}

function num(v) {
  const n = parseFloat(v);
  return Number.isFinite(n) ? n : 0;
}

function round2(n) {
  return Math.round(n * 100) / 100;
}

function closeSortKey(row) {
  return row.closed_utc || row.closed || row.opened_utc || '';
}

function deskScore(metrics) {
  if (metrics.closedTrades === 0) return 50;
  const wr = metrics.winRate / 100;
  const pf = Math.min(metrics.profitFactor, 3);
  const exp = Math.max(-1, Math.min(1, metrics.expectancyR));
  const raw =
    wr * 35 + (pf / 3) * 35 + ((exp + 1) / 2) * 30 + (metrics.realized > 0 ? 5 : 0);
  return Math.round(Math.max(0, Math.min(100, raw)));
}

function tierFromScore(score, closedTrades) {
  if (closedTrades === 0) {
    return { tier: 1, label: 'Tier 1 · Standard', multiplier: 1.0 };
  }
  if (score >= 75 && closedTrades >= 5) {
    return { tier: 3, label: 'Tier 3 · Elite', multiplier: 1.5 };
  }
  if (score >= 60) {
    return { tier: 2, label: 'Tier 2 · Proven', multiplier: 1.25 };
  }
  if (score >= 40) {
    return { tier: 1, label: 'Tier 1 · Standard', multiplier: 1.0 };
  }
  return { tier: 0, label: 'Tier 0 · Probation', multiplier: 0.5 };
}

const ALPHA_BOTS = [
  {
    id: 'vision',
    name: 'V.I.S.I.O.N',
    subtitle: 'Intraday Momentum / ORB',
    batches: ['VI-ORB', 'VI-VWAP', 'VI-HOD'],
    category: 'active',
  },
  {
    id: 'athena',
    name: 'A.T.H.E.N.A',
    subtitle: 'Intraday Options / Catalysts',
    batches: ['PA'],
    category: 'active',
  },
  {
    id: 'apollo',
    name: 'A.P.O.L.L.O',
    subtitle: '24/7 Spot Crypto',
    batches: ['AP', 'AP-CRYPTO'],
    category: 'active',
  },
  {
    id: 'hermes',
    name: 'H.E.R.M.E.S',
    subtitle: 'Extended / 24h Market',
    batches: ['HM-EXT'],
    category: 'active',
  },
  {
    id: 'plato',
    name: 'P.L.A.T.O',
    subtitle: 'Track A Swing',
    batches: ['PL'],
    category: 'active',
  },
];

// Legacy sleeves (B1 / RL-1 / RL-X / RC-1) were retired in the 2026-12-11 P&L reset.
// Their trades are archived off-repo; only the 5 active alpha bots are tracked.
const RESET_UTC = '2026-12-11T23:33:43Z';
const DESK_BOTS = 12;

const SUPPORT_BOTS = [
  { id: 'friday', name: 'F.R.I.D.A.Y', stage: 1, role: 'Scan' },
  { id: 'edith', name: 'E.D.I.T.H', stage: 1, role: 'Scan' },
  { id: 'mercury', name: 'M.E.R.C.U.R.Y', stage: 3, role: 'Execution Guard' },
  { id: 'veronica', name: 'V.E.R.O.N.I.C.A', stage: 4, role: 'Risk Veto' },
  { id: 'homer', name: 'H.O.M.E.R', stage: 5, role: 'Paper Book' },
  { id: 'karen', name: 'K.A.R.E.N', stage: 6, role: 'Red Team & Command' },
  { id: 'jarvis', name: 'J.A.R.V.I.S', stage: 6, role: 'Red Team & Command' },
];

function asOfUtc() {
  try {
    const m = JSON.parse(readFileSync(join(OUT_DIR, 'live-marks.json'), 'utf8'));
    if (m.as_of_utc) return m.as_of_utc;
  } catch {
    /* fall through */
  }
  return new Date().toISOString();
}

function loadWatchlist() {
  try {
    const q = JSON.parse(readFileSync(join(OUT_DIR, 'signals_queue.json'), 'utf8'));
    return (q.items || [])
      .filter((i) => i.status === 'watch' || i.status === 'actionable')
      .map((i) => {
        const lv = i.levels || {};
        const k = Object.keys(lv).find((x) => x.includes('trigger')) || Object.keys(lv)[0];
        const trig = k && lv[k] !== null ? k.replace(/_/g, ' ') + ' ' + lv[k] : 'see Live Desk';
        return {
          symbol: i.symbol,
          kind: i.asset_class === 'crypto' ? 'crypto' : 'equity',
          thesis: (i.source_bot || '') + (i.direction_bias ? ' · ' + i.direction_bias : ''),
          trigger: trig,
          status: i.status === 'actionable' ? 'active' : 'watch',
        };
      });
  } catch {
    return [];
  }
}

function main() {
  const csv = readFileSync(CSV_PATH, 'utf8');
  const rows = parseCsv(csv);
  const closed = rows.filter((r) => r.status === 'closed');
  const open = rows.filter((r) => r.status === 'open');

  let realized = 0;
  let unrealized = 0;
  for (const r of closed) realized += num(r.pnl_usd);
  for (const r of open) unrealized += num(r.pnl_usd);

  realized = round2(realized);
  unrealized = round2(unrealized);
  const totalPnl = round2(realized + unrealized);
  const paperEquity = round2(STARTING_EQUITY + totalPnl);
  const totalPct = round2((totalPnl / STARTING_EQUITY) * 100);

  let wins = 0;
  let losses = 0;
  let grossWin = 0;
  let grossLoss = 0;
  for (const r of closed) {
    const pnl = num(r.pnl_usd);
    if (pnl > 0) {
      wins += 1;
      grossWin += pnl;
    } else {
      losses += 1;
      grossLoss += Math.abs(pnl);
    }
  }
  const winRate = closed.length ? round2((wins / closed.length) * 100) : 0;
  const profitFactor =
    grossLoss > 0 ? round2(grossWin / grossLoss) : grossWin > 0 ? 99 : 0;

  const sortedClosed = [...closed].sort((a, b) =>
    closeSortKey(a).localeCompare(closeSortKey(b)),
  );

  let cum = 0;
  let peak = STARTING_EQUITY;
  let maxDrawdown = 0;
  const startPoint = {
    id: 'start',
    closedUtc: RESET_UTC,
    symbol: 'START',
    batch: '—',
    pnlUsd: 0,
    equity: STARTING_EQUITY,
    drawdown: 0,
    cumPnl: 0,
  };
  const equityCurve = [startPoint, ...sortedClosed.map((r) => {
    cum += num(r.pnl_usd);
    const equity = STARTING_EQUITY + cum;
    peak = Math.max(peak, equity);
    const drawdown = equity - peak;
    maxDrawdown = Math.min(maxDrawdown, drawdown);
    return {
      id: r.id,
      closedUtc: r.closed_utc || r.closed,
      symbol: r.symbol,
      batch: r.batch,
      pnlUsd: round2(num(r.pnl_usd)),
      equity: round2(equity),
      drawdown: round2(drawdown),
      cumPnl: round2(cum),
    };
  })];

  // Append open marks to current equity point
  const currentEquityPoint = {
    id: 'current',
    closedUtc: asOfUtc(),
    symbol: 'OPEN',
    batch: '—',
    pnlUsd: unrealized,
    equity: paperEquity,
    drawdown: round2(paperEquity - peak),
    cumPnl: totalPnl,
  };
  if (open.length || equityCurve.length === 1) {
    if (!open.length) currentEquityPoint.symbol = 'NOW';
    equityCurve.push(currentEquityPoint);
  }

  const openRiskUsd = round2(
    open.reduce((s, r) => {
      const entry = num(r.entry);
      const qty = num(r.qty);
      return s + entry * qty * 0.03;
    }, 0),
  );

  const alphaBots = ALPHA_BOTS.map((def) => {
    const mine = rows.filter((r) => def.batches.includes(r.batch));
    const mineClosed = mine.filter((r) => r.status === 'closed');
    let realizedB = 0;
    let winsB = 0;
    let lossesB = 0;
    let gw = 0;
    let gl = 0;
    let sumR = 0;
    for (const t of mineClosed) {
      const pnl = num(t.pnl_usd);
      realizedB += pnl;
      sumR += num(t.r);
      if (pnl > 0) {
        winsB += 1;
        gw += pnl;
      } else {
        lossesB += 1;
        gl += Math.abs(pnl);
      }
    }
    const unrealB = mine.filter((r) => r.status === 'open').reduce((s, r) => s + num(r.pnl_usd), 0);
    const n = mineClosed.length;
    const m = {
      realized: round2(realizedB),
      unrealized: round2(unrealB),
      closedTrades: n,
      wins: winsB,
      losses: lossesB,
      winRate: n ? round2((winsB / n) * 100) : 0,
      profitFactor: gl > 0 ? round2(Math.min(gw / gl, 99)) : gw > 0 ? 99 : 0,
      expectancyR: n ? round2(sumR / n) : 0,
    };
    const score = deskScore(m);
    const tier = tierFromScore(score, n);
    return {
      ...def,
      ...m,
      totalPnl: round2(m.realized + m.unrealized),
      deskScore: score,
      tier: tier.tier,
      tierLabel: tier.label,
      rrMultiplier: tier.multiplier,
    };
  });

  const positions = open.map((r) => {
    const entry = num(r.entry);
    const mark = num(r.mark_or_exit);
    const isShort = r.side === 'short';
    const stopPct = 0.03;
    const stop = isShort ? entry * (1 + stopPct) : entry * (1 - stopPct);
    const tp1 = isShort ? entry * (1 - stopPct) : entry * (1 + stopPct);
    const opened = r.opened_utc;
    const openedMs = Date.parse(opened.endsWith('Z') ? opened : `${opened}Z`);
    const timeStopMs = openedMs + 24 * 60 * 60 * 1000;
    return {
      id: r.id,
      batch: r.batch,
      symbol: r.symbol,
      side: r.side,
      entry: round2(entry),
      mark: round2(mark),
      qty: num(r.qty),
      unrealizedPnl: round2(num(r.pnl_usd)),
      pnlPct: round2(num(r.pnl_pct)),
      stop: round2(stop),
      tp1: round2(tp1),
      openedUtc: opened,
      timeStopUtc: new Date(timeStopMs).toISOString(),
      note: r.reason,
    };
  });

  const trades = closed.map((r) => ({
    id: r.id,
    batch: r.batch,
    assetClass: r.asset_class,
    symbol: r.symbol,
    side: r.side,
    openedUtc: r.opened_utc,
    closedUtc: r.closed_utc || r.closed,
    entry: num(r.entry),
    exit: num(r.mark_or_exit),
    qty: num(r.qty),
    pnlUsd: round2(num(r.pnl_usd)),
    pnlPct: round2(num(r.pnl_pct)),
    r: round2(num(r.r)),
    reason: r.reason,
    win: num(r.pnl_usd) > 0,
  }));

  const batchPnl = {};
  const symbolPnl = {};
  for (const t of trades) {
    batchPnl[t.batch] = round2((batchPnl[t.batch] || 0) + t.pnlUsd);
    symbolPnl[t.symbol] = round2((symbolPnl[t.symbol] || 0) + t.pnlUsd);
  }

  const snapshotUtc = asOfUtc();

  const payload = {
    meta: {
      snapshotUtc,
      csvSource: 'claude/paper-trade-book.csv',
      closedTradeCount: closed.length,
      openTradeCount: open.length,
      startingEquity: STARTING_EQUITY,
      resetUtc: RESET_UTC,
      status:
        closed.length === 0 && open.length === 0
          ? 'Fresh start · $10,000.00 paper equity · all bot P&Ls reset to $0.00'
          : `${closed.length} closed / ${open.length} open trades since the ${RESET_UTC.slice(0, 10)} reset`,
    },
    kpis: {
      paperEquity,
      realizedPnl: realized,
      unrealizedPnl: unrealized,
      totalPnl,
      totalPnlPct: totalPct,
      winRate,
      wins,
      losses,
      profitFactor,
      openPositions: open.length,
      activeBots: ALPHA_BOTS.length,
      deskBots: DESK_BOTS,
    },
    equity: {
      peak: round2(peak),
      maxDrawdown: round2(maxDrawdown),
      maxDrawdownPct: round2((maxDrawdown / STARTING_EQUITY) * 100),
      curve: equityCurve,
    },
    tripwires: {
      dailyHalt: { limitPct: -1.0, currentPct: round2((totalPnl / STARTING_EQUITY) * 100) },
      fiveDay: { limitPct: -2.5, currentPct: round2((totalPnl / STARTING_EQUITY) * 100) },
      peakToTrough: {
        limitPct: -5.0,
        currentPct: round2((maxDrawdown / STARTING_EQUITY) * 100),
      },
      openRisk: { limitUsd: 100, currentUsd: openRiskUsd },
    },
    bots: alphaBots,
    supportBots: SUPPORT_BOTS,
    pipeline: [
      { stage: 1, label: 'Scan', agents: ['F.R.I.D.A.Y', 'E.D.I.T.H'] },
      {
        stage: 2,
        label: 'Alpha',
        agents: [
          'V.I.S.I.O.N',
          'A.T.H.E.N.A',
          'A.P.O.L.L.O',
          'H.E.R.M.E.S',
          'P.L.A.T.O',
        ],
      },
      { stage: 3, label: 'Execution Guard', agents: ['M.E.R.C.U.R.Y'] },
      { stage: 4, label: 'Risk Veto', agents: ['V.E.R.O.N.I.C.A'] },
      { stage: 5, label: 'Paper Book', agents: ['H.O.M.E.R'] },
      { stage: 6, label: 'Red Team & Command', agents: ['K.A.R.E.N', 'J.A.R.V.I.S'] },
    ],
    schedule: [
      {
        id: 'weekday',
        label: 'Weekday Desk Cycle',
        timesMt: ['5:15 AM', '7:15 AM', '2:15 PM', '5:15 PM'],
        description: 'Mon-Fri: early pre-market, open prep, post-close reconciliation, after-hours catalysts',
      },
      {
        id: 'intraday',
        label: 'Intraday Pipeline',
        timesMt: ['7:45 AM', '8:45 AM', '9:45 AM', '10:45 AM', '11:45 AM', '12:45 PM', '1:45 PM'],
        description: 'Mon-Fri hourly: ORB through power-hour / 0DTE flatten',
      },
      {
        id: 'overnight',
        label: '24/7 Crypto + 24h Market',
        timesMt: ['8:00 PM', '10:00 PM', '12:00 AM', '3:00 AM'],
        description: 'Nightly: A.P.O.L.L.O spot crypto and H.E.R.M.E.S 24h-market cycle',
      },
      {
        id: 'weekend',
        label: 'Weekend Crypto',
        timesMt: ['6:00 AM', '9:00 AM', '12:00 PM', '3:00 PM', '6:00 PM'],
        description: 'Sat-Sun every 3 hours: 24/7 spot crypto',
      },
    ],
    positions,
    watchlist: loadWatchlist(),
    riskPolicy: {
      version: 'v0.3',
      capitalBand: '< $25k',
      rules: [
        'Cash Account T+1 default settlement',
        '3-day-trade margin cap enforcement',
        'Options: 5% premium cap · $0.05 max spread',
        '15:00 ET hard flatten for all 0DTE options',
        'Paper mode only — Robinhood full-market sandbox',
      ],
    },
    trades,
    aggregates: {
      pnlByBatch: Object.entries(batchPnl).map(([batch, pnlUsd]) => ({ batch, pnlUsd })),
      pnlBySymbol: Object.entries(symbolPnl).map(([symbol, pnlUsd]) => ({ symbol, pnlUsd })),
    },
    tierRules: [
      { tier: 3, label: 'Elite', multiplier: 1.5, minScore: 75, minTrades: 5 },
      { tier: 2, label: 'Proven', multiplier: 1.25, minScore: 60, minTrades: 1 },
      { tier: 1, label: 'Standard', multiplier: 1.0, minScore: 40, minTrades: 0 },
      { tier: 0, label: 'Probation', multiplier: 0.5, minScore: 0, minTrades: 0 },
    ],
  };

  const json = JSON.stringify(payload, null, 2);
  mkdirSync(OUT_DIR, { recursive: true });
  mkdirSync(dirname(BUNDLE_PATH), { recursive: true });
  writeFileSync(OUT_PATH, json);
  writeFileSync(BUNDLE_PATH, json);
  console.log(`Wrote ${OUT_PATH}`);
  console.log(
    `KPIs: equity=${paperEquity} realized=${realized} unreal=${unrealized} trades=${closed.length}`,
  );
}

main();