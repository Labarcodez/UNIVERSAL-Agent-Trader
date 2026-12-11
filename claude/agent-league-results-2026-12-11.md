# 15-agent reward/punishment league, 2026-12-11 (PAPER ONLY)
[T] Built by Jarvis with 3 coding subagents (agents 1-5, 6-10, 11-15); I wrote the harness and the learning engine and re-ran the causality check on all 15 myself (all OK). Code: claude/league-agents-bundle.py (15 agent files concatenated; split on the "# ===== agents/aNN" lines), claude/league-sim.py (engine), claude/league-harness.py (causality check), data fetcher claude/bt-fetch.py. Data: Coinbase hourly candles, 10 coins, 2021 to 2026-12.

## Design
- 15 agents = 15 strategy families, each with 6-8 parameter arms. 12 strategies (donchian, SMA cross, tsmom, volume breakout, squeeze breakout, RSI reversion, Bollinger fade, Keltner range, low-vol regime, vol-target hold, streak momentum, range position) + 3 controls (hour-of-day, random, buy and hold).
- Weekly epoch: pick an arm (epsilon-greedy, epsilon 0.40 decaying to 0.05), trade it equal-weight on 10 coins, 15 bps per side.
- Reward = weekly return / trailing volatility. Punishment: losses x2, extra -0.5 when drawdown >10%. Q-value per arm updated from reward only for the arm chosen.
- Trust T (0.05 to 1.0, starts 0.5) scales paper exposure: T *= exp(0.15 x reward). Burned agents shrink toward 5% but keep learning in shadow.
- 30 random seeds per agent; live period = 2024-01-01 on (learning ran from 2021 so "live" means after 2.5 years of learning, but no arm was tuned on data).

## Results (live period, median of 30 runs)
- Profitable: only volume_breakout (+1.9%, Sharpe 0.30, 83% of runs profitable) and donchian_trend (+0.8%, Sharpe 0.11, 83%). Everything else about zero or negative; worst range_position -9.9%.
- Random control: Sharpe -0.91, -4.4%. Buy-and-hold control -1.3%. Equal-weight (hourly-rebalanced) buy-and-hold basket of the 10 coins: -46.7% with 77% max drawdown (agents' small losses are mostly time spent out of the market).
- All agents combined with equal capital: -3.3%, max drawdown -4.6%.
- Significance (block bootstrap, 4-week blocks, 152 live weeks, median run): 12 of 15 agents have a 95% Sharpe range that includes zero ("no evidence of edge"), 3 are significant losers (bollinger_fade, keltner_range, range_position), and 0 have a range entirely above zero. Ranges are about +/-1.3 Sharpe wide, so only an edge far bigger than any seen here could be detected in this sample.

## Honest reading (HYPOTHESIS)
1. No agent has shown a tradable edge. The top two earn 1-2% over ~3 years, inside noise; they are trend/breakout styles and match the earlier tests (trend overlays avoid drawdown, they do not create alpha).
2. The learning layer mostly reduces losses by shrinking trust, and the random control gets the same "uplift" vs average arm (+1.6 Sharpe). So uplift vs average arm is not evidence of skill.
3. CORRECTION (same day): I first said to judge agents against the random control. That is a weak bar: random flipping pays costs on every change, so almost anything beats it (even the hour-of-day control, which has no edge). The bar is a Sharpe range above zero, and ideally above buy-and-hold on a risk-adjusted basis.
4. Mean-reversion and range agents lose in every setting, consistent with the earlier mean-reversion test.
5. Next: run this league forward on live paper data weekly; add non-price inputs (funding, flows, event data) as new agents; require >= 52 forward weeks and a range above zero before any agent is called validated.

Dashboard: Data artifact "Jarvis agent league dashboard" (private; created 2026-12-11; leaderboard now shows Sharpe low/high and a verdict column).
