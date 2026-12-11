# BTC Day Trading Playbook (v0.1, 2026-12-06)

Goal: trade Bitcoin intraday consistently and reliably. "Perfect" is not achievable; the target is a positive-expectancy system, strict risk limits, and proof (backtest -> paper -> small live) before size.

## Base rates (sourced)
- TradeMedic analysis of 500k+ accounts (2026): 17.3% of day traders net profitable.
- EU regulator data on retail CFD accounts: 74-89% lose money.
- Strongest separator in the TradeMedic data: risk-reward ratio. Profitable share ran from 10.2% (RR < 0.5) to 44.6% (RR > 2.0).
- Worst behaviors: doubling down (5.3% profitable), revenge trading (13.4%).
- Strong marker: skill in calm/ranging markets (~50% profitable).

## Rules this implies
1. Position sizing and risk per trade matter more than entries. Risk 0.25-1% of equity per trade.
2. Minimum 1:2 reward:risk on every plan; no plan, no trade.
3. Daily loss limit and a losing-streak stop (circuit breaker). Never add to a loser.
4. No revenge trades: mandatory cool-off after a stop-out.
5. Leverage: liquidation distance must sit well beyond the stop. 500x leaves ~0.2% room, so a stop inside normal 1-minute noise is unavoidable. Use low leverage for any real money; size by stop distance, not by leverage.
6. Costs: model fees, spread and funding in every backtest.

## Research leads (papers found, not yet read in full)
- Momentum and liquidity in cryptocurrencies
- Short-horizon mean reversion in cryptocurrency markets
- Turn-of-the-candle effect in bitcoin returns
- Machine learning-based Bitcoin trading under transaction costs (walk-forward)
- Stylized facts of high-frequency bitcoin time series

## Tooling found
- Data for backtests: Coinbase 1-min BTC-USD candles and Hyperliquid candles via Firecrawl (Alexandria).
- tradermonty/claude-trading-skills: backtest-expert, edge-strategy-reviewer (overfitting check), position-sizer, pre-trade-discipline-gate, drawdown-circuit-breaker, crypto-regime-analyzer, trade-performance-coach. Equity-focused mostly; crypto-regime-analyzer is BTC-relevant.

## Pipeline
1. Pull 1+ years of 1-min/5-min BTC candles.
2. Backtest 3-4 simple strategies (opening-range/momentum breakout, VWAP mean reversion, regime-filtered trend) with costs, walk-forward splits, out-of-sample holdout.
3. Reject anything that depends on parameter tuning or has too few trades.
4. Paper trade survivors for 4+ weeks; log every trade; review with a performance-coach pass.
5. Go live only at small size, with the circuit breaker active, and only on explicit user approval.

## Status
- [ ] Data pulled  - [ ] Backtests  - [ ] Paper trader  - [ ] Journal/review loop  - [ ] Custom skill built
