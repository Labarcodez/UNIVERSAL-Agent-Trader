# New Alpha Bot Mandates — A.P.O.L.L.O & H.E.R.M.E.S (`ops/new_bot_mandates.md`)

- **Date**: 2026-12-11 (America/Denver) · **Author**: J.A.R.V.I.S · **Mode**: PAPER_ONLY · **Version**: v1.1 (role mapping corrected 2026-12-11; v1.0 had the two roles swapped)
- Both start at **Tier 1 (`1.00x`)**, `0` closed trades, `$0.00` P&L, per `ops/bot_rewards_policy.md`. Both follow `risk_policy.md` v0.3 and route every idea through the 6-stage bus in `ops/automation_flow.md`. Each bot's own playbook is authoritative for strategy detail; `risk_policy.md` wins any conflict.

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
