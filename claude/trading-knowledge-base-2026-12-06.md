# Jarvis Trading Knowledge Base (v1.2, 2026-12-06)

Purpose: durable, reusable trading knowledge for this Project. Each claim is tagged:
- [S] sourced this session from a paper or page I retrieved (search excerpts unless noted)
- [T] tested by me this session on real data (see the linked results docs; assumptions listed there)
- [G] general professional knowledge from my training, not re-verified today
- [H] hypothesis: plausible, not tested here

Nothing here is a trade recommendation. Where evidence is thin I say so. See also: btc-research-library, btc-day-trading-playbook, btc-backtest-results, funding-carry-results, trend-and-funding-signals-results.

## 1. Core principles (what survives scrutiny)
1. Edge = positive expectancy AFTER fees, spread, slippage and funding. Win rate alone means nothing. [G]
2. Sizing and risk control decide survival more than entries. Risk-reward ratio was the strongest separator of profitable retail accounts in vendor data (indicative only). [S via playbook]
3. Most day traders lose; persistent skill is very rare (Barber/Odean line of work). [S via research library]
4. Intraday technical rules are rarely profitable once REAL transaction costs are used; one tick-level FX study found real costs wiped out most apparent profit. [S]
5. Technical-rule profitability claims must survive data-snooping control (White reality check, SPA). Studies that do this find mixed results; some find edge in specific markets and periods (e.g. Chinese equities), which is evidence of market-specific, not universal, effects. [S]
6. The best-documented systematic premium across assets is trend/time-series momentum. Full text of Moskowitz, Ooi, Pedersen (2012) read: significant persistence in each of 58 liquid futures over 1-12 months, partly reversing at longer horizons; a diversified TSMOM portfolio has little exposure to standard factors and does best in extreme markets; it lost sharply when the 2008-09 crisis ended. Trend evidence also reaches back to 1880 (Hurst, Ooi, Pedersen, excerpt only). It works at slow horizons (weeks to months), with long drawdowns, not at 1-minute scale. [S]
7. Volatility scaling of positions improves Sharpe and reduces tail events in many studies; scaling momentum by volatility reduces crash risk (Barroso and Santa-Clara 2015, excerpt only). [S]
8. Beware backtest Sharpe ratios from low-volatility, tail-risk strategies: funding carry showed Sharpe 3-10 in sample while the real risks (venue failure, margin calls) were absent from the data. [T]
9. Crypto trend test (BTC, ETH, SOL daily, vol-targeted, 10 bps costs): out-of-sample 2022+ Sharpe 0.5-0.9 for the better SMA variants vs about 0.1-0.4 for buy-and-hold, with drawdowns cut by half or more. Not statistically established: bootstrap intervals for the Sharpe difference span zero, fewer than half of variants clear the noise hurdle, three surviving assets, one regime. [T]

## 2. Edge math (use trading_trade_stats)
- Expectancy (in R) = winRate x avgWin - (1 - winRate) x avgLoss. [G]
- Break-even win rate = 1 / (1 + payoff). At 1:2 payoff you need >33.3% before costs. [G]
- Kelly f = W - (1 - W)/payoff. Use at most half Kelly; Kelly from <100 trades is unreliable. Negative Kelly = no edge. [G]
- Sample size: with per-trade std ~1R, the standard error of mean R is 1/sqrt(n). Distinguishing +0.2R from zero needs roughly n >= 100. Under 30 trades supports no conclusion. [G]
- Risk of ruin rises steeply with risk per trade; 0.25-1% per trade is the professional range. [G]
- Leverage is not edge. Size from stop distance; liquidation must sit far beyond the stop. [G]

## 3. Backtest integrity checklist (use trading_backtest_ema_trend)
1. No look-ahead: signal at bar close, trade next bar. Test with freqtrade-style lookahead analysis if porting. [S via library]
2. Costs: fee + spread + slippage + funding on every change of position. Engines agree at zero cost and diverge on cost handling. [S via library]
3. Hold out data you never touched. Prefer purged/embargoed walk-forward and combinatorial purged CV. [S via library]
4. Count every variant tried. Deflate the best result by the trial count (deflated Sharpe, probability of backtest overfitting). The MCP tool logs trials and prints the noise hurdle. Use a block bootstrap on the Sharpe DIFFERENCE vs the benchmark; a good-looking gap can still have an interval spanning zero. [S via library, T]
5. Need enough trades (>=30 out of sample, ideally >=100) and multiple regimes. [G]
6. LLM-driven strategy search is itself a many-trials search; structural no-look-ahead guards matter more than statistics. [S via library]
7. Paper trade >= 4 weeks before any real size; real fills differ. [G]
8. Check data regime breaks before computing: Hyperliquid funding rows before 2023-06-08 are 8-hour-period rates, not hourly; mixing them overstated carry until caught. [T]
9. Test on assets you did not pick for being survivors; BTC, ETH and SOL are survivors, which flatters any trend rule. [T]

## 4. Market microstructure and derivatives
- Perpetual futures: funding keeps perp near spot; perp-spot deviations in crypto are larger than in FX and shrink over time; funding information helps forecast volatility more than direction. [S via library]
- Hyperliquid funding is hourly with a baseline of 0.00125% per hour (about 11% a year); about half of all hours for BTC and ETH sat exactly at baseline; about 13% (BTC/ETH) and 24% (SOL) of hours were negative. [T]
- Funding level did not predict next-week BTC returns (185 weeks, correlation 0.06, terciles not significant). [T]
- Cross-venue: OKX and Hyperliquid BTC funding correlated only 0.28 over 3 months; trading the gap at taker fees loses to switching costs. [T]
- Liquidity: displayed depth overstates real liquidity in cascades; Oct 2025 saw ~$19B of leveraged liquidations in ~24h. Stops can slip badly. [S via library]
- Order flow imbalance, spread and adverse selection carry stable predictive importance at 1-second scale, but need level-2 data, low latency and maker economics. Not reachable with candles. [S via library]
- Open interest + price: rising OI with rising price = new longs; falling price with rising OI = new shorts; both are positioning descriptions, not signals by themselves. [G]
- Liquidation clusters attract price short term but are widely watched; treat as risk map, not edge. [H]
- Binance and Bybit public APIs are geo-blocked from this environment; OKX and Hyperliquid are reachable. Do not route around eligibility blocks. Historical open interest was not available from these public sources. [T]

## 5. Asset-class cheat sheet
Crypto: 24/7, high vol, funding and liquidation risk, weekend thin liquidity, exchange counterparty risk, many manipulated small caps. Use BTC/ETH for liquidity. [G]
Equities: earnings gaps, overnight gap risk, dilution in small caps, borrow limits for shorts, sector rotation; PDT rule applies to small US margin accounts. [G]
Options: price = intrinsic + time value; IV vs realized vol is the main edge question; defined-risk spreads cap loss; theta works against buyers, short gamma blows up in gaps; expiry and assignment mechanics matter. [G]
FX: sessions (Tokyo, London, New York) drive liquidity; central-bank rate differentials and carry; carry trades crash in risk-off. [G]
Futures: margin, contract specs, roll/expiry, contango/backwardation; leverage amplifies drawdown. [G]
Commodities: inventory reports, weather, OPEC/geopolitics, roll yield; seasonal patterns exist but are fragile. [G]
Fixed income/macro: yield curve, real yields, credit spreads; rate-sensitive assets (growth stocks, gold, USD) respond to repricing of Fed expectations. [G]
Correlations are unstable: in stress, correlations rise toward 1. Count correlated positions as one bet. [G]

## 6. Strategy families and where each tends to work
- Trend following: slow, positive skew in theory, long drawdowns; needs vol-scaled sizing. Best evidence base in the literature [S]; in crypto 2022-26 it cut drawdowns and improved Sharpe but not significantly [T].
- Mean reversion: works in ranges, loses to trends; shorts into momentum are the classic blow-up. [G]
- Breakout/momentum intraday: costs dominate; unproven on candles. [S/G]
- Carry (funding, basis, FX): tested on Hyperliquid perps 2023-06 to 2026-12. BTC always-on delta-neutral carry earned about 11.7% a year on capital overall but 6.8% in 2025-26 (ETH 6.0%), about 2-3 points over an assumed 4% risk-free rate. SOL fell to 2.6% out of sample, below the risk-free rate. Funding decayed from about 24% a year (BTC 2024) to about 6% (2026). Trailing-funding filters did worse than always-on. A 5x short leg needs margin top-ups: BTC rose more than 19.5% within 30 days of 18% of start days. Tail risks are not in the data. Verdict: real, shrinking, low-return yield; not a high-Sharpe edge. [T]
- Event-driven: edge usually belongs to those with speed or information; retail rarely has it. [G]
- Regime filters: hidden-Markov regime models beat a single-regime random walk for BTC/ETH one-step forecasts in one study; use regimes to size and filter, not to predict direction. [S via library]

## 7. Behaviour rules (from the data)
Doubling down and revenge trading marked the worst accounts. Daily loss limit, 3-loss cool-off, written invalidation before entry, no widening stops. Enforced by trading_risk_gate. [S via playbook + G]

## 8. Capability ledger (what I can and cannot do)
Can: research with search tools; compute with code; pull Coinbase spot candles and Hyperliquid and OKX funding; run cost-aware backtests with a trial-count guard and bootstrap; log decisions; write skills and MCP servers. Built this session: jarvis_trading_mcp (9 tools, tested, with research scripts), three proposed skills, and three result docs (carry, trend, funding signals).
Cannot: change my own model weights; remember anything not written to Project docs or memory; see live order books or perp prices from this sandbox; guarantee profit; place live trades without your explicit approval and configured limits.
Learning protocol: every signal and trade goes into the journal; after >= 30 closed trades per strategy run trading_trade_stats; only then change a strategy. Record what was tried, including failures.

## 9. Open research queue
DONE 2026-12-06: funding carry (BTC, ETH, SOL); cross-venue OKX vs Hyperliquid; funding as a directional signal; vol-targeted trend on BTC/ETH/SOL; full-text read of Moskowitz 2012.
Remaining:
1. Purged walk-forward on the trend rule, plus equities, gold and bonds to test generality beyond crypto survivors.
2. Actual current T-bill yield instead of the assumed 4% in the carry and trend tests.
3. Read full text of Barroso-Santa-Clara 2015 and Hurst-Ooi-Pedersen (only excerpts so far); extract their cost and capacity numbers.
4. Which venue does the user actually use (BTCC vs MyFundedPerps) and its fee, funding, leverage rules.
5. Paper trade the slow trend rule for 4+ weeks through the journal before any real size; needs the user's approval and configured risk limits.

## 10. Sources and data used
- Moskowitz, Ooi, Pedersen, Time series momentum, J. Financial Economics (sciencedirect S0304405X11002613), full text read
- Hurst, Ooi, Pedersen, A Century of Evidence on Trend-Following Investing (excerpt)
- Trend-following via dynamic momentum learning, arXiv 2106.08420 (excerpt)
- The Impact of Volatility Targeting (Harvey et al.); Barroso and Santa-Clara 2015 as cited in arXiv 2609.07946 (excerpts)
- Does frequency matter for intraday technical trading? (Finance Research Letters, S1544612316300587) (excerpt)
- Technical analysis profitability without data snooping bias, Chinese stock market (Int. Review of Finance) (excerpt)
- Psaradellis et al., Technical analysis, spread trading and data snooping control (IJF 2023) (excerpt)
- Data: Hyperliquid public funding history (BTC, ETH, SOL, hourly, from 2023-06-08); OKX BTC-USDT-SWAP funding (about 3 months); Coinbase Exchange daily and intraday candles (BTC, ETH, SOL).
