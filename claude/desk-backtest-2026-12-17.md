# Desk-gate backtest of A.P.O.L.L.O-style long-only crypto setups (paper-only research)

- File date label: 2026-12-17 (fixed by the requester). Run on the sandbox clock of 2026-12-18/19 UTC.
- Code: `claude/ops/desk_backtest.py` (tests: `claude/ops/test_desk_backtest.py`). Data cache and outputs: `/tmp/deskbt/` (never in the repo).
- Mode: PAPER-ONLY research. No orders, no account tools, no credentials. The real gate code (`claude/ops/trade_engine.py`, `size_check`) is imported and called unmodified.
- Structure of this document: **Part P (pre-registration) is frozen text written before any real-data backtest result existed.** Part R (results) is appended below it after the run. Part P is never edited after that point; its SHA-256 is recorded in Part R so you can check.

## How to read this if you have no context

- **R** means "one unit of risk": for a trade, R = (entry - stop) + round-trip cost, per unit of the coin. A trade stopped out at its stop is -1R. **Net R** is the profit or loss in those units AFTER the desk's cost model.
- **Gate PASS / VETO** is the verdict of the real pre-trade gate in `trade_engine.py` (stop distance must be 0.50%-3.00%, cost drag at most 20% of risk, net post-cost reward:risk to TP1 at least 1.50, spread at most 50 bps, price at least $1, crypto long-only). The desk only trades PASS. A VETO trade is simulated here only as a counterfactual ("what if the gate had let it through").
- **Cluster bootstrap**: trades on the same day or week in correlated coins are not independent, so confidence intervals come from resampling whole calendar weeks, not individual trades.
- **Held-out window**: the later period (2024-01-01 onward) that no choice in this study was allowed to use.
- A null result ("no edge") is a valid, expected and useful answer. Nothing in this document is a trading recommendation.

---

# PART P. PRE-REGISTRATION (frozen)

## P0. Provenance and honest disclosures (written before the run)

1. **Commit timestamp not available.** `claude/ops/strategy_preregistration.md` asks for the pre-registration to be committed before anything runs. The agent that wrote this is not allowed to commit. Substitute evidence: this Part P was written before the first full run, and its SHA-256 and the SHA-256 of `desk_backtest.py` taken at that moment are recorded in Part R. A reader should treat the ladder step as "TESTED, with the commit-timestamp requirement not met".
2. **A design check preceded this registration.** It used only the TRAIN period (entries before 2024-01-01), only the geometry of tickets (stop distance and which gates fire), and no exits and no R values. It found (a) the first stop grid, ATR multiples 2, 3, 4, put 60-97% of signals outside the 3.00% stop band (breakouts happen when volatility is high), so the grid was changed to 1.0, 1.5, 2.0 before any outcome was computed; (b) Coinbase returns flat zero-volume candles for hours with no trades (XRP: 21,729 such hours, because XRP was not trading on Coinbase from early 2021 until mid 2023; BTC 13; others 15-727). Those hours are not real prices, so they are dropped and treated as data gaps.
3. **The held-out window is not new to the desk.** Earlier desk studies (breakout and mean-reversion backtests of 2026-12-10, the agent league of 2026-12-11) already looked at the same ten coins through 2024-2026 for related rule families and found no stable edge after costs. This study chose its rules without seeing any of its own outcomes, but not without knowledge of those earlier nulls. Treat the held-out window as "untouched by this study's choices", not as virgin data.
4. **Machinery checks done on synthetic data only, before the run:** a random-walk universe produced no surviving variant; a universe with built-in return autocorrelation (phi 0.3 and 0.5) produced surviving variants and a CANDIDATE-level verdict. This shows the detector can find a real edge of that size. Both are in the unit tests.
5. **Survivorship and venue caveats** are listed in P9.

## P1. Hypothesis (template field: Hypothesis)

Long-only spot crypto, entered at the next hourly open after a price-momentum or breakout signal while Bitcoin is in an uptrend, with a volatility-scaled stop and the smallest take-profit the desk gate accepts and a 24-hour time stop, earns a positive mean net R per trade after the desk's own cost model, among the tickets the real gate PASSES. The reason it might persist: crypto momentum is documented at some horizons and the gate removes the setups where fixed costs dominate. **Null hypothesis: mean net R of gate-PASS trades is 0 or negative.** Earlier work (216 crypto trials, 2026-12-10 and 2026-12-11) gives the prior that this null is likely true.

## P2. Universe and data (template field: Universe)

- Coins (10, USD spot pairs on Coinbase Exchange): BTC, ETH, SOL, XRP, DOGE, ADA, AVAX, LINK, LTC, DOT. Long only. 24/7.
- Data: Coinbase public candles, `https://api.exchange.coinbase.com/products/<SYM>-USD/candles?granularity=3600`, 300-candle windows, from 2021-01-01 00:00 UTC to the last fully closed hour at fetch time. Columns used: open, high, low, close, volume. Candles are the only data (no order book).
- Bars with zero volume are dropped (they are carried-forward prices with no trades). Dropped hours become gaps. Any lookback window that contains a gap blocks a signal. A trade that spans a gap is evaluated on the first real bar after the gap (open beyond stop exits at that open; time stop is by clock time).
- Exact coverage per coin is reported in Part R1.

## P3. Rules (template fields: Signal rule, Entry/stop/TP). All mechanical, all from closed bars.

**Signal at the close of bar i** (hourly bars):
- `DON N`: close[i] > max(high[i-N .. i-1]), N in {24, 72} hours.
- `MOM N`: z = ln(close[i] / close[i-N]) / (rms of hourly log returns over bars i-335..i, times sqrt(N)); signal when z >= 2.0; N in {24, 72}.
- **BTC trend filter (on/off)**: when ON, the signal is taken only if BTC's close at bar i is above the simple average of BTC's last 480 hourly closes (20 days). For BTC itself the same test applies. Missing BTC history means no signal.

**Ticket, re-priced at the next bar's open** (entry bar j = i+1; if bar j is not exactly one hour after bar i, or ATR is missing or zero, there is no trade):
- entry = open[j]
- ATR24 = mean true range of bars i-23..i (true range uses the previous close). Stop = entry - m x ATR24, with m in {1.0, 1.5, 2.0}.
- c = entry x (spread_bps + 10) / 10,000 per unit: the desk round-trip cost (spread plus 5 bps slippage each side).
- TP1 = entry + (1.5 + 0.000001) x (risk_per_unit + c) + c, which is the smallest take-profit that clears the desk's net post-cost R:R gate of 1.50 ("TP1 chosen by the gate geometry").

**Gate**: `trade_engine.size_check(bot="A.P.O.L.L.O", symbol="<COIN>-USD", side="long", entry, stop, tp1, spread_bps, asset_class="crypto", strategy_tag="AP-CRYPTO", book_rows=[], leaderboard=<Tier 1 row>)`, called unmodified. PASS means `decision == "PASS"`. The returned reasons are tagged (labeling only): `stop_lt_band`, `stop_gt_band`, `cost_drag`, `net_rr`, `min_price`, `spread_cap`. Only per-ticket gates act, because the book is empty: desk-level concurrency, open-risk headroom, correlated-cluster and drawdown tripwires are NOT modeled, so PASS trade counts here are an upper bound on what the desk could take. Verified on the hand tickets: entry 100000, stop 98500, TP1 103500, spread 8 bps gives PASS with net R:R 1.976; stop 97000 gives VETO with net R:R 1.044. Note: the real gate applies a minimum price of $1.00 to crypto, so XRP (until it traded above $1), DOGE and most ADA tickets are VETO for that reason alone.

**Exits** (desk conventions), walked bar by bar starting with the entry bar:
1. A bar whose low is at or below the stop exits at the stop price (stop is checked FIRST when one bar touches both stop and TP1).
2. A bar that OPENS at or below the stop exits at that open (gap through the stop; loss can exceed 1R). A bar that opens at or above TP1 exits at that open.
3. A bar whose high reaches TP1 exits at TP1.
4. Time stop: the first bar at or after entry time + 24 hours exits at its open.
5. A trade still open when the data ends is dropped (unresolved).

**Net R** = (exit price - entry - c) / (risk_per_unit + c). A stop exit at exactly the stop is -1R; a TP1 exit is +1.5R (plus 0.000001). This is per unit and independent of position size.

**One open position per coin.** Signals while a position in that coin is open are skipped; the next entry bar must be strictly after the previous exit bar. This is run as four separate populations, each with its own non-overlapping chain per coin:
- `PASS`: only gate-PASS signals open positions. This is what the desk would actually trade. **Primary population.**
- `VETO`: only gate-VETO signals (counterfactual shadow trades).
- `ALL`: every signal, gates ignored (the plain strategy, for comparison).
- `PASSX`: PASS plus signals refused only by the $1 minimum-price gate (sensitivity for that rule).

## P4. Variants (template field: Variants). Exact count N = 24.

4 signal rules (DON24, DON72, MOM24, MOM72) x 2 BTC filter settings (off, on) x 3 stop multiples (ATR24 x 1.0, 1.5, 2.0) = **24 variants**. Variant names look like `DON24|btcON|atr1.5`. No variant is added, removed or changed after seeing results. All 24 enter every correction. (The spread sensitivity of P6 re-runs the same 24, it does not add variants.)

## P5. Walk-forward split (template field: Data window)

- TRAIN / selection: trades with entry time before 2024-01-01 00:00 UTC.
- HELD-OUT / test: trades with entry time at or after 2024-01-01 00:00 UTC, through the last bar fetched.
- The held-out window is used for reporting only. **Selection rule (uses TRAIN only):** the train-selected variant is the one with the highest TRAIN mean net R of PASS trades among variants with at least 100 TRAIN PASS trades. Nothing is re-tuned after looking at the held-out window.
- Trades are assigned by entry time. The chain runs across the boundary (a trade entered in December 2023 belongs to TRAIN even if it exits in January).

## P6. Costs and spread assumption (template field: Costs)

Candles have no spread, so the spread is an ASSUMPTION, constant through time: BTC 8 bps and ETH 8 bps (the worked example in the engine docs), every other coin 15 bps (the A.P.O.L.L.O mandate target "<= 15 bps"). Round-trip cost = spread + 10 bps, through the desk formula above. Sensitivity: every spread multiplied by 0.5, 1.0 (primary) and 2.0; the gate decisions, TP1 and costs are all recomputed at each multiplier. Real spreads widen in volatile periods, exactly when breakouts occur, so 1x is probably optimistic and 2x is the more cautious case.

## P7. Inference and multiple-testing correction

- Unit of independence: **calendar weeks (Monday-Sunday, UTC) of the entry time**. All weeks in the held-out window are clusters, including weeks with no trade. Mean net R per variant = total R / total trades, bootstrapped by resampling weeks with replacement. B = 4000 draws, seed 20261217, the same resampled weeks for every variant and population (needed for the joint correction). 95% CI = 2.5th and 97.5th percentiles. Robustness: the same with calendar days as clusters, reported for the train-selected variant.
- p-value per variant: one-sided percentile-bootstrap p for "mean net R <= 0" (the fraction of bootstrap means at or below 0, with +1 smoothing); a variant with mean <= 0 gets p = 1. This is the counterpart of "CI lower bound > 0".
- **Primary correction: Holm step-down over the N = 24 PASS variants (alpha 0.05)**, as `strategy_preregistration.md` requires Holm or Bonferroni. Bonferroni (min(1, 24 p)) is reported next to it.
- **Robustness correction:** White-style reality check: studentised max-t over the same 24 variants with the shared bootstrap draws; a variant's simultaneous one-sided 95% lower bound is mean - critical value x bootstrap SE. A second joint max-t is run over all 96 series (4 populations x 24) to cover the VETO, ALL and PASSX comparisons.
- Power: reported for the train-selected variant as the cluster SE, the effective number of independent trades (SD/SE)^2, the count of distinct entry days and weeks, and the minimum detectable true mean at 80% power (one test: (1.96 + 0.84) x SE; Bonferroni-adjusted one-sided: (z[1-0.05/24] + 0.84) x SE).
- Reported per variant on the held-out window: trade count, win rate, mean net R with CI, profit factor, maximum drawdown in R (cumulative sum of net R in exit order), split by PASS, VETO, ALL, PASSX, and by veto reason tag.

## P8. Primary metric, kill criteria, acceptance, verdict rule (template field: Acceptance)

**Primary metric:** mean net R per trade of the PASS population on the held-out window, spread 1x, week-cluster bootstrap.

**A variant is a CANDIDATE-level result (ladder step CANDIDATE) only if ALL hold:**
1. its held-out PASS mean net R is > 0 and its Holm-adjusted p (over N = 24) is < 0.05 (equivalently the corrected 95% lower confidence bound is above 0);
2. its held-out PASS mean net R is still > 0 at 2x spread;
3. the concentration flag is clear: no single symbol and no single calendar month supplies more than 50% of the total net R of its held-out PASS trades (ladder rule 7).

**Kill criteria (each ends the hypothesis for this rule family):** (K1) no variant satisfies the three conditions above; (K2) the train-selected variant's held-out mean net R is <= 0.

**Verdict rule, fixed now (the one line the desk reads):**
- `CANDIDATE-LEVEL EVIDENCE` if at least one variant satisfies all three conditions.
- `INCONCLUSIVE` if none does, but the train-selected variant's held-out 95% CI upper bound is at least +0.15R (the data could not exclude an edge of the size the ladder table treats as the smallest worth detecting).
- `NO EDGE DETECTED` otherwise (none survives the correction and an edge of +0.15R or more is excluded for the train-selected variant).

**Ladder mapping** (`claude/ops/strategy_preregistration.md`): this study can reach at most step TESTED (back-test run as registered, result published, null included) or, if and only if the verdict is CANDIDATE-LEVEL, step CANDIDATE. FORWARD, VALIDATED and LIVE-ELIGIBLE need forward paper rows and cannot be earned by a back-test. Even a CANDIDATE result would not allow real money: the desk stays paper-only.

## P9. Known limitations (stated before the run)

- Survivor list: the 10 coins are large pairs that exist today; coins that died or were delisted are absent, which flatters any long-only result.
- Venue: Coinbase candles, not Robinhood execution. The desk quotes and fills at Robinhood; spreads, fills and the traded-coin universe differ.
- Spread is assumed constant (P6). No order-book, queue-position, partial-fill, funding or tax effect is modeled. Slippage is only the desk's flat 5 bps per side inside c.
- Desk-level limits (concurrent caps, open-risk headroom, correlated-cluster caps, tripwires) are not modeled, only per-ticket gates.
- The 2021-2026 sample is one long period with its own regime mix (a large 2021 peak, a long 2022 bear market, a 2023-2024 recovery); a rule that works across regimes would still need forward confirmation.
- XRP has real data only from mid 2023 onward, and SOL, DOGE, ADA, AVAX, DOT from their listing dates; coverage differs by coin.

## P10. Reproduce

```
python3 claude/ops/desk_backtest.py fetch        # candles into /tmp/deskbt/data (about 5 minutes)
python3 claude/ops/desk_backtest.py verify-gate  # the two hand tickets against the real size_check
python3 claude/ops/desk_backtest.py run          # full run; writes /tmp/deskbt/report.md and results_1x.json
python3 claude/ops/test_desk_backtest.py -v      # unit tests, no network
```

# END OF PART P (frozen)


---

# PART R. RESULTS (appended after the run; Part P above is unchanged)

Run: `python3 claude/ops/desk_backtest.py run`, sandbox clock 2026-12-19 UTC, last candle 2026-12-18 03:00 UTC. In the tables below a variant is written `DON24/btcON/atr1.5` (slashes instead of the pipes used in Part P, because a pipe breaks a Markdown table); it is the same variant. "SEL" marks the train-selected variant.

## R0. Verdict in plain words

**Pre-registered verdict label: INCONCLUSIVE. Plain reading: NO EDGE WAS DEMONSTRATED, and the registered kill criterion K1 fired.** Ladder step reached: **TESTED** (a back-test run exactly as registered, null result published). It did **not** reach CANDIDATE. Nothing here supports raising size, promoting the rule family, or any real-money use.

- FACT: N = 24 variants. Held-out window 2024-01-01 to 2026-12-18 (1083 days, 155 calendar-week clusters). Spread 1x.
- FACT: **0 of 24** variants have a 95% CI lower bound above zero even BEFORE the multiple-testing correction. After Holm over N = 24 the smallest adjusted p is 1.000; the studentised max-t best t is +1.00 against a critical value of 2.42. The same holds for the VETO, ALL and PASSX populations and for the joint 96-series family (critical value 2.64, best adjusted p 0.588).
- FACT: 8 of 24 variants have a positive held-out PASS mean and 16 are negative; 7 have a CI entirely below zero (all seven are Donchian breakouts: DON24/off/atr1, DON24/off/atr1.5, DON24/off/atr2, DON24/ON/atr1, DON24/ON/atr1.5, DON72/off/atr1, DON72/ON/atr1).
- FACT: **every one of the 24 variants lost money on the TRAIN window** (train PASS mean net R from -0.182 to -0.033; none positive). The train-selection rule therefore picked the least-bad loser, `MOM72/btcON/atr2` (train -0.033R, 260 PASS trades).
- FACT: that train-selected variant's held-out PASS result is **+0.109R per trade, 95% CI [-0.166, +0.319]** (week clusters; day clusters [-0.075, +0.283]), 374 trades, win rate 47.1%, profit factor 1.24, max drawdown 23.1R. The CI includes zero and includes +0.15R, which is why the registered label is INCONCLUSIVE rather than NO EDGE: the sample cannot rule out a modest edge for that one variant. It cannot demonstrate one either.
- FACT: that result is concentrated. One calendar month (2026-08, 39 trades, +33.4R) supplies 81.9% of the variant's total +40.8R, so the registered concentration flag (ladder rule 7, threshold 50%) is raised. Three months (2026-08, 2025-05, 2024-11) supply +79.4R; the other 26 months sum to about -38.6R. Excluding 2026-08 the mean is +0.022R over 335 trades.
- FACT: at 2x spread the selected variant is +0.043R, CI [-0.236, +0.259] (296 trades).
- INFERENCE: with 61 distinct entry weeks and 79 effective independent trades, this test can only detect a true mean of about +0.35R (80% power, one test) or +0.46R (after the Bonferroni adjustment). It has essentially no power to confirm a +0.15R edge; confirming one at this variance would need roughly 430 independent trades, about 2,000 raw trades at this clustering, about 16 years at this variant's trade rate.

What the desk should and should not take from this: **do not promote the rule family; keep it at TESTED; do not treat the positive point estimates of the MOM variants as evidence.** The honest reading is that simple momentum/breakout rules run through the desk's gates and cost model show no demonstrable net edge on these ten coins in 2024-2026, and the tight-stop Donchian variants reliably lose. A null result was the registered expectation (P1) and is the result. Nothing was searched for after the fact: the verdict above is the output of the rules in P8.

#### R1. Data coverage (Coinbase public hourly candles, fetched 2026-12-19)

| coin | traded bars used | first bar (UTC) | last bar (UTC) | hours in span | zero-volume hours dropped | gaps after drop (count, longest hours) |
|---|---|---|---|---|---|---|
| BTC | 52239 | 2021-01-01 00:00 | 2026-12-18 03:00 | 52252 | 13 | 3, 5 |
| ETH | 52239 | 2021-01-01 00:00 | 2026-12-18 03:00 | 52252 | 13 | 3, 5 |
| SOL | 48215 | 2021-06-01 00:00 | 2026-12-18 03:00 | 48628 | 413 | 5, 311 |
| XRP | 30523 | 2021-01-01 00:00 | 2026-12-18 03:00 | 52252 | 21729 | 5, 21413 |
| DOGE | 48551 | 2021-05-31 00:00 | 2026-12-18 03:00 | 48652 | 101 | 5, 63 |
| ADA | 50399 | 2021-03-01 00:00 | 2026-12-18 03:00 | 50836 | 437 | 5, 335 |
| AVAX | 45693 | 2021-09-01 00:00 | 2026-12-18 03:00 | 46420 | 727 | 5, 623 |
| LINK | 52237 | 2021-01-01 00:00 | 2026-12-18 03:00 | 52252 | 15 | 3, 5 |
| LTC | 52237 | 2021-01-01 00:00 | 2026-12-18 03:00 | 52252 | 15 | 3, 5 |
| DOT | 48239 | 2021-06-01 00:00 | 2026-12-18 03:00 | 48628 | 389 | 5, 311 |

Assumed spread (bps, constant): BTC 8, ETH 8, SOL 15, XRP 15, DOGE 15, ADA 15, AVAX 15, LINK 15, LTC 15, DOT 15. Sensitivity multipliers: 0.5x, 1x, 2x.

Held-out window: 2024-01-01 to 2026-12-18 = 1083 calendar days, 155 calendar weeks (cluster units).

#### R2. Gate mix per variant, trade counts (non-overlapping per coin per population), spread 1x

| variant | train ALL | train PASS | test ALL | test PASS | test VETO | test PASSX |
|---|---|---|---|---|---|---|
| DON24/btcoff/atr1 | 6144 | 2774 | 7377 | 1832 | 5626 | 2421 |
| DON24/btcoff/atr1.5 | 5134 | 2918 | 6121 | 3212 | 3077 | 4192 |
| DON24/btcoff/atr2 | 4505 | 2267 | 5365 | 3109 | 2416 | 4036 |
| DON24/btcON/atr1 | 3951 | 1675 | 4677 | 1133 | 3593 | 1530 |
| DON24/btcON/atr1.5 | 3309 | 1979 | 3875 | 1993 | 1971 | 2604 |
| DON24/btcON/atr2 | 2889 | 1581 | 3397 | 1976 | 1511 | 2535 |
| DON72/btcoff/atr1 | 3359 | 1678 | 3971 | 1046 | 2968 | 1399 |
| DON72/btcoff/atr1.5 | 2817 | 1715 | 3304 | 1804 | 1566 | 2370 |
| DON72/btcoff/atr2 | 2483 | 1271 | 2874 | 1743 | 1214 | 2228 |
| DON72/btcON/atr1 | 2553 | 1223 | 2965 | 799 | 2195 | 1084 |
| DON72/btcON/atr1.5 | 2141 | 1348 | 2470 | 1351 | 1167 | 1759 |
| DON72/btcON/atr2 | 1881 | 1014 | 2147 | 1300 | 900 | 1639 |
| MOM24/btcoff/atr1 | 1960 | 1049 | 2335 | 1029 | 1378 | 1431 |
| MOM24/btcoff/atr1.5 | 1373 | 748 | 1613 | 899 | 771 | 1224 |
| MOM24/btcoff/atr2 | 1094 | 445 | 1293 | 615 | 738 | 811 |
| MOM24/btcON/atr1 | 1626 | 872 | 1954 | 838 | 1175 | 1166 |
| MOM24/btcON/atr1.5 | 1117 | 647 | 1331 | 742 | 631 | 1015 |
| MOM24/btcON/atr2 | 881 | 389 | 1044 | 520 | 575 | 682 |
| MOM72/btcoff/atr1 | 1338 | 741 | 1713 | 799 | 997 | 1122 |
| MOM72/btcoff/atr1.5 | 870 | 461 | 1121 | 614 | 556 | 815 |
| MOM72/btcoff/atr2 | 675 | 279 | 853 | 388 | 509 | 493 |
| MOM72/btcON/atr1 | 1236 | 677 | 1621 | 754 | 945 | 1053 |
| MOM72/btcON/atr1.5 | 800 | 428 | 1061 | 589 | 522 | 771 |
| MOM72/btcON/atr2 | 616 | 260 | 801 | 374 | 471 | 465 |

Veto reasons, held-out window, VETO-chain trades pooled over all 24 variants (labels are not exclusive; the same trade can carry several; variants overlap heavily so these are descriptive, not independent samples):

| veto reason tag | trades | mean net R | win rate |
|---|---|---|---|
| cost_drag | 21160 | -0.175 | 33.4% |
| min_price | 16006 | -0.085 | 37.3% |
| stop_gt_band | 7173 | -0.090 | 38.6% |
| stop_lt_band | 1428 | -0.253 | 30.5% |

#### R3. PRIMARY TABLE: held-out PASS trades, spread 1x (N = 24 variants)

Net R per trade after the desk cost model. CI = 95% two-sided percentile CI from the calendar-week cluster bootstrap (B=4000, seed 20261217, 155 week clusters). p = one-sided cluster-bootstrap p for mean <= 0; Holm = Holm-adjusted over N=24; Bonf = min(1, N*p); maxT-LB = simultaneous one-sided 95% lower bound (studentised max-t over the 24 variants, critical value 2.42).

| variant | train n | train mean R | test n | win | mean net R | CI95 (week) | PF | max DD (R) | p | Holm | Bonf | maxT-LB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DON24/btcoff/atr1 | 2774 | -0.141 | 1832 | 31.8% | -0.212 | [-0.286, -0.137] | 0.69 | -402.5 | 1.0000 | 1.000 | 1.000 | -0.305 |
| DON24/btcoff/atr1.5 | 2918 | -0.093 | 3212 | 37.8% | -0.095 | [-0.160, -0.033] | 0.84 | -317.5 | 1.0000 | 1.000 | 1.000 | -0.174 |
| DON24/btcoff/atr2 | 2267 | -0.095 | 3109 | 39.5% | -0.081 | [-0.151, -0.014] | 0.85 | -260.6 | 1.0000 | 1.000 | 1.000 | -0.165 |
| DON24/btcON/atr1 | 1675 | -0.111 | 1133 | 32.4% | -0.193 | [-0.291, -0.103] | 0.71 | -227.1 | 1.0000 | 1.000 | 1.000 | -0.309 |
| DON24/btcON/atr1.5 | 1979 | -0.068 | 1993 | 38.4% | -0.078 | [-0.155, -0.005] | 0.87 | -173.5 | 1.0000 | 1.000 | 1.000 | -0.171 |
| DON24/btcON/atr2 | 1581 | -0.052 | 1976 | 40.0% | -0.058 | [-0.144, +0.026] | 0.90 | -145.7 | 1.0000 | 1.000 | 1.000 | -0.163 |
| DON72/btcoff/atr1 | 1678 | -0.176 | 1046 | 32.6% | -0.189 | [-0.284, -0.096] | 0.72 | -201.6 | 1.0000 | 1.000 | 1.000 | -0.307 |
| DON72/btcoff/atr1.5 | 1715 | -0.077 | 1804 | 38.6% | -0.065 | [-0.146, +0.012] | 0.89 | -120.8 | 1.0000 | 1.000 | 1.000 | -0.164 |
| DON72/btcoff/atr2 | 1271 | -0.082 | 1743 | 39.8% | -0.069 | [-0.158, +0.015] | 0.88 | -129.2 | 1.0000 | 1.000 | 1.000 | -0.175 |
| DON72/btcON/atr1 | 1223 | -0.136 | 799 | 32.4% | -0.192 | [-0.306, -0.085] | 0.71 | -157.6 | 1.0000 | 1.000 | 1.000 | -0.329 |
| DON72/btcON/atr1.5 | 1348 | -0.058 | 1351 | 38.9% | -0.064 | [-0.155, +0.029] | 0.89 | -93.6 | 1.0000 | 1.000 | 1.000 | -0.178 |
| DON72/btcON/atr2 | 1014 | -0.043 | 1300 | 40.4% | -0.057 | [-0.164, +0.044] | 0.90 | -96.4 | 1.0000 | 1.000 | 1.000 | -0.185 |
| MOM24/btcoff/atr1 | 1049 | -0.158 | 1029 | 36.2% | -0.102 | [-0.232, +0.015] | 0.84 | -123.9 | 1.0000 | 1.000 | 1.000 | -0.256 |
| MOM24/btcoff/atr1.5 | 748 | -0.121 | 899 | 42.5% | +0.005 | [-0.130, +0.121] | 1.01 | -47.4 | 0.4989 | 1.000 | 1.000 | -0.150 |
| MOM24/btcoff/atr2 | 445 | -0.067 | 615 | 46.0% | +0.075 | [-0.092, +0.223] | 1.15 | -43.2 | 0.1872 | 1.000 | 1.000 | -0.118 |
| MOM24/btcON/atr1 | 872 | -0.140 | 838 | 36.9% | -0.088 | [-0.246, +0.047] | 0.86 | -91.8 | 1.0000 | 1.000 | 1.000 | -0.267 |
| MOM24/btcON/atr1.5 | 647 | -0.136 | 742 | 42.7% | +0.010 | [-0.151, +0.142] | 1.02 | -44.6 | 0.4589 | 1.000 | 1.000 | -0.172 |
| MOM24/btcON/atr2 | 389 | -0.078 | 520 | 46.7% | +0.092 | [-0.100, +0.257] | 1.19 | -36.2 | 0.1712 | 1.000 | 1.000 | -0.132 |
| MOM72/btcoff/atr1 | 741 | -0.173 | 799 | 36.8% | -0.090 | [-0.255, +0.039] | 0.86 | -85.1 | 1.0000 | 1.000 | 1.000 | -0.271 |
| MOM72/btcoff/atr1.5 | 461 | -0.182 | 614 | 41.7% | +0.001 | [-0.199, +0.147] | 1.00 | -52.5 | 0.5299 | 1.000 | 1.000 | -0.215 |
| MOM72/btcoff/atr2 | 279 | -0.061 | 388 | 46.4% | +0.087 | [-0.186, +0.298] | 1.19 | -28.9 | 0.2712 | 1.000 | 1.000 | -0.212 |
| MOM72/btcON/atr1 | 677 | -0.152 | 754 | 37.1% | -0.082 | [-0.256, +0.052] | 0.87 | -75.1 | 1.0000 | 1.000 | 1.000 | -0.271 |
| MOM72/btcON/atr1.5 | 428 | -0.170 | 589 | 42.3% | +0.020 | [-0.183, +0.170] | 1.04 | -44.2 | 0.4479 | 1.000 | 1.000 | -0.198 |
| MOM72/btcON/atr2 (SEL) | 260 | -0.033 | 374 | 47.1% | +0.109 | [-0.166, +0.319] | 1.24 | -23.1 | 0.2229 | 1.000 | 1.000 | -0.194 |

#### R4. Held-out comparison populations, spread 1x (mean net R [CI95 week], n)

VETO = signals the real gate refused, simulated anyway (counterfactual, not tradeable). ALL = same signals with gates ignored. PASSX = PASS plus signals refused ONLY by the $1 minimum-price gate.

| variant | PASS | VETO | ALL (ungated) | PASSX |
|---|---|---|---|---|
| DON24/btcoff/atr1 | -0.212 [-0.286, -0.137] n=1832 | -0.189 [-0.238, -0.141] n=5626 | -0.196 [-0.244, -0.148] n=7377 | -0.197 [-0.266, -0.128] n=2421 |
| DON24/btcoff/atr1.5 | -0.095 [-0.160, -0.033] n=3212 | -0.164 [-0.227, -0.100] n=3077 | -0.123 [-0.178, -0.067] n=6121 | -0.092 [-0.155, -0.029] n=4192 |
| DON24/btcoff/atr2 | -0.081 [-0.151, -0.014] n=3109 | -0.124 [-0.194, -0.053] n=2416 | -0.100 [-0.162, -0.040] n=5365 | -0.082 [-0.153, -0.014] n=4036 |
| DON24/btcON/atr1 | -0.193 [-0.291, -0.103] n=1133 | -0.188 [-0.244, -0.131] n=3593 | -0.188 [-0.242, -0.132] n=4677 | -0.177 [-0.264, -0.097] n=1530 |
| DON24/btcON/atr1.5 | -0.078 [-0.155, -0.005] n=1993 | -0.153 [-0.239, -0.067] n=1971 | -0.111 [-0.182, -0.042] n=3875 | -0.083 [-0.164, -0.006] n=2604 |
| DON24/btcON/atr2 | -0.058 [-0.144, +0.026] n=1976 | -0.093 [-0.189, +0.003] n=1511 | -0.076 [-0.156, +0.005] n=3397 | -0.060 [-0.148, +0.026] n=2535 |
| DON72/btcoff/atr1 | -0.189 [-0.284, -0.096] n=1046 | -0.181 [-0.246, -0.118] n=2968 | -0.182 [-0.244, -0.121] n=3971 | -0.165 [-0.259, -0.076] n=1399 |
| DON72/btcoff/atr1.5 | -0.065 [-0.146, +0.012] n=1804 | -0.138 [-0.234, -0.042] n=1566 | -0.093 [-0.173, -0.018] n=3304 | -0.064 [-0.149, +0.019] n=2370 |
| DON72/btcoff/atr2 | -0.069 [-0.158, +0.015] n=1743 | -0.077 [-0.189, +0.028] n=1214 | -0.073 [-0.161, +0.011] n=2874 | -0.063 [-0.158, +0.029] n=2228 |
| DON72/btcON/atr1 | -0.192 [-0.306, -0.085] n=799 | -0.187 [-0.265, -0.111] n=2195 | -0.187 [-0.263, -0.113] n=2965 | -0.169 [-0.283, -0.066] n=1084 |
| DON72/btcON/atr1.5 | -0.064 [-0.155, +0.029] n=1351 | -0.151 [-0.269, -0.034] n=1167 | -0.099 [-0.192, -0.008] n=2470 | -0.065 [-0.163, +0.032] n=1759 |
| DON72/btcON/atr2 | -0.057 [-0.164, +0.044] n=1300 | -0.059 [-0.193, +0.067] n=900 | -0.059 [-0.165, +0.041] n=2147 | -0.052 [-0.166, +0.057] n=1639 |
| MOM24/btcoff/atr1 | -0.102 [-0.232, +0.015] n=1029 | -0.102 [-0.228, +0.013] n=1378 | -0.099 [-0.209, +0.001] n=2335 | -0.093 [-0.223, +0.029] n=1431 |
| MOM24/btcoff/atr1.5 | +0.005 [-0.130, +0.121] n=899 | -0.015 [-0.170, +0.131] n=771 | +0.000 [-0.131, +0.119] n=1613 | +0.026 [-0.121, +0.151] n=1224 |
| MOM24/btcoff/atr2 | +0.075 [-0.092, +0.223] n=615 | -0.011 [-0.143, +0.110] n=738 | +0.020 [-0.112, +0.144] n=1293 | +0.095 [-0.075, +0.246] n=811 |
| MOM24/btcON/atr1 | -0.088 [-0.246, +0.047] n=838 | -0.092 [-0.232, +0.033] n=1175 | -0.088 [-0.217, +0.025] n=1954 | -0.077 [-0.235, +0.062] n=1166 |
| MOM24/btcON/atr1.5 | +0.010 [-0.151, +0.142] n=742 | +0.028 [-0.146, +0.178] n=631 | +0.024 [-0.126, +0.154] n=1331 | +0.030 [-0.145, +0.173] n=1015 |
| MOM24/btcON/atr2 | +0.092 [-0.100, +0.257] n=520 | +0.033 [-0.118, +0.164] n=575 | +0.052 [-0.106, +0.188] n=1044 | +0.110 [-0.085, +0.279] n=682 |
| MOM72/btcoff/atr1 | -0.090 [-0.255, +0.039] n=799 | -0.069 [-0.215, +0.049] n=997 | -0.086 [-0.213, +0.010] n=1713 | -0.045 [-0.201, +0.078] n=1122 |
| MOM72/btcoff/atr1.5 | +0.001 [-0.199, +0.147] n=614 | -0.001 [-0.154, +0.123] n=556 | -0.003 [-0.170, +0.128] n=1121 | +0.031 [-0.175, +0.183] n=815 |
| MOM72/btcoff/atr2 | +0.087 [-0.186, +0.298] n=388 | +0.053 [-0.101, +0.174] n=509 | +0.035 [-0.155, +0.179] n=853 | +0.115 [-0.154, +0.323] n=493 |
| MOM72/btcON/atr1 | -0.082 [-0.256, +0.052] n=754 | -0.068 [-0.222, +0.054] n=945 | -0.080 [-0.212, +0.016] n=1621 | -0.044 [-0.211, +0.086] n=1053 |
| MOM72/btcON/atr1.5 | +0.020 [-0.183, +0.170] n=589 | +0.011 [-0.144, +0.139] n=522 | +0.013 [-0.159, +0.143] n=1061 | +0.041 [-0.171, +0.198] n=771 |
| MOM72/btcON/atr2 | +0.109 [-0.166, +0.319] n=374 | +0.059 [-0.103, +0.183] n=471 | +0.046 [-0.149, +0.195] n=801 | +0.113 [-0.170, +0.325] n=465 |

#### R5. Multiple-testing summary (held-out, spread 1x)

- PASS family (N=24): variants with a positive held-out mean: 8. Best t-statistic: MOM24/btcON/atr2 (t=+1.00). Max-t adjusted p for the best: 0.538. Smallest Holm-adjusted p: 1.000. Smallest Bonferroni-adjusted p: 1.000.
- All-populations family (PASS, VETO, ALL, PASSX x 24 = 96 series): critical value 2.64, best series MOM24/btcON/atr2/PASSX, adjusted p 0.588, any simultaneous LB > 0: False.
- VETO family: variants with positive held-out mean 5 / 24; smallest Holm-adjusted p 1.000.
- ALL family: variants with positive held-out mean 7 / 24; smallest Holm-adjusted p 1.000.
- PASSX family: variants with positive held-out mean 8 / 24; smallest Holm-adjusted p 1.000.

#### R6. Spread sensitivity (held-out PASS; variant fixed by the 1x train rule)

| spread multiplier | selected: n | mean net R | CI95 (week) | win | variants with positive PASS mean | smallest Holm p (PASS family) |
|---|---|---|---|---|---|---|
| 0.5x | 393 | +0.118 | [-0.143, +0.320] | 47.6% | 8 / 24 | 1.000 |
| 1x | 374 | +0.109 | [-0.166, +0.319] | 47.1% | 8 / 24 | 1.000 |
| 2x | 296 | +0.043 | [-0.236, +0.259] | 43.2% | 5 / 24 | 1.000 |

#### R7. Train-selected variant in detail: MOM72/btcON/atr2

- Held-out PASS trades: 374; mean net R +0.109; CI95 (week clusters) [-0.166, +0.319]; CI95 (day clusters, robustness) [-0.075, +0.283]; win rate 47.1%; profit factor 1.24; max drawdown -23.1 R; trade SD 1.11 R.
- Independent units: 136 distinct entry days and 61 distinct entry weeks carry at least one trade (of 1083 days / 155 weeks in the window).
- Cluster SE of the mean: 0.125 R. Effective independent trades (SD/SE)^2: 79 vs 374 raw trades. Minimum detectable true mean at 80% power: 0.350 R (one test, 5% two-sided) and 0.464 R (Bonferroni one-sided 5%/24).
- Exit mix: STOP 42.8%, TIME 23.0%, TP1 34.2%.
- Median stop distance 2.20% of price; mean round-trip cost 0.097 R per trade (cost is already inside every net R above).
- Concentration (ladder rule 7): largest symbol share of total net R 29.8% (AVAX), largest month share 81.9% (2026-08); flag True (total net R +40.8).
- By coin (n, sum R): AVAX 48/+12.1, BTC 73/+4.0, DOT 25/+1.6, ETH 74/+5.9, LINK 45/+8.8, LTC 38/+1.7, SOL 39/-1.5, XRP 32/+8.1.

Best held-out PASS mean by point estimate (reported for transparency, NOT a selection): MOM72/btcON/atr2 mean +0.109 CI95 [-0.166, +0.319] n=374, Holm-adjusted p 1.000, max-t LB -0.194; concentration flag True.

#### R8. Pre-registered verdict rules, evaluated

- Variants whose held-out PASS mean net R is > 0 with Holm-adjusted p < 0.05 over N=24: 0
- Train-selected variant: MOM72/btcON/atr2 ; held-out 95% cluster CI [-0.166, +0.319] ; upper bound +0.319 vs +0.15R threshold

**VERDICT: INCONCLUSIVE (no variant survives the correction, but the train-selected variant's held-out CI cannot exclude +0.15R)**


#### R9. Extra descriptive facts (not pre-registered tests; no inference is drawn from them)

From `/tmp/deskbt/extra_facts.py` on the same 1x run (held-out window unless stated):

- Pooled trade means over all 24 variants (variants overlap heavily, so these are descriptive only): PASS -0.078R (29,459 trades), VETO -0.127R (37,472), ALL ungated -0.107R (65,283), PASSX -0.069R (38,845). PASS is 45.1% of all ungated trades.
- Paired by variant, PASS beat VETO in 17 of 24 variants (average +0.023R) and beat ALL in 16 of 24 (average +0.014R). The gate removes some of the worst trades (cost-drag VETOs average -0.175R, stop-too-tight VETOs -0.253R) but the effect is small next to the noise, and PASS itself is negative on average.
- By signal family, average held-out PASS mean over its 12 variants: DON -0.113R, MOM +0.003R. By stop multiple: ATR x1.0 -0.143R, x1.5 -0.033R, x2.0 +0.012R. INFERENCE: tight stops lose because the round-trip cost is a large share of 1R and stops get hit by noise; wider stops (within the 3.00% band) are about break-even. BTC filter off -0.061R, on -0.048R.
- Pooled PASS held-out mean by coin (n, mean R): ADA 172 / -0.355, AVAX 4,347 / -0.043, BTC 3,351 / -0.124, DOT 3,348 / -0.060, ETH 4,892 / -0.036, LINK 4,100 / -0.054, LTC 3,109 / -0.193, SOL 3,875 / -0.118, XRP 2,265 / +0.004. No coin is clearly positive.
- Selected variant by entry year: 2024 n=136 +0.079R; 2025 n=128 +0.136R; 2026 n=110 +0.115R (all small, all inside noise). 11 of the 29 months with trades are net positive.
- Gate finding to review (does not change any gate here): `trade_engine.size_check` applies its `$1.00 minimum price` rule to crypto as well as equities. In the held-out window 16,006 pooled VETO trades carry the `min_price` tag, and XRP (until it trades above $1), DOGE and most ADA tickets are vetoed for that reason alone. That keeps most sub-$1 coins out of the A.P.O.L.L.O universe even though `new_bot_mandates.md` says "every Robinhood-listed spot crypto pair". Whether that is intended is a desk decision; the PASSX population shows including them would not have changed this result (best PASSX t-statistic still not significant).

#### R10. Reading of the result (INFERENCE, labelled as such)

- INFERENCE: this agrees with the earlier desk studies (216 trials, 2026-12-10 and 2026-12-11): simple price momentum and breakout rules on liquid crypto hourly bars do not clear costs in a demonstrable way. Adding the desk's real gates, the desk's real exits and a BTC regime filter did not change that.
- INFERENCE: the data do not exclude a small positive edge for the wide-stop momentum variants (point estimates +0.05R to +0.11R with CIs about 0.5R wide), but they also do not show one, and the one variant with the best number earns most of it in a single month. That is the pattern of a fat-tailed, regime-dependent payoff, not of a stable edge.
- INFERENCE: the cheapest useful use of the MOM wide-stop variants is as a FORWARD paper experiment, because only forward rows can add independent bets, not as a reason to change size. Under `strategy_preregistration.md` a rule needs CANDIDATE first; this one is not there, so the ladder does not allow FORWARD status yet.
- The `INCONCLUSIVE` label is a statement about statistical power for one variant. It is NOT a partial pass. A reader who needs a binary: **no edge established; stay paper-only; no promotion.**

#### R11. Ladder step and what was and was not done

- Ladder step reached: **TESTED** (steps 1-2 of `strategy_preregistration.md` done as registered: real gates, no look-ahead, N counted (24), walk-forward split, week-cluster bootstrap, Holm and max-t correction, 0.5x/1x/2x spread stress, concentration check, null published). **Not CANDIDATE**: no variant has a corrected CI lower bound above zero, and the best variant fails the concentration rule.
- Caveat on Step 1: the pre-registration was not git-committed before the run (the agent may not commit); see P0.1 and R12.
- Not done (deliberately): no variant was added, dropped or re-tuned after seeing results; no order, quote, account or credential tool was used; the repo gate and engine files were not modified.

#### R12. Integrity record

- SHA-256 of this document at the end of Part P (before any result existed, 129 lines through the line "# END OF PART P (frozen)"): `e59b7887181c8e1a92adba0d4ffe6dc2953e773a43ec3aeb2dc5874796f3bbdd`. Verify with `head -n 129 claude/desk-backtest-2026-12-17.md | sha256sum` (if a pointer line is later added at the top, hash the 129 lines starting at "# Desk-gate backtest").
- SHA-256 of `claude/ops/desk_backtest.py` at pre-registration: `40087ef4419ba397b8e38c6995d072bb0f3a616fa2ac7e64bad2b5c33a291079`; after the run: identical (the code that produced these numbers is the code that existed when Part P was frozen). `claude/ops/test_desk_backtest.py`: `5c5e57514ba687048f4576084f8e06f2a63086cf2533042a5b40c2ac5bb76649`.
- Gate harness check (real `size_check`): entry 100000, stop 98500, TP1 103500, spread 8 bps -> PASS, net R:R 1.976; stop 97000 -> VETO, net R:R 1.044. The unit tests also compare the harness with a direct `size_check` call on 300 random tickets (identical decisions and reasons).
- Unit tests: 36 tests, all pass (entry at next open, stop-first on a double touch, gap through the stop, gap above TP1, 24h time stop, data-gap time stop, no overlapping trades per coin, VETO shadow trades do not block PASS trades, no look-ahead (changing future bars leaves earlier signals, ATR and regime unchanged), reproducible cluster bootstrap with a fixed seed, Holm and max-t helpers, concentration flag, zero-volume handling, plus end-to-end synthetic controls: a built-in autocorrelation edge is found, a random walk yields no survivor).
- Data and outputs not in the repo: `/tmp/deskbt/data/*.csv`, `/tmp/deskbt/report.md`, `/tmp/deskbt/results_1x.json`.
- Erratum to P0.2 (Part P is not edited in place): P0.2 says the first stop grid (ATR x2, x3, x4) put "60-97%" of signals outside the 3.00% band. That wording was loose. The train-only design check printed gate PASS rates by coin and multiple from 0% to 80% (BTC x2 80.3%, ETH x2 73.9%, SOL x2 28.6%), with a median of about 10% over the x3 and x4 cells, and `stop_gt_band` as the dominant veto reason at x3 and x4. The reason for moving to ATR x1.0, 1.5, 2.0 stands (most higher-multiple tickets would have been vetoed before any exit was simulated); no outcome was viewed to make that decision.
- Other data note: the XRP series has only 30,523 traded hourly bars (of 52,252 hours since 2021-01-01) because Coinbase carried flat zero-volume candles during its 2021-2023 trading suspension; those were dropped. Several coins also have a few multi-hour gaps (longest 623 hours, AVAX); signals whose lookback crosses a gap are blocked.
