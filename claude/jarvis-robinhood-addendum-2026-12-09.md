# JARVIS addendum: Robinhood venue (2026-12-09 ~16:00 UTC). Supersedes capabilities/inbox in jarvis-state-2026-12-09.md where they conflict.
## Capabilities (FACT, tool-confirmed)
- Robinhood MCP now exposes ~99 tools: equities, options, crypto (spot, cash-only), quotes, historicals, scanner, SEC filings, orders, watchlists, alerts, Legend charts.
- Tradable account: the one named "MCP" (limited margin, [account number redacted for the public repo]). Only this account is agentic-allowed; the others are read-only/inaccessible to me. Crypto uses rhs_account_number (same number as the account number).
- Account value 2026-12-09: $0.0465 total, $0.04 cash/buying power. Positions: dust (0.006 USDC, ~0 SOL). No open orders. Trade approvals: human_must_approve_trades=false (read 15:50Z), so orders execute without per-trade approval.
- Data limits: get_equity_historicals works but a multi-symbol daily pull crashed the MCP connection (response too large). Pull 1-2 symbols at weekly interval or small ranges only. Results come into context, not the shell, so large backtests on equities are expensive; prefer few symbols, weekly bars.
- Venue rules: crypto cash-only (no leverage, no shorts); equities can be shorted only if margin allows (limited margin; unverified). Fees: Robinhood quote spread is the main cost (BTC bid/ask 50601.30/50603.39 ~0.4 bps in a calm moment).
## Market state 12-09 (FACT from tools)
- Robinhood quotes: BTC 50,602 (+6.5% vs prior close 47,521), ETH 1,528, SOL 62.69.
- SPY weekly close 728 (peak 778 early Oct; week of 11-16 fell to 690); QQQ weekly close 654 (peak 762 early Oct; 608 on 11-20 week). Equities in a drawdown like crypto: macro risk-off.
## Decision 12-09: NO-TRADE. Reason: buying power $0.04 (below any useful size; min notional rules), and slow-trend rule is flat (below SMAs). 
## Inbox P1: Fund the MCP account to enable trading, or tell me the intended starting capital. With approvals off and no owner risk cap, my own risk policy v1 governs (0.25% equity per trade, leverage <=3x, no more than 2x notional; crypto cash-only here so leverage 1x). Note at small capital, fees/spread and min order sizes dominate.
## Agenda additions
- Test slow trend on SPY/QQQ/TLT/GLD/etc with 1-2 symbols per call, weekly bars, 10-yr range (check size limits first).
- Pre-trade for Robinhood: call get_equity_tradability / preview_crypto_order / review_equity_order before any place_* call.
