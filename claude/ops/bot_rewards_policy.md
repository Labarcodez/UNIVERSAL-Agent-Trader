# UNIVERSAL-Agent-Trader — Bot Risk & Reward Allocation Policy (`ops/bot_rewards_policy.md`)

> **Free mode (2026-12-19).** While `claude/desk_mode.json` says `free`, the tiers, multipliers, budgets and caps below are informational: the engine does not enforce them. The bots' reward is the points and $2,000 bankroll in `ops/learn.py` (see `ops/FREE-PLAY-2026-12-19.md` section 3). `strict` restores everything below.

- **Version**: `v1.0.1` · **Effective**: 2026-12-11 (America/Denver) · **Author**: J.A.R.V.I.S (owner-authorized by William, 2026-12-11) · **Risk countersign**: V.E.R.O.N.I.C.A (requested; tightening-only, so binding now under `risk_policy.md` §8)
- **Referenced by**: `risk_policy.md` §10 (`v0.3`)
- **Mode**: **PAPER_ONLY.** Nothing here authorizes a live order. Live promotion still requires all 5 gates in `risk_policy.md` §9 and William's explicit approval.
- **Computed by**: `ops/build_leaderboard.py` → `ops/bot_leaderboard.json`; validated by `ops/pipeline_status.py` (recomputes from `paper-trade-book.csv` + `live-marks.json` and fails on any mismatch).
- **Precedence**: `risk_policy.md` > this file > playbooks. A tier multiplier can **never** push a ticket past a hard cap in `risk_policy.md` §1–§4 or §9.1.

---

## 1. Why this exists

Every alpha-generating bot earns (or loses) its own risk budget from its own closed paper record. Good bots get more risk and first claim on capital; bad bots are automatically cut, audited, or halted. No bot keeps size on narrative.

**No-loosening design.** To give rewards head-room without loosening the §1 hard caps (loosening needs `>= 30` OOS trades per §8), the **Tier 1 base risk unit is set below the hard cap** and the Elite ceiling lands just under it:

| Profile | Hard cap (`risk_policy.md` §1) | Tier 0 (`0.50x`) | **Tier 1 base (`1.00x`)** | Tier 2 (`1.25x`) | Tier 3 (`1.50x`) | Halt (`0.00x`) |
| --- | --- | --- | --- | --- | --- | --- |
| RL-1 risk / trade | `$25.00` (`0.25%`) | `$8.00` (`0.08%`) | **`$16.00` (`0.16%`)** | `$20.00` (`0.20%`) | `$24.00` (`0.24%`) | `$0` |
| RL-X risk / trade | `$10.00` (`0.10%`) | `$3.00` (`0.03%`) | **`$6.00` (`0.06%`)** | `$7.50` (`0.075%`) | `$9.00` (`0.09%`) | `$0` |
| Options (full premium + costs) | RL-1 cap | `$8.00` | **`$16.00`** | `$20.00` | `$24.00` | `$0` |
| Bot open-risk budget | desk `$100` (§1) | `$16` | **`$32`** | `$40` | `$48` | `$0` |
| Max concurrent positions / bot | desk `12` | `1` | **`2`** | `3` | `4` | `0` |

Percentages are of reference equity (`$10,000` paper; `E_live` after promotion). On a live account the same % applies, then the §9.1 ceilings (e.g. micro-tier `$10.00` hard max) clip it. Moving the Tier 1 base from `$25` to `$16` is a **tightening** (allowed any time under §8).

## 2. Bot sleeves

- Each **active alpha bot** gets a notional paper sleeve of **`$2,000.00`** (`20%` of the `$10,000` book). Bot drawdown % = peak-to-trough of the bot's cumulative realized + current unrealized P&L ÷ `$2,000`.
- **Active alpha bots (5)**: V.I.S.I.O.N (`VI-ORB/VI-VWAP/VI-HOD`), A.T.H.E.N.A (`PA-###`), A.P.O.L.L.O (24/7 spot crypto; `AP` / `AP-CRYPTO`, IDs `AP-###`), H.E.R.M.E.S (extended & 24h equities, RL-X; `HM-EXT`), P.L.A.T.O (`PL-###`, shadow by default).
- **Legacy sleeves (retired, no new trades)**: `B1 Legacy Desk`, `RL-1 Legacy Desk`, `RL-X Legacy Desk`, `RC-1 Legacy Crypto Shorts`. Pre-bus trades are attributed only to these by their actual `batch` column. **No historical trade is ever re-attributed to a new bot.** Legacy tiers are shown for diagnostics only; their allocation is `0.00x`.
- Attribution rule for new trades: the book row's `batch` must equal a bot's batch tag (`VI-ORB`, `VI-VWAP`, `VI-HOD`, `PA`, `AP`, `AP-CRYPTO`, `HM-EXT`, `PL`). An unknown batch is a `pipeline_status.py` error.

## 3. Performance tiers

Evaluated by `build_leaderboard.py` after every book change and at each session close. Checks run top-down; the first match wins.

| Order | Tier | Multiplier | Trigger / requirement |
| --- | --- | --- | --- |
| 1 | **HALT** | `0.00x` | Bot drawdown `<= -3.50%` of sleeve (`-$70`). Stays halted until **K.A.R.E.N + V.E.R.O.N.I.C.A** clear it in writing; resumes at Tier 0. |
| 2 | **Tier 0 — Probation / Cooldown** | `0.50x` + mandatory Red Team audit | Any of: rolling 5-day drawdown `<= -2.00%` (`-$40`); `>= 5` consecutive losses; Profit Factor `< 0.75` over `>= 8` closed trades; any risk / spread / venue rule violation. |
| 3 | **Tier 3 — Elite** | `1.50x` + priority capital slots | `>= 20` closed trades, PF `>= 1.50`, expectancy `> +0.25R`, max bot DD `< 2.50%`, zero violations in last 10 trades. |
| 4 | **Tier 2 — Proven** | `1.25x` | `>= 10` closed trades, PF `>= 1.25`, expectancy `> +0.10R`, max bot DD `< 3.00%`. |
| 5 | **Tier 1 — Standard** | `1.00x` | Default: new bots (`0–9` trades) or neutral performance (PF `0.90–1.24`). PF `0.75–0.89` with `>= 8` trades is Tier 1 with a **WATCH** flag. |

**Movement rules**
- **Demotion is immediate** (intraday) the moment a Tier 0 or HALT trigger fires; `pipeline_status.py` raises a P1 escalation.
- **Promotion** happens at most one tier per session close and only if K.A.R.E.N's anomaly check has no open finding on that bot.
- **Leaving Tier 0**: Red Team audit written + `>= 5` further trades at `0.50x` with PF `>= 1.00` and zero violations → Tier 1.
- **Desk tripwires override tiers**: a desk Tier 2 (`-$250` / 5d) cut halves every bot's effective risk; a desk Tier 3 (`-$500`) halt zeroes all.

## 4. Capital slots (who gets capital first)

1. The desk open-risk cap stays `$100` (`$75` per asset class, §3). Bot budgets above sum to more than that on purpose: slots are claimed in priority order.
2. Priority: **Tier 3 → Tier 2 → Tier 1 → Tier 0**, ties broken by Desk Score (higher first), then by time of guard PASS.
3. Small-account live mode (§9.1 cash account, 3–4 daily settled-cash slots): Elite may claim up to 2 slots/day, Proven 1 guaranteed, Standard shares the rest by Desk Score, Tier 0 max 1 slot/day only if unused at 11:00 ET. HALT gets none.
4. Limited-margin (PDT) day-trade budget (`<= 2` discretionary / 5 days): goes to the highest Desk Score bot whose setup passes guard.

## 5. Desk Score (0–100)

`Desk Score = 0.35·E + 0.25·PF + 0.25·C + 0.15·X` (each component 0–100, clamped):

| Component | Weight | Formula |
| --- | --- | --- |
| **E — Net Expectancy** | 35% | `100 · clamp((avg_R + 0.50) / 1.00)` → `-0.50R = 0`, `0R = 50`, `+0.50R = 100` |
| **PF — Profit Factor** | 25% | `100 · clamp((PF - 0.50) / 1.50)` → `0.50 = 0`, `2.00 = 100`; no losses with wins = `100` |
| **C — Risk-Adjusted Consistency / DD Control** | 25% | `70 · clamp(1 - maxDD% / 3.50) + 30 · clamp(1 - max_consecutive_losses / 5)` |
| **X — Execution / Spread Discipline** | 15% | `100 - 25 · violations_last_10 - 5 · max(0, median_slippage_bps - 5)`; slippage uses logged fills, else the modeled `5 bps` |

- A bot with `0` closed trades scores every component at a neutral **`50`** (score `50.0`) — no unearned credit.
- Violations counted automatically: realized loss beyond the `6%` slack (`R < -1.06`), entry price `< $1.00`, crypto short (non-executable on Robinhood spot), unknown batch, or a guard/risk breach logged in `guard_checks.json` / `risk_rulings.json` against that bot.

## 6. Reporting

`ops/bot_leaderboard.json` lists every active bot and legacy sleeve with: closed / open counts, W/L, win rate, realized / unrealized / total P&L (to the cent), gross profit / loss, PF, avg R, max & rolling-5d DD (USD and % of sleeve), streaks, violations, tier, multiplier, effective RL-1 / RL-X / options risk, open-risk budget, slot priority, and Desk Score with components. Totals must reconcile to the book to the cent (`pipeline_status.py` enforces this).

## 7. Changelog

| Date | Version | Change |
| --- | --- | --- |
| 2026-12-11 | v1.0.1 | Corrected bot mapping: A.P.O.L.L.O = 24/7 spot crypto (`AP`/`AP-CRYPTO`), H.E.R.M.E.S = extended & 24h markets (`HM-EXT`). |
| 2026-12-11 | v1.0 | Initial 4-tier (+HALT) risk & reward system, Desk Score, capital slots; Tier 1 base set to `$16` / `$6` (tightening) so Elite `1.50x` stays under the §1 hard caps. |
