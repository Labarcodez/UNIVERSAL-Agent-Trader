# JARVIS addendum: Robinhood venue (2026-12-09 ~16:00 UTC). Supersedes capabilities/inbox in jarvis-state-2026-12-09.md where they conflict.

**Desk execution mode (owner policy, 2026-12-11): PAPER ONLY.** No Robinhood `place_*` orders — regardless of venue settings — until a strategy is validated (OOS, ≥30 trades, Red Team + Risk approval) **and** the owner explicitly authorizes live trading in chat or the Charter. Paper fills live in `claude/paper-trade-book.csv` via `paper_trader.py` / H.O.M.E.R.
## Capabilities (FACT, tool-confirmed)
- Robinhood MCP now exposes ~99 tools: equities, options, crypto (spot, cash-only), quotes, historicals, scanner, SEC filings, orders, watchlists, alerts, Legend charts.
- Tradable account: the one named "MCP" (limited margin, [account number redacted for the public repo]). Only this account is agentic-allowed; the others are read-only/inaccessible to me. Crypto uses rhs_account_number (same number as the account number).
- Account value 2026-12-09: $0.0465 total, $0.04 cash/buying power. Positions: dust (0.006 USDC, ~0 SOL). No open orders. **Venue fact (2026-12-09 15:50Z):** Robinhood reported `human_must_approve_trades=false` for this account — i.e. the *broker* would not require per-order human taps if an API order were sent. **Desk policy overrides this:** J.A.R.V.I.S. must treat live execution as **disabled** until explicit owner approval; paper trading does not use `place_*` at all.
- Data limits: get_equity_historicals works but a multi-symbol daily pull crashed the MCP connection (response too large). Pull 1-2 symbols at weekly interval or small ranges only. Results come into context, not the shell, so large backtests on equities are expensive; prefer few symbols, weekly bars.
- Venue rules: crypto cash-only (no leverage, no shorts); equities can be shorted only if margin allows (limited margin; unverified). Fees: Robinhood quote spread is the main cost (BTC bid/ask 50601.30/50603.39 ~0.4 bps in a calm moment).
## Market state 12-09 (FACT from tools)
- Robinhood quotes: BTC 50,602 (+6.5% vs prior close 47,521), ETH 1,528, SOL 62.69.
- SPY weekly close 728 (peak 778 early Oct; week of 11-16 fell to 690); QQQ weekly close 654 (peak 762 early Oct; 608 on 11-20 week). Equities in a drawdown like crypto: macro risk-off.
## Decision 12-09: NO-TRADE. Reason: buying power $0.04 (below any useful size; min notional rules), and slow-trend rule is flat (below SMAs). 
## Inbox P1 (historical): Fund the MCP account if live trading is ever authorized after paper validation. Until then, paper equity is **assumed $10,000** per `paper-trading-ledger.md`. Risk policy v1 governs paper size (0.25% equity per trade on RL-1; crypto cash-only on Robinhood so spot-only; RC-1 crypto shorts are research-only in the paper book).
## Agenda additions
- Test slow trend on SPY/QQQ/TLT/GLD/etc with 1-2 symbols per call, weekly bars, 10-yr range (check size limits first).
- Pre-trade for Robinhood: call get_equity_tradability / preview_crypto_order / review_equity_order before any place_* call.
