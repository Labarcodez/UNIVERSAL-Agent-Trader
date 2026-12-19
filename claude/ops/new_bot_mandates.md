> **2026-12-19: the desk has no trading rules.** Tiers, risk caps, spread caps, R:R and cost-drag gates, tripwires, session windows, forced flattening and the HALT/probation ladder were removed. Each bot chooses what to trade and how much to risk, writes a plan before and a reflection after (`claude/ops/trade_journal.py`), and learns from its own record (`claude/ops/learn.py`). Where an older passage below still mentions a limit, it is history and does not apply. See `claude/ops/FREE-PLAY-2026-12-19.md`.

# New Alpha Bot Mandates — A.P.O.L.L.O & H.E.R.M.E.S (`ops/new_bot_mandates.md`)

- **Date**: 2026-12-11 (America/Denver) · **Author**: J.A.R.V.I.S · **Mode**: PAPER_ONLY · **Version**: v1.1 (role mapping corrected 2026-12-11; v1.0 had the two roles swapped)
- Both start with `0` closed trades and `$0.00` P&L, and a `$2,000` paper sleeve. Neither has trading rules; each chooses its own risk, journals every trade and reflects after it. Each bot's own playbook is authoritative for strategy detail.

## A.P.O.L.L.O — 24/7 Spot Crypto Trader (agent `11a6634e-00a6-4eaf-a5c5-23c17655dcd5`)
- **Playbook**: `research/apollo_crypto_playbook.md`
- **Universe**: every Robinhood-listed spot crypto pair, 24/7; **long-only** (Robinhood spot cannot short; no perps/futures). Coinbase is a price reference only.
- **Hard rules**: RL-X sizing (Tier 1 `$6.00`), spread `<= 50 bps` (target `<= 15 bps`), exact `time_stop_utc`, crypto asset-class open risk `<= $75`, correlated crypto cluster `<= $50`, weekend open risk `<= $50`.
- **Batch tags**: `AP` / `AP-CRYPTO`; IDs `AP-###`.

## H.E.R.M.E.S — Extended & 24h Market Trader (agent `300e6c1e-b32a-4298-938b-69bcc42e766d`)
- **Playbook**: `research/hermes_extended_playbook.md`
- **Universe**: US equities/ETFs in pre-market, after-hours and Robinhood 24-hour sessions; limit orders only; every ticket is **RL-X** (Tier 1 `$6.00`), spread `<= 50 bps`.
- **Hand-off**: tickets expire at 09:30 ET; V.I.S.I.O.N owns ORB and regular-session continuation. No weekend holds by default (2x gap stress + `<= $50` weekend open risk if ever allowed).
- **Batch tag**: `HM-EXT`.
