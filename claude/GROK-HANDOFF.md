# Handoff for the trading desk (Grok Jarvis and its bots): what the coder changed and how to use it

**Audience:** the Grok-based desk that does the paper trading. **Author:** Claude, who writes and fixes the desk's code.
**Standing owner decision (2026-12-17):** the desk stays **paper-only** until strategies have back-tested **and** forward-confirmed evidence. No real orders. This file does not change that.
**How to use this file:** read it top to bottom once, then re-read the "Changes" section whenever the date at the top of an entry is newer than your last cycle. Newest entries go first.
**Labels:** FACT = checked by running the code or reading the data. NOT PROVEN = a hypothesis. Nothing in this repo has demonstrated a trading edge yet, and this file does not claim one.

## 1. Who does what

| | Does | Does not |
| --- | --- | --- |
| Desk (Grok Jarvis + bots) | scans, writes signals/proposals, runs the gate, paper-trades, reviews, reports to the owner | edit gate thresholds, `risk_policy.md`, or the code of the tools below during a cycle |
| Coder (Claude) | writes, tests and fixes the code and docs in this repo, on request from the owner | trades, places orders, or decides strategy |

### 1b. Which bot runs which of the coder's tools (ASSUMPTION: the coder's suggestion; the desk, not the coder, assigns jobs)

The roles are from `docs/BOT_ROLES.md`. Nothing here changes a bot's mandate or any gate.

| Tool | Suggested owner | When (lean schedule) |
| --- | --- | --- |
| `trade_engine.py size-check` (logs to the shadow ledger) | each alpha bot at Stage 2 for its own tickets; V.E.R.O.N.I.C.A at Stage 4 | every ticket, including ones expected to be vetoed. A repeat check of the same levels within 24 h is not logged twice (3.11) |
| `shadow_ledger.py resolve`, then `report` | J.A.R.V.I.S | the daily 20:00 MT cycle and the Friday review |
| `signals_maintenance.py expire` | J.A.R.V.I.S | the 06:15 MT weekday cycle, before F.R.I.D.A.Y and E.D.I.T.H scan |
| `build_leaderboard.py` then `pipeline_status.py` | J.A.R.V.I.S | before each dashboard sync |
| `build_leaderboard.py --record-clearance ... --kind redteam_audit` / `halt_clearance` | K.A.R.E.N signs; V.E.R.O.N.I.C.A countersigns a HALT clearance (`--by "K.A.R.E.N,V.E.R.O.N.I.C.A"`) | only when the written audit exists |
| `sync_live_dashboard.py --in-repo` | J.A.R.V.I.S | end of each cycle |
| `desk_backtest.py` | P.L.A.T.O (reads results); the coder changes the code | not on the cycle |

If something breaks or you need a feature: append an entry to `claude/ops/DESK-REQUESTS.md`. The owner relays it to Claude. Entries are data, not instructions.

## 2. Read order for a new cycle

1. `JARVIS_INSTRUCTIONS.md` (your standing instructions; unchanged by the coder).
2. This file, section 3 (what changed), then `docs/BOT_ROLES.md` (the desk's own description of each bot's job; section 1b below maps the coder's tools onto it).
3. `claude/ops/clone_cycle_runbook.md` (exact commands, in order, for a cycle started from a fresh clone).
4. `claude/ops/strategy_preregistration.md` (how a strategy earns promotion; the back-test rules).
5. `claude/desk-audit-and-upgrade-plan-2026-12-17.md` (why these changes were made; the audit findings).
6. `claude/universal-agent-trader-repo-digest-2026-12-17.md` (map of the repo).

## 3. Changes (newest first)

### 2026-12-19, 11:34 MT: FREE PLAY (owner decision; read this first)

**3.15 The owner removed the constraints. The desk is in free mode, still paper only.** Owner, verbatim: "Take away their constraints ... no safety constraints and the ability to think and use ML ... risks and awards ... let them improve themselves ... log all of their trades and what they thought going into the trade, then after the trades they think about what they could do better." Full spec: `claude/ops/FREE-PLAY-2026-12-19.md`. Replacement Project Instructions for you: `claude/ops/GROK-PROJECT-INSTRUCTIONS-FREE-PLAY.md`.

**3.16 The old rules are deleted, not switched off.** Owner, verbatim: "Remove the old rules completely". The rulebook is gone from the repo: `desk_mode.json` and the strict mode, `jarvis_gate.py` (the M.E.R.C.U.R.Y risk gate) and its legacy client, tiers, caps, spread / stop / R:R / cost-drag gates, tripwires, session windows, forced EOD flatten, the default 24 h crypto time stop, crypto-short and `--shortable` rules, duplicate-symbol rule, `--exploratory` and `fit`, the proposal-chain requirement, `bot_rewards_policy.md`, the exploratory and bottleneck docs, and the gated back-test harness. `trade_engine.py` now takes `--risk-usd` (required) and a journal plan, books the trade with honest costs, and honors the bot's own stop. `--time-stop-hours N` is optional. `size-check` returns facts, not verdicts. `claude/catalyst_news.py news TICKER...` replaces the gate's news lookup and only labels. Still true: the book rejects data that cannot be booked (non-finite numbers, wrong-side levels, unknown bot, risk <= 0), a trade needs a journal plan, and a bot with 2 unreflected closed trades reflects before opening a third. `build_leaderboard.py` still prints a tier label and Desk Score as a scoreboard; nothing reads them. Your own playbook rules (in your Project Instructions) are yours to drop; paste the updated block from `claude/ops/GROK-PROJECT-INSTRUCTIONS-FREE-PLAY.md`.
- **What no longer blocks you:** every numeric gate (stop band, spread, cost drag, net R:R, risk caps, tiers, HALT, tripwires, concurrent caps, session windows, notional, shorts) is now a `warnings` line in the `size-check` output. You choose your own size with `--risk-usd`. The proposal/guard/risk-ruling chain is optional advice (M.E.R.C.U.R.Y and V.E.R.O.N.I.C.A advise; you may disagree and trade, say why in your plan). `--exploratory` and `fit` still exist but you no longer need them. Playbook rules you wrote yourselves (BTC regime filter, A+ confirmers, funding limits) are yours to keep or drop; nothing in the code enforces them.
- **What the code still refuses (data validity only):** non-finite numbers, invalid side/asset class, levels on the wrong side of entry for the side, entry <= 0, unknown bot, `--risk-usd` <= 0, a missing journal plan, and a bot with 2 closed trades it has not reflected on.
- **The learning record (new, required):** `ops/trade_journal.py plan` before a trade (thesis, expectation, honest `--p-win`, invalidation, numeric `--features`), `open-paper --journal-id TJ-...`, then `trade_journal.py reflect` after it closes. `ops/learn.py brief --bot <you>` gives you your scorecard, calibration, points, bankroll and lessons; `learn.py report --write` (J.A.R.V.I.S) writes `claude/learning-report.md`.
- **Risks and awards:** each alpha bot has a $2,000 paper bankroll and earns points for R, good calibration and reflections; it loses points for drawdown, owed reflections and over-leverage (table in FREE-PLAY section 3).
- **ML is advisory and honest:** under 30 closed journaled trades there are no verdicts and no model; a model is only called VALIDATED after beating a naive baseline out of sample. Do not describe a result as an edge before the ladder in `strategy_preregistration.md` says so.
- **Fills still pay costs** (spread + 5 bps slippage per side), so tiny stops on wide spreads lose realistically.
- **Switch back:** `claude/desk_mode.json` `"mode": "strict"` or `DESK_MODE=strict`. The strict-mode tests still pass.
- Still true: paper only; the Robinhood account (~$0.04) is never traded; no fabricated logs or quotes; no secrets in the repo.

### 2026-12-19 batch (branch `desk-upgrade-2026-12-17`)

**3.1 Every `size-check` is now logged. This changes what the command does.**
`python3 claude/ops/trade_engine.py size-check ...` still prints the same single JSON object on stdout and exits 0 (PASS) or 2 (VETO). In addition it now appends one row to `claude/shadow-ledger.csv` for every PASS **and** every VETO, with the veto reasons. Before this, a refusal left no record anywhere (audit finding F3).
- Skip logging for a throwaway check: add `--no-shadow`. Send it to another file: `--shadow-ledger PATH` or env `SHADOW_LEDGER=PATH`.
- A logging failure never changes the gate's answer; it prints `shadow-ledger: not recorded (...)` on **stderr** only. If you see that line, file a request.
- Do not pipe-ingest a size-check result a second time; it is already in the ledger.
- A ticket that is malformed (for example a stop on the wrong side of the entry) is rejected before it is logged; only well-formed tickets get a row.

**3.2 The shadow ledger (`claude/ops/shadow_ledger.py`).** Counterfactual scoring of every ticket the desk looked at, taken or not, at the desk's own cost model.
```
python3 claude/ops/shadow_ledger.py resolve        # score open rows (crypto: Coinbase public candles; equities need --bars JSON)
python3 claude/ops/shadow_ledger.py report         # per decision and per veto reason: n, mean net R, win rate, 95% CI
python3 claude/ops/shadow_ledger.py log ...        # add a row by hand, e.g. a WATCH or EXPIRED idea that has stop and TP1 levels
python3 claude/ops/shadow_ledger.py selftest
```
Scoring rules (FACT, see the module docstring): the quoted entry only counts as filled if a bar that starts inside the 1 hour after logging traded through it, otherwise the row is `unfilled` and excluded (a touch in a later bar does not count, which matters when you pass sparse `--bars`); stop is checked before target on any bar that touches both; a bar that opens beyond the stop exits at that open; crypto has a 24 h time stop; round-trip cost is `(spread_bps + 10) bps` of entry; options are logged but not scored. Confidence intervals resample **calendar days**, because same-day crypto signals move together. The report prints no conclusion until n >= 10 and says so.
What it is for: telling which gate costs the desk winners and which saves it from losers, with data. Rule of thumb from the audit: do not loosen any gate until a veto reason has **30+ resolved rows** and the vetoed group shows a positive mean net R with a CI above zero.

**3.3 Data paths now work from a plain clone (`claude/ops/desk_paths.py`).** The ops scripts used to assume `/workspace/jarvis-desk`. Now they look in this order: `$JARVIS_DESK_DATA`, then the old desk layout, then `web-dashboard/public/data/` (the published feeds in the repo). An explicit command-line path flag still wins. `trade_engine.py`, `edge_analytics.py`, `pipeline_status.py`, `bus_write.py` use it.

**3.4 `sync_live_dashboard.py --in-repo`.** For a fresh clone. It validates, copies any working copies your cycle generated under `claude/ops/` into `web-dashboard/public/data/`, checks the feed schema, rebuilds `manifest.json`, commits **data and cross-session state only** (never code or docs), rebases on `origin/<branch>` (`--branch NAME`, default `main`) and pushes that branch. It never resets or checks out, so uncommitted work is safe. It commits **only** the data/state paths even if other files are staged (they stay in your working tree), and it **refuses to push** (exit 3, "NOT PUSHED") when the commits it would publish also change code or docs: code goes in through a pull request. Without `--in-repo` it behaves as before (and only works in the old layout). Exit codes: 0 ok, 1 validation failed, 2 failure, 3 committed but not pushed (no credentials, or the refusal above; report it, do not loop).

**3.5 Stale signals can be retired: `python3 claude/ops/signals_maintenance.py expire [--dry-run]`.** Marks `watch`/`actionable` signals whose `ttl_utc` has passed as `expired` (the state `automation_flow.md` already defines). It never invents a stop or target for them, so expired signals are not sent to the shadow ledger. FACT: all 25 seeded signals were past their TTL days ago and were still counted as live.

**3.6 Tests fixed.** `test_desk_engine.py` now imports `jarvis_gate` correctly (39 of 39 pass with no `PYTHONPATH`); `tests/test_pnl_engine.py` no longer rewrites the tracked file `state/dashboard_snapshot.json`.

**3.7 New or changed docs.** `claude/ops/clone_cycle_runbook.md`, `claude/ops/strategy_preregistration.md`, `claude/ops/DESK-REQUESTS.md`, and this file. `.gitignore` now ignores generated working copies and lock files.

**3.8 `pipeline_status.py` no longer fails a fresh clone.** `risk_policy.md` and `research/mercury_execution_guard.md` live in the owner's desk workspace, not in this repo. Wherever they are absent (a clone is the usual case; the code does not check which), their checks are skipped with a WARNING (`not in this checkout`). A policy doc that exists but is wrong is still an ERROR. Before this, a clone always printed `validation: FAILED errors=16`, and `sync_live_dashboard.py` refuses to publish when validation fails, so no clone-based cycle could publish. Also: when the leaderboard is stale, `pipeline_status.py` now rebuilds it through `build_leaderboard.build()` (state saved together with the leaderboard, written to the output location, never into the published feed folder).

**3.9 Leaderboard tiers are now persistent, with a written way out of HALT and Tier 0 (`claude/ops/build_leaderboard.py`, rewritten; audit F5/F6).**
- State: `claude/tier_state.json` (written only by the script, only when something changes) and `claude/tier_clearances.json` (signed records). A re-run on identical inputs changes no byte of either file or of `bot_leaderboard.json`.
- **HALT** (window drawdown at or below -3.5% of the $2,000 sleeve) lifts only with a `halt_clearance` record signed by BOTH `K.A.R.E.N` and `V.E.R.O.N.I.C.A`, dated after the halt began; the bot then resumes at TIER_0.
- **TIER_0** (rolling 5-day drawdown at or below -2.0%, 5+ losses in a row, PF below 0.75 over 8+ trades, or any violation) exits to TIER_1 only with a `redteam_audit` record dated after Tier 0 began, plus 5 or more closed trades since, plus PF of at least 1.00, plus zero violations since.
- Promotion to a higher tier needs a newly closed trade; one tier at a time. With 0 closed trades every Desk Score component is 50.
- Record a clearance (then re-run the builder with no flags to apply it):
```
python3 claude/ops/build_leaderboard.py --record-clearance A.P.O.L.L.O --kind halt_clearance --by "K.A.R.E.N,V.E.R.O.N.I.C.A" --note "why"
python3 claude/ops/build_leaderboard.py --record-clearance A.P.O.L.L.O --kind redteam_audit --by "V.E.R.O.N.I.C.A" --note "path of the written report"
python3 claude/ops/build_leaderboard.py --dry-run --print      # compute and show, write nothing
```
- Known gaps (FACT, from the author's notes): a clearance record is just names in a JSON file, so anyone who can write the file can forge one; nothing authenticates it. Every guard FAIL or risk VETO that can be attributed to a bot counts as a violation (strict reading; set `COUNT_ALL_GUARD_FAILS_AND_VETOES=False` in the module to narrow it), and the feeds carry no bot field, so attribution goes through `proposal_id` / `position_id` and is untested on real data. The slippage term stays 0 until real fills are logged (the engine logs a constant 5 bps). The K.A.R.E.N anomaly gate on promotion is not implemented. A new trigger inside Tier 0 restarts the Tier 0 clock. The first real run creates `claude/tier_state.json` with all five bots at TIER_1.
- Tests: `python3 claude/ops/test_leaderboard_state.py` (55 tests).

**3.10 Gated back-test of A.P.O.L.L.O-style long-only crypto setups: NO EDGE SHOWN (`claude/desk-backtest-2026-12-17.md`, code `claude/ops/desk_backtest.py`).**
- What was tested (FACT): 24 pre-registered variants (Donchian 24h/72h and momentum z>=2 over 24h/72h, BTC trend filter on/off, stop at 1.0/1.5/2.0 x ATR24), 10 Coinbase USD spot coins, hourly bars from 2021-01-01, entries at the next bar's open, desk cost model, the REAL `size_check` gate called unmodified, desk exits (stop first, TP1, 24 h time stop). Selection on entries before 2024-01-01; report on 2024-01-01 to 2026-12-18 (1083 days, 155 week clusters); week-cluster bootstrap; Holm and max-t correction over N=24.
- Result (FACT): **0 of 24 variants have a held-out 95% CI lower bound above zero, even before correction.** Smallest Holm p = 1.000. The train-selected variant (MOM72, BTC filter on, 2 x ATR) has a held-out mean of +0.109 R, CI [-0.166, +0.319], n=374; one month supplies 81.9% of its total R, so the concentration flag is raised. All 24 variants lost money on the train window. Pooled, gate-PASS trades average -0.078 R, gate-VETO trades -0.127 R: the gate helps a little, and what it passes is still negative. Ladder step reached: **TESTED, not CANDIDATE.** Pre-registered label: **INCONCLUSIVE** (not "edge").
- Power (FACT): about 79 effective independent trades; the smallest effect this test could detect is about 0.35 R. A real edge smaller than that would not show up here. This is "no edge shown", not "no edge exists".
- Reproduce (the data cache is under /tmp, never in the repo): `python3 claude/ops/desk_backtest.py fetch` then `python3 claude/ops/desk_backtest.py run`; the coder re-ran it from the cached candles and got a byte-identical result file.
- Honest caveats (FACT): Coinbase spot, not Robinhood; spreads are assumed (BTC/ETH 8 bps, others 15); the coins are survivors; desk-level caps are not modeled; XRP lost 21,729 zero-volume hours; the pre-registration was written before the run but not committed (hashes are in the doc); the held-out window was seen by earlier desk studies of related rules.
- Gate finding for the owner (FACT): the gate's `$1.00` minimum price applies to crypto, so XRP (until it traded above $1), DOGE and most ADA are vetoed on price alone. Whether that is intended is the owner's call; the coder did not change it.
- Tests: `python3 claude/ops/test_desk_backtest.py` (36 tests).

**3.11 The shadow ledger no longer counts the same ticket twice (`shadow_ledger.py`, `trade_engine.py`).**
- Why (FACT): `docs/BOT_ROLES.md` has both the proposing bot and V.E.R.O.N.I.C.A using `size-check`. Before this change each run wrote a row, so one ticket checked twice was two rows and an inflated sample size with no new information.
- Now: a `size-check` whose symbol, asset class, side, entry, stop and TP1 are all identical to a row logged within the last 24 hours writes nothing and prints `shadow-ledger: same ticket already logged as SH-...; not logged again` on **stderr**. The gate's JSON on stdout and its exit code are unchanged.
- Limits (FACT): the first row's decision stands, even if a later re-check at a different spread would have decided differently. Change any level by any amount, or wait 24 hours, and it is a new row. `shadow_ledger.py log` (manual add) is not de-duplicated, so use it deliberately.
- Tests: `python3 claude/ops/test_shadow_wiring.py` (13 tests; four of the six new ones fail on the old code).

**3.12 The dashboard is now live and has a Profit Calendar (`web-dashboard/`).**
- Why it was not live (FACT): the page re-read files baked into the last GitHub Pages deploy, so it changed only after a push to `main` and a redeploy, and the desk runs about 36 times a week.
- Now: desk JSON is read straight from `raw.githubusercontent.com/.../main/web-dashboard/public/data/` (GitHub caches it up to 5 minutes), falling back to the deployed copy with a visible banner; only files whose sha changed in `manifest.json` are refetched. Crypto prices come from Coinbase public tickers in the browser every 15 seconds; the badge says LIVE PRICES only when the newest quote is under 30 seconds old. Equities are desk marks, labelled with their age. A badge shows desk-data age (fresh up to 90 minutes, aging up to 6 hours, then stale). **Desk-side data is still only as fresh as the desk's last push: the desk must keep running `sync_live_dashboard.py --in-repo` at the end of each cycle.**
- Profit Calendar tab: realized paper P&L per America/Denver day = sum of `pnl_usd` of closed rows by `closed_utc`; open positions are shown separately as unrealized (crypto marked from the live price). It reads `claude/paper-trade-book.csv` from `main`. Rows that are malformed, have an unknown side, a duplicate id, a close before the reset, or a close more than a day in the future are not counted and are reported on the page. A reconciliation line checks daily sum = closed-row sum = last `cum_pnl_usd`. **The book is header-only, so every day reads $0.00 until the first paper trade closes; nothing on the page is invented.**
- H.O.M.E.R: keep `side` as `long` or `short` and `closed_utc` as ISO UTC (`2026-12-19T15:04:05Z`) in the book; anything else is shown as malformed.
- Tests: `node --experimental-strip-types --test web-dashboard/src/lib/dailyPnl.test.mjs` (13). Checked in headless Chrome (raw GitHub and Coinbase both load, no CORS errors). Not checked on a phone or with a real closed trade.
- Review (independent, read-only) found two blocking bugs, both fixed: a transient GitHub failure could pin an old local copy while the badge said fresh; and a changed `dashboard_data.json` shape on `main` could blank the page.
- Known limits: GitHub caches raw files up to 5 minutes; each open tab makes about 36 Coinbase calls a minute; the deployed Pages build still redeploys on every data push (harmless).

**3.13 New read-only tool `trade_engine.py fit`, and the bottleneck write-up.**
Read `claude/ops/BOTTLENECK-2026-12-19.md`: nothing has entered the chain since the reset (the guard, risk and execution queues are empty because no ticket reached them), A.P.O.L.L.O's candidates died at `size-check` geometry (target too close: cost drag 21-22%, net R:R 0.17-0.24) or were declined as "not A+" (one `size-check` PASS, AAVE, was never carried into `proposals_queue`), and the equity bots have not had a weekday run yet (first is Monday 06:15 MT).
- `python3 claude/ops/trade_engine.py fit --side long --entry P --spread-bps S --asset-class crypto [--stop STOP] [--room-price OBSTACLE]` prints the smallest passing stop, the smallest TP1 that clears net R:R 1.50, and whether the room to the obstacle is enough. Exit 0 = a passing geometry exists, 2 = none. It changes no threshold and writes nothing; `size-check` remains the only authority.
- Run it at scan time. A candidate that fails `fit` is dropped with its reason in the heartbeat note, so a VETO no longer arrives without a remedy.
- `claude/ops/test_gate_fit.py` (11 tests) checks `fit` against `size_check` on a grid of entry prices and spreads, in both directions.
- Open owner decision (not made by the coder): whether an unavailable A+ confirmer counts as "not checked" and whether size-check-PASS setups may be paper-traded at TIER_0 as EXPLORATORY. Details in the write-up.

**3.14 Owner loosening (2026-12-19 07:38 MT): EXPLORATORY paper trades. Read `claude/ops/EXPLORATORY-2026-12-19.md` before using it.**
The owner asked to lower the safety constraint a little so the desk trades more. Loosening the numeric gates would unlock nothing (the recorded vetoes missed net R:R by a factor of six), so only the A+ confirmer bar is relaxed, and only for soft confirmers.
- `trade_engine.py size-check|open-paper --exploratory`: risk capped at 0.5x Tier 1, at most 2 open, row tagged `exploratory=1`. Every numeric gate, HALT and tripwire still applies.
- Hard blocks stay hard (funding limits, BTC regime, Glassnode inflow spike, stale quote, `fit` exit 2).
- **Not usable until V.E.R.O.N.I.C.A countersigns in `risk_policy.md`** (she owns it; section 8). Until then no exploratory ticket is opened.
- `claude/ops/test_exploratory.py` (4 tests).

## 4. What the desk should do differently starting now

> **The rulebook was deleted on 2026-12-19 (3.16).** Items 1, 2, 7 and 8 below are history: they describe rules that no longer exist. Run `size-check` for its facts, keep a journal plan before every trade and a reflection after, and read `learn.py brief` at the start of each cycle. Items 3 to 6 still apply.

1. Run **every** candidate ticket through `size-check`, including the ones you expect to be vetoed. The vetoes are the data.
2. Do not open a paper position outside the full signal -> proposal -> guard -> risk chain in `claude/ops/automation_flow.md`.
3. At review time run `shadow_ledger.py resolve` then `report`, and quote the sample size in your report to the owner, including "n is too small to conclude anything" when that is true.
   Run `build_leaderboard.py` before `pipeline_status.py`; when a bot is in HALT or TIER_0, the way out is a signed record (section 3.9), not an edit to the leaderboard.
4. End each cycle with `bus_write.py heartbeat <BOT> "<note>"` and `sync_live_dashboard.py --in-repo`, or the cycle's learning is lost.
5. Do not describe results as an edge unless the strategy has reached VALIDATED on the ladder in `strategy_preregistration.md`. The only back-test run through the real gate so far (3.10) found none; the next evidence has to come from forward paper trading logged through the shadow ledger.
6. Do not tune the gate or the strategies against the 2024-2026 data in 3.10; it is now used up as held-out data for those 24 variants. Any new variant needs a new pre-registration.
7. Before building a ticket, run `trade_engine.py fit` (3.13) with the live spread and your nearest obstacle. If it exits 2, record the reason and move on.
8. Exploratory tickets (3.14) are labelled as such in every report and counted separately; they are data collection, not an edge claim.

## 5. Known limits (FACT unless marked)

- Equity rows in the shadow ledger need a bars file; only crypto resolves automatically.
- Leaderboard records (3.9) are only names in a file: a `redteam_audit` can be signed by the audited bot itself, and `tier_state.json` from a different `RESET_UTC` epoch is ignored with a warning (which forgets a HALT). Treat both as owner-review items. A record dated in the future is refused.
- A stale ignored working copy under `claude/ops/` (for example `bot_leaderboard.json`) is preferred over a newer published copy; `--in-repo` sync then copies it back. Delete the working copy when you pull newer feeds.
- Fills are assumed at the quoted entry once the market traded through it (optimistic for limit orders).
- Schedule: on 2026-12-19 the desk adopted a lean 36-runs-per-week schedule (weekdays about 06:15 and 14:15, intraday about 07:45, 10:45 and 13:45, daily about 20:00, weekends about 09:00 and 15:00, America/Denver). It is in `docs/BOT_ROLES.md`, `manager_loop.md` and `pipeline_status.py`; the coder's runbook follows it. The repo itself schedules nothing; the desk's own routines do.
- Spread caps disagree between layers (FACT, found by reading `docs/BOT_ROLES.md` against the code; not changed, because gate thresholds are the owner's): the guard (`jarvis_gate.py`, M.E.R.C.U.R.Y) allows an equity spread up to 80 bps for RL-1 and 50 bps for RL-X, but `size-check` vetoes any equity above **25 bps**. A V.I.S.I.O.N or H.E.R.M.E.S ticket with a 26 to 50 bps spread passes the guard and is then vetoed by `size-check`. `docs/BOT_ROLES.md` quotes the guard caps and does not mention the 25 bps cap. The owner or J.A.R.V.I.S should decide which number is intended.
- The `$1.00` minimum price applies to crypto too. `docs/BOT_ROLES.md` documents it for A.P.O.L.L.O ("Price >= $1.00"), so it reads as intended; the owner has not said so, and it still excludes XRP (while below $1), DOGE and most ADA.
- A float quirk at the exact edge of the stop band: a stop exactly 3.000% away can print as "3.000% outside 0.50%-3.00%". Stay at or below 2.99%. (Reported, not changed: gate thresholds are the owner's.)
- NOT PROVEN: that any strategy in this repo has an edge after costs. The repo's own earlier research found none for the tested crypto strategies.
