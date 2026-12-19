> **2026-12-19: the desk has no trading rules.** Tiers, risk caps, spread caps, R:R and cost-drag gates, tripwires, session windows, forced flattening and the HALT/probation ladder were removed. Each bot chooses what to trade and how much to risk, writes a plan before and a reflection after (`claude/ops/trade_journal.py`), and learns from its own record (`claude/ops/learn.py`). Where an older passage below still mentions a limit, it is history and does not apply. See `claude/ops/FREE-PLAY-2026-12-19.md`.

# UNIVERSAL-Agent-Trader: 8-Feed Data Stack & Confirmation Matrix (`ops/data_stack_playbook.md`)

- **Version**: `v1.0` · **Effective**: 2026-12-11 (America/Denver) · **Author**: J.A.R.V.I.S
- **Mode**: **PAPER_ONLY.** Every connector below is used **read-only**. No bot places, previews, cancels, or routes a real order on any venue (Robinhood, Moomoo, Binance, Phantom) until `risk_policy.md` §9 is satisfied and William approves in writing.
- **Role of the feeds**: a feed informs the bot's decision. Nothing here blocks, downgrades or caps a ticket; the bot weighs the evidence itself and records its reasoning in the trade journal.

---

## 1. The 8 feeds: who uses what

| # | Feed (connector) | Primary job | Key read-only tools | Primary bots |
| --- | --- | --- | --- | --- |
| 1 | **Robinhood** (`user-Robinhood-xai`) | **Execution-reference quotes** (the only prices that size or mark a paper fill), full-market scans, earnings calendar, options chains, SEC filings, 23/5 & 24/7 marks | `get_equity_quotes`, `get_crypto_quotes`, `get_option_chains` / `get_option_quotes`, `get_scans` / `run_scan` / `preview_scan`, `get_earnings_calendar`, `get_equity_historicals`, `get_equity_technical_indicators`, `get_sec_filing*` | **All** (H.O.M.E.R marks `live-marks.json`) |
| 2 | **Moomoo** (`user-Moomoo-mcp`) | Institutional **capital flow**, K-lines, economic calendar, financials/valuation, second options chain, short volume, insider trades | `quote_capital_flow` / `quote_capital_distribution`, `quote_history_kline` / `quote_cur_kline`, `quote_economic_calendar_*`, `quote_fed_watch_*`, `quote_financials_*`, `quote_daily_short_volume`, `quote_insider_trade_list` | V.I.S.I.O.N, A.T.H.E.N.A, E.D.I.T.H, H.E.R.M.E.S |
| 3 | **Perigon** (`user-Perigon`) | Real-time breaking news, **catalyst velocity** (article-count acceleration), sentiment | `search_news_articles`, `get_company_news`, `get_article_counts`, `get_avg_sentiment`, `search_news_stories` | F.R.I.D.A.Y, H.E.R.M.E.S, A.T.H.E.N.A |
| 4 | **Binance** (`user-Binance`) | Spot/perp order books, candlesticks, **USDⓈ-M funding**, open interest, long/short ratios (leading crowding/squeeze gauge) | `get_futures_usds_mark_price` (funding), `get_futures_usds_funding_rate_history`, `get_futures_usds_open_interest*`, `*long_short_ratio*`, spot `kline` / `order_book` | A.P.O.L.L.O, E.D.I.T.H |
| 5 | **Glassnode** (`user-Glassnode`) | On-chain **regime** & exchange flow (net exchange flows, active addresses, SOPR/MVRV-style regime) | `fetch_metric`, `fetch_bulk_metrics`, `get_metrics_list`, `get_asset_metrics` | A.P.O.L.L.O, P.L.A.T.O |
| 6 | **Ordalie** (`user-Ordalie`) | Free **entity verification** & screening: entity lookup / ownership graph, sanctions screening, sector benchmarks. Pair with Robinhood `get_sec_filing*` for EDGAR 8-K / 424B5 / Form D text | `search_entities`, `get_entity`, `get_entity_graph`, `screen_sanctions`, `get_sector_benchmarks` | F.R.I.D.A.Y, H.E.R.M.E.S, K.A.R.E.N |
| 7 | **X** (`x` / `user-X`) | Real-time **social tape velocity** (mention bursts, cashtag acceleration, source credibility) | recent search / post lookup | F.R.I.D.A.Y, H.E.R.M.E.S, A.P.O.L.L.O |
| 8 | **Firecrawl** (`user-Firecrawl`) | **Primary-source verification**: scrape the actual press release, SEC filing, exchange notice, FDA page | `scrape`, `search`, `extract` | F.R.I.D.A.Y, K.A.R.E.N, V.E.R.O.N.I.C.A |

> **Price authority:** only Robinhood prices size a ticket, mark a position, or score an exit. Moomoo/Binance prices are *confirmation only*. A > 0.50% disagreement between Robinhood and a confirmation feed is a **stale-quote integrity breaker** (`risk_policy.md` §4): re-quote, do not trade.

---

## 2. Confirmation matrix (what must agree before a proposal is written)

A setup needs **Robinhood + at least 2 confirming feeds** for its lane, and **zero blocking feeds**. Record each feed's verdict in the proposal `notes` as `feed:verdict` (e.g. `moomoo:flow+ perigon:clear binance:neutral`).

| Lane (bot / tag) | Required (BLOCK if missing) | Confirmers (need >= 2 agreeing) | Hard blockers |
| --- | --- | --- | --- |
| **Intraday equity momentum**: V.I.S.I.O.N `VI-ORB/VI-VWAP/VI-HOD` | Robinhood quote (bid & ask present, spread read for cost) + 2x RVOL from historicals | Moomoo net capital inflow > 0 on the day; Perigon catalyst or no adverse news; X mention velocity rising; sector ETF (SMH/XLK/etc.) same direction | `catalyst_news.py news` ALERT item; earnings within 24h; Tier-1 macro within 2h (Moomoo economic calendar); 8-K items 1.03/3.01/4.02/1.05/2.06 |
| **Options & catalysts**: A.T.H.E.N.A `PA` | Robinhood option chain (OI >= 500, vol >= 100, abs(delta) >= 0.20, spread <= 5% of mid) | Moomoo second chain agrees on IV/OI; Perigon catalyst velocity; Firecrawl-verified primary source | Losing 0DTE after 14:00 ET / any 0DTE after 15:00 ET; contracts < 1 (`NOT-EXECUTABLE-SMALL-ACCOUNT`) |
| **24/7 spot crypto**: A.P.O.L.L.O `AP-CRYPTO` | Robinhood crypto quote (spread <= 50 bps), long-only | Binance funding in `[-0.03%, +0.05%]` per 8h; Binance perp OI rising with price; Glassnode net exchange **outflow** / healthy regime; BTC above 1h 20-EMA | **Crypto short (always)**; Binance funding > **+0.05%/8h** = long crowding: no new longs on that pair (downgrade to watch); > +0.10%/8h = block alt longs desk-wide; large Glassnode exchange **inflow** spike = block |
| **Extended & 24h equities**: H.E.R.M.E.S `HM-EXT` | Robinhood quote fresh (< 60 s), RL-X, `get_equity_tradability` when shorting | Perigon/X catalyst confirmed; Moomoo capital flow same direction; Ordalie entity + Robinhood SEC filing checked for offerings (424B5/S-3) | Spread > 25 bps; AH tape with < 3 prints in 15 min; Friday entries after 19:45 ET |
| **Research / shadow**: P.L.A.T.O `PL` / `Track A` | Robinhood historicals | Glassnode regime; Moomoo macro; `ops/edge_analytics.json` slice stats | Any slice flagged in `coaching_flags` stays shadow-only |
| **Compliance / anomaly**: K.A.R.E.N | Ordalie `screen_sanctions` + entity match on any unfamiliar issuer | Firecrawl primary source; Robinhood SEC filing facts | Sanctions hit, shell/entity mismatch, unverifiable source |

### Funding-rate rules of thumb (Binance USDⓈ-M, per 8h)
| Funding | Read | Action |
| --- | --- | --- |
| `< -0.03%` | Shorts crowded (squeeze fuel) | Long breakouts allowed; prefer tighter stops |
| `-0.03% to +0.05%` | Neutral / healthy | Normal |
| `+0.05% to +0.10%` | **Long crowding caution** | No new longs on that pair; tighten trailing stops |
| `> +0.10%` | Euphoric | Block new alt longs desk-wide until it normalizes |

---

## 3. Mandatory pre-trade sequence (every ticket)

1. **Scan** (F.R.I.D.A.Y / E.D.I.T.H): Robinhood scan → `ops/signals_queue.json` via the flock writer.
2. **Confirm**: run the lane's matrix row above. Fewer than 2 confirmers means it stays `watch`.
3. **Size & gate**: `ops/trade_engine.py size-check` must return `PASS`. A `VETO` is final for that ticket.
4. **Guard + Risk**: M.E.R.C.U.R.Y records the quote and cost facts (`catalyst_news.py news` for context); V.E.R.O.N.I.C.A records an opinion in `ops/risk_rulings.json`. Neither is a gate.
5. **Paper fill**: H.O.M.E.R runs `trade_engine.py open-paper --proposal-id <approved id>`, then refreshes `live-marks.json`.
6. **Monitor**: every cycle `trade_engine.py check-stops` → `close-paper` on `STOP` / `TP1` / `TIME_STOP` / `EOD_FLATTEN`.
7. **Learn**: `ops/edge_analytics.py` after every exit; `coaching_flags` go to P.L.A.T.O / K.A.R.E.N / J.A.R.V.I.S.
8. **Publish**: `ops/pipeline_status.py` (must be `errors=0`) → `ops/sync_live_dashboard.py`.

---

## 4. CLI reference

### `ops/trade_engine.py` (stdlib, PAPER_ONLY)
Gates: crypto short VETO · cost drag (`(spread_bps + 10) / risk`) > 20% VETO · net post-cost R:R to TP1 < 1.50 VETO · spread > 50 bps crypto / 25 bps equity / 5% option VETO · stop outside 0.50–3.00% VETO · tier multiplier from `ops/bot_leaderboard.json` (Tier 0 0.50x, Tier 1 1.00x, Tier 2 1.25x, Tier 3 1.50x, HALT 0.00x) on base `$16` RL-1 / `$6` RL-X / `$16` options, capped `$25` / `$10`; desk `$100`, asset class `$75`, bot-tier open-risk budget; 12 desk / 6 RL-X / tier concurrent caps; max notional `$2,000` RL-1 / `$1,000` RL-X. Exit code `0` = PASS/ok, `2` = VETO/refused, `1` = error.

```bash
# Pre-trade check (read-only; never writes)
python3 ops/trade_engine.py size-check --bot A.P.O.L.L.O --symbol AVAX-USD --side long \
  --entry 5.6973 --stop 5.60 --tp1 5.95 --spread-bps 3.69 --asset-class crypto --strategy-tag AP-CRYPTO
#   -> {"decision": "PASS", "tier": "TIER_1", "risk_multiplier": 1.0, "allowed_risk_usd": 6.0, "qty": 57.0887,
#       "notional_usd": 325.25, "cost_drag_pct": 8.02, "net_rr_tp1": 2.33, ...}

python3 ops/trade_engine.py size-check --bot V.I.S.I.O.N --symbol MU --side long \
  --entry 100 --stop 99 --tp1 103 --spread-bps 4 --asset-class equity --strategy-tag VI-ORB
python3 ops/trade_engine.py size-check --bot H.E.R.M.E.S --symbol GME --side short --shortable \
  --entry 25 --stop 25.5 --tp1 23.9 --spread-bps 8 --asset-class equity --strategy-tag HM-EXT   # RL-X

# Paper entry (only after V.E.R.O.N.I.C.A APPROVE): flock-atomic book append + execution_log 'entry'
python3 ops/trade_engine.py open-paper --proposal-id PR-20261214-001 --bot A.P.O.L.L.O --symbol AVAX-USD \
  --side long --entry 5.6973 --stop 5.60 --tp1 5.95 --spread-bps 3.69 --asset-class crypto --strategy-tag AP-CRYPTO

# Monitor every cycle: STOP_BREACH / TP1_HIT / TIME_STOP (24h crypto) / NO_MARK
python3 ops/trade_engine.py check-stops

# Close: net of 5 bps entry + 5 bps exit slippage; --run-pipeline re-validates the bus
python3 ops/trade_engine.py close-paper --trade-id AP-001 --exit-price 5.95 --exit-reason TP1 --run-pipeline
#   exit reasons: STOP | TP1 | TIME_STOP | EOD_FLATTEN | MANUAL
```
Book conventions (header unchanged: `id,batch,asset_class,symbol,side,status,opened_utc,closed_utc,entry,mark_or_exit,qty,pnl_usd,r,reason,pnl_pct,cum_pnl_usd,seq`): `entry` / `mark_or_exit` are slippage-adjusted fills; `asset_class` is `stock|option|crypto`; open-row `reason` carries `open | tag= | bot= | profile= | stop= | tp1= | risk_usd= | ... | proposal=`; closed rows start with `stop`, `TP1`, `time stop`, `time stop (EOD flatten)` or `manual exit`. Trade ids: `VI-###`, `PA-###`, `AP-###`, `HM-###`, `PL-###`.

### `ops/edge_analytics.py`
```bash
python3 ops/edge_analytics.py            # writes ops/edge_analytics.json + prints summary (clean-slate safe)
python3 ops/edge_analytics.py --json     # also dump full JSON
```
Slices: bot, strategy tag (`VI-ORB, VI-VWAP, VI-HOD, PA, AP-CRYPTO, HM-EXT, Track A`), asset class, session window (`pre_market, orb, midday, power_hour, after_hours, overnight_247`, ET clock). Coaching flag when a slice has >= 5 closed trades and expectancy < 0 or PF < 1.0 (HIGH if <= -0.25R or PF < 0.75).

### `ops/bus_write.py`
```bash
python3 ops/bus_write.py heartbeat A.P.O.L.L.O "scan 21 pairs, 0 proposals"   # flock-atomic heartbeat stamp
```

### `ops/sync_live_dashboard.py`
```bash
python3 ops/sync_live_dashboard.py              # validate, copy feeds to the dashboard repo, commit, push
python3 ops/sync_live_dashboard.py --no-push    # commit locally only
python3 ops/sync_live_dashboard.py --force      # sync even if pipeline_status.py reports errors
# exit 3 = committed but push not possible -> publish ops/.sync_pending_push.json paths via the GitHub connector
```

### Tests
```bash
python3 ops/test_desk_engine.py -v    # 20 tests, all in TemporaryDirectory sandboxes; live book never touched
```
