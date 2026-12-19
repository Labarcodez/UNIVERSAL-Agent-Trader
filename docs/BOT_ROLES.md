# Bot Roles — The 12-Bot UNIVERSAL-Agent-Trader Desk (`docs/BOT_ROLES.md`)

- **Date:** 2026-12-19 (America/Denver) · **Maintainer:** J.A.R.V.I.S · **Mode:** **PAPER_ONLY**
- **Purpose:** one place that says exactly what each of the 12 desk bots does: its mandate, where it sits in the 6-stage pipeline, what it reads and writes, which markets and sessions it covers, which data feeds it uses, and which rules bind it.

**Sources.** Every detail below comes from the desk operating files. Copies of the ops docs are in this repo under [`claude/ops/`](../claude/ops/):

| Source | What it governs |
| --- | --- |
| [`claude/ops/automation_flow.md`](../claude/ops/automation_flow.md) (v1.1) | 6-stage bus, single-writer file ownership, schemas, state machine, escalation |
| [`claude/ops/manager_loop.md`](../claude/ops/manager_loop.md) (v1.0) | J.A.R.V.I.S manager SOP, Robinhood read-only data standard, coaching / promotion / hire-fire, auto-sync |
| [`claude/ops/bot_rewards_policy.md`](../claude/ops/bot_rewards_policy.md) (v1.0.1) | Tier scaling for the 5 alpha bots, Desk Score, capital slots |
| [`claude/ops/data_stack_playbook.md`](../claude/ops/data_stack_playbook.md) (v1.0) | The 8 read-only data feeds, which bots use each, confirmation matrix |
| [`claude/ops/new_bot_mandates.md`](../claude/ops/new_bot_mandates.md) (v1.1) | A.P.O.L.L.O and H.E.R.M.E.S mandates |
| [`web-dashboard/public/data/desk_heartbeat.json`](../web-dashboard/public/data/desk_heartbeat.json) | The 12-bot roster: role, stage, output queue, batch tags, playbook path |
| [`web-dashboard/public/data/bot_leaderboard.json`](../web-dashboard/public/data/bot_leaderboard.json) | Current tier and P&L of each alpha bot |
| `risk_policy.md` (v0.3, owner V.E.R.O.N.I.C.A) and the per-bot playbooks in `research/` | Desk risk limits and strategy detail (desk workspace files) |
| [`JARVIS_INSTRUCTIONS.md`](../JARVIS_INSTRUCTIONS.md) §6 | The original seven-agent charter |

**Precedence:** `risk_policy.md` > `bot_rewards_policy.md` > `manager_loop.md` > `automation_flow.md` > individual playbooks. A lower document never loosens a rule set by a higher one.

---

## 1. Quick-Reference Roster

| # | Bot | Role | Stage | Writes (single writer) | Alpha bot / batch tags |
| --- | --- | --- | --- | --- | --- |
| 1 | **J.A.R.V.I.S** | Desk manager, orchestrator, routine runner, owner liaison, final escalation | 6 (all stages, oversight) | `bot_leaderboard.json`, `dashboard_data.json` (via `build_leaderboard.py` / `pipeline_status.py`); seeds the queues; archives old items weekly | No |
| 2 | **F.R.I.D.A.Y** | Full-market scanner & news/catalyst monitor | 1 — Scan | `signals_queue.json` | No |
| 3 | **E.D.I.T.H** | Full-market catalyst / flow scanner & earnings-calendar watch | 1 — Scan | `signals_queue.json` | No |
| 4 | **V.I.S.I.O.N** | Intraday momentum & opening-range trader | 2 — Setup | `proposals_queue.json` | Yes — `VI-ORB`, `VI-VWAP`, `VI-HOD` |
| 5 | **A.T.H.E.N.A** | Intraday options & catalyst specialist (defined-risk) | 2 — Setup | `proposals_queue.json` | Yes — `PA` |
| 6 | **A.P.O.L.L.O** | 24/7 spot crypto momentum & breakout specialist (long-only) | 2 — Setup | `proposals_queue.json` | Yes — `AP` / `AP-CRYPTO` (IDs `AP-###`) |
| 7 | **H.E.R.M.E.S** | Extended-hours, pre-market gap & 24-hour market trader (RL-X, limit orders) | 2 — Setup | `proposals_queue.json` | Yes — `HM-EXT` |
| 8 | **P.L.A.T.O** | Quant & strategy researcher / Track A swing (shadow by default) | 2 — Setup & Research | `proposals_queue.json` | Yes — `PL` |
| 9 | **M.E.R.C.U.R.Y** | Intraday tape, spread & exit monitor (execution guard) | 3 — Guard | `guard_checks.json` | No |
| 10 | **V.E.R.O.N.I.C.A** | Risk manager with binding veto; owns `risk_policy.md` | 4 — Risk Veto | `risk_rulings.json` | No |
| 11 | **H.O.M.E.R** | Paper execution, ledger & live-marks steward | 5 — Execute & Mark | `paper-trade-book.csv` (sole writer), `live-marks.json`, `execution_log.json` | No |
| 12 | **K.A.R.E.N** | Red Team, reviewer & librarian | 6 — Audit & Governance | Audit findings routed via J.A.R.V.I.S / `execution_log.json` review | No |

Each bot also stamps `last_seen_utc` on **its own row only** in `desk_heartbeat.json` (use `python3 ops/bus_write.py heartbeat <BOT> "note"`). As of the 2026-12-19 sync, all five alpha bots are **Tier 1**, and the paper book is a clean slate (0 open, 0 closed, $10,000.00).

---

## 2. End-to-End 6-Stage Pipeline

The pipeline runs one way and is backed by files. **No stage is skipped:** a ruling needs a guard PASS, and an `execution_log` entry needs an APPROVE ruling. Otherwise `pipeline_status.py` fails validation. Handoffs are **file-first and quiet**: bots write JSON and do not message each other for routine handoffs.

```text
Stage 1  SCAN          F.R.I.D.A.Y + E.D.I.T.H      -> ops/signals_queue.json        (watch -> actionable)
Stage 2  SETUP         V.I.S.I.O.N / A.T.H.E.N.A /    -> ops/proposals_queue.json     (status pending_guard)
                       A.P.O.L.L.O / H.E.R.M.E.S /
                       P.L.A.T.O
Stage 3  GUARD         M.E.R.C.U.R.Y                -> ops/guard_checks.json        (PASS | FAIL)
Stage 4  RISK VETO     V.E.R.O.N.I.C.A              -> ops/risk_rulings.json        (APPROVE | APPROVE_WITH_CHANGES | VETO)
Stage 5  EXECUTE/MARK  H.O.M.E.R                    -> paper-trade-book.csv, live-marks.json, ops/execution_log.json
Stage 6  AUDIT/GOVERN  K.A.R.E.N (audit) +           -> audit notes; ops/bot_leaderboard.json, ops/dashboard_data.json;
                       J.A.R.V.I.S (status + sync)     web terminal + in-app Page
```

| # | Stage | Reads | Writes | Gate to advance |
| --- | --- | --- | --- | --- |
| 1 | Scan | Market data, 8-K / news feeds | `signals_queue.json` | Signal has symbol, class, catalyst/news tag (CLEAR / WATCH / BLOCK / UNKNOWN) and TTL. `watch` is not yet actionable; the owner re-quotes and then sets `actionable`. |
| 2 | Setup | `signals_queue.json` (`actionable` only) | `proposals_queue.json` (`pending_guard`) | Full ticket: side, profile RL-1/RL-X, entry / stop (0.50–3.00%) / TP1 / TP2 / time stop, sizing inside caps **at the bot's current tier**, net R:R, score ≥ 18/25, `signal_ids`, `mode`. |
| 3 | Guard | `pending_guard` proposals | `guard_checks.json` (PASS/FAIL + quote snapshot) | Fresh two-sided quote, spread cap, halt/LULD/SSR, ADV/depth, `jarvis_gate.py check`, cost drag. FAIL → proposal `guard_fail`. |
| 4 | Risk | Guard-PASS proposals, `risk_policy.md` | `risk_rulings.json` | Sizing, caps, cluster / asset-class, tripwires, event gate. A VETO is binding; only a revised ticket re-enters at Stage 2. |
| 5 | Execute & Mark | Approved proposals, fresh quote | Book, marks, `execution_log.json` | Re-quote at fill, paper fill convention, protective stop + time stop logged, then proposal `logged`. |
| 6 | Audit & Dashboard | All queues, book, marks | Audit notes, leaderboard, dashboard | K.A.R.E.N audits anomalies/drift; J.A.R.V.I.S runs `pipeline_status.py` and syncs the dashboard. |

**Proposal state machine:** `pending_guard` → `guard_pass` | `guard_fail` → `approved` | `approved_with_changes` | `vetoed` → `logged`. Side exits: `expired`, `withdrawn`. Signals: `watch` → `actionable` → `consumed` | `expired` | `rejected`.

**TTLs:** equity signals expire at the end of the session they were raised for; crypto signals last about 24 h. Proposals expire after 30 min in `pending_guard`, or 60 min after a guard PASS.

**Wake rules:** J.A.R.V.I.S is woken immediately only for a P0 integrity breaker, a tripwire (P1), a disputed or escalating risk veto, or an approved `mode: paper` proposal ready to log. Anything that needs William goes through J.A.R.V.I.S only.

### Desk-wide rules that bind every bot

- **Paper-trading-first.** No bot places, previews, stages, or cancels a live broker order. Live trading needs all five gates in `risk_policy.md` §9 **and** William's explicit approval. Every connector is used read-only.
- **Universe:** the full Robinhood-tradable market (US equities, non-leveraged ETFs, liquid options, long-only spot crypto). There are no static ticker lists. Leveraged/inverse ETFs are blocked, the price floor is `$1.00`, and missing bid/ask is a BLOCK.
- **No crypto shorts, perps, or futures.** Robinhood spot is long-only.
- **Net R:R and costs:** `risk_policy.md` §1 sets a minimum net TP1 R:R of `>= 0.90`. The desk gates in `ops/trade_engine.py size-check` and `ops/jarvis_gate.py` are stricter: **net post-cost R:R to TP1 `>= 1.50`** and **cost drag `<= 20%`**. These are deliberate tightenings allowed under §8.
- **Desk limits:** one open position per symbol; total open risk `<= $100`; asset class `<= $75`; correlated cluster `<= $50`; RL-1 entries stop at 15:00 ET and flatten by 15:55 ET; weekend open risk `<= $50`.
- **Tripwires:** Tier 1 `-$100` day halts new entries; Tier 2 `-$250` over 5 days halves risk; Tier 3 `-$500` drawdown halts the whole desk.
- **Price authority:** only Robinhood prices size a ticket, mark a position, or score an exit. A > 0.50% disagreement with a confirmation feed is a stale-quote integrity breaker.

### Current lean routine schedule (America/Denver, ±15 min)

On 2026-12-19 the four desk routines were cut from 173 to 36 runs per week so the desk uses less of the weekly Grok Bot usage limit.

| Routine | When (MT) | Main participants |
| --- | --- | --- |
| **Weekday Pre-Market & Post-Close** | Mon–Fri around **6:15 AM** and **2:15 PM** | F.R.I.D.A.Y, E.D.I.T.H, H.E.R.M.E.S, A.T.H.E.N.A, H.O.M.E.R, K.A.R.E.N, J.A.R.V.I.S |
| **Intraday Day-Trading Pipeline** | Mon–Fri around **7:45 AM, 10:45 AM, 1:45 PM** | V.I.S.I.O.N, A.T.H.E.N.A → M.E.R.C.U.R.Y → V.E.R.O.N.I.C.A → H.O.M.E.R |
| **Evening 24/7 Crypto + 24h Market** | Daily around **8:00 PM** (includes the P.L.A.T.O Track A check) | A.P.O.L.L.O, H.E.R.M.E.S, P.L.A.T.O, H.O.M.E.R, J.A.R.V.I.S |
| **Weekend 24/7 Crypto** | Sat–Sun around **9:00 AM** and **3:00 PM** | A.P.O.L.L.O → M.E.R.C.U.R.Y → V.E.R.O.N.I.C.A → H.O.M.E.R |

This schedule is mirrored in [`claude/ops/manager_loop.md`](../claude/ops/manager_loop.md) §3, `claude/ops/pipeline_status.py`, and the `schedule` block published in `dashboard_data.json` / `ops_dashboard_data.json` (crons `15 6,14 * * 1-5`, `45 7,10,13 * * 1-5`, `0 20 * * *`, `0 9,15 * * 0,6`; all `CRON_TZ=America/Denver`).

---

## 3. Bot-by-Bot Detail

### 3.1 J.A.R.V.I.S — Desk Manager, Orchestrator, Routine Runner & Final Escalation Command

- **Role & core mandate:** Desk manager, coordinator, and owner liaison. The heartbeat lists it as: "runs `ops/pipeline_status.py`, manager loop (`ops/manager_loop.md`), coaching/promotion/hire-fire, dashboard & web terminal sync, decides GO/WATCH/NO-TRADE". William made J.A.R.V.I.S the manager of the other bots, with authority to hire and to retire sleeves.
- **Pipeline stage & handoffs:** Stage 6, with oversight of every stage. It runs the scheduled desk cycles and drives the pipeline end to end. It polls the bus with `python3 ops/pipeline_status.py`, which also prints `WAKE J.A.R.V.I.S NOW` for missed P0/P1 triggers. It runs `build_leaderboard.py` to regenerate `bot_leaderboard.json`, and `pipeline_status.py` writes `dashboard_data.json`. It archives old queue items weekly. It never deletes queue items; items are marked `expired` / `withdrawn`.
- **Auto-sync:** whenever `paper-trade-book.csv` changes, H.O.M.E.R confirms the book and marks. J.A.R.V.I.S then rebuilds the leaderboard and status (exit 0, 0 errors, 0 warnings, reconciled to the cent) and pushes to `main` via `sync_live_dashboard.py`. The web terminal and the in-app Page "J.A.R.V.I.S Trading Desk" must show the same numbers.
- **Markets & sessions:** all markets. It orchestrates the weekday, intraday, evening, and weekend cycles in the schedule above.
- **Data feeds & tools:** `pipeline_status.py`, `build_leaderboard.py`, `sync_live_dashboard.py`, `edge_analytics.py`, `bus_write.py`, and the Robinhood plugin (read-only) when it checks data itself.
- **Management duties:**
  - **Weekly review** on the Friday post-close cycle. It audits each alpha bot's net P&L, PF, expectancy, win rate, drawdown, violations, and Desk Score, and writes `ops/manager_reviews/YYYY-MM-DD.md`.
  - **Coaching:** when a bot hits Tier 0 or repeats the same spread or sizing mistake, K.A.R.E.N writes the audit, P.L.A.T.O reviews the statistics, and J.A.R.V.I.S revises the playbook. Revisions may only tighten or re-target rules.
  - **Retiring a sleeve:** when a bot still has PF `< 0.80` after `>= 20` paper trades and one revision, or breaches hard rules twice, J.A.R.V.I.S sets it to `0.00x`, blocks its proposals, and briefs a replacement.
- **Constraints:** **deleting an agent** and **going live** stay William's decisions. J.A.R.V.I.S recommends and never deletes a bot itself. It reports to William only on a new paper trade or exit, a risk alert, a coaching/tier change, or a hire/fire recommendation. It may not edit policy to approve a ticket.

### 3.2 F.R.I.D.A.Y — Market Scanner & News/Catalyst Monitor (Stage 1: Scan)

- **Role & core mandate:** heartbeat: "Full-market scanner & news/catalyst candidates (Robinhood plugin screeners, read-only)". In `JARVIS_INSTRUCTIONS.md` §6 it is the "Market scanner, news/catalyst monitor", delivering a ranked shortlist with catalyst tags.
- **Pipeline stage & handoffs:** Stage 1. It reads market data and 8-K/news feeds and writes `ops/signals_queue.json` (`SIG-` items) through the flock writer. Each signal carries symbol, asset class, catalyst/news tag (CLEAR / WATCH / BLOCK / UNKNOWN), and TTL. Stage 2 bots read only `actionable` signals. Its scan notes are saved under `scans/` (e.g. `scans/2026-12-11-startup-scan.md`).
- **Markets & sessions:** the full Robinhood market: US equities, non-leveraged ETFs, options underlyings, and spot crypto as long-only context. It runs in the weekday pre-market/post-close cycles and supplies catalyst context across sessions. A cycle that covered only crypto, or only a hand-picked list, is incomplete and gets re-run.
- **Data feeds & tools:** Robinhood (`get_scans` / `run_scan` / `preview_scan`, `get_equity_quotes`, `get_earnings_calendar`, `get_sec_filing*`), the `jarvis_gate.py news` check (SEC 8-K + headlines), **Perigon** (breaking news, catalyst velocity, sentiment), **X** (social tape velocity), **Ordalie** (entity verification, sanctions screening, paired with SEC filings), and **Firecrawl** (primary-source verification of press releases and filings).
- **Key rules:** read-only; it proposes no trades. Hard-BLOCK 8-K items `1.03`, `3.01`, `4.02`, `1.05`, `2.06` are tagged BLOCK. A failed news feed is tagged UNKNOWN, never clear. Bad quotes (e.g. crossed or absurdly wide extended-hours quotes) are flagged and not used.

### 3.3 E.D.I.T.H — Catalyst / Flow Scanner & Earnings-Calendar Watch (Stage 1: Scan)

- **Role & core mandate:** the current 12-bot roster (`desk_heartbeat.json`) defines E.D.I.T.H as the **"Full-market catalyst / flow scanner & earnings-calendar watch (Robinhood plugin, read-only)"**. The older seven-agent charter in `JARVIS_INSTRUCTIONS.md` §6 called it the "Technical & flow/positioning analyst". The 12-bot bus files (`automation_flow.md`, `manager_loop.md`) place it in Stage 1 alongside F.R.I.D.A.Y.
- **Pipeline stage & handoffs:** Stage 1. It reads market data, flow data, and the earnings calendar, and writes `ops/signals_queue.json`. Its playbook is listed as `ops/automation_flow.md`.
- **Markets & sessions:** full Robinhood market. It is listed with F.R.I.D.A.Y on the weekday pre-market and post-close desk cycles, which pull the earnings calendar, gaps, and RVOL.
- **Data feeds & tools:** Robinhood (screeners, `get_earnings_calendar`, quotes, historicals, technical indicators), **Moomoo** (institutional capital flow, K-lines, economic calendar, short volume, insider trades), and **Binance** (order books, funding, open interest, long/short ratios). Both Moomoo and Binance list E.D.I.T.H as a primary bot in the data-stack playbook.
- **Key rules:** read-only, and it proposes no trades. The earnings gate applies to signals: no new momentum entries within 24 h before a company's earnings or 2 h before FOMC/CPI/NFP. It follows the same signal requirements as F.R.I.D.A.Y (symbol, class, news tag, TTL).

### 3.4 V.I.S.I.O.N — Intraday Momentum & Opening-Range Trader (Stage 2: Alpha Setup)

- **Role & core mandate:** "Intraday momentum & opening-range trader (RL-1/RL-X, full-market, long crypto only)". Playbook: `research/vision_intraday_playbook.md` (draft v0.1, EXPERIMENTAL). Batch tags `VI-ORB`, `VI-VWAP`, `VI-HOD`; trade IDs `VI-###`.
- **Pipeline stage & handoffs:** Stage 2. It reads `actionable` signals from `signals_queue.json` and writes full tickets to `proposals_queue.json` with `status: pending_guard` and `trade_id: null`. M.E.R.C.U.R.Y guards the ticket, V.E.R.O.N.I.C.A rules on it, and H.O.M.E.R logs it. It takes over from H.E.R.M.E.S at 09:30 ET and owns ORB and regular-session continuation.
- **Setups:**
  - **ORB:** a completed bar closes above the 15-minute opening range (09:30–09:45 ET) while price is above VWAP.
  - **VWAP hold/reclaim.**
  - **HOD/LOD continuation:** within 1% of the session high or low.
- **Markets & sessions:** US equities/ETFs in the regular session (RL-1), plus long-only crypto momentum. It runs in the weekday intraday cycles (7:45 AM, 10:45 AM, 1:45 PM MT). RL-1 screen: price > $1, day volume > 300k, spread < 0.8%, RVOL ≥ 2x, move ≥ 5%.
- **Data feeds & tools:** Robinhood (scans, quotes, historicals for opening range/VWAP/ATR, technical indicators), **Moomoo** capital flow, and `trade_engine.py size-check`. The intraday-momentum lane needs the Robinhood quote plus at least 2 agreeing confirmers (Moomoo inflow, Perigon/no adverse news, X velocity, sector ETF direction) and zero blockers.
- **Key rules:** no new RL-1 entries after 15:00 ET; RL-1 flat by 15:55 ET. Stop band 0.50–3.00%. Equity shorts only if venue-confirmed shortable; crypto is never shorted. Desk-gate net R:R ≥ 1.50 and cost drag ≤ 20%. Tier scaling applies (Tier 1 base `$16` RL-1 / `$6` RL-X). Leveraged ETFs are blocked.

### 3.5 A.T.H.E.N.A — Intraday Options & Catalyst Specialist (Stage 2: Alpha Setup)

- **Role & core mandate:** "Intraday options & catalyst specialist (defined-risk, small-account)". Playbook: `research/athena_options_playbook.md`. Batch tag `PA`; IDs `PA-###`.
- **Pipeline stage & handoffs:** Stage 2. It reads actionable signals (catalyst-tagged by Stage 1) and writes options tickets, including `structure` legs, to `proposals_queue.json` (`pending_guard`). From there the ticket goes to guard, risk, and paper logging. It also supplies catalyst notes to V.I.S.I.O.N.
- **Markets & sessions:** liquid Robinhood US equity/ETF options, plus catalyst-driven spot crypto (long-only). Catalyst classes: earnings reactions, 8-K filings, post-macro reactions, sector sympathy, and crypto catalysts. It runs in the weekday pre-market/post-close and intraday cycles.
- **Data feeds & tools:** Robinhood `get_option_instruments` / option chains and quotes, **Moomoo** second options chain, **Perigon** catalyst velocity, and **Firecrawl** primary-source verification.
- **Key rules (`risk_policy.md` §1.1):**
  - Defined-risk only: long single-leg calls/puts or `$1–$5` debit verticals. No naked or undefined-risk structures. Limit orders only.
  - Single-leg spread `<= 5.0%` of mid (`<= $0.05` if mid `< $3`). Verticals `<= 10%` of net debit and `<= $0.10`.
  - OI `>= 500` (`>= 1,000` weeklies/0DTE), volume `>= 100`, `|delta| >= 0.20`.
  - Sized on 100% of premium plus costs within the RL-1 cap (Tier 1 `$16`). If fewer than 1 contract fits, the ticket is tagged `NOT-EXECUTABLE-SMALL-ACCOUNT`.
  - Losing 0DTE positions exit by 14:00 ET, all 0DTE by 15:00 ET, and other intraday options by 15:55 ET.
  - Tier scaling applies.

### 3.6 A.P.O.L.L.O — 24/7 Spot Crypto Momentum & Breakout Specialist (Stage 2: Alpha Setup)

- **Role & core mandate:** "24/7 spot crypto trader (every Robinhood-listed coin, long-only; momentum/breakout with BTC-regime filter)". Playbook: `research/apollo_crypto_playbook.md`; mandate: [`claude/ops/new_bot_mandates.md`](../claude/ops/new_bot_mandates.md). Batch tags `AP` / `AP-CRYPTO`; IDs `AP-###`.
- **Pipeline stage & handoffs:** Stage 2. It reads `actionable` signals and writes `proposals_queue.json` (`pending_guard`, `mode: paper`). Tickets then go through M.E.R.C.U.R.Y, V.E.R.O.N.I.C.A, and H.O.M.E.R.
- **Setups (long-only):**
  - **Breakout (`AP-BRK`):** a completed 5-min bar closes above the 24h high.
  - **VWAP reclaim (`AP-VWAP`).**
  - **Volatility expansion (`AP-VOLEXP`).**
  - No new alt longs while BTC is below its session VWAP **and** its 1h 20-EMA. Time stop 24h at exact `time_stop_utc`.
- **Markets & sessions:** every Robinhood-listed spot crypto pair, re-read from `get_currency_pairs`, 24/7 including weekends. It runs in the daily 8:00 PM MT evening cycle and the weekend 9:00 AM / 3:00 PM MT cycles.
- **Data feeds & tools:** Robinhood `get_crypto_quotes` / `get_currency_pairs` (price authority). Coinbase public candles are a reference for OHLCV/VWAP, because Robinhood exposes no crypto candle tool. Also **Binance** funding, OI, and long/short ratios; **Glassnode** on-chain regime and exchange flows; and **X** social velocity.
- **Key rules:**
  - RL-X on every ticket; Tier 1 `$6.00`.
  - Spread `<= 50 bps` (target `<= 15 bps`). Price `>= $1.00`; stablecoins excluded.
  - **Crypto shorts always vetoed.**
  - Crypto asset class `<= $75`; correlated crypto cluster `<= $50`; weekend open risk `<= $50`.
  - Binance funding `> +0.05%/8h` means no new longs on that pair. `> +0.10%/8h` blocks alt longs desk-wide. A large Glassnode exchange inflow spike blocks.
  - A weekend spread tightening to 30 bps is proposed but not yet ruled.

### 3.7 H.E.R.M.E.S — Extended-Hours, Pre-Market Gap & 24-Hour Market Trader (Stage 2: Alpha Setup)

- **Role & core mandate:** "Extended-hours & 24h market trader (pre-market, after-hours, Robinhood 24-hour equities/ETFs; RL-X only, limit orders)". Playbook: `research/hermes_extended_playbook.md`; mandate: [`claude/ops/new_bot_mandates.md`](../claude/ops/new_bot_mandates.md). Batch tag `HM-EXT`; IDs `HM-###`.
- **Pipeline stage & handoffs:** Stage 2. It reads `actionable` signals and writes `proposals_queue.json`. Its tickets **expire at 09:30 ET**, and V.I.S.I.O.N then owns ORB and regular-session continuation. A name H.E.R.M.E.S holds at the open is closed or handed off with a fresh ticket, because only one open position per symbol is allowed.
- **Setups:** post-earnings dislocations (continuation or fade), pre-market gap continuations and fades (04:00–09:30 ET), and 24-hour-market continuation on catalyst names.
- **Markets & sessions:** US equities and non-leveraged ETFs in pre-market, after-hours, and the Robinhood 24-hour market (Sun 8:00 PM ET – Fri 8:00 PM ET). It runs in the weekday 6:15 AM / 2:15 PM MT cycles and the daily 8:00 PM MT evening cycle. It is skipped when the 23/5 market is closed (Fri 18:00 MT – Sun 18:00 MT).
- **Data feeds & tools:** Robinhood quotes, `get_equity_tradability` (for shorts), **Perigon** and **X** (catalyst confirmation), **Moomoo** capital flow, and **Ordalie** plus Robinhood SEC filings (offering checks, 424B5/S-3).
- **Key rules:**
  - **Every ticket is RL-X** (Tier 1 `$6.00`), limit orders only.
  - Price `>= $3.00`; spread `<= 50 bps`; day volume `>= 500k`; ADV `>= 1M`.
  - Use the bid/ask midpoint, not scanner "Last".
  - Whole shares only unless fractional extended-hours trading is allowed.
  - No entries in the first 30 min after the Sunday 24h open. Overnight: continuation only.
  - Time stop 8h or 15:55 ET; Friday sessions flat by 19:45 ET. **No weekend holds by default.**

### 3.8 P.L.A.T.O — Quant & Strategy Researcher / Track A Swing (Stage 2: Alpha Setup & Research)

- **Role & core mandate:** "Track A swing / quant research alpha bot (shadow-only strategy pre-reg, validation harness; stats review for coaching)". In `JARVIS_INSTRUCTIONS.md` §6 it is the "Quant & strategy researcher". It owns `research/strategy_prereg_v1.md` (Track A `TREND-VT-OVERLAY-A`, a slow vol-targeted trend overlay framed as drawdown reduction, not directional alpha) and `research/validation_spec.md`. Batch tag `PL`; IDs `PL-###`.
- **Pipeline stage & handoffs:** Stage 2. It writes Track A proposals to `proposals_queue.json`. **Track A proposals default to `mode: "shadow"`**, because the pre-registration is `PAPER_ONLY` with `deployment_scalars: 0.0`. H.O.M.E.R logs only `mode: "paper"` into the book unless V.E.R.O.N.I.C.A's ruling says otherwise. Its Track A check runs in the daily 8:00 PM MT cycle. For coaching, P.L.A.T.O reviews the statistics (sample size, expectancy by setup, cost drag) after K.A.R.E.N's audit. It receives `coaching_flags` from `edge_analytics.json`.
- **Markets & sessions:** the pre-registered Track A universe (pinned; no additions during paper-forward), spanning crypto and TradFi sleeves. Swing / multi-day horizon.
- **Data feeds & tools:** Robinhood historicals, **Glassnode** regime, Moomoo macro, `edge_analytics.json` slice stats, and the validation harness / calculation scripts in `research/calc/`.
- **Key rules:** shadow-only until ruled otherwise. Any slice flagged in `coaching_flags` stays shadow-only. The pre-registration stays DRAFT until K.A.R.E.N runs the final freeze check. Retired hypotheses (R-1..R-8) are not re-tested without a new pre-registration. Tier scaling applies to P.L.A.T.O as an alpha bot.

### 3.9 M.E.R.C.U.R.Y — Intraday Tape, Spread & Exit Monitor (Stage 3: Guard)

- **Role & core mandate:** "Intraday tape, spread & exit monitor (execution guard)". Checklist: `research/mercury_execution_guard.md` (v1.1).
- **Pipeline stage & handoffs:** Stage 3. It reads `pending_guard` proposals and writes `ops/guard_checks.json` (`GRD-`, `check_type` = `proposal_prelisting` or `open_position_monitor`, PASS/FAIL, quote snapshot with source and time). A FAIL sets the proposal to `guard_fail`. It moves only the `guard_pass` / `guard_fail` statuses. **Its guard snapshot is not a fill quote:** H.O.M.E.R re-quotes at fill.
- **Monitoring:** on open positions it watches stop, TP1, and time stop (yellow alerts near levels; red on a touch), spread widening, adverse VWAP breaks, halts, and desk tripwires. It escalates P0/P1 to J.A.R.V.I.S and V.E.R.O.N.I.C.A.
- **Markets & sessions:** the full Robinhood universe across all sessions. It runs in the intraday, evening, and weekend cycles.
- **Data feeds & tools:** Robinhood quotes (equities, options, crypto), `claude/jarvis_gate.py check`, and `live-marks.json`.
- **Key rules (hard blocks):**
  - Missing, zero, crossed, or stale (> 60 s) bid/ask.
  - Spread over cap: RL-1 `> 80 bps`, RL-X `> 50 bps`, crypto `> 50 bps`, single-leg options `> 5.0%` of mid.
  - Leveraged/inverse ETFs. Equity short without confirmed shortability. Any crypto short.
  - Active halt, or a halt resumed less than 15 min ago. SSR handling.
  - Stop outside 0.50–3.00% (options exempt). Cost consuming `> 20%`.
  - It defines the paper fill convention: buy/cover at ask + 5 bps, sell/short at bid − 5 bps.

### 3.10 V.E.R.O.N.I.C.A — Risk Manager with Veto Power (Stage 4: Risk Veto)

- **Role & core mandate:** "Risk manager (binding veto), owns `risk_policy.md`; countersigns tier promotions/HALT clearance".
- **Pipeline stage & handoffs:** Stage 4. It reads guard-PASS proposals and `risk_policy.md`, and writes `ops/risk_rulings.json` (`RSK-`: `APPROVE` / `APPROVE_WITH_CHANGES` / `VETO`, plus policy rulings). It moves only the `approved*` / `vetoed` statuses. `APPROVE_WITH_CHANGES` must list exact numeric changes, and the proposer re-submits a new proposal. It escalates disputed vetoes and policy conflicts to J.A.R.V.I.S.
- **Markets & sessions:** all markets and sessions; it rules on every ticket that passes the guard.
- **Data feeds & tools:** `risk_policy.md`, `jarvis_gate.py` / `trade_engine.py size-check`, `bot_leaderboard.json` tiers, and **Firecrawl** (listed as a primary bot for primary-source checks).
- **Veto powers & rules:**
  - A VETO is binding and can only be lifted by a fresh review of a revised ticket. Policy is never edited in the same cycle to bypass a veto.
  - It checks sizing and tier limits, desk/asset-class/cluster caps, duplicate symbols, tripwires, event gates, and small-capital PDT/T+1 rules once live.
  - It may tighten policy at any time. Loosening needs §8 evidence.
  - It countersigns promotions and, with K.A.R.E.N, clears a HALT in writing.
  - Live promotion needs its written approval plus William's.

### 3.11 H.O.M.E.R — Paper Execution, Ledger & Live Marks Steward (Stage 5: Execute & Mark)

- **Role & core mandate:** "Paper ledger & marks (owns `paper-trade-book.csv`, `live-marks.json`)". In `JARVIS_INSTRUCTIONS.md` §6 it is the "Execution & paper-book operator".
- **Pipeline stage & handoffs:** Stage 5. It reads approved proposals and a fresh quote, and writes `paper-trade-book.csv` (**sole writer**), `live-marks.json`, and `ops/execution_log.json` (`EXE-`: `entry` / `exit` / `mark_refresh`). It moves only the `logged` status. **Trade IDs belong to H.O.M.E.R**; it assigns `VI-###`, `PA-###`, `AP-###`, `HM-###`, `PL-###`. It runs `trade_engine.py open-paper --proposal-id <approved id>`, `check-stops` every cycle, and `close-paper` on `STOP` / `TP1` / `TIME_STOP` / `EOD_FLATTEN` / `MANUAL`.
- **Marks:** it refreshes `live-marks.json` before each poll and before any Stage 3/5 step. `pipeline_status.py` warns when marks are older than 15 min and raises P0 when they are stale with a proposal in flight. It confirms the book and marks before each dashboard sync.
- **Markets & sessions:** all paper positions: equities, options, and crypto, in every cycle.
- **Data feeds & tools:** Robinhood quotes (the only prices that mark a fill), `trade_engine.py`, and `paper_trader.py` (snapshot, mark, close, reconcile).
- **Key rules:**
  - Re-quote at fill, never use a stale quote, and re-check the spread cap and stop band. If either fails, set `guard_fail` or send the ticket back to Stage 3.
  - Paper fill convention: buy/cover at ask + 5 bps, sell/short at bid − 5 bps.
  - Log the protective stop and time stop.
  - Log only `mode: paper` proposals unless V.E.R.O.N.I.C.A rules otherwise.
  - Never invent IDs in the CSV. Simulated fills only; no live orders.

### 3.12 K.A.R.E.N — Red Team, Reviewer & Librarian (Stage 6: Audit & Governance)

- **Role & core mandate:** "Red Team & reviewer/librarian (anomaly/drift audits; mandatory Tier 0 audits and HALT clearance with V.E.R.O.N.I.C.A)". In `JARVIS_INSTRUCTIONS.md` §6 it is the "Red team, reviewer, librarian", delivering challenges and post-mortems.
- **Pipeline stage & handoffs:** Stage 6. It reads all queues, the book, and marks, and sends its findings via J.A.R.V.I.S / `execution_log.json` review. It audits anomalies and drift: unexplained P&L, bar-scoring errors, and slippage degradation. It runs in the weekday desk cycles, including post-close reconciliation and the Friday review.
- **Governance duties:**
  - Writes the mandatory Red Team audit when a bot hits Tier 0.
  - Clears a HALTed bot in writing together with V.E.R.O.N.I.C.A.
  - Its open findings block promotions.
  - Provides the written Red Team clearance required for live promotion.
  - Ran the pre-freeze review of P.L.A.T.O's pre-registration (`research/red_team_clearance_prereg_v1.1.md`) and must run the final freeze check.
  - Receives `coaching_flags` from `edge_analytics.json`.
- **Data feeds & tools:** desk files, **Ordalie** (`screen_sanctions` and entity match on unfamiliar issuers), **Firecrawl** primary sources, and Robinhood SEC filing facts. A sanctions hit, shell/entity mismatch, or unverifiable source blocks.
- **Key rules:** independent and adversarial review. It works from the ticket and raw data. It never loosens policy and places no orders.

---

## 4. Tier Scaling (the 5 alpha bots)

Applies to V.I.S.I.O.N, A.T.H.E.N.A, A.P.O.L.L.O, H.E.R.M.E.S, and P.L.A.T.O. Each has a `$2,000` paper sleeve. Source: [`claude/ops/bot_rewards_policy.md`](../claude/ops/bot_rewards_policy.md).

| Tier | Multiplier | RL-1 / options risk | RL-X risk | Bot open-risk budget | Max concurrent |
| --- | --- | --- | --- | --- | --- |
| HALT | `0.00x` | `$0` | `$0` | `$0` | 0 |
| Tier 0 — Probation | `0.50x` | `$8.00` | `$3.00` | `$16` | 1 |
| **Tier 1 — Standard** | `1.00x` | **`$16.00`** | **`$6.00`** | `$32` | 2 |
| Tier 2 — Proven | `1.25x` | `$20.00` | `$7.50` | `$40` | 3 |
| Tier 3 — Elite | `1.50x` | `$24.00` | `$9.00` | `$48` | 4 |

Hard caps (`$25` RL-1 / `$10` RL-X) always bind. Demotion is immediate. Promotion happens at most one tier per session close and needs no open K.A.R.E.N finding. V.E.R.O.N.I.C.A countersigns promotions.

---

## 5. Related Docs

- [Dashboard snapshot schema](dashboard_snapshot_schema.md)
- [Automation & handoff protocol](../claude/ops/automation_flow.md)
- [Manager SOP](../claude/ops/manager_loop.md)
- [Bot rewards policy](../claude/ops/bot_rewards_policy.md)
- [Data stack playbook](../claude/ops/data_stack_playbook.md)
- [New bot mandates](../claude/ops/new_bot_mandates.md)
