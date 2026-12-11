# All-markets test of the slow trend rule (subagent desk, 2026-12-09)
[T] tested by subagents with python on saved Robinhood weekly closes (split-adjusted, no dividends, 5 bps per position change, signal lagged 1 week, SMA20 "A" and SMA40 "B", 2018-11 to 2026-11, 419 weekly bars, IS 2018-12..2022-12, OOS 2023-01..2026-11 ~4y). Multiple-testing: 2 rules x 31 symbols + 29 crypto coins x 3 lengths; noise hurdle ~0.4-0.5 Sharpe for ~4y weekly. CSVs in sandbox /home/claude/research/{equity,macro,stocks}/ (ephemeral).

## Verdict: no robust out-of-sample edge in any market class. The rule cuts drawdown, not return.
| Class | Result (OOS) |
|---|---|
| Crypto (29 coins, daily, vol-target) | SMA50/100 mean Sharpe 0.26/0.20 vs buy&hold -0.04; beats B&H 26/29, but red-team pending; correlated coins, survivorship in coin list |
| US equity ETFs (9) | Beat B&H Sharpe only SPY A (1.34 vs 1.18), QQQ A (1.25 vs 1.23) ~ties; 15/18 pairs lag B&H. Rule cut max DD (SPY -8% vs -17%) but lowered CAGR (14.6% vs 17.7%). EAFE/EM/energy/health: whipsaw, poor |
| Macro ETFs (bonds, HYG, gold, silver, oil, natgas, DBC, USD, EUR, JPY) | Beat B&H only GLD (A 1.41, B 1.24 vs 1.07; inside noise). Bonds/credit/oil/natgas lag or lose. USO/UNG roll decay caveat |
| Large single stocks (11, survivors) | Equal-weight basket OOS Sharpe 1.36/1.40 vs B&H 1.58; CAGR 31-32% vs 59%; DD -18% vs -29%. IS advantage came from the 2022 drawdown |
Confidence there is no tradable standalone edge: 60-75% per class. Low power: few trades, one bull regime OOS.

## Current signals (latest closed weekly bar 2026-11-30)
- FLAT/below both SMAs: SPY, QQQ, IWM, EFA, EEM, XLK; MSTR, COIN, MU, GOOGL, NVDA; TLT, IEF, HYG, GLD, SLV, UNG, DBC, FXE, FXY; BTC/ETH/SOL (daily SMAs).
- Long signal: XLV (both), UUP (A,B), USO (B only), TSLA and AAPL (both); XLE/XLF above SMA40 only.
=> Rule says mostly flat/defensive. Mixed, weak evidence anyway.

## Market regime 2026-12-09 (scanner subagent; web items are stored copies, labeled)
- FACT (Robinhood 10:53 ET): SPX 7270.74, VIX 21.12; SPY 725.93, QQQ 654.49, TLT 80.85, GLD 347.41, USO 137.45; BTC +6.4%, ETH +7.5%, SOL +5.5% on the day.
- FACT (MarketWatch/Morningstar 11-20): Nasdaq fell >10% week of 11-16, S&P entered correction. Causes cited by analysts are opinion.
- UNVERIFIED (stored CME/tradingeconomics copies, 12-04/12-08, dates inferred): FOMC decision with ~95% priced 25bp hike on 12-09, Nov CPI 12-10 (consensus 3.7% headline / 2.9% core). AVGO and ADBE earnings 12-09 after close. Verify from a live source before relying on it.
- Decision: NO-TRADE (account $0.04, no cleared setup, binary event risk today and tomorrow).

## Lessons (HYPOTHESIS)
- L4: Trend overlays here behave like market-timing/drawdown reducers, not alpha; judge them on drawdown-adjusted outcomes and account survival (relevant to prop-style 5% drawdown limits), not on Sharpe edge.
- L5: Never run big multi-symbol historicals through one MCP call; save to disk or go one symbol per call (a 31-symbol daily request crashed the connection).
