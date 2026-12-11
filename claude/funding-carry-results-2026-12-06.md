# Funding-Rate Carry Test: BTC and ETH (2026-12-06)

Question: does a delta-neutral carry (long spot, short perpetual, collect funding) beat a risk-free yield after costs and margin, and does it still work out of sample?

## Verdict
**Real but shrinking yield, not a trading edge.** Always-on carry earned about 11.7% a year on capital over 2023-06 to 2026-12, but only 6.8% (BTC) / 6.0% (ETH) in 2025-2026, roughly 2-3 points above an assumed 4% risk-free rate. Timing it with a funding filter did not help out of sample. Tail risks the data cannot show (venue failure, margin calls, depegs) are the real cost of that small premium. It does not resemble the 500x directional goal and should not be sized as if its low backtest volatility were the true risk.

## Method (so it can be checked)
- Funding: Hyperliquid hourly funding and premium history, 2023-06-08 onward (earlier rows are 8-hour-period rates and were excluded). 30,662 hourly rows each for BTC and ETH.
- Hedge P&L per hour on notional = funding received minus the change in perp premium (premium change approximates basis P&L of long spot / short perp). Spot priced at oracle; no spot venue modelled.
- Capital = notional x 1.2 (spot paid in full plus 20% perp margin, about 5x). Returns are on capital and compared with an assumed 4.0% risk-free yield (my assumption, not looked up).
- Round-trip costs on both legs: 0.10%, 0.20%, 0.40% of notional per entry+exit.
- Filters: hold only when trailing 7-day funding (annualised) exceeds 5%, 10% or 15%; decision uses past data only and applies from the next hour. Thresholds were set before testing, not tuned. Variants tried: 4 per coin (always-on plus 3 thresholds), 2 coins, 3 cost scenarios; all are reported.
- Split: in-sample 2023-06 to 2024-12, out-of-sample 2025-01 onward.
- Scripts: `research/fetch_funding.py`, `research/funding_carry.py` inside the jarvis_trading_mcp package.

## Funding facts
| | BTC | ETH |
|---|---|---|
| Mean funding, annualised on notional | 14.1% | 14.1% |
| By year (2023 part / 2024 / 2025 / 2026 YTD) | 16.4 / 24.1 / 10.6 / 5.6% | 23.5 / 22.0 / 8.5 / 5.8% |
| Hours with negative funding | 12.6% | 13.6% |
| Hours sitting at the 0.00125%/h baseline (about 11%/yr) | 52% | 49% |
| Worst 30-day funding, annualised | -10.9% | -3.7% |

Funding has decayed steadily; the recent 30 days averaged about 6.6% annualised for BTC (tool `trading_funding_snapshot`).

## Results on capital (mid cost scenario 0.20%; annualised)
| Strategy | BTC all | BTC OOS 2025+ | BTC OOS excess vs 4% | ETH OOS 2025+ | ETH OOS excess |
|---|---|---|---|---|---|
| Always on | 11.7% | 6.8% | +2.8 | 6.0% | +2.0 |
| 7d funding > 5% | 10.2% | 4.2% | +0.2 | 3.6% | -0.4 |
| 7d funding > 10% | 8.7% | 2.7% | -1.3 | 1.9% | -2.1 |
| 7d funding > 15% | 6.8% | 1.2% | -2.8 | 0.9% | -3.1 |

- Costs barely matter for always-on (one entry, one exit) but erode the filtered versions; at 0.40% every filtered variant fell below the risk-free rate out of sample.
- Filters did worse than always-on in every cost case. Trailing funding is a lagging signal and the strategy keeps missing the baseline-funding hours it would otherwise earn.
- Backtested drawdown was under 1.5% of capital (worst 30 days about -0.7% always-on). Reported Sharpe ratios of 3-10 are an artefact of tiny sample volatility and should be ignored; they exclude the risks listed below.

## Margin risk on the short leg (BTC daily highs)
At 5x the short is liquidated after roughly a 19.5% rise (assumed 0.5% maintenance margin). On 18.2% of start days the next-30-day high exceeded that; the worst 30-day run-up was 62.9%. Holding the carry through BTC rallies therefore needs extra margin or lower leverage. At 2x (50% margin) the on-capital return falls to about 14.1/1.5 = 9.4% on the full sample, and proportionally less now.

## What this test does NOT cover
- Venue and counterparty risk (Hyperliquid is an on-chain venue; spot custody elsewhere), auto-deleveraging, withdrawal and transfer friction, taxes.
- Spot-perp execution gaps, funding caps, borrow costs, rate changes in the real risk-free yield.
- Basis P&L is approximated from the premium field, not from matched spot and perp fills.
- One venue and two coins; no cross-venue funding gaps (OKX funding history is reachable; Binance and Bybit were geo-blocked from this environment and were not used).

## Conclusions for this Project
1. Funding carry is a legitimate, low-return, tail-risk yield. Do not size it as a high-Sharpe edge.
2. Negative funding hours (about 13%) and 30-day stretches near -11% show the sign can flip; the position is not a bond.
3. The earlier belief that carry is "the best-documented structural return in BTC perps" is supported in direction but weaker than it looked: the premium has compressed toward the risk-free rate.
4. No evidence here supports leveraged directional trading; that question still rests on the earlier backtests.

## Next tests
1. Cross-venue funding differences (OKX vs Hyperliquid) after costs.
2. Same test on SOL and a mid-cap basket, where funding is higher and so is risk.
3. Funding and open interest as risk filters for a slow volatility-targeted trend rule, using purged walk-forward.
4. Replace the assumed 4% with the actual current T-bill yield.
