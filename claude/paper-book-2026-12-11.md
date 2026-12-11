# Paper trade book and dashboard P&L, 2026-12-11 (PAPER ONLY, no real orders)
[T] Data: claude/paper-trade-book.csv (every paper trade, exact dollars). Resolver for crypto shorts: claude/paper-crypto-resolver.py. Dashboard "Jarvis agent league dashboard" now has a trade book (bar per trade + running total + full table) and weekly dollar gain/loss per league agent.

## State at 15:58Z 2026-12-11
- Closed: 21 trades, realized -$142.80 (stocks -$92.03 over 19, crypto -$50.77 over 2), 7 wins. Open: 5 trades, unrealized about -$21.4.
- This session scored the four overnight RL-X shorts that had expired: MSTR time stop +$2.56, DELL time stop +$3.27, GME stop -$9.87, PL stop -$10.21 (mechanical, 5-min bars incl. overnight, 5 bps exit slip; scored by a subagent, arithmetic re-checked by me).
- New paper trades 15:50Z: RC-1 crypto shorts SOL, XRP, DOGE (risk $10 each, stop 3%, TP1 3%, 24h time stop; Robinhood spot cannot short crypto so this is research only); RL-1 stock longs LOVE (entry 6.4032) and SFIX (3.1816) from a subagent scan, gate PASS, both news-WATCH post-earnings gap-ups (stop/TP1 1.5%, time stop 20:55Z).
- Crypto resolver: `python3 paper-crypto-resolver.py trades.csv` closes RC-1 shorts from Coinbase candles. Stock exits must be scored by hand from Robinhood 5-min bars.

## Caveats (FACT unless marked)
- Weekly league P&L on the dashboard is seed 0 of 30 runs, starting from each agent's equity on 2024-01-01; the leaderboard shows the median run, so totals differ.
- The hourly scan task (trig_01DoE3uP1WstbnpwsinuWfa1) and the daily cycle are DISABLED; the hourly task's last run at 06:11Z failed with a usage limit. So the ledger claude/paper-trading-ledger.md stopped at 05:12Z and does not include the results above. The book CSV is the current record.
- Entry/exit order in the trade-book chart uses close time; trades with only a date are placed approximately.
- n=21 closed trades: no conclusions.
