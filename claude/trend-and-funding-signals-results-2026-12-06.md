# Trend, Cross-Venue Funding and Funding-Signal Tests (2026-12-06)

Follow-up to funding-carry-results. Four tests on real data. Scripts are in the jarvis_trading_mcp package under `research/`.

## 1. Volatility-targeted trend vs buy-and-hold (BTC, ETH, SOL daily)
Design: signal = price vs SMA(50/100/200), decided at the close, position from the next day. Positions scaled to a 25% annual volatility target (30-day realized vol, lagged, leverage cap 1.5). Costs 10 bps per unit of turnover. Variants: long-only and long/short. Data: Coinbase spot daily closes (BTC from 2015, ETH from 2016, SOL from 2021). Out-of-sample = 2022-01-01 onward; lookbacks were fixed in advance (6 variants per asset, not tuned). Noise hurdle for the best of 6 trials over the OOS length: Sharpe about 0.6.

Out-of-sample (2022+) annualized Sharpe / max drawdown:
| | Buy-hold raw | Buy-hold vol-targeted | Long-only 50 / 100 / 200 | Long-short 50 / 100 / 200 |
|---|---|---|---|---|
| BTC | 0.25 / -67% | 0.25 / -48% | 0.85 / 0.57 / 0.67 (DD -29 to -19%) | 0.91 / 0.51 / 0.69 (DD -40 to -31%) |
| ETH | 0.06 / -74% | 0.08 / -43% | 0.78 / 0.28 / 0.45 | 0.96 / 0.29 / 0.49 |
| SOL (2021+) | 0.36 / -93% | 0.33 / -43% | 0.71 / 0.17 / 0.60 | 0.62 / -0.12 / 0.42 |

OOS CAGR of the better variants was about 10-26% at 19-29% volatility. Buy-and-hold was about 0% BTC, -17% ETH, -9% SOL.

Reading:
- Trend rules cut drawdown by half or more and beat buy-and-hold on Sharpe in the 2022-2026 period. This matches the literature (Moskowitz, Ooi, Pedersen: persistence over 1-12 months in 58 instruments, strongest in extreme markets, sharp losses when a crisis ends).
- It is NOT statistically established. Bootstrap 95% intervals for the Sharpe difference vs vol-targeted buy-and-hold straddle zero (BTC long-short 100: -1.05 to +1.50; long-only 100: -0.44 to +1.05; ETH and SOL similar or wider). Fewer than half the variants (7 of 18) clear the ~0.6 noise hurdle, and the 100-day SMA was the weakest everywhere, a sign of fragility.
- Most of the gain is avoiding the 2022 bear. One regime sample, three surviving assets (selection bias), no borrow or funding on shorts, spot not perp prices.
Verdict: **promising, consistent with prior research, not proven.** Candidate for paper trading at low leverage with volatility-scaled size; not a high-return machine.

## 2. SOL funding carry
Same method as BTC/ETH. Funding averaged 12.2% annualized over 2023-06 to 2026-12 but fell to 5.3% (2025) and 0.9% (2026); 24% of hours were negative; worst 30-day funding -27.6% annualized. Always-on carry (mid cost): 10.1% a year on capital overall, only 2.6% out of sample, which is 1.4 points BELOW the assumed 4% risk-free rate. Verdict: carry on SOL no longer pays for its risk.

## 3. Cross-venue funding (OKX vs Hyperliquid, BTC)
Only about 3 months of OKX history is available (285 eight-hour periods, 2026-09 to 2026-12). Correlation of the two venues' funding was 0.28. Hyperliquid paid about 3.1 points a year more than OKX on average (8.2% vs 5.1%). Choosing the long/short side each period by the previous gap earned about 2.8% a year gross, but needed 93 side switches. Each switch is four taker trades, so costs (several tenths of a percent per switch) exceed the gain by a wide margin. Verdict: no net cross-venue edge at taker fees; sample far too short for firm claims.

## 4. Does funding predict next-week BTC returns?
185 non-overlapping weeks, trailing 7-day funding in terciles. Mean next-week return: low funding +0.18%, mid +0.55%, high +0.98% (t-stats 0.2, 0.7, 1.2). Correlation 0.06. No significant relationship; the sign is the opposite of the "crowded longs get flushed" story, and it is not distinguishable from zero. Verdict: no usable directional signal from funding level at this horizon. Open-interest history is not publicly available from these sources, so no OI test was possible.

## 5. Paper check
Full text of Moskowitz, Ooi, Pedersen (J. Financial Economics 2012) was read via page scrape. Confirmed: significant time-series momentum in each of 58 liquid futures (equity index, currency, commodity, bond); persistence from 1 to 12 months that partly reverses at longer horizons; a diversified TSMOM portfolio shows abnormal returns with little exposure to standard factors and does best in extreme markets; sharp losses occurred when the 2008-09 crisis ended. Transaction-cost and capacity details were not extracted from the scrape.

## What to do with this
1. If any strategy gets paper traded, make it the slow vol-targeted trend, at low leverage, with the journal and risk gate on. Expect long flat periods and 20-40% drawdowns.
2. Keep funding carry as an optional low-return yield on BTC/ETH only; skip SOL.
3. No evidence here supports intraday leverage or high-leverage directional trading.
4. Next tests: walk-forward with purged splits on the trend rule, add equities/gold/bonds to check generality beyond crypto survivors, and replace the assumed 4% risk-free rate with the current actual yield.
