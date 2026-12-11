# RL-X extended-hours paper batch: setup notes (2026-12-10 00:13Z / 17:13 MT 12-09)
Companion to claude/paper-trading-ledger.md (RL-X rule is drafted there). No real orders; paper only.

## Done
- Hourly scheduled task (trig_01DoE3uP1WstbnpwsinuWfa1) prompt updated: owner correction that stocks trade 23/5; bars must include extended hours; RL-1 in the regular session, RL-X in extended/overnight; P&L line every run. Next run about 01:02Z. Daily cycle task unchanged.
- RL-X as written into the task: price >3, volume >500k, spread <0.5%, |move vs prior close| >5%, within 1% of the all-session day high (long) or low (short); skip leveraged/inverse ETFs; stop 2%, TP1 +2%, TP2 +4%; risk $10, notional cap $1,000; max 2 new per scan, 6 open; time stop 8h or 15:55 ET.

## First RL-X scan at ~00:13Z: NO TRADES (data-quality finding)
- 28 symbols passed the loose filters, but the scanner's "Last" price (tradeAllDay.price) does not match the overnight bid/ask for many names. Examples: ADBE last 197.24 vs bid/ask 208.13/208.30; LAES last 3.84 vs 3.06/3.07; EMXC last 82.01 vs 86.98/87.01; ILF last 32.50 vs 30.70/30.71. The "|move vs prior close| >5%" test therefore looks contaminated by a price-basis mismatch (stale regular-session "Last" versus live overnight quotes), so it cannot be trusted for the overnight session.
- By bid/ask vs the all-session day high/low only a few sat within 1% of an extreme (ILF, EMXC, ABX, BRUN near highs; LXEO at its low), but they all failed the move test once the mismatch is considered, and several are ETFs. Decision: NO-TRADE this scan (WATCH: none).
- Fix for the next runs: compute the move from the live quote midpoint vs the prior regular close (get_equity_quotes), not from tradeAllDay.price; verify with get_equity_quotes before logging any RL-X entry. Until the first 30 RL-X trades exist, treat everything as EXPERIMENTAL.
