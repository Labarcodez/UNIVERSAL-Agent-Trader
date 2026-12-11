# Red Team on the crypto trend result (2026-12-09). Supersedes the crypto row of all-markets-trend-test-2026-12-09.md
[T] independent rerun by a subagent, fresh Coinbase daily data, 29 coins, OOS 2024-01-01 to 2026-12-09.
- Reproduced exactly: mean per-coin OOS Sharpe 0.26 (L=50) / 0.20 (L=100) vs buy&hold -0.04; beats B&H 26/29.
- Equal-weight basket L=50: rule Sharpe 0.46 vs B&H -0.07; block-bootstrap difference 0.52, 95% CI [-0.34, 1.35]; P(diff<=0) 12-14%. NOT significant. Coins are highly correlated, so 26/29 is ~one observation.
- Costs: mean Sharpe 0.26 -> 0.21 at 20 bps, 0.10 at 40 bps; wins fall to 19/29 at 40 bps. 10 bps is optimistic for small alts.
- Regime: Coinbase history mostly starts 2022+, so sample is bear/chop; B&H basket max DD -83%, 2025 -45%, 2026 -42%. Rule lagged in 2024 bull (+16% vs +73%). Rolling 180d edge positive in only 13-14 of 30 windows.
- Vol-targeted buy&hold scores -0.01; rule's gain is mostly loss avoidance (rule vol ~12% vs 73%), annualized return only 4-5%.
- Excluding BTC/ETH/SOL: rule 0.17 vs B&H -0.08, so not driven by the already-seen coins. No look-ahead found. Survivorship (coins listed today) unquantified.
- Red Team confidence of real alpha: 30%. As a drawdown-control overlay: 55%.
- Would change mind: delisted coins in universe, a bull-heavy OOS window with positive edge, CI excluding 0 at 40-day blocks, 40 bps still beating vol-targeted B&H.
Doctrine consequence: the rule stays EXPERIMENTAL; at most exploration size, as a defensive overlay, never a return source. No GO.
