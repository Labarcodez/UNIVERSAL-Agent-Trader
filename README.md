# UNIVERSAL Agent Trader (J.A.R.V.I.S.)

Export of the "J.A.R.V.I.S. — UNIVERSAL FINANCIAL MARKET INTELLIGENCE" Claude Project: operating instructions, research docs, backtests, **paper-trading** records, and helper scripts.

**Paper-trading-first.** No live broker orders without explicit owner authorization. Nothing here is financial advice or a validated trading edge.

## Seven-agent desk

| Agent | Function |
|---|---|
| J.A.R.V.I.S. | Coordinator, dashboard owner |
| F.R.I.D.A.Y. | Scanner & news/catalyst monitor |
| E.D.I.T.H. | Technical & flow analyst |
| P.L.A.T.O. | Quant & strategy research |
| V.E.R.O.N.I.C.A. | Risk manager (veto) |
| K.A.R.E.N. | Red team & librarian |
| H.O.M.E.R. | Paper-book execution |

See `JARVIS_INSTRUCTIONS.md` for the full handoff workflow.

## 12-bot desk — bot roles

The desk now runs as **12 bots** on a 6-stage, file-backed pipeline. [`docs/BOT_ROLES.md`](docs/BOT_ROLES.md) documents the job of every bot: role and mandate, pipeline stage and file handoffs, markets and sessions, data feeds, and key rules. It also has the roster table, the pipeline overview, and the current routine schedule. Desk operating docs are in [`claude/ops/`](claude/ops/).

## Web dashboard

Paper trading terminal (React + Vite): [`web-dashboard/`](web-dashboard/). After GitHub Pages is enabled for this repo, the live build is at [https://labarcodez.github.io/UNIVERSAL-Agent-Trader/](https://labarcodez.github.io/UNIVERSAL-Agent-Trader/).

## Layout

- `JARVIS_INSTRUCTIONS.md` — desk charter, paper-first policy, operating cycle.
- `paper_trader.py` — CLI for the legacy paper engine (snapshot, mark, close, reconcile).
- `src/jarvis/` — modular paper engine (book, metrics, dashboard).
- `state/dashboard_snapshot.json` — generated dashboard feed (schema: `docs/dashboard_snapshot_schema.md`).
- `claude/` — exported project docs and scripts (including `catalyst_news.py`, `paper-trade-book.csv`).
- `claude/GROK-HANDOFF.md` — **read first after a new coder batch:** what the coder (Claude) changed, how to use each tool, what the desk should do differently. `claude/ops/DESK-REQUESTS.md` is where the desk reports bugs and asks for features.

### Paper engine (quick start)

```bash
pip install -r requirements.txt
python3 paper_trader.py snapshot
python3 paper_trader.py reconcile
python3 claude/catalyst_news.py selftest
pytest
```

Look up news and filings for tickers (information only, no gate):

```bash
python3 claude/catalyst_news.py news AAPL MSFT --hours 48
```

Resolve RC-1 crypto shorts (Coinbase candles):

```bash
python3 claude/paper-crypto-resolver.py claude/paper-trade-book.csv
```

### Research and results (`claude/*.md`)

| Topic | Files |
|---|---|
| State and venue notes | `jarvis-state-2026-12-09.md`, `jarvis-robinhood-addendum-2026-12-09.md`, `jarvis-tooling-notes-2026-12-10.md`, `rlx-extended-hours-notes-2026-12-10.md` |
| Knowledge base and playbooks | `trading-knowledge-base-2026-12-06.md`, `btc-day-trading-playbook.md`, … |
| Backtests | `btc-backtest-results-2026-12-06.md`, `cross-market-trend-test-2026-12-09.md`, … |
| Paper trading | `paper-trading-ledger.md`, `paper-book-2026-12-11.md`, `paper-trade-book.csv` |

### Code (`claude/*.py` + `src/jarvis`)

- `claude/ops/` — desk engine: `trade_engine.py` (rule-free paper engine: sizing from the risk the bot chooses, honest costs, journal-linked), `trade_journal.py` (plan before, reflect after), `learn.py` (scorecards, calibration, validated-only ML), `shadow_ledger.py` (counterfactual scoring of vetoed and passed tickets), `desk_paths.py`, `signals_maintenance.py`, `sync_live_dashboard.py --in-repo`. Runbook: `claude/ops/clone_cycle_runbook.md`. Promotion rules: `claude/ops/strategy_preregistration.md`.

- `catalyst_news.py` — read-only SEC 8-K and headline lookup (information, not a gate).
- `paper-crypto-resolver.py` — RC-1 crypto exit/mark resolver.
- `bt-fetch.py`, `bt-engine.py` — data fetch and backtest engine.
- `league-*.py` — agent league simulation harness.

Broker and prop-firm account identifiers were removed from exported docs.