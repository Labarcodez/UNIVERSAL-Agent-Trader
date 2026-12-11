# BTC Research Library (compiled 2026-12-06)

Research only. No strategies tested in this pass. Items marked [read] I read an abstract or page; [listed] I only saw a title/snippet. Verify before relying on a claim.

## 1. What the evidence says about day trading itself
- Barber, Lee, Liu, Odean, "The cross-section of speculator skill: evidence from day trading" [read snippet]: the vast majority of day traders lose money; only about 4,000 traders per year (under 1% of the population) earned reliable positive abnormal returns net of costs the following year. Persistent skill exists but is extremely rare.
- Barber et al., "Do day traders rationally learn about their ability?" [read snippet]: unprofitable traders tend to quit; traders start small and scale up with experience.
- TradeMedic (2026, 500k accounts) [read]: 17.3% net profitable; risk-reward ratio was the strongest separator; doubling down and revenge trading marked the worst accounts. Vendor data, so treat as indicative.
- Takeaway: the realistic goal is to be in the rare persistent group, which requires a cost-aware positive-expectancy edge plus discipline. Not guaranteed.

## 2. Perpetual futures structure (BTC's main derivative)
- He, Manela, Ross, von Wachter, "Fundamentals of Perpetual Futures" (arXiv 2212.06888, v7 Sep 2026) [read abstract]: derives no-arbitrage prices; perp-spot deviations in crypto are larger than in FX, comove across coins and shrink over time; an implied arbitrage strategy shows high Sharpe ratios. Implication: funding/basis is a structural, non-directional return source.
- "Perpetual futures as predictors of Bitcoin volatility" (ScienceDirect, 2026) [read highlights]: funding rates add strong incremental information for forecasting spot volatility, mainly at weekly and monthly horizons. Implication: funding helps size risk and set regimes more than it picks direction.
- Funding carry and cross-venue spread, Hyperliquid vs centralized venues (SSRN 6993978) [listed]: claims a significance-tested carry edge. Needs verification of costs, capacity and risk.
- "Funding fragility..." and "Funding-anchored asset pricing for perpetual futures" (ScienceDirect) [listed].
- Practitioner guides on funding arbitrage (OneKey, Upshift, Earnpark) [listed]. Risks to check: exchange risk, liquidation of the short leg, funding sign flips, fees.

## 3. Microstructure and high-frequency prediction
- "Better inputs matter more than stacking another hidden layer" (BTC/USDT LOB, 100 ms+) [read abstract]: tests logistic regression, XGBoost, DeepLOB, Conv1D+LSTM; the framing is that data preprocessing and features drive gains more than model depth.
- "Explainable patterns in cryptocurrency microstructure" (Binance perps, 1-second, 2022 to Oct 2025) [read abstract]: order-flow imbalance, spread and adverse-selection features show stable importance across coins; includes a conservative top-of-book taker backtest. Check its net-of-cost result before drawing conclusions.
- Hawkes-based LOB forecasting; Deep learning for digital-asset LOBs; Hybrid VAR + neural net for order flow imbalance [listed].
- Takeaway: tick-level edges exist in research but need co-located execution, maker rebates and level-2 data. Not reachable with 15-minute candles or retail latency.

## 4. Regimes, volatility and time-of-day
- Bayesian non-homogeneous hidden Markov models for BTC/ETH [read abstract]: a 4-state model (bull, bear, calm) beat a single-regime random walk in one-step forecasts. Regime-aware logic is academically supported.
- Bouri et al., "On the intraday return curves of Bitcoin: predictability and trading opportunities" [listed, PDF at kar.kent.ac.uk/93919]; "Bitcoin time-of-day, day-of-week, month-of-year effects"; "Calendar effects in Bitcoin returns and volatility" (Kinateder 2021) [listed]. Time-of-day volatility patterns are well documented; return predictability is weaker and fragile.
- Liquidation cascades [listed]: Oct 10-11 2025 saw about $19B of leveraged positions liquidated in roughly 24 hours; preprint "Hidden liquidity, displayed depth, and execution risk during a Bitcoin perpetual futures liquidation cascade". Lesson: stops can slip badly in cascades; displayed depth overstates real liquidity.

## 5. Avoiding self-deception (most important for a self-learning trader)
- López de Prado methods: triple-barrier labels, meta-labeling, purged and embargoed cross-validation, combinatorial purged CV, deflated Sharpe ratio, probability of backtest overfitting [read snippets of repos].
- "What survives honest evaluation? Leakage-safe, search-aware assessment of LLM-driven strategy discovery" [read abstract]: LLM agents run many implicit backtests; the best one must be deflated by the trial count. A look-ahead-leaky strategy with Sharpe 35 passed deflation tests, so the structural no-look-ahead guard matters more than the statistics.
- "Can a search hold its own bar?" [read abstract]: in-loop deflation can be gamed by near-duplicate candidates; use a pre-registered variance floor and a high-water-mark threshold.
- "Implementation risk in portfolio backtesting" [read abstract]: five open-source engines agree at zero cost and diverge only through transaction-cost handling. Costs are where backtests lie.
- Rule for me: log every configuration tried, deflate by that count, and prefer pre-registered hypotheses over search.

## 6. Reinforcement learning / ML on crypto
- "Recurrent reinforcement learning crypto agent" (XBTUSD perp on BitMEX) [read abstract]: reports 350% net over about five years, with 71% of that from funding profit. Even the success case is mostly a funding-carry story, not a directional-prediction story.
- "Ensemble of deep RL for automated crypto trading" [read abstract]: improves out-of-sample over benchmarks with periodic retraining. Treat with caution; RL papers often omit realistic execution.

## 7. Risk and sizing
- Kelly criterion: full Kelly is too aggressive; half or quarter Kelly is standard, and a negative Kelly result on a real journal means no demonstrated edge [read, practitioner source]. Fractional Kelly sacrifices some growth for much lower drawdown.
- Trade sizing techniques for drawdown and tail-risk control (SSRN) [listed].
- Own rule set lives in the btc-trading-discipline skill and the playbook doc.

## 8. Repositories and tools
Backtesting and execution:
- freqtrade/freqtrade [read]: open-source crypto bot with backtesting, hyperopt, FreqAI, plus built-in `lookahead-analysis` and `recursive-analysis` commands to detect look-ahead bias. Docs warn about hyperopting parameters that change predictions.
- jesse.trade [listed]: Python algo trading for crypto.
- vectorbt (zients/vectorbt, vectorbt.dev) [listed]: fast vectorized backtesting.
- nautechsystems/nautilus_trader [listed]: event-driven Rust/Python engine, institutional-style.
- hummingbot.org [listed]: market-making framework, relevant to maker-fee execution.
- botcrypto-io/awesome-crypto-trading-bots [listed].
Research method libraries:
- Neyt/How-To-Backtest-Correctly [read]: triple-barrier, meta-labeling, purging, CPCV, deflated Sharpe.
- landtml/finlab-ml (quantowl) [read]: AFML toolkit: purged CV, PBO, deflated Sharpe, HRP, bet sizing.
- achillekrtf/AFML_Public [read]: worked example with meta-labeling and purged walk-forward.
Curated lists:
- grananqvist/awesome-quant-machine-learning-trading, ernie55ernie/awesome-quant, ai4finance-foundation/awesome_ai4finance, leoncuhk/awesome-quant-ai, tradingaihub/awesome-quant [listed].
User-requested:
- tradermonty/claude-trading-skills [read earlier]: backtest-expert, edge-strategy-reviewer, position-sizer, drawdown-circuit-breaker, pre-trade-discipline-gate, crypto-regime-analyzer, trade-performance-coach.
Data:
- Coinbase public candles API (works from this sandbox shell); Hyperliquid candles, funding history, predicted fundings, order book via Firecrawl Alexandria; Yahoo/Twelve Data for other assets.

## 9. What I now believe (and what to do next, after the user lifts the no-testing hold)
Beliefs, with confidence:
1. Directional intraday scalping on candles has no demonstrated edge after costs (high confidence; my own 3-year test plus academic base rates).
2. The best-documented structural returns in BTC perps are funding/basis carry and volatility-regime risk control, not price prediction (medium confidence; needs cost and risk verification).
3. Process quality (sizing, stops, discipline, overfitting control) is what separates the rare persistent winners (high confidence).
Candidate research order when testing resumes:
1. Funding-rate carry: historical Hyperliquid/Binance funding vs costs, margin and liquidation risk, delta-neutral version.
2. Funding/open-interest as regime filters for the existing slow trend candidate.
3. Re-test with purged CV and deflated Sharpe, logging every trial.
4. Order-flow features only if level-2 data and maker execution are available.

## 10. Open questions
- Does funding carry survive realistic margin, borrow and exchange-risk costs over 2023-2026?
- Which exchange does the user actually trade on (BTCC per memory; MyFundedPerps tools exist), and what are its fees, funding and leverage rules?
- Is the user's goal income from carry, or directional day trading?
