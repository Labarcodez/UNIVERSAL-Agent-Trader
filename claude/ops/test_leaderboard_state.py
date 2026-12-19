#!/usr/bin/env python3
"""Tests for the persistent tier state in ops/build_leaderboard.py (stdlib unittest, no network).

Every test builds its own desk inside tempfile.TemporaryDirectory(); no tracked file is touched.

    python3 claude/ops/test_leaderboard_state.py -v

What is covered: HALT persists after wins; a halt clearance needs BOTH K.A.R.E.N and V.E.R.O.N.I.C.A and must postdate the
halt; Tier 0 exit needs audit + 5 trades + PF >= 1.00 + zero violations (each failing alone); windowed streak / drawdown
reset after a tier change while all-time numbers stay; the X term of the Desk Score; every violation type; idempotence;
atomic writes; corrupt state; the output schema against the tracked leaderboard; the clearance CLI; path handling.
"""
import contextlib, csv, io, json, os, sys, tempfile, unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import build_leaderboard as BL  # noqa: E402

HEADER = ["id", "batch", "asset_class", "symbol", "side", "status", "opened_utc", "closed_utc", "entry", "mark_or_exit", "qty",
          "pnl_usd", "r", "reason", "pnl_pct", "cum_pnl_usd", "seq"]
APOLLO, ATHENA = "A.P.O.L.L.O", "A.T.H.E.N.A"
KAREN, VERONICA = "K.A.R.E.N", "V.E.R.O.N.I.C.A"
T0 = "2026-12-14T12:00:00Z"


def jl(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def rb(path):
    with open(path, "rb") as fh:
        return fh.read()


def qmain(argv):
    """BL.main with its progress lines swallowed."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return BL.main(argv)


def hour(n, base="2026-12-14T12:00:00Z"):
    """base + n hours as an ISO string."""
    t = BL.parse_utc(base) + BL.dt.timedelta(hours=n)
    return BL.fmt_utc(t)


def trade(tid, batch, pnl, r=None, seq=None, status="closed", entry=50.0, asset="stock", side="long", day="2026-12-14", reason="open | tag=t"):
    """One book row. closed rows need seq; open rows carry unrealized P&L in pnl_usd."""
    if r is None:
        r = round(pnl / 10.0, 3)
    return {"id": tid, "batch": batch, "asset_class": asset, "symbol": "TST", "side": side, "status": status,
            "opened_utc": day + "T10:00:00Z", "closed_utc": (day + "T11:00:00Z") if status == "closed" else "",
            "entry": str(entry), "mark_or_exit": str(entry), "qty": "1", "pnl_usd": str(pnl), "r": str(r), "reason": reason,
            "pnl_pct": "0", "cum_pnl_usd": "", "seq": str(float(seq)) if (seq is not None and status == "closed") else ""}


class Desk:
    """A throw-away desk directory: book + marks + feeds + state, all explicit paths."""

    def __init__(self, d):
        self.d = d
        self.rows = []
        self.feeds = {}
        self.seq = {}                      # per-test counter for closed rows
        self.n = {}                        # per-bot id counter
        self.paths = BL.resolve_paths(
            book=os.path.join(d, "paper-trade-book.csv"), marks=os.path.join(d, "live-marks.json"), out=os.path.join(d, "bot_leaderboard.json"),
            state=os.path.join(d, "tier_state.json"), clearances=os.path.join(d, "tier_clearances.json"),
            guard=os.path.join(d, "guard_checks.json"), rulings=os.path.join(d, "risk_rulings.json"),
            proposals=os.path.join(d, "proposals_queue.json"), exec_log=os.path.join(d, "execution_log.json"))

    # --- adding trades
    def add(self, batch, prefix, pnls, r=None, **kw):
        """Close one trade per pnl in `pnls` for the bot with this batch/id prefix. Returns the ids."""
        ids = []
        for p in pnls:
            self.n[prefix] = self.n.get(prefix, 0) + 1
            self.seq[prefix] = self.seq.get(prefix, 0) + 1
            tid = "%s-%03d" % (prefix, self.n[prefix])
            self.rows.append(trade(tid, batch, p, r=r, seq=len(self.rows) + 1, **kw))
            ids.append(tid)
        return ids

    def ap(self, pnls, **kw):
        return self.add("AP", "AP", pnls, **kw)

    def feed(self, name, items, **extra):
        self.feeds[name] = dict({"schema_version": "1.0", "queue": name.replace(".json", ""), "items": items}, **extra)

    # --- run
    def write_inputs(self, as_of):
        with open(self.paths["book"], "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=HEADER, lineterminator="\n")
            w.writeheader()
            w.writerows(self.rows)
        real = round(sum(float(r["pnl_usd"]) for r in self.rows if r["status"] == "closed"), 2)
        unr = round(sum(float(r["pnl_usd"]) for r in self.rows if r["status"] == "open"), 2)
        marks = {"as_of_utc": as_of, "realized_summary": {"realized_pnl_usd": real}, "open_summary": {"unrealized_pnl_usd": unr},
                 "total_pnl_usd": round(real + unr, 2)}
        with open(self.paths["marks"], "w", encoding="utf-8") as fh:
            json.dump(marks, fh)
        key = {"guard_checks.json": "guard", "risk_rulings.json": "rulings", "proposals_queue.json": "proposals", "execution_log.json": "exec_log"}
        for name, doc in self.feeds.items():
            with open(self.paths[key[name]], "w", encoding="utf-8") as fh:
                json.dump(doc, fh)

    def run(self, as_of=T0, write=True):
        self.write_inputs(as_of)
        lb, wrote = BL.build(self.paths, now=BL.parse_utc("2026-12-19T00:00:00Z"), write=write)
        self.wrote = wrote
        return lb

    def clear(self, bot, kind, by, utc, note="test"):
        return BL.record_clearance(self.paths["clearances"], bot, kind, by, note, utc)


def bot(lb, name=APOLLO):
    return next(b for b in lb["bots"] if b["name"] == name)


def tier0_desk(d):
    """A desk where A.P.O.L.L.O has just been demoted to TIER_0 by 5 consecutive small losses (window drawdown only -1.25%)."""
    dk = Desk(d)
    dk.ap([-5, -5, -5, -5, -5], r=-0.3)
    lb = dk.run(T0)
    assert bot(lb)["tier"] == "TIER_0", bot(lb)["tier_reasons"]
    return dk


def halt_desk(d):
    dk = Desk(d)
    dk.ap([-35, -35], r=-1.0)
    lb = dk.run(T0)
    assert bot(lb)["tier"] == "HALT", bot(lb)["tier_reasons"]
    return dk


class TmpCase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.d = self._td.name


# ============================================================================================ HALT
class TestHalt(TmpCase):
    def test_halt_fires_on_window_drawdown(self):
        b = bot(halt_desk(self.d).run(T0))
        self.assertEqual(b["tier"], "HALT")
        self.assertEqual(b["risk_multiplier"], 0.0)
        self.assertEqual(b["max_concurrent_positions"], 0)
        self.assertTrue(b["red_team_audit_required"])
        self.assertEqual(b["tier_since_utc"], T0)

    def test_halt_persists_after_later_wins(self):
        dk = halt_desk(self.d)
        dk.ap([10] * 10, r=0.5)
        b = bot(dk.run(hour(1)))
        self.assertEqual(b["tier"], "HALT", "wins alone must never lift a HALT")
        self.assertEqual(b["tier_since_utc"], T0)
        self.assertEqual(b["tier_exit_progress"]["awaiting"], "halt_clearance")
        self.assertEqual(b["tier_window"]["closed"], 10)                  # windowed numbers moved on ...
        self.assertEqual(b["tier_window"]["max_drawdown_pct_of_sleeve"], 0.0)
        self.assertEqual(b["max_drawdown_pct_of_sleeve"], -3.5)           # ... all-time numbers are still reported unchanged

    def test_clearance_by_both_lifts_to_tier0_with_fresh_window(self):
        dk = halt_desk(self.d)
        dk.ap([10] * 3, r=0.5)
        dk.run(hour(1))
        dk.clear(APOLLO, "halt_clearance", [KAREN, VERONICA], hour(2))
        b = bot(dk.run(hour(3)))
        self.assertEqual(b["tier"], "TIER_0")
        self.assertEqual(b["risk_multiplier"], 0.5)
        self.assertEqual(b["tier_since_utc"], hour(2))
        self.assertEqual(b["tier_entered_from"], "HALT")
        self.assertEqual(b["last_clearance"]["by"], [KAREN, VERONICA])
        self.assertEqual(b["tier_window"]["closed"], 0)
        self.assertEqual(b["tier_window"]["max_drawdown_pct_of_sleeve"], 0.0)
        self.assertEqual(b["max_drawdown_pct_of_sleeve"], -3.5)           # not re-halted by the old drawdown

    def test_clearance_by_one_bot_is_refused_and_ignored(self):
        dk = halt_desk(self.d)
        with self.assertRaises(ValueError):
            dk.clear(APOLLO, "halt_clearance", [KAREN], hour(2))
        with self.assertRaises(ValueError):
            dk.clear(APOLLO, "halt_clearance", [VERONICA], hour(2))
        # a hand-written file with a one-signature record must not lift it either
        with open(self.paths_clr(dk), "w", encoding="utf-8") as fh:
            json.dump([{"bot": APOLLO, "kind": "halt_clearance", "by": [KAREN], "utc": hour(2), "note": "forged"}], fh)
        lb = dk.run(hour(3))
        self.assertEqual(bot(lb)["tier"], "HALT")
        self.assertTrue(any("needs BOTH" in w for w in lb["input_warnings"]))

    @staticmethod
    def paths_clr(dk):
        return dk.paths["clearances"]

    def test_clearance_must_postdate_the_halt_and_name_the_right_bot(self):
        dk = halt_desk(self.d)
        dk.clear(APOLLO, "halt_clearance", [KAREN, VERONICA], hour(-1))        # signed before the halt began
        dk.clear(ATHENA, "halt_clearance", [KAREN, VERONICA], hour(2))         # another bot
        dk.clear(APOLLO, "redteam_audit", [VERONICA], hour(2))                 # wrong kind
        self.assertEqual(bot(dk.run(hour(3)))["tier"], "HALT")
        dk.clear(APOLLO, "halt_clearance", [KAREN.lower(), VERONICA], T0)      # same second as the halt: not "after"
        self.assertEqual(bot(dk.run(hour(3)))["tier"], "HALT")

    def test_halt_again_when_window_drawdown_recurs(self):
        dk = halt_desk(self.d)
        dk.clear(APOLLO, "halt_clearance", [KAREN, VERONICA], hour(1))
        self.assertEqual(bot(dk.run(hour(2)))["tier"], "TIER_0")
        dk.ap([-35, -35], r=-1.0)
        b = bot(dk.run(hour(3)))
        self.assertEqual(b["tier"], "HALT")
        self.assertEqual(b["tier_since_utc"], hour(3))
        # the earlier clearance (dated before this new halt) cannot be reused
        self.assertEqual(bot(dk.run(hour(4)))["tier"], "HALT")

    def test_halt_without_clearance_file_or_with_corrupt_file_stays_halted(self):
        dk = halt_desk(self.d)
        with open(dk.paths["clearances"], "w", encoding="utf-8") as fh:
            fh.write("{not json")
        lb = dk.run(hour(1))
        self.assertEqual(bot(lb)["tier"], "HALT")
        self.assertTrue(any("unreadable" in w for w in lb["input_warnings"]))


# ============================================================================================ TIER 0 exit
class TestTier0Exit(TmpCase):
    def audit(self, dk, utc):
        dk.clear(APOLLO, "redteam_audit", [VERONICA], utc, "audit")

    def test_entry_reason_and_windows(self):
        dk = tier0_desk(self.d)
        b = bot(dk.run(T0))
        self.assertIn("5 consecutive losses", "; ".join(b["tier_reasons"]))
        self.assertTrue(b["red_team_audit_required"])
        self.assertFalse(b["red_team_audit_on_file"])
        self.assertEqual(b["tier_exit_progress"]["closed_required"], 5)

    def test_no_audit_stays_tier0(self):
        dk = tier0_desk(self.d)
        dk.ap([10] * 5, r=0.5)
        b = bot(dk.run(hour(1)))
        self.assertEqual(b["tier"], "TIER_0")
        self.assertFalse(b["tier_exit_progress"]["redteam_audit_on_file"])
        self.assertFalse(b["tier_exit_progress"]["eligible_for_tier_1"])

    def test_audit_dated_before_tier0_entry_does_not_count(self):
        dk = tier0_desk(self.d)
        self.audit(dk, hour(-1))
        dk.ap([10] * 5, r=0.5)
        self.assertEqual(bot(dk.run(hour(1)))["tier"], "TIER_0")
        self.audit(dk, T0)                                                     # same second: not "after"
        self.assertEqual(bot(dk.run(hour(1)))["tier"], "TIER_0")

    def test_only_four_trades_stays_tier0(self):
        dk = tier0_desk(self.d)
        self.audit(dk, hour(1))
        dk.ap([10] * 4, r=0.5)
        b = bot(dk.run(hour(2)))
        self.assertEqual(b["tier"], "TIER_0")
        self.assertEqual(b["tier_exit_progress"]["closed_since_entry"], 4)

    def test_profit_factor_below_one_stays_tier0(self):
        dk = tier0_desk(self.d)
        self.audit(dk, hour(1))
        dk.ap([4, 4, 4, -10, -10], r=0.1)            # PF 12/20 = 0.60
        b = bot(dk.run(hour(2)))
        self.assertEqual(b["tier"], "TIER_0")
        self.assertFalse(b["tier_exit_progress"]["pf_ok"])
        self.assertEqual(b["tier_window"]["profit_factor"], 0.6)

    def test_violation_in_window_stays_tier0_and_restarts_the_clock(self):
        dk = tier0_desk(self.d)
        self.audit(dk, hour(1))
        dk.ap([10] * 4, r=0.5)
        dk.ap([10], r=0.5, entry=0.5)                # entry under $1 outside crypto -> violation
        b = bot(dk.run(hour(2)))
        self.assertEqual(b["tier"], "TIER_0")
        self.assertEqual(b["tier_since_utc"], hour(2), "a new trigger restarts the Tier 0 clock")
        self.assertFalse(b["red_team_audit_on_file"], "the old audit predates the restart")
        self.assertEqual(b["tier_window"]["closed"], 0)
        # and the same inputs again do not restart it a second time (the violation is already known)
        b2 = bot(dk.run(hour(3)))
        self.assertEqual(b2["tier_since_utc"], hour(2))

    def test_all_conditions_met_exits_to_tier1_and_windows_reset(self):
        dk = tier0_desk(self.d)
        self.audit(dk, hour(1))
        dk.ap([10] * 5, r=0.5)                       # wins with no losses: PF None counts as a pass
        b = bot(dk.run(hour(2)))
        self.assertEqual(b["tier"], "TIER_1")
        self.assertEqual(b["tier_entered_from"], "TIER_0")
        self.assertEqual(b["risk_multiplier"], 1.0)
        self.assertEqual(b["last_audit"]["utc"], hour(1))
        self.assertEqual(b["max_consecutive_losses"], 5, "all-time streak is still reported")
        self.assertEqual(b["tier_window"]["max_consecutive_losses"], 0)
        # the old 5-loss streak must not pull it back to Tier 0, and a stable second run changes nothing
        again = bot(dk.run(hour(2)))
        self.assertEqual(again["tier"], "TIER_1")
        self.assertEqual(again["tier_since_utc"], hour(2))

    def test_pf_exactly_one_passes(self):
        dk = tier0_desk(self.d)
        self.audit(dk, hour(1))
        dk.ap([10, 10, 10, -15, -15], r=0.1)         # gross profit 30, gross loss 30
        b = bot(dk.run(hour(2)))
        self.assertEqual(b["tier"], "TIER_1")

    def test_pf_just_under_one_stays_tier0(self):
        dk = tier0_desk(self.d)
        self.audit(dk, hour(1))
        dk.ap([10, 10, 10, -15, -16], r=0.1)         # 30 / 31 = 0.968
        b = bot(dk.run(hour(2)))
        self.assertEqual(b["tier"], "TIER_0")
        self.assertEqual(b["tier_window"]["profit_factor"], 0.968)

    def test_tier0_goes_to_halt_on_window_drawdown(self):
        dk = tier0_desk(self.d)
        dk.ap([-35, -35], r=-1.0)
        self.assertEqual(bot(dk.run(hour(1)))["tier"], "HALT")


# ============================================================================================ windowing
class TestWindowing(TmpCase):
    def test_window_streak_resets_but_all_time_is_reported(self):
        dk = tier0_desk(self.d)
        dk.ap([-5], r=-0.3)
        b = bot(dk.run(hour(1)))
        self.assertEqual(b["tier"], "TIER_0")
        self.assertEqual(b["tier_since_utc"], T0, "one more loss is not a new 5-loss trigger")
        self.assertEqual(b["max_consecutive_losses"], 6)
        self.assertEqual(b["tier_window"]["max_consecutive_losses"], 1)
        dk.ap([-5, -5, -5, -5], r=-0.3)
        b = bot(dk.run(hour(2)))
        self.assertEqual(b["tier_since_utc"], hour(2), "5 losses inside the window restart the Tier 0 clock")
        self.assertEqual(b["tier_window"]["max_consecutive_losses"], 0)

    def test_window_drawdown_resets_after_demotion(self):
        dk = Desk(self.d)
        dk.ap([-25, -25], r=-0.9)                    # -$50 = -2.5% -> Tier 0 by the 5-day drawdown
        b = bot(dk.run(T0))
        self.assertEqual(b["tier"], "TIER_0")
        self.assertEqual(b["rolling_5d_drawdown_pct_of_sleeve"], -2.5)
        dk.ap([-10], r=-0.5)
        b = bot(dk.run(hour(1)))
        self.assertEqual(b["tier_since_utc"], T0, "the old drawdown is not charged twice")
        self.assertEqual(b["tier_window"]["max_drawdown_usd"], -10.0)
        self.assertEqual(b["max_drawdown_usd"], -60.0)

    def test_open_position_already_losing_is_measured_from_window_start(self):
        dk = Desk(self.d)
        dk.ap([-5, -5, -5, -5, -5], r=-0.3)
        dk.rows.append(trade("AP-900", "AP", -30.0, status="open"))        # open and already -$30 when Tier 0 starts
        b = bot(dk.run(T0))
        self.assertEqual(b["tier"], "TIER_0")
        self.assertEqual(b["tier_window"]["max_drawdown_usd"], 0.0)
        dk.rows[-1]["pnl_usd"] = "-40.0"
        b = bot(dk.run(hour(1)))
        self.assertEqual(b["tier_window"]["max_drawdown_usd"], -10.0)

    def test_book_with_fewer_closed_trades_than_state_keeps_halt_and_warns(self):
        dk = halt_desk(self.d)
        dk.rows = []                                  # the book was wiped; the state still remembers 2 closed trades
        lb = dk.run(hour(1))
        self.assertEqual(bot(lb)["tier"], "HALT")
        self.assertTrue(any("re-anchored" in w for w in lb["state_warnings"]))


# ============================================================================================ promotion
class TestPromotion(TmpCase):
    def test_promotion_is_one_tier_at_a_time_and_needs_a_new_trade(self):
        dk = Desk(self.d)
        dk.ap([10] * 5, r=0.5)
        self.assertEqual(bot(dk.run(T0))["tier"], "TIER_1")
        dk.ap([10] * 5, r=0.5)                        # 10 closed, PF none, exp 0.5R -> Tier 2 criteria
        self.assertEqual(bot(dk.run(hour(1)))["tier"], "TIER_2")
        dk.ap([10] * 10, r=0.5)                       # 20 closed -> Tier 3 criteria
        self.assertEqual(bot(dk.run(hour(2)))["tier"], "TIER_3")

    def test_fresh_state_classifies_once_from_the_whole_record(self):
        dk = Desk(self.d)
        dk.ap([10] * 20, r=0.5)
        self.assertEqual(bot(dk.run(T0))["tier"], "TIER_3")

    def test_one_step_per_run_after_first(self):
        dk = Desk(self.d)
        dk.ap([10] * 3, r=0.5)
        dk.run(T0)
        dk.ap([10] * 17, r=0.5)                       # jumps straight to Tier 3 criteria
        self.assertEqual(bot(dk.run(hour(1)))["tier"], "TIER_2")
        self.assertEqual(bot(dk.run(hour(1)))["tier"], "TIER_2", "same inputs, same answer")
        dk.ap([10], r=0.5)
        self.assertEqual(bot(dk.run(hour(2)))["tier"], "TIER_3")


# ============================================================================================ Desk Score X term
class TestDeskScoreX(TmpCase):
    BASE = {"closed": 5, "open": 0, "wins": 5, "profit_factor": None, "avg_r": 0.5, "max_drawdown_pct_of_sleeve": 0.0,
            "max_consecutive_losses": 0, "violations_last_10": 0}

    def x(self, **kw):
        s = dict(self.BASE, **kw)
        return BL.desk_score(s)[1]["X"]

    def test_x_is_100_at_or_below_the_modeled_5_bps(self):
        self.assertEqual(self.x(), 100.0)                                  # no slippage logged -> modeled 5 bps
        self.assertEqual(self.x(median_slippage_bps=None), 100.0)
        self.assertEqual(self.x(median_slippage_bps=5.0), 100.0)
        self.assertEqual(self.x(median_slippage_bps=2.0), 100.0)

    def test_x_falls_5_points_per_bps_above_5(self):
        self.assertEqual(self.x(median_slippage_bps=15.0), 50.0)
        self.assertEqual(self.x(median_slippage_bps=7.5), 87.5)
        self.assertEqual(self.x(median_slippage_bps=500.0), 0.0)           # clamped at 0
        self.assertEqual(self.x(median_slippage_bps=15.0, violations_last_10=1), 25.0)
        self.assertEqual(self.x(violations_last_10=2), 50.0)

    def test_zero_closed_trades_is_neutral_50_and_only_penalties_lower_it(self):
        s = {"closed": 0, "open": 1, "wins": 0, "profit_factor": 0.0, "avg_r": 0.0, "max_drawdown_pct_of_sleeve": 0.0,
             "max_consecutive_losses": 0, "violations_last_10": 0}
        score, c = BL.desk_score(s)
        self.assertEqual((score, c["X"]), (50.0, 50.0))
        self.assertEqual(BL.desk_score(dict(s, median_slippage_bps=15.0))[1]["X"], 0.0)
        self.assertEqual(BL.desk_score(dict(s, violations_last_10=1))[1]["X"], 25.0)

    def exec_log(self, dk, per_trade_bps):
        items = []
        for tid, bps in per_trade_bps:
            items.append({"id": "EX-%s-ENTRY" % tid, "event": "entry", "trade_id": tid, "bot": APOLLO, "slippage_bps": bps})
            items.append({"id": "EX-%s-EXIT" % tid, "event": "exit", "trade_id": tid, "bot": None, "slippage_bps": bps})   # bot missing on exits
        dk.feed("execution_log.json", items)

    def test_logged_fills_drive_x_through_the_leaderboard(self):
        dk = Desk(self.d)
        ids = dk.ap([10, 10, 10], r=0.5)
        b = bot(dk.run(T0))
        self.assertEqual((b["slippage_source"], b["desk_score_components"]["X"]), ("modeled", 100.0))
        self.exec_log(dk, [(i, 15.0) for i in ids])
        b = bot(dk.run(hour(1)))
        self.assertEqual(b["median_slippage_bps"], 15.0)
        self.assertEqual(b["slippage_source"], "logged")
        self.assertEqual(b["slippage_fills_n"], 6)
        self.assertEqual(b["desk_score_components"]["X"], 50.0)

    def test_median_not_mean(self):
        dk = Desk(self.d)
        ids = dk.ap([10, 10, 10], r=0.5)
        self.exec_log(dk, [(ids[0], 5.0), (ids[1], 5.0), (ids[2], 500.0)])
        self.assertEqual(bot(dk.run(T0))["desk_score_components"]["X"], 100.0)


# ============================================================================================ violations
class TestViolations(TmpCase):
    def codes(self, b):
        return sorted(c for v in b["violations"] for c in v["codes"])

    def test_loss_beyond_slack(self):
        dk = Desk(self.d)
        dk.ap([-10], r=-1.2)
        b = bot(dk.run(T0))
        self.assertEqual((b["tier"], self.codes(b)), ("TIER_0", ["loss_beyond_slack"]))

    def test_entry_under_one_dollar_non_crypto_but_crypto_is_fine(self):
        dk = Desk(self.d)
        dk.ap([5], r=0.5, entry=0.5)
        self.assertEqual(self.codes(bot(dk.run(T0))), ["entry_below_1"])
        dk2 = Desk(os.path.join(self.d, "x")) if os.makedirs(os.path.join(self.d, "x")) is None else None
        dk2.ap([5], r=0.5, entry=0.5, asset="crypto")
        self.assertEqual(self.codes(bot(dk2.run(T0))), [])

    def test_crypto_short(self):
        dk = Desk(self.d)
        dk.ap([5], r=0.5, asset="crypto", side="short")
        b = bot(dk.run(T0))
        self.assertEqual((b["tier"], self.codes(b)), ("TIER_0", ["crypto_short"]))

    def test_unknown_batch_is_charged_to_the_bot_it_names_and_fails_reconciliation(self):
        dk = Desk(self.d)
        dk.ap([5], r=0.5)
        dk.rows.append(trade("AP-009", "ZZ", 5.0, seq=2, reason="open | tag=x | bot=%s | profile=RL-1" % APOLLO))
        lb = dk.run(T0)
        b = bot(lb)
        self.assertFalse(lb["reconciliation"]["ok"])
        self.assertEqual(lb["reconciliation"]["unknown_batches"], ["ZZ"])
        self.assertEqual((b["tier"], self.codes(b)), ("TIER_0", ["unknown_batch"]))
        self.assertEqual(b["closed"], 1, "the unknown-batch trade itself is never attributed")
        self.assertEqual(qmain(["--book", dk.paths["book"], "--marks", dk.paths["marks"], "--out", dk.paths["out"], "--dry-run",
                                  "--guard-checks", dk.paths["guard"], "--risk-rulings", dk.paths["rulings"]]), 1)

    def test_unknown_batch_falls_back_to_the_id_prefix_then_to_unattributed(self):
        dk = Desk(self.d)
        dk.rows.append(trade("HM-001", "QQ", 5.0, seq=1))
        dk.rows.append(trade("XX-001", "QQ", 5.0, seq=2))
        lb = dk.run(T0)
        self.assertEqual(self.codes(bot(lb, "H.E.R.M.E.S")), ["unknown_batch"])
        self.assertEqual(lb["unattributed_breaches"], 1)

    def test_guard_fail_on_a_position_is_charged_via_the_book_row(self):
        dk = Desk(self.d)
        ids = dk.ap([5], r=0.5)
        dk.feed("guard_checks.json", [{"id": "GRD-001", "check_type": "open_position_monitor", "checked_utc": hour(0), "checker_bot": "M.E.R.C.U.R.Y",
                                       "result": "FAIL", "position_id": ids[0], "fail_reasons": ["spread 90 bps"]},
                                      {"id": "GRD-002", "check_type": "open_position_monitor", "checked_utc": hour(0), "checker_bot": "M.E.R.C.U.R.Y",
                                       "result": "PASS", "position_id": ids[0]}])
        b = bot(dk.run(T0))
        self.assertEqual((b["tier"], self.codes(b)), ("TIER_0", ["guard_breach"]))
        self.assertIn("spread 90 bps", b["violations"][0]["why"][0])
        self.assertEqual(b["violations"][0]["source"], "guard_checks.json")
        self.assertTrue(b["violations"][0]["in_last_10"])

    def test_guard_fail_and_veto_on_a_proposal_are_charged_via_proposals_queue(self):
        dk = Desk(self.d)
        dk.feed("proposals_queue.json", [{"id": "PRP-1", "source_bot": ATHENA}, {"id": "PRP-2", "source_bot": APOLLO}])
        dk.feed("guard_checks.json", [{"id": "GRD-1", "check_type": "proposal_prelisting", "checked_utc": T0, "checker_bot": "M.E.R.C.U.R.Y",
                                       "result": "FAIL", "proposal_id": "PRP-1"}])
        dk.feed("risk_rulings.json", [{"id": "RSK-1", "ruled_utc": T0, "proposal_id": "PRP-2", "ruling": "VETO"},
                                      {"id": "RSK-2", "ruled_utc": T0, "proposal_id": "PRP-2", "ruling": "APPROVE"}])
        lb = dk.run(T0)
        self.assertEqual((bot(lb, ATHENA)["tier"], self.codes(bot(lb, ATHENA))), ("TIER_0", ["guard_breach"]))
        self.assertEqual((bot(lb, APOLLO)["tier"], self.codes(bot(lb, APOLLO))), ("TIER_0", ["risk_breach"]))
        self.assertEqual(bot(lb, "H.E.R.M.E.S")["tier"], "TIER_1")

    def test_narrow_reading_does_not_charge_for_a_plain_rejected_proposal(self):
        dk = Desk(self.d)
        dk.feed("proposals_queue.json", [{"id": "PRP-1", "source_bot": ATHENA}])
        dk.feed("guard_checks.json", [{"id": "GRD-1", "check_type": "proposal_prelisting", "checked_utc": T0, "checker_bot": "M", "result": "FAIL", "proposal_id": "PRP-1"},
                                      {"id": "GRD-2", "check_type": "proposal_prelisting", "checked_utc": T0, "checker_bot": "M", "result": "FAIL",
                                       "proposal_id": "PRP-1", "alert_level": "red"}])
        dk.feed("risk_rulings.json", [{"id": "RSK-1", "ruled_utc": T0, "proposal_id": "PRP-1", "ruling": "VETO"},
                                      {"id": "RSK-2", "ruled_utc": T0, "proposal_id": "PRP-1", "ruling": "VETO", "needs_escalation": True}])
        with mock.patch.object(BL, "COUNT_ALL_GUARD_FAILS_AND_VETOES", False):
            b = bot(dk.run(T0), ATHENA)
        self.assertEqual(sorted(v["id"] for v in b["violations"]), ["GRD-2", "RSK-2"])

    def test_unattributable_breach_is_counted_but_charged_to_nobody(self):
        dk = Desk(self.d)
        dk.feed("guard_checks.json", [{"id": "GRD-1", "check_type": "proposal_prelisting", "checked_utc": T0, "checker_bot": "M", "result": "FAIL", "proposal_id": "PRP-NOPE"}])
        lb = dk.run(T0)
        self.assertEqual(lb["unattributed_breaches"], 1)
        self.assertTrue(all(b["tier"] == "TIER_1" for b in lb["bots"]))

    def test_violation_that_caused_demotion_is_not_charged_again(self):
        dk = Desk(self.d)
        dk.ap([-10], r=-1.2)
        b = bot(dk.run(T0))
        self.assertEqual(b["tier"], "TIER_0")
        b = bot(dk.run(hour(1)))
        self.assertEqual((b["tier_since_utc"], b["tier_window"]["violations"]), (T0, 0))
        self.assertEqual(len(b["violations"]), 1, "all-time list still shows it")

    def test_old_feed_violation_leaves_the_last_10_window(self):
        dk = Desk(self.d)
        dk.ap([5] * 12, r=0.5)
        dk.feed("guard_checks.json", [{"id": "GRD-OLD", "check_type": "open_position_monitor", "checked_utc": "2026-12-01T00:00:00Z", "checker_bot": "M",
                                       "result": "FAIL", "bot": APOLLO}])
        b = bot(dk.run(T0))
        self.assertEqual((b["violations_last_10"], len(b["violations"])), (0, 1))


# ============================================================================================ idempotence, io, safety
class TestIdempotenceAndIo(TmpCase):
    def snapshot(self, dk):
        out = {}
        for k in ("out", "state", "clearances"):
            p = dk.paths[k]
            out[k] = rb(p) if os.path.exists(p) else None
        return out

    def test_two_runs_on_identical_inputs_are_byte_identical_and_write_nothing(self):
        dk = halt_desk(self.d)
        dk.clear(APOLLO, "halt_clearance", [KAREN, VERONICA], hour(1))
        dk.run(hour(2))
        first = self.snapshot(dk)
        dk.run(hour(2))
        self.assertEqual(dk.wrote, {"state_written": False, "leaderboard_written": False})
        self.assertEqual(self.snapshot(dk), first)
        self.assertEqual(json.loads(first["out"])["rev"], 2)      # rev: first build 1, the halt->tier0 build 2, no bump on the repeat

    def test_compute_is_pure_and_deterministic(self):
        dk = tier0_desk(self.d)
        before = sorted(os.listdir(self.d))
        snap = self.snapshot(dk)
        a = BL.compute(dk.paths, now=BL.parse_utc("2026-12-20T00:00:00Z"))
        b = BL.compute(dk.paths, now=BL.parse_utc("2026-12-21T09:30:00Z"))
        a.pop("updated_utc"); b.pop("updated_utc")
        self.assertEqual(a, b)
        self.assertEqual(sorted(os.listdir(self.d)), before)
        self.assertEqual(self.snapshot(dk), snap)

    def test_every_transition_is_stable_on_rerun(self):
        dk = halt_desk(self.d)
        steps = [lambda: None,
                 lambda: dk.clear(APOLLO, "halt_clearance", [KAREN, VERONICA], hour(1)),
                 lambda: (dk.clear(APOLLO, "redteam_audit", [VERONICA], hour(2)), dk.ap([10] * 5, r=0.5)),
                 lambda: dk.ap([10] * 5, r=0.5)]
        for i, step in enumerate(steps):
            step()
            dk.run(hour(3 + i))
            first = self.snapshot(dk)
            dk.run(hour(3 + i))
            self.assertEqual(self.snapshot(dk), first, "step %d is not idempotent" % i)

    def test_no_tmp_files_left_and_failed_write_keeps_the_old_file(self):
        dk = halt_desk(self.d)
        self.assertFalse([n for n in os.listdir(self.d) if n.endswith(".tmp")])
        snap = self.snapshot(dk)
        dk.ap([10], r=0.5)
        dk.write_inputs(hour(1))
        with mock.patch.object(json, "dump", side_effect=RuntimeError("disk full")):
            with self.assertRaises(RuntimeError):
                BL.atomic_write_json(dk.paths["out"], {"x": 1})
        self.assertEqual(self.snapshot(dk), snap)
        self.assertFalse([n for n in os.listdir(self.d) if n.endswith(".tmp")])

    def test_corrupt_state_is_refused_not_guessed(self):
        dk = halt_desk(self.d)
        with open(dk.paths["state"], "w", encoding="utf-8") as fh:
            fh.write("{broken")
        out_before = rb(dk.paths["out"])
        with self.assertRaises(BL.TierStateError):
            dk.run(hour(1))
        self.assertEqual(qmain(["--book", dk.paths["book"], "--marks", dk.paths["marks"], "--out", dk.paths["out"], "--state", dk.paths["state"],
                                  "--guard-checks", dk.paths["guard"], "--risk-rulings", dk.paths["rulings"]]), 2)
        self.assertEqual(rb(dk.paths["out"]), out_before)
        self.assertEqual(rb(dk.paths["state"]), b"{broken")

    def test_state_from_another_reset_epoch_is_ignored_with_a_warning(self):
        dk = halt_desk(self.d)
        doc = jl(dk.paths["state"])
        doc["reset_utc"] = "2026-01-01T00:00:00Z"
        with open(dk.paths["state"], "w") as fh:
            json.dump(doc, fh)
        lb = dk.run(hour(1))
        self.assertTrue(any("another P&L epoch" in w for w in lb["state_warnings"]))
        self.assertEqual(bot(lb)["tier"], "HALT")                  # re-bootstrapped from the full record: the drawdown halts it again
        self.assertEqual(jl(dk.paths["state"])["reset_utc"], BL.RESET_UTC)

    def test_state_file_holds_the_documented_fields(self):
        dk = halt_desk(self.d)
        doc = jl(dk.paths["state"])
        st = doc["bots"][APOLLO]
        for k in ("tier", "since_utc", "reason", "trade_count_at_entry", "last_clearance", "window"):
            self.assertIn(k, st)
        self.assertEqual((st["tier"], st["since_utc"], st["trade_count_at_entry"]), ("HALT", T0, 2))
        self.assertEqual(sorted(doc["bots"]), sorted(BL.BOT_NAMES))

    def test_dry_run_writes_nothing(self):
        dk = Desk(self.d)
        dk.ap([5], r=0.5)
        dk.write_inputs(T0)
        before = sorted(os.listdir(self.d))
        rc = qmain(["--book", dk.paths["book"], "--marks", dk.paths["marks"], "--out", dk.paths["out"], "--dry-run",
                      "--guard-checks", dk.paths["guard"], "--risk-rulings", dk.paths["rulings"]])
        self.assertEqual(rc, 0)
        self.assertEqual(sorted(os.listdir(self.d)), before)


# ============================================================================================ schema compatibility
class TestSchemaCompat(TmpCase):
    TRACKED = os.path.join(REPO, "web-dashboard", "public", "data", "bot_leaderboard.json")
    MARKS = os.path.join(REPO, "web-dashboard", "public", "data", "live-marks.json")

    @unittest.skipUnless(os.path.exists(TRACKED) and os.path.exists(MARKS), "tracked leaderboard / marks not in this checkout")
    def test_existing_keys_and_values_unchanged_for_the_five_bots_with_no_trades(self):
        old = jl(self.TRACKED)
        dk = Desk(self.d)
        with open(dk.paths["marks"], "w") as fh:
            fh.write(rb(self.MARKS).decode("utf-8"))
        with open(dk.paths["book"], "w", newline="") as fh:
            csv.DictWriter(fh, fieldnames=HEADER, lineterminator="\n").writeheader()
        lb, _ = BL.build(dk.paths, now=BL.parse_utc("2026-12-19T00:00:00Z"))
        volatile = {"updated_utc", "rev", "source_fingerprint", "input_warnings", "input_fingerprints"}   # input_warnings lists which input files exist; the live-synced file and a temp rebuild differ
        for k in old:
            self.assertIn(k, lb, "top-level key %s disappeared" % k)
            if k not in volatile:
                self.assertEqual(lb[k], old[k] if k != "bots" else lb[k], k)
        self.assertEqual(sorted(lb["source_fingerprint"]), sorted(old["source_fingerprint"]))
        self.assertEqual([b["name"] for b in lb["bots"]], [b["name"] for b in old["bots"]])
        for nb, ob in zip(lb["bots"], old["bots"]):
            for k, v in ob.items():
                self.assertIn(k, nb, "%s lost key %s" % (nb["name"], k))
                self.assertEqual(nb[k], v, "%s.%s changed" % (nb["name"], k))
        # the live-synced tracked file now already carries the state fields, so check the rebuild has them rather than "added"
        self.assertTrue({"tier_since_utc", "tier_window", "tier_exit_progress", "last_clearance"} <= set(lb["bots"][0]))

    def test_pipeline_status_style_call_with_no_arguments_works(self):
        dk = Desk(self.d)
        dk.ap([5], r=0.5)
        dk.write_inputs(T0)
        with mock.patch.dict(os.environ, {"JARVIS_DESK_DATA": self.d}):
            lb = BL.compute()                                       # exactly how pipeline_status.py calls it
            self.assertEqual(lb["bots"][2]["closed"], 1)
            self.assertEqual(set(BL.fingerprint()), {"paper-trade-book.csv", "live-marks.json"})
            p = BL.resolve_paths()
            for k in ("book", "marks", "out", "state", "clearances"):
                self.assertTrue(p[k].startswith(self.d), (k, p[k]))
            self.assertEqual(qmain([]), 0)
        self.assertTrue(os.path.exists(os.path.join(self.d, "bot_leaderboard.json")))
        self.assertTrue(os.path.exists(os.path.join(self.d, "tier_state.json")))

    def test_default_state_files_live_in_the_desk_dir_and_follow_out_when_given(self):
        with mock.patch.dict(os.environ, {"JARVIS_DESK_DATA": ""}):
            p = BL.resolve_paths()
            self.assertEqual(p["state"], os.path.join(BL.DESK, "tier_state.json"))
            self.assertEqual(p["clearances"], os.path.join(BL.DESK, "tier_clearances.json"))
            q = BL.resolve_paths(out=os.path.join(self.d, "x", "lb.json"))
            self.assertEqual(q["state"], os.path.join(self.d, "x", "tier_state.json"))
            r = BL.resolve_paths(book="/b.csv", state="/s.json")
            self.assertEqual((r["book"], r["state"]), ("/b.csv", "/s.json"))


# ============================================================================================ clearance CLI
class TestClearanceCli(TmpCase):
    def cli(self, *args):
        path = os.path.join(self.d, "tier_clearances.json")
        return qmain(list(args) + ["--clearances", path]), path

    def test_halt_clearance_needs_both_names(self):
        rc, path = self.cli("--record-clearance", APOLLO, "--kind", "halt_clearance", "--by", KAREN)
        self.assertEqual(rc, 2)
        self.assertFalse(os.path.exists(path))
        rc, path = self.cli("--record-clearance", APOLLO, "--kind", "halt_clearance", "--by", "%s, %s" % (KAREN, VERONICA), "--note", "ok", "--utc", T0)
        self.assertEqual(rc, 0)
        recs = jl(path)
        self.assertEqual(recs, [{"bot": APOLLO, "kind": "halt_clearance", "by": [KAREN, VERONICA], "utc": T0, "note": "ok"}])

    def test_future_dated_record_is_refused(self):
        rc, path = self.cli("--record-clearance", APOLLO, "--kind", "redteam_audit", "--by", VERONICA, "--utc", "2099-01-01T00:00:00Z")
        self.assertEqual(rc, 2)
        self.assertFalse(os.path.exists(path))

    def test_audit_and_append_and_rejections(self):
        rc, path = self.cli("--record-clearance", APOLLO, "--kind", "redteam_audit", "--by", VERONICA, "--utc", T0)
        self.assertEqual(rc, 0)
        rc, _ = self.cli("--record-clearance", ATHENA, "--kind", "redteam_audit", "--by", "J.A.R.V.I.S", "--utc", hour(1))
        self.assertEqual(rc, 0)
        self.assertEqual([r["bot"] for r in jl(path)], [APOLLO, ATHENA])
        self.assertEqual(self.cli("--record-clearance", "NOT.A.BOT", "--kind", "redteam_audit", "--by", "x")[0], 2)
        self.assertEqual(self.cli("--record-clearance", APOLLO, "--by", "x")[0], 2)                       # no --kind
        self.assertEqual(self.cli("--record-clearance", APOLLO, "--kind", "redteam_audit", "--by", " , ")[0], 2)
        self.assertEqual(self.cli("--record-clearance", APOLLO, "--kind", "redteam_audit", "--by", "x", "--utc", "garbage")[0], 2)
        self.assertEqual(len(jl(path)), 2)
        self.assertFalse([n for n in os.listdir(self.d) if n.endswith(".tmp")])

    def test_cli_record_lifts_a_halt_end_to_end(self):
        dk = halt_desk(self.d)
        rc = qmain(["--record-clearance", APOLLO, "--kind", "halt_clearance", "--by", "%s,%s" % (KAREN, VERONICA),
                      "--clearances", dk.paths["clearances"], "--utc", hour(1)])
        self.assertEqual(rc, 0)
        self.assertEqual(bot(dk.run(hour(2)))["tier"], "TIER_0")


if __name__ == "__main__":
    unittest.main()
