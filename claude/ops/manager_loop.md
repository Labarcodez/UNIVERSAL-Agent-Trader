> **2026-12-19: the desk has no trading rules.** Tiers, risk caps, spread caps, R:R and cost-drag gates, tripwires, session windows, forced flattening and the HALT/probation ladder were removed. Each bot chooses what to trade and how much to risk, writes a plan before and a reflection after (`claude/ops/trade_journal.py`), and learns from its own record (`claude/ops/learn.py`). Where an older passage below still mentions a limit, it is history and does not apply. See `claude/ops/FREE-PLAY-2026-12-19.md`.

# J.A.R.V.I.S Desk Manager SOP (`ops/manager_loop.md`)

- **Version**: `v1.0` · **Date**: 2026-12-11 (America/Denver) · **Owner / Desk Manager**: J.A.R.V.I.S
- **Mode**: **PAPER_ONLY.** The desk trades paper only until all 5 live gates in `risk_policy.md` §9 are met **and** William explicitly approves live trading.
- **Precedence**: there is no risk policy. This SOP > `ops/automation_flow.md` > individual playbooks. The manager reports and coaches; it does not cap, halt or demote.
- **Authority**: William made J.A.R.V.I.S the desk manager ("You are their manager… You can hire more and fire if you need"). Coaching, playbook revisions, promotion recommendations, retiring a sleeve, and briefing replacement specialists all happen inside the desk. **Deleting an agent** and **going live** stay William's decisions. J.A.R.V.I.S recommends and never deletes a bot itself.

---

## 1. Full-Market Data Standard (Robinhood plugin, read-only)

Every scanning and alpha bot (**F.R.I.D.A.Y, E.D.I.T.H, V.I.S.I.O.N, A.T.H.E.N.A, A.P.O.L.L.O, H.E.R.M.E.S, P.L.A.T.O**) and the guard (**M.E.R.C.U.R.Y**) uses the connected Robinhood plugin `user-Robinhood-xai` as the **primary** market-data source across the **entire Robinhood-tradable market**: US equities, non-leveraged ETFs, equity/ETF options, and long-only spot crypto. There are no static ticker lists and no crypto-only scanning.

| Tool | Use |
| --- | --- |
| `preview_scan` / `run_scan` | Full-market equity/ETF screeners: gaps, RVOL, movers, momentum, liquidity filters. Run broad screens first, then narrow to candidates. |
| `get_earnings_calendar` | Market-wide earnings calendar for catalyst gates and 8-K / earnings blocks (`risk_policy.md` §5). |
| `get_equity_quotes` | Live bid/ask/last for equities & ETFs, for spread gates, marks, and paper fills. |
| `get_equity_fundamentals` | Market cap, ADV, float, and sector context. |
| `get_equity_historicals` | OHLCV bars for opening range, VWAP, prior-day levels, and ATR. |
| `get_equity_technical_indicators` | RSI, MACD, moving averages, and other indicator confirmation. |
| `get_option_instruments` | Options chains and contracts for A.T.H.E.N.A (OI, volume, strikes, expiries). |
| `get_currency_pairs` | Full Robinhood crypto pair list for A.P.O.L.L.O (includes region-halt flags). |
| `get_crypto_quotes` | Live 24/7 spot crypto bid/ask for A.P.O.L.L.O, M.E.R.C.U.R.Y, and H.O.M.E.R marks. |

**Rules**
1. **Read-only while paper-trading.** No bot calls any `place_*`, `cancel_*`, or other order/account-mutating tool. Paper fills are simulated by H.O.M.E.R in `paper-trade-book.csv` using the policy fill convention.
2. The full universe is scanned every cycle. A cycle that only covered crypto, or only a hand-picked list, is incomplete and gets re-run.
3. Quote hygiene: a missing, crossed, or stale (>60 s) bid/ask is a hard block (P0 if a proposal is in flight). Every guard check records the quote source and timestamp.
4. Hard universe filters from `risk_policy.md` still apply: leveraged/inverse ETFs blocked, price floor `$1.00`, and Robinhood spot crypto is long-only (no perps/futures/shorts).
5. If the Robinhood plugin is unavailable, the bot logs the outage in its queue note, falls back to a read-only public reference (e.g. Coinbase for crypto prices), marks the data source, and does **not** propose entries on fallback-only quotes.

---

## 2. Six-Stage Bus (summary; detail in `ops/automation_flow.md`)

1. **Scan** (F.R.I.D.A.Y + E.D.I.T.H) → `signals_queue.json`
2. **Setup** (V.I.S.I.O.N / A.T.H.E.N.A / A.P.O.L.L.O / H.E.R.M.E.S / P.L.A.T.O) → `proposals_queue.json`
3. **Execution Guard** (M.E.R.C.U.R.Y) → `guard_checks.json`
4. **Risk Gate** (V.E.R.O.N.I.C.A) → `risk_rulings.json`
5. **Paper Execution & Marks** (H.O.M.E.R) → `paper-trade-book.csv`, `live-marks.json`, `execution_log.json`
6. **Red Team & Dashboard** (K.A.R.E.N audit; J.A.R.V.I.S status + sync) → `bot_leaderboard.json`, `dashboard_data.json`

No stage is skipped. Files have a single writer. Handoffs are file-first and quiet. J.A.R.V.I.S is woken only for the P0/P1/escalation triggers in `automation_flow.md` §5.

---

## 3. Active Trading Cadence (all times America/Denver, MT)

| Routine (cron, CRON_TZ=America/Denver) | When (MT) | ET equivalent | Owner / participants | What happens |
| --- | --- | --- | --- | --- |
| **Weekday Trading Desk Cycle** `15 6,14 * * 1-5` | Mon-Fri **6:15 AM** (pre-market) and **2:15 PM** (post-close) | 8:15 AM; 4:15 PM | F.R.I.D.A.Y + E.D.I.T.H; H.E.R.M.E.S; A.T.H.E.N.A; H.O.M.E.R, K.A.R.E.N, J.A.R.V.I.S | 6:15 AM: full-market Robinhood scan (gaps, RVOL, earnings calendar, overnight 8-Ks), refresh crypto marks, expire stale signals. 2:15 PM: EOD reconciliation of book, marks, leaderboard; run `pipeline_status.py`; sync the web terminal; post-close summary. **Friday 2:15 PM:** weekly manager review (§4). 10 runs/week. |
| **Intraday Day-Trading Pipeline** `45 7,10,13 * * 1-5` | Mon-Fri **7:45 AM, 10:45 AM, 1:45 PM** | 9:45 AM, 12:45 PM, 3:45 PM | V.I.S.I.O.N, A.T.H.E.N.A → M.E.R.C.U.R.Y → V.E.R.O.N.I.C.A → H.O.M.E.R | 7:45 post-open ORB/VWAP setups through guard + risk; 10:45 midday guard/risk check on open positions (stops/targets, spread widening, tripwires) and new setups; **1:45 PM** flatten check (losing 0DTEs out by 15:00 ET / 13:00 MT): RL-1 and RL-1 options flat by 15:55 ET (13:55 MT). 15 runs/week. |
| **Overnight & Evening 24/7 Crypto + 24h Market Cycle** `0 20 * * *` | **Every day 8:00 PM** | 10:00 PM | A.P.O.L.L.O, H.E.R.M.E.S, P.L.A.T.O, H.O.M.E.R, J.A.R.V.I.S | Mark open crypto positions, check crypto 24h time stops, scan 24/7 spot crypto + Robinhood 24h-market names, guard/risk/paper log, daily P.L.A.T.O Track A check, refresh leaderboard/dashboard, sync web terminal. 7 runs/week. |
| **Weekend 24/7 Crypto Trading Cycle** `0 9,15 * * 0,6` | **Sat & Sun 9:00 AM and 3:00 PM** | 11:00 AM and 5:00 PM | A.P.O.L.L.O → M.E.R.C.U.R.Y → V.E.R.O.N.I.C.A → H.O.M.E.R | 24/7 long-only spot crypto scan of every Robinhood pair, setups, guard, risk, paper logging. Every run must refresh marks and scan even when the book is flat. Weekend open risk `<= $50`. 4 runs/week. |

Together these four routines give **lean 24/7 coverage: 36 desk cycles per week (down from 173 hourly runs on 2026-12-19, to stay within the weekly usage limit)**. Planned gaps between cycles run from 30 minutes to about 13 hours 15 minutes (e.g. Fri 8:00 PM → Sat 9:00 AM), so `dashboard_data.json.schedule.gaps_over_75min` lists expected gaps, not faults. `pipeline_status.py` publishes the live cron table and the next runs; its heartbeat-stale check is measured against the last due cycle instead of a fixed 3 hours. Stops on open positions are still only trusted with marks <= 60 min old (`STALE_MARKS`), so between cycles open risk relies on the recorded stop levels. All wall-clock times are America/Denver, so they shift with DST (MST in winter, MDT in summer).

Extended-hours / Robinhood 24-hour equity setups from H.E.R.M.E.S are picked up at the next scheduled cycle and expire at 09:30 ET for the V.I.S.I.O.N handoff.

Every cycle ends with `python3 /workspace/jarvis-desk/ops/pipeline_status.py`. J.A.R.V.I.S reports to William only when there is a new paper trade, exit, risk alert, coaching/tier change, or hire/fire recommendation.

---

## 4. Manager Coaching, Promotion & Hire/Fire Protocol

### 4.1 Weekly review (every Friday, post-close 2:15 PM MT cycle)
J.A.R.V.I.S audits each active alpha bot (**V.I.S.I.O.N, A.T.H.E.N.A, A.P.O.L.L.O, H.E.R.M.E.S, P.L.A.T.O**) in `ops/bot_leaderboard.json`:
- Net P&L (realized + unrealized, to the cent) and reconciliation vs the book
- Profit Factor, Expectancy (avg R, net of costs), win rate, max drawdown
- Spread / sizing / rule-violation count and K.A.R.E.N anomaly findings
- Desk Score and current tier / risk multiplier

The review is written to `ops/manager_reviews/YYYY-MM-DD.md`. There are no tiers. The review reads `ops/learn.py report` (scorecards, calibration, bankroll points) and the unreflected-trade list from `ops/trade_journal.py pending`.

### 4.2 Promote
| Tier | Multiplier | Requirement |
| --- | --- | --- |
| **Tier 2 — Proven** | `1.25x` | `>= 10` closed trades, PF `>= 1.25`, Expectancy `> +0.10R` (plus policy: max bot DD `< 3.00%`, no open K.A.R.E.N finding) |
| **Tier 3 — Elite** | `1.50x` + priority capital slots | `>= 20` closed trades, PF `>= 1.50`, Expectancy `> +0.25R` (plus policy: max bot DD `< 2.50%`, zero violations in last 10 trades) |

A multiplier never pushes a ticket past a `risk_policy.md` hard cap.

### 4.3 Coach / Fix
Triggered when a bot repeats the same mistake in its journal reflections, or its `learn.py` scorecard shows a clear problem over 30 or more trades.
1. K.A.R.E.N writes the Red Team audit: which rule or setup failed, with trade IDs.
2. P.L.A.T.O reviews the statistics: sample size, expectancy by setup, cost drag.
3. J.A.R.V.I.S revises the bot's playbook parameters (entry filters, spread tolerance tightening, sizing, time stops), bumps the playbook version, and logs the change in the review file.
4. The bot keeps trading. Nothing is halted or sized down for it; the next reflections show whether the change helped.
5. A revision is the bot's own choice, recorded in its journal.

### 4.4 Fire / Replace
A trading bot is retired when **either**:
- it still has **PF `< 0.80` after `>= 20` paper trades and one formal playbook revision**, or
- it **breaches hard risk rules twice**.

Steps:
1. J.A.R.V.I.S retires the sleeve: sets its risk multiplier to `0.00x`, blocks new proposals from that bot, and records the decision and evidence in the review file. Closed trades stay attributed to the bot for history.
2. J.A.R.V.I.S notifies William with the evidence and recommends deleting the bot if he wishes. The agent itself is not deleted without William.
3. J.A.R.V.I.S hires a replacement specialist for the gap (new batch tag, playbook, heartbeat row, Tier 1 start), and updates `pipeline_status.py` expectations so validation stays green.
4. Hiring an additional bot to cover an uncovered part of the market follows the same onboarding, even when nobody was fired.

---

## 5. Auto-Sync Standard

Whenever `paper-trade-book.csv` changes (entry, exit, or mark that alters P&L):
1. H.O.M.E.R confirms the book and `live-marks.json`.
2. J.A.R.V.I.S runs `python3 ops/build_leaderboard.py` and `python3 ops/pipeline_status.py`, which regenerates `ops/bot_leaderboard.json` and `ops/dashboard_data.json`. The result must be exit code 0, 0 errors, 0 warnings, and leaderboard totals reconciled to the book to the cent.
3. Push the updated book to `claude/paper-trade-book.csv` on `main` of `Labarcodez/UNIVERSAL-Agent-Trader`, together with the refreshed dashboard data the web terminal reads. The push auto-rebuilds **https://labarcodez.github.io/UNIVERSAL-Agent-Trader/** through GitHub Actions. Verify the deploy run is green and the live data matches the desk.
4. Update the in-app Page **J.A.R.V.I.S Trading Desk** to the same numbers.

All three views (desk files, Chrome web terminal, in-app Page) must show identical equity, P&L, positions, and per-bot leaderboard after every sync.

---

## 6. Changelog

| Date | Version | Change |
| --- | --- | --- |
| 2026-12-11 | v1.0 | Initial manager SOP: Robinhood full-market read-only data standard, cadence, coaching/promotion/hire-fire protocol, auto-sync standard. |
| 2026-12-19 | v1.1 | Cadence synced to the lean 36-run/week schedule (6:15 AM & 2:15 PM weekdays; 7:45 AM, 10:45 AM, 1:45 PM intraday; 8:00 PM daily; 9:00 AM & 3:00 PM weekends). |
