export type Json = string | number | boolean | null | Json[] | { [k: string]: Json };

export interface SignalItem {
  id: string;
  created_utc: string;
  source_bot: string;
  symbol: string;
  asset_class: string;
  direction_bias?: string;
  status: string;
  ttl_utc: string;
  profile_hint?: string;
  priority?: string;
  news_tag?: string;
  notes?: string;
  session?: string;
  metrics?: Record<string, Json>;
  levels?: Record<string, Json>;
}

export interface QueueEnvelope<T> {
  queue?: string;
  rev?: number;
  updated_utc?: string;
  updated_by?: string;
  items: T[];
}

export interface ProposalItem {
  id: string;
  created_utc: string;
  source_bot: string;
  symbol: string;
  asset_class: string;
  side: string;
  profile?: string;
  mode?: string;
  status: string;
}

export interface GuardChecks extends QueueEnvelope<Record<string, Json>> {
  proposal_checks?: Record<string, Json>[];
  position_monitors?: Record<string, Json>[];
}

export interface RiskRulings extends QueueEnvelope<Record<string, Json>> {
  policy_rulings?: Record<string, Json>[];
  owner_decisions_open?: Record<string, Json>[];
}

export interface HeartbeatBot {
  name: string;
  role?: string;
  stage: number;
  status: string;
  last_seen_utc: string | null;
  last_note?: string;
  alpha_bot?: boolean;
  wake_policy?: string;
}

export interface Heartbeat {
  rev?: number;
  updated_utc?: string;
  updated_by?: string;
  bot_count?: number;
  note?: string;
  bots: HeartbeatBot[];
}

export interface CryptoQuote {
  symbol: string;
  bid?: string;
  ask?: string;
  mark?: string;
  prev_close?: string;
  updated_at?: string;
}

export interface EquityQuote {
  symbol: string;
  bid?: string;
  ask?: string;
  last_reg_trade?: string;
  last_reg_trade_time?: string;
  last_ext_trade?: string;
  last_ext_trade_time?: string;
  official_prior_close?: string;
  state?: string;
}

export interface FundingRate {
  symbol: string;
  last_funding_rate: string;
  mark_price?: string;
  index_price?: string;
  next_funding_utc?: string;
  sampled_utc?: string;
}

export interface LiveMarks {
  as_of_utc: string;
  mode?: string;
  marks_refreshed_by?: string;
  quote_source?: string;
  open_summary?: { open_count: number; unrealized_pnl_usd: number };
  reference_quotes?: {
    note?: string;
    fetched_utc?: string;
    crypto?: CryptoQuote[];
    equity_etf?: EquityQuote[];
    futures_funding?: { source?: string; note?: string; rates: FundingRate[] };
  };
}

export interface LeaderboardBot {
  name: string;
  kind?: string;
  status?: string;
  closed: number;
  open: number;
  win_rate_pct: number;
  total_pnl_usd: number;
  realized_pnl_usd: number;
  unrealized_pnl_usd: number;
  profit_factor: number | null;
  tier_label?: string;
  risk_multiplier?: number;
  desk_score?: number;
  mandate?: string;
}

export interface Leaderboard {
  rev?: number;
  updated_utc?: string;
  reference_equity_usd?: number;
  sleeve_equity_usd?: number;
  bots: LeaderboardBot[];
}

export interface OpsPipelineStage {
  stage: number;
  name: string;
  owner?: string;
  health?: string;
  metrics?: Record<string, Json>;
}

export interface OpsDashboard {
  generated_utc?: string;
  mode?: string;
  validation?: { valid: boolean; errors: string[]; warnings: string[] };
  pipeline?: OpsPipelineStage[];
}

export interface LiveFeeds {
  marks: LiveMarks | null;
  signals: QueueEnvelope<SignalItem> | null;
  proposals: QueueEnvelope<ProposalItem> | null;
  guard: GuardChecks | null;
  risk: RiskRulings | null;
  heartbeat: Heartbeat | null;
  leaderboard: Leaderboard | null;
  ops: OpsDashboard | null;
  execution: QueueEnvelope<Record<string, Json>> | null;
  /** Raw text of claude/paper-trade-book.csv from the repo's main branch (null until fetched). Shared contract for the live layer and the profit calendar. */
  book: string | null;
}

/** Browser-fetched live prices (crypto only), keyed by base symbol such as 'BTC'. ts = epoch ms of the quote. */
export type LivePrices = Record<string, { price: number; ts: number }>;

/** Where a feed's bytes came from: GitHub raw (fresh from main) or the local ./data/ copy baked into the deploy. */
export type FeedOrigin = 'raw' | 'local';

export interface FeedMeta {
  source: FeedOrigin;
  /** epoch ms when the browser fetched this feed */
  fetchedAt: number;
}

/** Per-feed provenance, keyed by LiveFeeds key (marks, signals, ..., book). Missing key = never fetched. */
export type FeedMetaMap = Partial<Record<keyof LiveFeeds, FeedMeta>>;

export type PriceStatus = 'idle' | 'ok' | 'backoff';
