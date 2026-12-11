# Cross-market test of slow vol-targeted SMA trend (2026-12-09)
[T] tested by me. Data: Coinbase daily closes, 29 USD spot markets (BTC ETH SOL XRP ADA DOGE LINK AVAX DOT LTC BCH ATOM UNI AAVE NEAR ETC XLM HBAR ICP INJ SUI ARB OP FIL APT CRV LDO ALGO SNX), ~1,300-1,800 daily bars each (to 2026-12-08). One coin (BNB/TRX) dropped for insufficient data/failed fetch. Rule: long when close > SMA(L), shifted 1 bar; 25% vol target, leverage cap 1.5, 10 bps cost per unit turnover; flat otherwise. OOS = 2024-01-01 onward (not re-tuned; same rule as earlier BTC/ETH/SOL work, so L=50/100/200 are 3 trials).
| SMA | mean OOS Sharpe | buy&hold mean | beats B&H | Sharpe>0 | mean max DD |
|---|---|---|---|---|---|
| 50 | 0.26 | -0.04 | 26/29 | 18/29 | -29% |
| 100 | 0.20 | -0.04 | 26/29 | 20/29 | -28% |
| 200 | -0.00 | -0.04 | 15/29 | 15/29 | -30% |
Reading [INFERENCE]: the rule mostly helps by avoiding drawdowns in a weak alt market; absolute edge is small (Sharpe ~0.2) and markets are highly correlated (not 29 independent samples). Not validated. Long-only: flat now (all below SMAs).
Not tested: equities, FX, metals, oil (no data access from sandbox: Yahoo 429, Stooq blocked). Need a market-data source or the broker connector.
Robinhood connector (connected 2026-12-09) exposes ONLY 4 Legend chart-drawing tools (add/get/update/delete drawing). No quotes, account or order tools. Cannot trade or pull prices through it.
