# ML-for-Trading Research Digest, non-MIT sources (2026-12-06)

Tags: [FT] full text or large passages read this session | [EX] abstract or search excerpt only | [2nd] claim reported inside another paper, not checked at source | [ACT] change to Jarvis's process.
Nothing here is a trade signal. I have not run any of these methods on our data yet.

## 1. Bottom line
1. Where ML has the strongest support (equity cross-section, large panels), the gains come from nonlinear interactions among momentum, liquidity and volatility signals, and they have decayed since about 2004.
2. For our setting (a few liquid crypto assets, hourly to daily), the best-documented result is negative on naive use and conditional on careful use: forecasts have some information, but costs and turnover decide whether it is tradable.
3. Complexity is not the lever. Execution discipline, validation design and sizing matter more than architecture.
4. Deep models trained on one dataset or one regime lose much of their accuracy on new data.

## 2. Evidence by institution and paper

### Chicago Booth / Yale: Gu, Kelly, Xiu, Empirical Asset Pricing via Machine Learning (RFS 2020) [EX]
- Compares linear models, dimension reduction, boosted trees, random forests and neural nets on US stock returns. Trees and neural nets win, attributed to nonlinear predictor interactions. All methods agree on the dominant signals: momentum, liquidity, volatility.
- Reported out-of-sample: an S&P 500 timing strategy from neural-net forecasts had Sharpe 0.77 vs 0.51 buy-and-hold (excerpt).
- [ACT] Prefer tree and neural models only where there are many predictors and many assets; give them the same signals the linear baseline gets, and require them to beat it out of sample.

### University of Oxford / Oxford-Man Institute: Lim, Zohren, Roberts, Deep Momentum Networks (2019) [EX]
- LSTM trained to output positions directly by optimizing Sharpe, inside a volatility-scaling framework, on 88 futures. Abstract: more than 2x Sharpe of traditional methods before costs, still better at costs up to 2-3 basis points; turnover regularization added for costly assets.
- Their stated point: win rate and classification accuracy are poor targets for trend strategies because profit depends on magnitude and sizing.
- [ACT] Train on a risk-adjusted, cost-aware objective, not directional accuracy. Caution: 2-3 bps is far below the 10 bps I assume for crypto perps, so the published edge may not survive our costs.

### Oxford and others: limit-order-book deep learning [EX + benchmark read]
- DeepLOB (Zhang, Zohren, Roberts 2018) reported stable out-of-sample accuracy on London Stock Exchange data. [EX]
- Benchmark of 15 LOB deep models (Sapienza and J.P. Morgan AI Research, 2023): every model drops significantly on new data; F1 on newer NASDAQ sets about 48-61% and well below the older FI-2010 set, suggesting overfit to that set; the paper's own trading simulation assumed no fees and found profitability far from guaranteed. [FT passages]
- Other 2025 work finds better inputs matter more than extra layers on crypto LOB data. [EX]
- [ACT] Do not build LOB deep models: we have no level-2 feed and latency/maker economics are out of reach. Revisit only if a venue gives L2 history.

### Duke / Oklahoma: Harvey, Liu, Zhu, ...and the Cross-Section of Expected Returns (RFS 2016) [EX]
- With about 700 tests in the literature, a newly discovered factor should clear t > 3.0 (p about 0.27%) rather than 2.0.
- [ACT] Count every signal and parameter combination I try. A t-statistic of 2 is not evidence after many tries. Keep the trial counter and report the adjusted hurdle.

### Chen and Dim, High-Throughput Asset Pricing (2023-25) [FT passages]
- Mined 136,000 long-short strategies with empirical Bayes using only real-time data. Top 1% earned 5.7% a year out of sample (1983-2020), similar to 5.9% for 200 published strategies; Sharpe 1.46 vs 2.03 for published (which carry look-ahead bias).
- Returns are concentrated before 2004: 8.17% a year 1983-2005 vs 2.03% 2005-2020. Ticker-based strategies showed no predictability. 91% of the top 1% were accounting-ratio strategies.
- Simple false-discovery hurdles (one popular rule) rejected nearly all strategies although thousands had real out-of-sample returns, so the choice of multiple-testing method itself matters. Authors say structural breaks need theory; data mining cannot repair them.
- [ACT] Expect post-publication and post-structural-break decay; estimate edges with shrinkage rather than raw in-sample numbers; use rolling and regime-split evaluation. This agrees with the Lo adaptive-markets point in the MIT digest.

### Bitcoin ML under costs: Bysik and Slepaczuk (2026) [FT passages]
- 27-fold walk-forward on about 70,000 hourly BTC-USDT observations 2018-2026; XGBoost, LSTM, iTransformer.
- Naive sign-based trading: large post-cost losses (annualized return about -64% long-only, -93% long-short at 10 bps; 10,000+ trades). A filter that trades only when forecast magnitude exceeds a cost-based threshold cut trades to about 250 and gave long-only return 65.4%, Sharpe 1.09 vs buy-and-hold Sharpe 0.82 over the same sample.
- But: paired block-bootstrap tests do NOT show significant outperformance over buy-and-hold after multiple-testing correction (Sharpe difference CIs about -0.4 to +0.9); profitable in 16 of 27 folds, positive Sharpe in 14; one asset, one venue; drawdown about -67% to -77%. XGBoost beat LSTM and iTransformer descriptively but not significantly. Cost sensitivity: long-only return falls from 82.5% at 0 bps to 51% at 15 bps and about 32% at 20 bps (same filter re-run each time).
- Authors' conclusion: execution discipline matters more than model choice.
- [ACT] Adopt the cost-aware trade filter (trade only if expected move exceeds k times round-trip cost). Matches our own earlier finding that costs dominate. Treat 'beats buy-and-hold' as unproven until a bootstrap interval excludes zero.

### Overparameterized models: Kelly et al. 'virtue of complexity' and critics [2nd, plus FT on Coqueret and Laguerre]
- Claim (Kelly, Malamud, Zhou 2024): market-timing performance rises with parameter count. Critics cited in Coqueret and Laguerre (2025-26): Nagel says the random-Fourier-feature construction collapses to low-complexity kernel ridge, effectively volatility-timed trend following; Buncic and Guo et al. find the pattern reverses when an intercept is included; Cartea et al. say noise is underestimated. [2nd, not checked at source]
- Coqueret and Laguerre (FT passages): when the predictor-return relation drifts between training and test ('posterior drift'), overparameterized models lose out of sample, more so when the signal is weak; results are sensitive to sub-period and complexity setting; they recommend caution with large linear models. Typical monthly return-forecast R-squared is below 5%.
- A Guo et al. paper finds the benefit of ridgeless over ridge vanishes at large parameter-to-observation ratios. [EX]
- [ACT] No 'more features is better' assumption. Regularize, test across sub-periods, and compare against a low-dimensional vol-timed trend baseline, which may be what the complex model is rediscovering. This links to my existing trend result.

### Simple vs complex time-series models: Zeng et al. (AAAI 2023) [EX]
- A one-layer linear model (DLinear) beat sophisticated Transformer forecasters on nine standard benchmarks, often by 20-50%. A Hugging Face reply disputes that Transformers are ineffective. These are general forecasting benchmarks, not return prediction.
- [ACT] Always include a naive and a linear baseline; do not assume attention models help on noisy returns.

### Reinforcement learning and backtest overfitting: Gort et al. (AAAI-workshop style paper, 2022) [FT passages]
- Uses combinatorial cross-validation to estimate a probability of backtest overfitting (PBO) per agent and rejects agents above 10%: PPO 8.0% and TD3 9.6% accepted, SAC 21.3% rejected; a walk-forward-tuned PPO scored 17.5% (rejected). Test window May 1 to June 27, 2022, about two months and two crashes.
- Weakness: very short test window; authors report outperformance of accepted agents, but that is thin evidence.
- Survey of 167 RL-in-finance papers and the FinRL benchmark libraries stress low signal-to-noise, survivorship bias and overfitting. [EX]
- [ACT] If I ever test RL, gate it with a PBO estimate and many seeds. Do not use RL for live decisions; RL results here are research-grade only.

### LLM agents for trading [EX]
- A 2026 survey frames 'agentic trading' (perception, memory, reasoning, action, adaptation). I found no out-of-sample evidence that general LLM agents produce net-of-cost edge. Treat as unproven. Useful uses for me: news triage, document reading, code and research, not signal generation.

## 3. Process rules adopted for ML work (Jarvis)
1. Baselines first: buy-and-hold, vol-targeted trend, OLS or ridge, then trees. A deep model must beat the best of these out of sample.
2. Targets: predict volatility and magnitude, size by expected value after costs; do not optimize accuracy.
3. Cost-aware filter: act only when forecast edge exceeds a multiple of round-trip cost; report net results at 5, 10, 15, 20 bps.
4. Validation: purged walk-forward or combinatorial purged CV; at least 20 folds where data allow; report per-fold hit rate and worst fold.
5. Inference: block bootstrap on Sharpe differences vs benchmark; trial-counting and an adjusted significance hurdle (HLZ-style t > 3); report PBO or deflated Sharpe.
6. Regime stress: report by sub-period and expect decay; re-estimate on rolling windows.
7. Reporting: every result states data, venue, sample length, costs, number of variants tried, and whether it beats a simple baseline significantly.
8. No live use of any ML signal without a paper-trade record and your approval.

## 4. What this does not give us
- No source here proves a net-of-cost ML edge in crypto perps. The only crypto ML study I read in detail did not beat buy-and-hold significantly.
- Several papers are preprints or single-author arXiv papers not yet peer-reviewed; some numbers come from search excerpts.
- Equity-cross-section ML results do not transfer automatically to a handful of crypto assets.

## 5. Queue
1. Build the cost-aware filter into the existing trend backtest and re-run with 5-20 bps and block-bootstrap intervals (needs your approval to treat as research only).
2. Add a baseline ladder (buy-and-hold, vol-targeted SMA, ridge, gradient boosting) on BTC/ETH/SOL daily and 4h with purged walk-forward; log trial count.
3. Read in full: Gu-Kelly-Xiu, Harvey-Liu-Zhu, Lim et al. (check their cost assumptions), Lopez de Prado purged CV and deflated Sharpe.
4. Test a volatility-forecasting model (HAR-RV style) for position sizing, since volatility is more predictable than direction.
5. Check a crypto-specific replication of any claim before relying on it.

## Sources
- https://www.nber.org/papers/w25398 (Gu, Kelly, Xiu)
- https://arxiv.org/abs/1904.04912 (Lim, Zohren, Roberts)
- https://arxiv.org/abs/1808.03668 (DeepLOB); https://arxiv.org/abs/2308.01915 (LOBCAST benchmark)
- https://www.nber.org/system/files/working_papers/w20592/w20592.pdf (Harvey, Liu, Zhu)
- https://arxiv.org/abs/2311.10685 (Chen and Dim)
- https://arxiv.org/abs/2606.00060 (Bysik and Slepaczuk)
- https://arxiv.org/abs/2506.23619 (Coqueret and Laguerre); https://arxiv.org/abs/2608.23761 (Guo et al.)
- https://arxiv.org/abs/2205.13504 (Zeng et al.)
- https://arxiv.org/abs/2209.05559 (Gort et al.); https://arxiv.org/abs/2408.10932 (RL survey); https://arxiv.org/abs/2605.19337 (agentic trading survey)
