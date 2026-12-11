# BTC Backtest Results (2026-12-06)

Data: Coinbase BTC-USD 15-min candles, 2023-12-07 to 2026-12-06 (105,121 bars); 1h/4h resampled. Walk-forward: parameters chosen/seen on data before 2025-06-01, then judged on 2025-06-01 onward. One position at a time, entry at next bar open, stop checked before target within a bar (conservative), risk 0.5% per trade, 3x leverage cap.

## 15-minute intraday (the real "day trading" timeframe)
Taker costs (0.06% fee + 0.02% slippage per side):
- Donchian breakout: 0 of 18 configs profitable in or out of sample (best OOS avg -0.18R).
- Z-score mean reversion: 0 of 24 profitable (avg about -0.29R, t-stat -12).
- Trend + RSI pullback: 0 of 16 profitable.
Verdict: no intraday edge survives realistic costs. Cost per round trip (~0.16%) is large versus a 15-min ATR stop.

## 1h / 4h (96 configs: Donchian + time-series momentum)
- Taker costs: 1h 0 configs profitable in both periods; 4h 6 of 24.
- Maker-style costs (0.02%/side, no slippage): 1h 13 of 24 and 4h 10 of 24 positive in both periods.
- Best OOS: 1h momentum (168h lookback), 3xATR stop, 4R target: avg +0.18R, t-stat 1.69, OOS return +24%, max DD -5.9%. Not statistically significant (t < 2) and 96 configs were tried, so it should be treated as a hypothesis, not an edge.

## Conclusions
1. Fast scalping/day-trading rules tested here lose money after costs. Do not trade them live.
2. The only candidate is slow, wide-stop trend following with limit-order entries, which is a swing trade, not a scalp.
3. Needs 4+ weeks of forward paper trading before any live money. Live decision belongs to the user.
4. 500x leverage is incompatible with every stop distance tested.

## Paper trader
paper_trader.py (in the lab zip) runs the 1h momentum candidate with risk rules: 0.5% risk, 3x cap, 2% daily loss limit, halt after 4 straight losses. Initialized 2026-12-06 with a $10,000 paper account and one short position. It must be run hourly (`python3 paper_trader.py step`) to keep going.
