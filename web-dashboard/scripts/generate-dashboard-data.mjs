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

function computeBotMetrics(closedRows, batchId) {
  const trades = closedRows.filter((r) => r.batch === batchId);
  const openTrades = []; // batch filter for opens handled separately
  let realized = 0;
  let wins = 0;
  let losses = 0;
  let grossWin = 0;
  let grossLoss = 0;
  let sumR = 0;
  for (const t of trades) {
    const pnl = num(t.pnl_usd);
    realized += pnl;
    sumR += num(t.r);
    if (pnl > 0) {
      wins += 1;
      grossWin += pnl;
    } else {
      losses += 1;
      grossLoss += Math.abs(pnl);
    }
  }
  const closedCount = trades.length;
  const winRate = closedCount ? (wins / closedCount) * 100 : 0;
  const profitFactor =
    grossLoss > 0 ? grossWin / grossLoss : grossWin > 0 ? 99 : 0;
  const expectancyR = closedCount ? sumR / closedCount : 0;
  return {
    realized: round2(realized),
    unrealized: 0,
    closedTrades: closedCount,
    wins,
    losses,
    winRate: round2(winRate),
    profitFactor: round2(Math.min(profitFactor, 99)),
    expectancyR: round2(expectancyR),
    openTrades,
  };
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
    category: 'active',
  },
  {
    id: 'athena',
    name: 'A.T.H.E.N.A',
    subtitle: 'Intraday Options / Catalysts',
    category: 'active',
  },
  {
    id: 'apollo',
    name: 'A.P.O.L.L.O',
    subtitle: '24/7 Spot Crypto',
    category: 'active',
  },
  {
    id: 'hermes',
    name: 'H.E.R.M.E.S',
    subtitle: 'Extended / 24h Market',
    category: 'active',
  },
  {
    id: 'plato',
    name: 'P.L.A.T.O',
    subtitle: 'Track A Swing',
    category: 'active',
  },
];

const LEGACY_BOTS = [
  { id: 'rl1', batch: 'RL-1', name: 'RL-1 Legacy Desk', category: 'legacy' },
  { id: 'rlx', batch: 'RL-X', name: 'RL-X Legacy Desk', category: 'legacy' },
  { id: 'b1', batch: 'B1', name: 'B1 Legacy Desk', category: 'legacy' },
  {
    id: 'rc1',
    batch: 'RC-1',
    name: 'RC-1 Legacy Crypto Shorts',
    category: 'legacy',
  },
];

const SUPPORT_BOTS = [
  { id: 'friday', name: 'F.R.I.D.A.Y', stage: 1, role: 'Scan' },
  { id: 'edith', name: 'E.D.I.T.H', stage: 1, role: 'Scan' },
  { id: 'mercury', name: 'M.E.R.C.U.R.Y', stage: 3, role: 'Execution Guard' },
  { id: 'veronica', name: 'V.E.R.O.N.I.C.A', stage: 4, role: 'Risk Veto' },
  { id: 'homer', name: 'H.O.M.E.R', stage: 5, role: 'Paper Book' },
  { id: 'karen', name: 'K.A.R.E.N', stage: 6, role: 'Red Team & Command' },
  { id: 'jarvis', name: 'J.A.R.V.I.S', stage: 6, role: 'Red Team & Command' },
];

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
  const equityCurve = sortedClosed.map((r) => {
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
  });

  // Append open marks to current equity point
  const currentEquityPoint = {
    id: 'current',
    closedUtc: new Date().toISOString(),
    symbol: 'OPEN',
    batch: '—',
    pnlUsd: unrealized,
    equity: paperEquity,
    drawdown: round2(paperEquity - peak),
    cumPnl: totalPnl,
  };
  equityCurve.push(currentEquityPoint);

  const openRiskUsd = round2(
    open.reduce((s, r) => {
      const entry = num(r.entry);
      const qty = num(r.qty);
      return s + entry * qty * 0.03;
    }, 0),
  );

  const rc1Unreal = round2(
    open.filter((r) => r.batch === 'RC-1').reduce((s, r) => s + num(r.pnl_usd), 0),
  );

  const legacyBots = LEGACY_BOTS.map((def) => {
    const m = computeBotMetrics(rows, def.batch);
    if (def.batch === 'RC-1') {
      m.unrealized = rc1Unreal;
    }
    const score = deskScore(m);
    const tier = tierFromScore(score, m.closedTrades);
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

  const alphaBots = ALPHA_BOTS.map((def) => {
    const m = {
      realized: 0,
      unrealized: 0,
      closedTrades: 0,
      wins: 0,
      losses: 0,
      winRate: 0,
      profitFactor: 0,
      expectancyR: 0,
    };
    const tier = tierFromScore(50, 0);
    return {
      ...def,
      ...m,
      totalPnl: 0,
      deskScore: 50,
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

  const snapshotUtc = new Date().toISOString();

  const payload = {
    meta: {
      snapshotUtc,
      csvSource: 'claude/paper-trade-book.csv',
      closedTradeCount: closed.length,
      openTradeCount: open.length,
      startingEquity: STARTING_EQUITY,
      note:
        closed.length < 23
          ? `Snapshot built from ${closed.length} closed / ${open.length} open trades in-repo; figures reconcile to CSV (not speculative targets).`
          : undefined,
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
      activeBots: 12,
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
    bots: [...alphaBots, ...legacyBots],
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
        id: 'premarket',
        label: 'Pre-Market & Close',
        timesMt: ['7:15 AM', '2:15 PM'],
        description: 'Opening auction prep and session close hygiene',
      },
      {
        id: 'intraday',
        label: 'Intraday Pipeline',
        timesMt: ['7:45 AM', '10:45 AM', '1:45 PM'],
        description: 'Scan → alpha → execution guard cycle',
      },
      {
        id: 'crypto',
        label: 'Evening Crypto Mark',
        timesMt: ['8:00 PM'],
        description: 'Crypto book mark & RC-1 resolver window',
      },
    ],
    positions,
    watchlist: [
      {
        symbol: 'SHOP',
        kind: 'equity',
        thesis: 'Continuation watch',
        trigger: '> $162.47',
        status: 'watch',
      },
      {
        symbol: 'SFIX',
        kind: 'equity',
        thesis: 'Spread-gated entry',
        trigger: 'Bid/ask ≤ $0.05',
        status: 'watch',
      },
      {
        symbol: 'AVGO',
        kind: 'equity',
        thesis: 'RVOL momentum',
        trigger: '> 2× RVOL',
        status: 'active',
      },
      { symbol: 'BCH', kind: 'crypto', thesis: 'Spot crypto watch', trigger: 'Breakout', status: 'watch' },
      { symbol: 'COMP', kind: 'crypto', thesis: 'Spot crypto watch', trigger: 'Mean-revert band', status: 'watch' },
      { symbol: 'LTC', kind: 'crypto', thesis: 'Spot crypto watch', trigger: 'Trend flag', status: 'watch' },
    ],
    riskPolicy: {
      version: 'v0.2 / v0.3',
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