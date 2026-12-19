# EXPLORATORY paper trades: the owner's 2026-12-19 loosening, and exactly how far it goes

> **Superseded in free mode (2026-12-19 11:34 MT).** The owner removed the numeric gates for the paper desk; see `ops/FREE-PLAY-2026-12-19.md`. This note describes the strict-mode behavior (`DESK_MODE=strict`).

## The instruction

Owner, Sat 2026-12-19 07:38 MT: "it looks like we might need to lower the safety constraint alittle so we can trade more."

ASSUMPTION (coder's reading; the owner did not name the constraint): the owner accepted the recommendation made one message earlier
(`BOTTLENECK-2026-12-19.md`, option c). If the owner meant something else, say so and this file is superseded.

## What was checked before loosening anything

FACT: lowering the numeric gates a little would have unlocked nothing. The two recorded cost-drag vetoes (VVV) had net R:R **0.17 and
0.24** against a 1.50 minimum; even a 1.20 minimum fails them. A drag cap of 25% instead of 20% passes the drag line but not the R:R line.
Those gates are arithmetic about whether a trade can pay for its own costs. They stay as they are.

FACT: the thing that stopped the setups that did pass `size-check` is the A+ confirmer bar (`data_stack_playbook.md`): a judgement rule, not code.

## What changes (paper only)

A structure-qualified setup that passes **every** numeric gate may be paper-traded as **EXPLORATORY** when it fails the A+ bar **only** on a
soft confirmer. Soft confirmers: perp open interest not rising with price; a confirmer whose data is unavailable for that coin
(for example Glassnode has no series for it).

Enforced in code (`trade_engine.py size-check|open-paper --exploratory`, `claude/ops/test_exploratory.py`, 4 tests):
- risk is capped at **0.5x of Tier 1** ($3.00 for RL-X) and is never raised, whatever the bot's tier;
- at most **2** exploratory positions open at the same time, desk-wide;
- the book row carries `exploratory=1` in its reason column, so every exploratory trade can be sliced out later.

NOT changed, and still enforced in code: stop band 0.5-3%, spread caps, cost drag <= 20%, net R:R >= 1.50, $1 floor, crypto long-only,
HALT and Tier 0/1/2/3 rules, open-risk caps ($100 desk, $75 asset class, $50 cluster, $50 weekend), daily/rolling/drawdown tripwires,
24h time stop, one position per symbol.

NOT softened, and bots must not treat as soft (judgement rules the code cannot see): Binance funding > +0.05%/8h on that pair, funding >
+0.10%/8h on alts, BTC below both session VWAP and 1h 20-EMA, a large Glassnode exchange **inflow** spike, news or catalyst blocks, a
failed re-quote or stale quote, any `fit` exit 2.

## How a ticket travels

1. Scan, then `trade_engine.py fit` (exit 0 required).
2. Ticket to `proposals_queue.json` with `strategy_tag` unchanged and `"exploratory": true`, naming the confirmer that failed and why it is soft.
3. `size-check --exploratory` must PASS; then M.E.R.C.U.R.Y (guard) and V.E.R.O.N.I.C.A (risk) rule on it like any other ticket; H.O.M.E.R opens it with `open-paper --exploratory`.
   V.E.R.O.N.I.C.A may veto an exploratory ticket for any reason.
4. Nobody opens a position outside the chain. The AAVE case (a PASS that was never written to the queue) must not repeat.

## Countersign needed before first use

`risk_policy.md` is owned by V.E.R.O.N.I.C.A and section 8 requires her countersign for a loosening. The coder does not edit that file.
V.E.R.O.N.I.C.A: add a changelog line citing this file and the owner's message above; until it exists, no exploratory ticket is opened.

## Reading the results honestly

- Report exploratory trades separately from regular ones (`exploratory=1` in the reason column). Do not mix them in any edge claim.
- They count in the bot's tier statistics like any closed trade (a losing streak still demotes). OPEN ITEM for the owner: whether exploratory
  results should be kept out of promotions. Promotion already needs 10+ closed trades, so the exposure is small for now.
- n < 30 closed exploratory trades proves nothing in either direction (`strategy_preregistration.md`). The only back-test through the real gate found no edge,
  so this is data collection, not a bet that the confirmers were wrong.
- Review at 30 closed exploratory trades or 2027-01-16, whichever comes first (coder's suggestion): keep, tighten or end.
- Expect few trades. Of the three `size-check` PASSes on record: SOL 04:40 (OI falling) would qualify; UNI 03:25 would not (an on-chain inflow flag is a hard block);
  AAVE 12/12 is unknown (no confirmer detail was recorded).
