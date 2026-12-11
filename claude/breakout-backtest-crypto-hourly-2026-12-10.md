# Breakout (RL-1 style) backtest, crypto hourly, 2026-12-10
[T] Tested in the sandbox with python. Data: Coinbase public hourly candles, 10 coins (BTC ETH SOL XRP DOGE ADA AVAX LINK DOT LTC), 2021 to 2026-12, ~48-52k bars each. Costs 15 bps per side (10 fee + 5 slippage). Entry next bar open after the close breaks the N-hour high/low, with 24h move and volume-ratio filters. Stop-first if one bar touches both. One position per coin. Split: in-sample before 2024-01-01, out-of-sample 2024-01-01 onward.

## Grid (96 trials, all counted)
Long and short; lookback 24/72/168h; 24h move 3%/6%; volume ratio 1.5/2.5; stop 2%/4%; reward 1.5R/3R; 48h time stop. Each variant had 500 to 1,200 trades per period.

## Result: no edge
- Only 10 of 96 variants were positive in-sample. 28 of 96 were positive out of sample (29%). Only 7 were positive in both.
- Median out-of-sample expectancy -0.047R. Mean long variant -0.022R; mean short variant -0.096R.
- The best in-sample variants (long, volume ratio 2.5, 4% stop, 3R target) earned +0.04R in-sample and +0.01 to +0.06R out of sample. Their 95% bootstrap intervals all include zero (e.g. -0.04 to +0.16). With 96 trials tried, the best of them is within what luck produces.
- IS and OOS expectancy correlate 0.64, so the ranking is stable, but the level is about zero before any multiple-testing discount.
- Shorts lose in every setting here (costs plus crypto's upward drift).

## Consequence (HYPOTHESIS, strong sample)
- Momentum breakouts with volume filters are not an edge on liquid crypto hourly bars after costs. Treat the stock RL-1/RL-X breakout as unproven too; equity data to test it is limited to a few months.
- Do not size up RL-1 or RL-X on paper results. Keep them at exploration size only to collect fill-quality data.
- Better candidate directions to test next: mean reversion after extreme moves, volatility-compression breakouts, funding/basis carry (earlier test: weak), cross-sectional relative strength on daily bars.

## Reproduce
Scripts: claude/bt-fetch.py and claude/bt-engine.py (copy into one folder with a data/ subfolder; fetch.py writes data/<COIN>.csv). Runtime ~20s for the grid.
Caveats: coin list is survivors listed today; 2021-2026 is one long drift-down/chop regime for alts; no short borrow costs or funding modelled.
