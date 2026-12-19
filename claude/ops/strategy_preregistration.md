# Strategy pre-registration and promotion gate (paper-only phase)

**Status:** adopted 2026-12-17 on the owner's instruction: the desk stays paper-only until strategies have back-tested, forward-confirmed evidence.
**Precedence:** `risk_policy.md` > this file > `manager_loop.md`. This file never loosens a risk rule.

## Why this exists

A backtest that was tuned on its own data always looks good. The only results worth trusting are the ones where the rules were fixed
**before** the evaluation data was looked at, every variant tried was counted, and the answer survived data the rules never saw.
"Perfect back-tested trades" is not a thing that exists; what can exist is a strategy whose net edge, after costs, has a confidence
interval that sits above zero on untouched data. That is the bar below.

## Step 1: pre-register (commit this file BEFORE running anything)

Copy the template into `claude/strategies/<NAME>.md` and commit it. The commit timestamp is the pre-registration.

```
# <NAME>  (status: PROPOSED)
Hypothesis:        one sentence: what mispricing or behaviour, and why it should persist
Universe:          exact instruments, venue, session
Signal rule:       exact, mechanical, reproducible from bars alone (no discretion)
Entry / stop / TP: exact rules; stop distance must satisfy the desk gate (0.50%-3.00%)
Costs:             desk model: spread_bps + 10 bps round trip; also run at 2x spread
Data window:       train/selection period, and the later period held out untouched (state both before running)
Variants:          every parameter combination you will try, listed now (the count N is used for the correction below)
Acceptance:        the numbers that mean PASS, fixed now
```

## Step 2: back-test rules (all required)

1. **Real gates.** Every simulated ticket goes through `trade_engine.py size-check` logic and cost model. A trade the live gate would VETO is not a trade.
2. **No look-ahead.** Signal on a closed bar; entry at the next bar's open or a quoted limit that actually traded; stop checked before target on any bar that touches both.
3. **Count every variant** (N). The reported result is the best-of-N, so it is discounted: report the cluster-bootstrap p-value and apply a Holm or Bonferroni correction for N before calling anything significant.
4. **Walk-forward.** Choose parameters on the selection window only; report the later held-out window separately and never re-tune on it. If you look at it and change something, it is no longer held out.
5. **Independence.** Same-day signals in correlated crypto pairs are one bet. Confidence intervals resample **calendar days**, not rows.
6. **Cost stress.** The result must stay positive at 2x spread.
7. **Concentration.** If one month, one symbol or one regime supplies more than half of total net R, say so and treat the edge as unproven.

## Step 3: promotion ladder

| Status | Meaning | To reach it |
| --- | --- | --- |
| PROPOSED | pre-registered, nothing run | file committed |
| TESTED | back-test run exactly as registered | steps 1-2 done, result published in `claude/<name>-backtest-*.md`, including null results |
| CANDIDATE | back-test evidence is real | held-out window: mean net R > 0 and **95% cluster-bootstrap CI lower bound > 0**, after the multiple-testing correction, still positive at 2x spread, no concentration flag |
| FORWARD | collecting out-of-sample paper evidence | rows logged live in `shadow-ledger.csv` with the pre-registered rule |
| VALIDATED | evidence earned | **>= 30 independent trading days** of forward rows, CI lower bound of net R > 0, realised cost within the model, zero rule violations; K.A.R.E.N red-team audit recorded |
| LIVE-ELIGIBLE | may be proposed for real money | VALIDATED, plus the five live gates in `risk_policy.md` section 9, plus the owner's explicit written approval. Scheduled tasks never place real orders, whatever the status. |

A strategy is demoted one step (and the reason written in its file) if its forward rows have a CI upper bound below 0, or if realised costs exceed the model by more than 25%.

## What the numbers need (assumption: standard deviation of net R is about 1)

| Edge to detect (mean net R per independent bet) | Independent bets needed for 80% power |
| --- | --- |
| +0.50R | about 25 |
| +0.25R | about 100 |
| +0.15R | about 275 |

At a few paper cycles a day expect a few independent bets a week, so a real +0.15R edge takes the better part of a year to confirm forward.
The back-test is how that wait is shortened, and only if the rules above were followed.
