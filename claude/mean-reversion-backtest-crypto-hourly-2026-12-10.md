# Mean-reversion backtest, crypto hourly, 2026-12-10
[T] Same data, costs (15 bps per side) and split as claude/breakout-backtest-crypto-hourly-2026-12-10.md. Rule: fade a 6-hour move beyond 4% or 7% when volume is 2x or 3.5x its 14-day average; stops 2%/4%; targets 1R/2R; 24h time stop. 32 trials, 1,600 to 1,900 trades per variant for the 4% setting.

## Result: clearly negative
- 0 of 32 variants positive out of sample; 0 positive in both periods.
- Mean expectancy -0.19R to -0.24R per trade out of sample. The 4%-drop long fade has a 95% interval of -0.13 to -0.03R (n=1,647), so it reliably loses.
- Fading fast moves loses after costs here; the market tends to keep going after big hourly moves rather than snap back, but not by enough to pay the 30 bps round trip (see breakout note).

## Combined lesson (HYPOTHESIS, 128 trials over 10 coins and 5 years)
Simple price-and-volume rules on liquid crypto hourly bars show no edge after realistic costs, in either direction. Costs are the main killer: a 2% stop with 30 bps round trip costs 0.15R per trade before any signal quality. Next tests should use wider stops/longer holds (cost per R falls) or non-price information (funding, flows, catalysts).
