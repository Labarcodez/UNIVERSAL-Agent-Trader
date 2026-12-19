> **2026-12-19: the desk has no trading rules.** Tiers, risk caps, spread caps, R:R and cost-drag gates, tripwires, session windows, forced flattening and the HALT/probation ladder were removed. Each bot chooses what to trade and how much to risk, writes a plan before and a reflection after (`claude/ops/trade_journal.py`), and learns from its own record (`claude/ops/learn.py`). Where an older passage below still mentions a limit, it is history and does not apply. See `claude/ops/FREE-PLAY-2026-12-19.md`.

# UNIVERSAL-Agent-Trader — 12-Bot Automation & Handoff Protocol (`automation_flow.md`)

- **Version**: `v1.1` · **Date**: 2026-12-11 (America/Denver) · **Owner**: J.A.R.V.I.S
- **Mode**: **PAPER_ONLY.** No bot in this pipeline places, previews, or cancels a live broker order. Live trading requires all 5 gates in `risk_policy.md` §9 plus William's explicit approval.
- **Scope**: Full Robinhood-tradable market (US equities, non-leveraged ETFs, liquid options, long-only spot crypto). No static ticker lists; no perps/futures/crypto shorts for executable ideas. (Legacy paper crypto shorts PC-001..003 are tagged *non-executable on Robinhood spot*.)
- **Small-capital live readiness**: paper sizing stays on the `$10,000` reference book; each bot chooses its own risk per trade with `--risk-usd` (no tiers, no caps). PDT (<`$25k` margin) and T+1 cash-account rules are broker facts that matter only if the desk ever goes live. Live starting capital is William's decision; nobody invents a live figure.
- **Precedence**: `risk_policy.md` > playbooks > this file. This file never loosens a rule; if it conflicts with the policy, the policy wins.

Files (all in `/workspace/jarvis-desk/ops/`, paths below relative to it): `signals_queue.json`, `proposals_queue.json`, `guard_checks.json`, `risk_rulings.json`, `execution_log.json`, `desk_heartbeat.json`, `pipeline_status.py`, `build_leaderboard.py` → `bot_leaderboard.json`, `bot_rewards_policy.md`, and the generated `dashboard_data.json` (written by `pipeline_status.py`).

## 1. Pipeline (6 stages, one-way)

| # | Stage | Bots (writer) | Reads | Writes | Gate to advance |
| --- | --- | --- | --- | --- | --- |
| 1 | **Scan** | F.R.I.D.A.Y, E.D.I.T.H | market data, 8-K/news feeds | `signals_queue.json` | Signal has symbol, class, catalyst/news tag (CLEAR/WATCH/BLOCK/UNKNOWN), TTL. `watch` = not yet actionable; owner re-quotes then sets `actionable`. |
| 2 | **Setup** | V.I.S.I.O.N (intraday momentum/ORB), A.T.H.E.N.A (intraday options/catalysts), A.P.O.L.L.O (24/7 long-only spot crypto, `AP-CRYPTO`), H.E.R.M.E.S (extended & 24h equity sessions, RL-X, `HM-EXT`), P.L.A.T.O (Track A swing) | `signals_queue.json` (`actionable` only) | `proposals_queue.json` (status `pending_guard`) | Full ticket: side, profile RL-1/RL-X, entry/stop (0.50–3.00%)/TP1/TP2/time stop, sizing math inside caps **at the bot's current tier** (`bot_leaderboard.json`), net R:R >= 0.90, score >= 18/25, `signal_ids`, `mode`. |
| 3 | **Execution Guard** | M.E.R.C.U.R.Y | `proposals_queue.json` `pending_guard` | `guard_checks.json` (PASS/FAIL + live quote snapshot) | Fresh two-sided quote recorded with the proposal, plus facts only: spread, round-trip cost as a share of risk, halt/LULD/SSR status, `catalyst_news.py news` labels. No cap on any of them. FAIL only if the quote is missing or stale. |
| 4 | **Risk Gate** | V.E.R.O.N.I.C.A | guard-**PASS** proposals, `risk_policy.md` | `risk_rulings.json` (APPROVE / APPROVE_WITH_CHANGES / VETO) | Sizing, caps, cluster/asset-class, tripwires, event gate, small-capital/PDT/T+1 rules once ruled. A VETO is binding; only a revised ticket re-enters at Stage 2. |
| 5 | **Paper Execution & Marks** | H.O.M.E.R | approved proposals, fresh quote | `paper-trade-book.csv` (sole writer), `live-marks.json`, `execution_log.json` | Re-quote at fill (never stale), paper fill convention (buy/cover ask +5 bps, sell/short bid −5 bps), protective stop + time stop logged, then proposal `logged`. |
| 6 | **Red Team & Dashboard** | K.A.R.E.N (audit); J.A.R.V.I.S (status + dashboard) | all queues, book, marks | audit notes; Page | K.A.R.E.N audits anomalies/drift (unexplained P&L, bar-scoring errors, slippage degradation). J.A.R.V.I.S runs `python3 ops/pipeline_status.py` and refreshes the dashboard Page. |

**Hard rules**
1. **No skipping.** A ruling needs a guard PASS; an `execution_log` entry needs an APPROVE ruling (`pipeline_status.py` fails validation otherwise).
2. **Single writer per file** (table above). Others read only. Heartbeat: each bot edits only its own row.
3. **Guard snapshot is not a fill quote.** M.E.R.C.U.R.Y's quote ages out (stale = >60 s in an active session). H.O.M.E.R re-quotes at fill and re-checks spread cap + stop band; if either fails, set `guard_fail` / send back to Stage 3.
4. **Track A (P.L.A.T.O) proposals default to `mode: "shadow"`** (pre-reg is `PAPER_ONLY`, `deployment_scalars: 0.0`). H.O.M.E.R only logs `mode: "paper"` into the book unless V.E.R.O.N.I.C.A's ruling says otherwise.
5. **Trade IDs belong to H.O.M.E.R.** Proposals carry `trade_id: null`; H.O.M.E.R assigns the book ID (existing prefixes PT-/PX-/PC-; proposed VI-ORB/VI-VWAP/VI-HOD batch tags and PA-### are unassigned until ruled). Never invent IDs in the CSV.
6. **Policy is never edited in the same cycle to approve or bypass a ticket** (`risk_policy.md` §6, §8). Pending policy questions live in `risk_rulings.json` → `pending_policy_rulings`; the stricter existing value binds until ruled.
7. **Desk limits** (from `risk_policy.md`): one open position per symbol; total open risk <= `$100`; asset class <= `$75`; cluster <= `$50`; RL-1 entries stop at 15:00 ET and flatten by 15:55 ET; leveraged/inverse ETFs blocked; price >= `$1`; missing bid/ask = BLOCK.

## 2. State machine (`proposals_queue.json` `status`)

`pending_guard` → `guard_pass` | `guard_fail` → `approved` | `approved_with_changes` | `vetoed` → `logged`. Side exits: `expired` (TTL passed), `withdrawn` (proposer). Signals: `watch` → `actionable` → `consumed` | `expired` | `rejected`. Each stage bot moves only the status it owns (3: guard_pass/guard_fail; 4: approved*/vetoed; 5: logged). `APPROVE_WITH_CHANGES` must list exact numeric changes; the proposer re-submits a revised proposal (new id) rather than editing the cleared one.

## 3. File schemas

Every queue file shares the envelope: `schema_version` (`"1.0"`), `queue` (= file stem), `updated_utc`, `updated_by`, `rev` (int, +1 per write), `mode` (`PAPER_ONLY`), `items` (list). IDs are `PREFIX-YYYYMMDD-NNN`, unique within the file. All timestamps UTC ISO-8601 (`...Z`); report to William in America/Denver.

| File | Item required fields (checked by `pipeline_status.py`) | Key optional fields |
| --- | --- | --- |
| `signals_queue.json` `SIG-` | `id, created_utc, source_bot, symbol, asset_class, status, ttl_utc` | `direction_bias, profile_hint, session, metrics{move_pct,rvol,spread_pct}, levels, news_tag, notes, evidence_paths` |
| `proposals_queue.json` `PRP-` | `id, created_utc, source_bot, signal_ids[], symbol, asset_class, side, profile, mode(paper\|shadow), status` | `trade_id:null, entry, stop, tp1, tp2, time_stop_utc, qty, notional_usd, risk_usd, net_rr, score_25, ticket_ref, structure (options legs)` |
| `guard_checks.json` `GRD-` | `id, check_type(proposal_prelisting\|open_position_monitor), checked_utc, checker_bot, result(PASS\|FAIL)` + `proposal_id` or `position_id` | `alert_level(none\|yellow\|red), p0, quote_snapshot{bid,ask,mid,spread_bps,as_of_utc,source}, checks{}, fail_reasons[], levels, notes` |
| `risk_rulings.json` `RSK-` | `id, ruled_utc, proposal_id, ruling(APPROVE\|APPROVE_WITH_CHANGES\|VETO)` | `rule_refs[], numbers, required_changes[], needs_escalation`; top-level `policy_rulings[]` (`RISK-RULING-INTRA-01A/B/C`, v0.3 rewards), `resolved_items[]` (R-001..R-004), `pending_policy_rulings[]` / `additional_open_items[]` (currently empty) |
| `execution_log.json` `EXE-` | `id, logged_utc, proposal_id, trade_id, event(entry\|exit\|mark_refresh)` | `fill_price, slippage_bps, spread_bps, exit_reason, book_row_ref` (mirror M.E.R.C.U.R.Y §4 logging JSON) |
| `desk_heartbeat.json` | `bots[12]`: `name, role, stage, latest_artifacts[], output_queue` | `agent_id, last_seen_utc, status` |

## 4. Write protocol (concurrency, lightweight)

1. Read file → append/modify **your own** items only → bump `rev`, set `updated_utc`/`updated_by`.
2. Write to `<file>.tmp` in the same directory, then atomic rename over the original (never write in place).
3. If `rev` changed between your read and your rename, re-read and re-apply (no blind overwrites).
4. Never delete items; mark `expired`/`withdrawn`. J.A.R.V.I.S archives old items weekly.
5. After a write, run `python3 ops/pipeline_status.py` (≈ instant). Exit code 1 = you broke the schema; fix before finishing.

## 5. Anti-spam & escalation (file-first)

**Default: write JSON and stay quiet.** Bots do not message each other or J.A.R.V.I.S for routine handoffs; the next stage reads the file on its run, and J.A.R.V.I.S polls with `pipeline_status.py` (on every scheduled desk cycle, 36 per week on the lean schedule: see `manager_loop.md` §3) and batches everything into one digest.

**Wake J.A.R.V.I.S immediately (SendToAgent, priority true) only for:**
| Trigger | Sender | Example |
| --- | --- | --- |
| **P0 integrity breaker** | any | stale/missing bid-ask, unknown order state, open position without confirmed stop, unexplained P&L, stale marks with a proposal in flight |
| **Tripwire** (P1) | M.E.R.C.U.R.Y / H.O.M.E.R | Tier 1 −`$100` day, Tier 2 −`$250` 5d, Tier 3 −`$500` DD; stop/TP1/time-stop hit or halt on an open position |
| **Risk veto needing escalation** | V.E.R.O.N.I.C.A | VETO where the proposer disputes it, a policy conflict, or APPROVE_WITH_CHANGES that alters the thesis |
| **Ready-to-log approved setup** | V.E.R.O.N.I.C.A / H.O.M.E.R | proposal `approved` with `mode: paper` and no execution entry |

Everything else (new watch signals, normal PASS/FAIL, P2 spread warnings, routine marks) = file only. Limits: max **1** wake per bot per trigger per 30 min; duplicates of an unresolved wake are suppressed by writing the same `ref` in the file instead. `pipeline_status.py` prints `WAKE J.A.R.V.I.S NOW` using the same triggers, so J.A.R.V.I.S can catch missed ones. Anything needing William (live capital, policy loosening, live promotion) goes through J.A.R.V.I.S only.

## 6. Cadence & TTLs

| Item | Rule |
| --- | --- |
| Equity signals | TTL = end of the session they were raised for; re-quote before proposing |
| Crypto signals | TTL ≈ 24 h |
| Proposals | Expire after 30 min in `pending_guard` or 60 min after guard PASS (RL-1/RL-X); H.O.M.E.R re-quotes regardless |
| Guard on open positions | Re-run at each J.A.R.V.I.S poll; RL-1 flatten 15:55 ET (13:55 MST); crypto/RL-X at exact `time_stop_utc` |
| Marks | H.O.M.E.R refreshes `live-marks.json` before each poll and any Stage 3/5 step; `pipeline_status.py` warns at >15 min and raises P0 at >60 s if a proposal is in flight |
| Heartbeat | Each bot stamps `last_seen_utc` on its own row after a run; `pipeline_status.py` flags a stamp older than the last due scheduled cycle (+15 min jitter) |
| Desk cycles | Lean schedule, 36 runs/week (`manager_loop.md` §3): Mon-Fri 6:15 AM, 7:45 AM, 10:45 AM, 1:45 PM, 2:15 PM; daily 8:00 PM; Sat-Sun 9:00 AM, 3:00 PM (MT) |

## 7. Current seed state (2026-12-11)

- `signals_queue.json`: SHOP (above `162.47`; +10.43%, 11.38x RVOL), SFIX (spread-gated), AVGO (needs >2x RVOL), BCH/COMP/LTC crypto — all `watch`, none actionable.
- `proposals_queue.json`, `execution_log.json`: empty (no fake trades).
- `guard_checks.json`: M.E.R.C.U.R.Y's 15:45 MST position check on PC-001/002/003 (PASS, 1–2 bps reported). Quote snapshots come from `live-marks.json` (22:17Z), not re-fetched.
- `risk_rulings.json`: R-001..R-004 resolved by `RISK-RULING-INTRA-01A/B` (APPROVED_WITH_CHANGES) and `01C` (APPROVED); v0.3 bot rewards adopted (countersign requested). No pending policy rulings.
- `bot_leaderboard.json`: 5 active alpha bots at Tier 1 / `0` trades / `$0.00`; 4 legacy sleeves carry all 26 pre-bus rows (realized `-$144.47`, unrealized `-$11.05`, total `-$155.52`).
- Pre-bus trades (PT/PX/PC) stay in `paper-trade-book.csv` only.

## 8. Changelog

| Date | Version | Change |
| --- | --- | --- |
| 2026-12-11 | v1.0 | Initial 6-stage file-backed bus, schemas, escalation rules; `pipeline_status.py` validator. |
| 2026-12-11 | v1.1 | 12 bots (+A.P.O.L.L.O, H.E.R.M.E.S); options caps from policy §1.1; Stage 6 review now recomputes `bot_leaderboard.json` and writes `dashboard_data.json`. Tier demotions to Tier 0/HALT escalate P1 to J.A.R.V.I.S. |
| 2026-12-19 | v2.0 | Trading rules removed: no tiers, caps, spread/R:R/cost gates, tripwires, session windows or forced flatten. Bots size themselves, journal every trade and reflect on it. `guard_checks.json` carries facts, not verdicts. |
| 2026-12-19 | v1.2 | Cadence references synced to the lean 36-run/week schedule. |
