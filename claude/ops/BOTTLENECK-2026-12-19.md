# Why the desk has opened zero paper trades since the reset (2026-12-19)

> **Superseded in free mode (2026-12-19 11:34 MT).** The owner removed the numeric gates for the paper desk; see `ops/FREE-PLAY-2026-12-19.md`. This note describes the strict-mode behavior (`DESK_MODE=strict`).

Written by the coder (Claude) from the desk's own published data. Evidence is quoted from `desk_heartbeat.json` history on `main`
(26 desk syncs, 2026-12-11 to 2026-12-19) and from `trade_engine.py`. Labels: FACT = in the data or the code; INFERENCE = my reading.

## What the data says

FACT: `paper-trade-book.csv` is header-only; `proposals_queue`, `guard_checks`, `risk_rulings` and `execution_log` are all empty. So the
chain is not stuck between stages. **Nothing has ever entered it.** M.E.R.C.U.R.Y, V.E.R.O.N.I.C.A and K.A.R.E.N have never run because they
have never been handed a ticket.

FACT: only A.P.O.L.L.O (24/7 crypto) has scanned since the reset, about every hour on 12/11-12/12 and 12/18-12/19. Every scan ended
"0 proposals". V.I.S.I.O.N, A.T.H.E.N.A and E.D.I.T.H have never stamped a heartbeat: no desk sync was published 12/13-12/17, and the adopted lean
schedule only gives equities their first weekday run on **Monday 2026-12-21, 06:15 MT**. H.E.R.M.E.S is skipped while the 23/5 market is
closed (Fri 18:00 - Sun 18:00 MT). P.L.A.T.O Track A runs only at 20:00 MT.

## Where A.P.O.L.L.O's candidates died (from its own notes)

| Kill point | Examples quoted in the heartbeat notes | Who owns it |
|---|---|---|
| `size-check` cost drag / net R:R | VVV VWAP reclaim: drag 21.3% and 22.5%, net R:R 0.17 and 0.24 (target = 24h high, too close); INJ "VETO drag"; BCH and LTC "TP1 at 24h high" | gate (owner) |
| Structural stop too tight | SOL 22:30 breakout "structural stop too tight" | setup design |
| Low volume | VVV 02:30, UNI 05:45, QNT 02:55, SOL 03:05 (0.43x) | A.P.O.L.L.O playbook |
| `size-check` **PASS** but declined as "not A+" | SOL 04:40 (perp OI falling); UNI 03:25 (OI falling, "Glassnode UNI inflow") | A+ bar (owner / Grok) |
| `size-check` **PASS**, then nothing | AAVE 12/12 17:00: "no recorded M.E.R.C.U.R.Y guard/V.E.R.O.N.I.C.A ruling, not opened". The ticket was never written to `proposals_queue`, so the guard and risk stages had nothing to run | cycle procedure (Grok) |
| Reclaim or breakout failed to hold | most others | market |

INFERENCE: two things stop trades, and they are different.
1. **Geometry.** A VWAP reclaim whose nearest target is the 24h high usually has too little room. With a 4 bps spread, a passing ticket
   needs a stop of at least 0.71% and a TP1 at least 1.6% away (more room for a wider stop). Bots discover this only after the VETO.
2. **The A+ bar.** Two tickets passed `size-check` and were declined for confirmers (OI falling, an on-chain inflow flag); a third (AAVE)
   passed and was simply not carried forward. `data_stack_playbook.md` makes those confirmers part of the entry. Nothing in code blocks them; it is a judgement rule.

## What I changed (coder side, paper only, no threshold touched)

`trade_engine.py fit` (new, read-only, `claude/ops/test_gate_fit.py`, 11 tests that check it against `size_check` itself):

```
python3 claude/ops/trade_engine.py fit --side long --entry 6.15 --spread-bps 4 --asset-class crypto \
    --stop 6.10 --room-price 6.22      # room-price = nearest obstacle for TP1 (e.g. the 24h high)
```

It prints the smallest stop that passes at this spread, the smallest TP1 that clears net R:R 1.50, whether the room to the obstacle is
enough, and the exact reason when it is not. Exit 0 = a gate-passing geometry exists, 2 = none. Use it at scan time, before building a
ticket, so a candidate that cannot pass is dropped with a reason (and the heartbeat says "fit: needs 1.6% room, has 1.1%") instead of
leaving a VETO with no remedy. It does not look at tiers, headroom or the book, so `size-check` stays the only authority.

## What is not mine to change (owner / Grok decisions)

1. **The A+ confirmers.** Options: (a) keep strict; (b) treat an unavailable confirmer (for example Glassnode has no data for the coin) as
   "not checked" instead of "failed", and keep the Binance-OI confirmer; (c) allow a size-check-PASS, structure-qualified setup to be
   paper-traded at TIER_0 (0.5x, $3 risk) tagged EXPLORATORY so the desk builds a sample. (b) and (c) loosen an entry rule; per
   `risk_policy.md` section 8 that needs the owner's decision and V.E.R.O.N.I.C.A's countersign.
2. **Equity spread cap and the $1 crypto floor** (see GROK-HANDOFF section 5): still open.
3. Weekend open-risk cap `$50` and the proposed 30 bps weekend spread are unchanged.

## When trades can actually start

- Crypto: the next A.P.O.L.L.O run is the weekend 09:00 MT slot (today), then 15:00 and 20:00. A trade needs a candidate that passes
  `fit`, passes the A+ bar, and then goes M.E.R.C.U.R.Y -> V.E.R.O.N.I.C.A -> H.O.M.E.R.
- Equities: Monday 2026-12-21 06:15 MT is the first run for V.I.S.I.O.N, A.T.H.E.N.A, E.D.I.T.H and H.E.R.M.E.S after the reset.
- Expect few trades. In 26 syncs the notes record three `size-check` PASSes (AAVE 12/12, UNI 03:25, SOL 04:40): two declined on confirmers, one not carried forward.
  A desk that opens one qualified paper trade a week is behaving as designed; it is not evidence that something is broken.

**Update, same day 07:38 MT:** the owner asked to loosen a little. Result: `EXPLORATORY-2026-12-19.md` (only the A+ confirmer bar, for soft confirmers; all numeric gates unchanged). Option (c) above is implemented in code; it still needs V.E.R.O.N.I.C.A's countersign.
