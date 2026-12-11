# Crypto daily cross-section, trend and seasonality tests, 2026-12-10
[T] Same Coinbase data (10 coins, 2021 to 2026-12), daily bars built from hourly closes, 15 bps per side on turnover, in-sample before 2024-01-01, out-of-sample after. Script pattern in claude/bt-engine.py; this run used xs.py (not saved; logic below).

## Tests (88 trials incl. the earlier 128 = 216 total trials in the crypto series)
- Cross-sectional momentum / reversal: lookbacks 7/14/30/60/90 days, 2 or 3 names, weekly or biweekly rebalance, long-short or long-only, momentum or reversal. 80 variants.
- Donchian trend, long-only equal weight: 10/5, 20/10, 55/20, 100/50. 4 variants.
- Hour-of-day and day-of-week return seasonality (pooled, diagnostic).

## Results
- Equal-weight buy-and-hold basket: Sharpe 0.70 in-sample, 0.02 out-of-sample (the market went nowhere after 2024).
- Cross-sectional momentum looked great in-sample (best long-short Sharpe 1.19) and failed out of sample (-0.39). Mean long-short momentum: IS 0.53, OOS -0.14. Reversal is bad in both (-0.81 / -0.34). Classic overfit/decay: the in-sample winner reversed.
- 84 trials: 26 positive out of sample, 19 positive in both periods; the positive ones are mostly Donchian and a few long-only momentum variants.
- Donchian long-only: OOS Sharpe 0.55 / 0.46 / 0.39 / 0.28 vs buy-and-hold 0.02; in-sample 0.87 / 0.55 / -0.01 / 1.00. All four were positive out of sample. But ~3 years of daily data with one basket has a noise band of about +/-0.6 Sharpe, so this is not significant, and the gain again comes from sitting out falling markets (see claude/redteam-crypto-trend-2026-12-09.md: red team put real alpha at 30%, drawdown overlay at 55%).
- Seasonality: hour-of-day IS/OOS correlation -0.37 and day-of-week 0.14, so no stable time-of-day or weekday pattern.

## Lessons (HYPOTHESIS)
1. Simple price/volume rules on liquid crypto show no stable alpha after costs; what looks like edge in-sample decays out of sample (momentum Sharpe 1.2 to -0.4).
2. The one repeatable thing is slow trend filters acting as loss avoidance (3 independent tests agree). Use as a risk overlay, not a return source.
3. Costs dominate short-horizon rules. Anything with stops under ~3% needs a signal worth >0.15R before it starts.
4. Profit, if it exists for this account, has to come from something other than public price patterns: structural/carry returns (funding, basis, option premium), event information read faster than the crowd, or execution/cost advantages. Each needs its own data and test; none is proven here yet.
