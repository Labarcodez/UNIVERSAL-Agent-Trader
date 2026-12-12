export interface DashboardMeta {
  snapshotUtc: string;
  csvSource: string;
  closedTradeCount: number;
  openTradeCount: number;
  startingEquity: number;
  resetUtc?: string;
  status?: string;
  note?: string;
}

export interface DashboardKpis {
  paperEquity: number;
  realizedPnl: number;
  unrealizedPnl: number;
  totalPnl: number;
  totalPnlPct: number;
  winRate: number;
  wins: number;
  losses: number;
  profitFactor: number;
  openPositions: number;
  activeBots: number;
  deskBots?: number;
}

export interface EquityPoint {
  id: string;
  closedUtc: string;
  symbol: string;
  batch: string;
  pnlUsd: number;
  equity: number;
  drawdown: number;
  cumPnl: number;
}

export interface Tripwire {
  dailyHalt: { limitPct: number; currentPct: number };
  fiveDay: { limitPct: number; currentPct: number };
  peakToTrough: { limitPct: number; currentPct: number };
  openRisk: { limitUsd: number; currentUsd: number };
}

export interface BotRecord {
  id: string;
  name: string;
  subtitle?: string;
  batch?: string;
  category: 'active';
  realized: number;
  unrealized: number;
  totalPnl: number;
  closedTrades: number;
  wins: number;
  losses: number;
  winRate: number;
  profitFactor: number;
  expectancyR: number;
  deskScore: number;
  tier: number;
  tierLabel: string;
  rrMultiplier: number;
}

export interface Position {
  id: string;
  batch: string;
  symbol: string;
  side: string;
  entry: number;
  mark: number;
  qty: number;
  unrealizedPnl: number;
  pnlPct: number;
  stop: number;
  tp1: number;
  openedUtc: string;
  timeStopUtc: string;
  note: string;
}

export interface WatchItem {
  symbol: string;
  kind: string;
  thesis: string;
  trigger: string;
  status: 'watch' | 'active';
}

export interface TradeRow {
  id: string;
  batch: string;
  assetClass: string;
  symbol: string;
  side: string;
  openedUtc: string;
  closedUtc: string;
  entry: number;
  exit: number;
  qty: number;
  pnlUsd: number;
  pnlPct: number;
  r: number;
  reason: string;
  win: boolean;
}

export interface DashboardData {
  meta: DashboardMeta;
  kpis: DashboardKpis;
  equity: {
    peak: number;
    maxDrawdown: number;
    maxDrawdownPct: number;
    curve: EquityPoint[];
  };
  tripwires: Tripwire;
  bots: BotRecord[];
  supportBots: { id: string; name: string; stage: number; role: string }[];
  pipeline: { stage: number; label: string; agents: string[] }[];
  schedule: {
    id: string;
    label: string;
    timesMt: string[];
    description: string;
  }[];
  positions: Position[];
  watchlist: WatchItem[];
  riskPolicy: { version: string; capitalBand: string; rules: string[] };
  trades: TradeRow[];
  aggregates: {
    pnlByBatch: { batch: string; pnlUsd: number }[];
    pnlBySymbol: { symbol: string; pnlUsd: number }[];
  };
  tierRules: {
    tier: number;
    label: string;
    multiplier: number;
    minScore: number;
    minTrades: number;
  }[];
}

export type TabId =
  | 'live'
  | 'command'
  | 'bots'
  | 'pipeline'
  | 'positions'
  | 'tape';