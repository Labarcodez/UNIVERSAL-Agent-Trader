# JARVIS v3 STATE (persisted from ephemeral /jarvis, first cycle 2026-12-09 15:44 UTC)

## charter.md
SCOPE_VENUES_AND_ACCOUNTS: all trading-venue tools available (currently MyFundedPerps only)
OFF_LIMITS: none
REPORT_CADENCE: daily digest, plus P0 and P1 immediately
NOTIFY_CHANNELS: none set (chat only)
BUDGET: max concurrent subagents 5; max spawns per cycle 8
CHANGELOG: 2026-12-09 owner: "reread your rules and get better at trading" -> v3 charter installed as Project instructions.

## capabilities.md (FACT unless noted)
- Execution: MyFundedPerps API (live env). 4 accounts, ALL status=failed (stage evaluation): [4 account IDs redacted for the public repo; sizes 2.5K, 5K, 5K, 10K]. Policy flag manual_trading_blocked=true. No open positions, no working orders, no lockouts (checked 2026-12-09).
- Therefore: RESEARCH-ONLY mode. Signals logged as hypothetical. Trading resumes only if an account with status active appears.
- Venue hard rules (account policy, advisory): max daily loss 3%, max drawdown 5% static, profit target 10%, eval inactivity 30d, max 15 open positions, 30 orders/min, market-order slippage cap 100 bps. Max leverage per market: BTC 10, ETH 8, SOL 5, XYZ100/SP500 12, gold 10, most alts 2, equities-perps 2-3, FX 25-50.
- Markets: ~100 (crypto perps, equity perps, indices, metals, oil/natgas, FX). Prices from Binance/Hyperliquid/Veranta providers.
- Data I can reach: Coinbase public candles, Hyperliquid public info (funding), OKX funding. Binance/Bybit geo-blocked (not circumvented).
- Own tools: jarvis_trading_mcp (9 read-only tools), research scripts. Scheduler: create_trigger available. Subagents: Agent tool available (not used this cycle; no candidate trade to review).
- Economic calendar tool returns >100k chars; must be grep-filtered.

## risk_policy.md (v1, 2026-12-09, ASSUMPTIONS: not yet derived from Monte Carlo)
Evidence for starting values: this account family's own history (list-fills, 10K account, 100 fills, 11-28 to 12-01): realized -196, fees 56, net -252; opening notionals up to 84k on a 10k account; leverage up to 40x on XYZ100; 30 losing vs 22 winning closes; all 4 accounts ended failed. FACT from fills. INFERENCE: oversizing and leverage, not signal choice alone, ended the accounts; fees ~28% of gross loss.
- Exploration size: risk 0.25% of equity per trade; EXPERIMENTAL only.
- VALIDATED sizing: half-Kelly on lower confidence bound, cap 0.75% equity risk. None validated yet.
- Notional cap: total notional <= 2x equity; any single-position leverage <= 3x regardless of venue max. Liquidation distance >= 3x stop distance.
- Total open risk <= 1% equity; correlated crypto positions count as one.
- Tripwires: day -1.0% equity = stop opening for the day; -2.0% from peak = halve size and full review; -3.5% from peak = flat, no trading until review (venue limits are 3% daily / 5% static).
- Event rule: no new entries within 30 min before high-impact events; weekend: half size.
- Loosening requires 30+ trades, out-of-sample confirmation, written reason. Changelog: v1 created.

## agenda.md
1. Re-run cycle daily 15:30 UTC (scheduled). Check accounts for active status.
2. Purged walk-forward test of slow vol-targeted trend (BTC/ETH/SOL), then equities/gold/bonds generality.
3. Replace assumed risk-free 4% with actual T-bill yield.
4. Read ml-trading-research-digest and mit-research-digest; extract cost numbers.
5. Monte Carlo drawdown distribution for slow trend to derive tripwires.
6. Confirm user's real venue (BTCC vs MyFundedPerps); ask owner whether failed accounts can be reset (P1).
7. Calendar: grep list-economic-calendar for next 72h events.

## inbox.md
- P1: All 4 MyFundedPerps accounts are failed and manual trading is blocked. No execution possible until an active account exists. Recommendation: do not buy a new challenge until a paper-validated strategy exists (none yet); previous fills show oversizing as the likely cause of failure.
- P2: Stale paper short from 12-06 resolved as a stop-out (below).

## journal.md
- 2026-12-09 15:44Z cycle 1. Orient: accounts failed, flat, no orders. Scan: BTC 50,677 (30d -32.7%, 7d -13.9%), below 50/100/200d SMA (67.0k/74.3k/70.3k); ETH 1,533 and SOL 62.78 likewise below all SMAs. 30d realized vol ~80-87%. Intraday: 15m/1h up (bounce, RSI 83/77), 6h/1d down. BTC perp funding ~8.2%/yr annualized (near baseline), premium -0.04%. Decision: NO-TRADE (no execution; also slow-trend rule is flat when below SMAs, short side not validated, carry not attractive at 8% vs RF assumption 4% with tail risk). Next check 2026-12-10 15:30Z.

## positions.md
None.

## ledger (hypothetical)
| ID | time | instr | strategy (status) | dir | entry | stop | target | outcome |
|---|---|---|---|---|---|---|---|---|
| P-001 | 2026-12-06 ~14:00Z | BTC | discretionary paper short (EXPERIMENTAL) | short | 46,441.69 | 48,659.57 | 37,570.18 | STOPPED 2026-12-07 09:00Z, ~ -1R (hourly high 50,898 since entry; low 45,516 never reached target). Fees not modeled. |
| S-001 | 2026-12-09 | BTC/ETH/SOL | slow vol-targeted SMA trend (EXPERIMENTAL) | flat | - | - | - | signal flat (below all SMAs); no hypothetical trade |

## lessons.md (all HYPOTHESIS)
- L1: Shorting a -30%/month extended downtrend with target far below (R:R ~4:1 stated) got stopped within 1 day by a +9.6% bounce; one sample, no conclusion. Consider that stops sized inside daily ATR (7.5%) are noise-prone. Needs more samples.
- L2: Prior live-ish history on these accounts: leverage and notional far above risk policy v1; cost drag ~28% of gross loss. Sizing discipline is the first thing to fix. (FACT from fills; causal claim is INFERENCE.)
- L3: Calibration: no predicted probabilities were recorded for P-001, so no Brier scoring possible. Record probability on every ticket from now on.

## Red Team / Risk Manager
No GO ticket this cycle, so no review run (no subagents spawned).
