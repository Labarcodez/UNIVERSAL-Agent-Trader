# Jarvis tooling notes (2026-12-10)
## trader-skill repo review (github.com/jakeschincariol/trader-skill, MIT)
- Cloned and read: 11 skills, standard-library Python, 175 tests (all pass when run here). No exec/eval; network calls go only to SEC EDGAR, House Clerk, Yahoo RSS/chart. One commit, unaudited, no performance claims.
- INSTALL: none. Its risk check (trader-risk) is built for Alpaca long-only buy/sell orders with a cash buffer; it has no stops, shorts logic or day-trade caps, so it does not fit the paper desk. trader-broker connects to Alpaca (real orders): never used.
- ADOPTED IDEA: 8-K item flags + news monitor (trader-news) and the PASS/BLOCK gate pattern.
- BUILT: claude/jarvis_gate.py (own implementation, stdlib only). Commands: `risk`, `news`, `check`, `selftest`. Selftest passes; live SEC 8-K and Yahoo RSS fetch verified from the sandbox 2026-12-10.
  - risk gate blocks: bad format/geometry, stop distance outside 0.5-3%, tp1 R:R <0.9, risk or notional over cap, spread over cap, shorts not confirmed shortable, leveraged/inverse products, after-cutoff entries, duplicates, open count, total open risk over 1% of equity.
  - news gate: 8-K items 1.03/3.01/4.02/1.05/2.06 BLOCK; 2.02 earnings, 5.02 officer change, 3.02 dilution etc. WATCH; 5+ headlines in the window = WATCH; feed failure = UNKNOWN (not clean).
- First live reading (2026-12-10): ADBE had an 8-K item 2.02 (earnings) on 12-09; NVDA had item 5.02 the same day. ADBE paper trade PT-006 (pre-earnings bounce) lost -1.03R: earnings was the catalyst, which momentum rules ignore.
## How the hourly scan uses it
Save the script from this doc, write each candidate ticket to tickets.json, run `python3 jarvis_gate.py check tickets.json --policy policy.json --open open.json`; RL-1 policy: defaults. RL-X policy: {"max_risk_usd":10,"max_notional_usd":1000,"max_open":6,"max_spread_pct":0.5,"no_entry_after_et":null,"max_stop_pct":3}. Take only PASS tickets; log BLOCK/WATCH reasons as missed signals. A WATCH news flag is logged on the ticket; treat WATCH trades as a separate tag so the effect can be measured after 30 trades.
## Limits
- Free feeds can lag minutes; Yahoo RSS is unofficial. News is a filter, not an edge: no claim it improves results until measured (n>=30 per tag).
