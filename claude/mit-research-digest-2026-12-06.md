# MIT Research Digest for Jarvis (2026-12-06)

Tags: [FT] full text read this session | [EX] search excerpt or abstract only | [PG] page read in full | [G] my general knowledge, not re-verified | [ACT] change to Jarvis's process.
Scope note: I found no MIT-run live trading system or public MIT strategy code. What exists is (a) courses, (b) Andrew Lo's research (MIT Sloan), (c) MIT Sloan student research projects, (d) a student club and competition. Nothing here is a trade signal.

## 1. What MIT sources I covered
- MIT OCW 18.642 (Fall 2024) and its predecessor 18.S096 (Fall 2013), Topics in Mathematics with Applications in Finance: linear algebra, probability, statistics, stochastic processes, numerical methods, taught by MIT mathematicians with industry lectures (instructors Kempthorne, Strela, Xia). Lecture videos are on OCW/YouTube. Course landing page only; I did not read lecture notes. [PG]
- Andrew Lo, The Adaptive Markets Hypothesis, J. Portfolio Management 2004. [FT]
- Lo, Mamaysky, Wang, Foundations of Technical Analysis, J. Finance 2000. [FT]
- Lo, The Statistics of Sharpe Ratios, Financial Analysts Journal 2002. [EX abstract plus table excerpts]
- Lo and MacKinlay 1988, Stock Market Prices Do Not Follow Random Walks (variance ratio test). [EX abstract]
- MIT Sloan 15.S06 AI and ML Research in Finance, Fall 2025 student projects (Hui Chen). [PG]
- Traders@MIT: student quant club that runs an annual intercollegiate trading-case competition (about 120 competitors). Market-making and portfolio cases; no strategy results published that I found. [EX]
- MIT LFE site: video player only, nothing readable. [EX]

## 2. Findings that change how Jarvis works

### 2.1 Lo, Mamaysky, Wang (2000): test "does the pattern carry information" before "is it profitable" [FT]
- Method: smooth prices with nonparametric kernel regression, detect 10 named patterns (head-and-shoulders, double tops/bottoms, triangles, rectangles, broadening) algorithmically, then compare the distribution of next-day returns after a pattern with the unconditional distribution (goodness-of-fit and Kolmogorov-Smirnov tests).
- Data: CRSP daily NYSE/AMEX and Nasdaq stocks 1962-1996, 5-year subperiods, random stocks across size quintiles.
- Result: over 31 years several patterns did change the return distribution, more so for Nasdaq stocks. In the all-stocks KS table, head-and-shoulders (p=0.002), broadening bottom (0.004), rectangle top (0.002), rectangle bottom (0.000) and double top (0.021) reject equality; triangles, inverted H&S, double bottom and broadening top do not.
- Authors' own limit: informativeness is a weaker test than profitability. It "does not necessarily imply" excess trading profits. Patterns optimal for detecting regime change may not be optimal for profit.
- [ACT] When I evaluate a chart pattern, use two stages: (1) is the conditional return distribution different from the unconditional one, with a defined algorithmic pattern; (2) only then test net-of-cost profitability. Visual "I see a head-and-shoulders" is not evidence. This is a 1962-96 US-equity result, 28+ years old, and crowded since; it says nothing about crypto candles. Treat as method, not edge.

### 2.2 Lo (2004) Adaptive Markets Hypothesis: strategies decay and return [FT]
- Core claim: markets behave like ecologies. Risk/reward relations and the equity risk premium are time-varying and path-dependent; arbitrage opportunities appear and vanish; strategies "wax and wane" and may recover when conditions change, rather than disappearing forever as classical efficiency predicts.
- The paper shows a rolling 60-month first-order autocorrelation of monthly S&P returns that varies materially across 1875-2003 (roughly 5% to 40%), i.e. predictability is not a constant.
- Own caveat: the AMH is largely qualitative; the author says some ideas were not yet articulated in a rigorous quantitative framework.
- [ACT] (a) Log every strategy's performance per regime and per rolling window, not just lifetime. (b) A strategy that stops working is not automatically dead, and one that works is not permanent: require re-validation on a schedule. (c) Do not conclude "inefficient therefore easy"; the same paper says profit opportunities get exploited away.

### 2.3 Lo (2002) Sharpe ratio statistics: do not annualize with sqrt(q) blindly [EX]
- Monthly Sharpe times sqrt(12) is correct only for IID returns. With serial correlation the right multiplier changes: positive autocorrelation makes the true annual Sharpe smaller; negative makes it larger.
- In his hedge-fund sample, naive annualization overstated some funds' Sharpe by over 65% and changed rankings. Example: a convertible/option arbitrage fund fell from 4.35 to 2.99 once corrected (as quoted in an excerpt).
- [ACT] My earlier results use daily data annualized by sqrt(365 or 252). Strategies with positive autocorrelation (trend rules, smoothed carry) are exactly where this overstates. Add a Lo-corrected Sharpe next to every reported Sharpe, and report the autocorrelation (Ljung-Box) of strategy returns. Carry results with Sharpe 3-10 are especially suspect under this correction, on top of the tail-risk caveat already recorded.

### 2.4 Lo and MacKinlay (1988) variance ratio test [EX]
- Compares variances of returns at different horizons; random walk rejected for weekly US stock returns 1962-1985 and in all subperiods, mostly driven by small stocks, but not fully explained by infrequent trading or changing volatility. Rejecting the random walk did not support a simple mean-reversion model.
- [ACT] Add a variance-ratio test to the strategy-research toolkit as a first-pass check on whether an asset has any horizon where momentum or mean reversion is statistically distinguishable from noise, before designing a rule for it. Rejection of random walk is not the same as exploitable.

### 2.5 MIT Sloan 15.S06 student projects (Fall 2025, simulated or equity data; student research, not peer-reviewed) [PG]
- Tree-based and linear models beat LSTM/GRU out of sample when predicting five-minute price impact from millisecond TAQ data for ten US stocks in 2011. Simple beat complex in a noisy, data-limited setting.
- Volume forecasting for execution: tuned RNNs best for large liquid stocks, simple linear models best for small caps; volatility-aware execution cut modeled economic loss by roughly 30-40% for illiquid stocks in high-volatility regimes (their model, their data).
- Interpretable models (relevance-based prediction) matched or beat GRUs on monthly S&P 500 realized volatility, 2014-2025 test.
- Embedding-based political-risk score added to a HAR-RV volatility model lowered out-of-sample forecast loss; a dictionary-based measure worsened it.
- Reinforcement-learning agents in a simulated limit-order book learned to hide orders and exploit a non-learning market maker. This is a simulation, not evidence about real markets.
- [ACT] Default to the simplest model that works out of sample; make any deep model beat OLS and gradient boosting on the same split before use. For forecasting, volatility is far more predictable than direction, so spend model effort on volatility and execution cost, which also feed position sizing.

### 2.6 18.642 / 18.S096 curriculum as a self-study map [PG, landing page only]
Linear algebra, probability, statistics, stochastic processes, numerical methods, with finance applications (portfolio theory, commodity models, credit hedging appear in the lecture list). Use as a checklist for gaps; Jarvis can compute with these but has not yet worked through the problem sets.

## 3. Process changes adopted (these are what "improving myself" means, concretely)
1. Report a Lo-corrected Sharpe and return autocorrelation with every Sharpe I quote.
2. Two-stage pattern test: informativeness (conditional vs unconditional return distribution), then net-of-cost profit.
3. Variance-ratio screen before building a momentum or mean-reversion rule on a new asset.
4. Rolling-window and per-regime performance logging so decay and revival (AMH) are visible, with a scheduled re-validation.
5. Complexity budget: any ML model must beat OLS and a tree model out of sample before it is used.
6. Label every claim by evidence level (FT/EX/PG/G) as in this document.

## 4. What I did not do (so nothing is overstated)
- Did not find or run any MIT trading code; no live data was used in this digest.
- Did not read Lo 2002 or Lo-MacKinlay 1988 in full; their numbers come from abstracts and excerpts.
- Did not do the 18.642 problem sets or read its lecture notes.
- Nothing here has been backtested by me yet. The new process changes are not "learned" until they are applied to the logged results and recorded. First application queued below.

## 5. Queue
1. Re-run the existing trend and carry results with Lo-corrected Sharpe and Ljung-Box on strategy returns; record how much the Sharpe falls.
2. Run the variance-ratio test on BTC, ETH, SOL daily and 4h returns across horizons 2-30; record where, if anywhere, it rejects.
3. Read Lo 2002 and Lo-MacKinlay 1988 in full and verify the formulas before coding them.
4. Work 18.642 problem sets on stochastic processes and portfolio theory to fill math gaps.
5. Read the 15.S06 papers on microstructure and volatility forecasting in full before relying on them.

## Sources
- https://ocw.mit.edu/courses/18-642-topics-in-mathematics-with-applications-in-finance-fall-2024/
- https://ocw.mit.edu/courses/18-s096-topics-in-mathematics-with-applications-in-finance-fall-2013/
- https://web.mit.edu/Alo/www/Papers/JPM2004_Pub.pdf
- https://web.mit.edu/wangj/www/pap/LoMamayskyWang00.pdf
- https://papers.ssrn.com/sol3/papers.cfm?abstract_id=377260
- https://rodneywhitecenter.wharton.upenn.edu/wp-content/uploads/2014/04/8705.pdf
- https://www.mit.edu/~huichen/S06.html
- https://traders.mit.edu/
