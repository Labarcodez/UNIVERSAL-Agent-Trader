# `state/dashboard_snapshot.json` schema (v1.0.0)

Paper-only dashboard feed written by `paper_trader.py snapshot` or the `PaperTradingEngine` on each persist.

| Field | Type | Description |
|---|---|---|
| `schema_version` | string | Semver schema id (`1.0.0`). |
| `generated_utc` | string | ISO UTC timestamp of export. |
| `mode` | string | Always `paper_only` until explicit owner authorization for live trading. |
| `summary` | object | Portfolio metrics: `realized_pnl`, `unrealized_pnl`, `total_pnl`, `equity`, `win_rate`, `profit_factor`, `max_drawdown_pct`, `sharpe`, `closed_count`, `open_count`, `avg_r`. |
| `equity_curve` | array | Closed-trade equity points: `seq`, `closed_utc`, `equity`. |
| `open_positions` | array | Open `TradeRecord` dicts from the book. |
| `closed_trades` | array | Closed `TradeRecord` dicts. |
| `strategy_research` | object | Validation status (min 30 trades, OOS, approvals). |
| `risk_gate` | object | `status` (`ARMED`/`HALT`), `circuit_breakers`, `policy_highlights`. |
| `recent_bot_activity` | array of string | Latest engine log lines. |