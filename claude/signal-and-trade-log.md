# Signal and Trade Log (auditable)

Rules: log every signal, executed or not, with thesis and outcome. No live execution without explicit user authorization and configured risk limits. Hypothetical = paper only.

## Live trades
None. No live orders have ever been placed by this system.

## Paper / hypothetical signals
| # | Date (UTC) | Asset | Dir | Entry | Stop | Target | Rule | Status | Outcome |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 2026-12-06 | BTC-USD | Short | 46,441.69 | 48,659.57 (3x ATR on 1h) | 37,570.18 (4R) | 1h time-series momentum, 168h lookback, paper_trader.py | OPEN (paper) | pending |
Risk on #1: 0.5% of a $10,000 paper account ($50). Backtest basis: avg +0.18R, t=1.69 out of sample, not significant, assumes maker-style costs. Caveat added 12-06: entry is after a -45% 60-day move; bounce risk high.

## Review template (post-trade)
1 thesis; 2 evidence; 3 entry quality; 4 sizing; 5 stop; 6 exit; 7 what happened after; 8 wrong assumptions; 9 improvement. Track separately by asset class, instrument, strategy, timeframe, regime.

## Lessons recorded
- 2026-12-06: 15-minute strategies tested (breakout, mean reversion, trend-pullback) all lost after costs over 3 years (0/58 configs profitable).
- 2026-12-06: Always state data as-of dates; equity data on a Sunday is Friday's close.
