# UNIVERSAL Agent Trader (J.A.R.V.I.S.)

Export of the "J.A.R.V.I.S. — UNIVERSAL FINANCIAL MARKET INTELLIGENCE" Claude Project: the operating instructions, research docs, backtests, paper-trading records and helper scripts.

**Research and paper trading only. Nothing here is financial advice or a validated trading edge.** Most strategies tested so far have no significant out-of-sample edge after costs (see the results docs).

This repository is public. Broker and prop-firm account identifiers were removed from the exported docs.

## Web dashboard

Paper trading terminal (React + Vite): [`web-dashboard/`](web-dashboard/). After GitHub Pages is enabled for this repo, the live build is at [https://labarcodez.github.io/UNIVERSAL-Agent-Trader/](https://labarcodez.github.io/UNIVERSAL-Agent-Trader/).

## Layout
- `JARVIS_INSTRUCTIONS.md`: the full J.A.R.V.I.S. v3 project instructions (manager of a subagent research desk, risk policy, operating cycle).
- `claude/`: the project's documents and code, mirrored under their original paths.

### Research and results (`claude/*.md`)
| Topic | Files |
|---|---|
| State and venue notes | `jarvis-state-2026-12-09.md`, `jarvis-robinhood-addendum-2026-12-09.md`, `jarvis-tooling-notes-2026-12-10.md`, `rlx-extended-hours-notes-2026-12-10.md` |
| Knowledge base and playbooks | `trading-knowledge-base-2026-12-06.md`, `btc-day-trading-playbook.md`, `btc-research-library-2026-12-06.md`, `mit-research-digest-2026-12-06.md`, `ml-trading-research-digest-2026-12-06.md` |
| Backtests | `btc-backtest-results-2026-12-06.md`, `funding-carry-results-2026-12-06.md`, `trend-and-funding-signals-results-2026-12-06.md`, `cross-market-trend-test-2026-12-09.md`, `all-markets-trend-test-2026-12-09.md`, `redteam-crypto-trend-2026-12-09.md`, `mean-reversion-backtest-crypto-hourly-2026-12-10.md`, `breakout-backtest-crypto-hourly-2026-12-10.md`, `crypto-daily-cross-section-and-seasonality-2026-12-10.md` |
| Surveillance and logs | `market-surveillance-2026-12-06.md`, `signal-and-trade-log.md` |
| Paper trading | `paper-trading-ledger.md`, `paper-book-2026-12-11.md`, `paper-trade-book.csv`, `agent-league-results-2026-12-11.md` |

### Code (`claude/*.py`)
- `jarvis_gate.py`: pre-trade risk and news gate (stdlib only, has a selftest).
- `bt-fetch.py`, `bt-engine.py`: data fetch and backtest engine.
- `paper-crypto-resolver.py`: resolves open paper crypto trades from candles.
- `league-harness.py`, `league-sim.py`, `league-agents-bundle.py`: agent league simulation harness and the bundled agents.

Docs were transcribed from the Project; files are in the state they had on 2026-12-11.
