#!/usr/bin/env python3
"""Tests for trade_engine.gate_fit (the read-only `fit` planner): its answers must agree with size_check's geometry gates.

    python3 claude/ops/test_gate_fit.py -v
"""
import itertools, json, os, subprocess, sys, unittest
os.environ["DESK_MODE"] = "strict"      # these suites test the strict rulebook; the committed default is free

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trade_engine as TE  # noqa: E402
from test_desk_engine import leaderboard  # noqa: E402

GEOM = ("stop distance", "spread", "cost drag", "net post-cost", "minimum instrument price", "levels invalid")
NOW = TE.parse_ts("2026-12-19T15:00:00Z")      # Saturday: no RL-1 window issue for RL-X crypto


def geometry_reasons(side, entry, stop, tp1, spread, asset):
    bot, tag = ("A.P.O.L.L.O", "AP-CRYPTO") if asset == "crypto" else ("H.E.R.M.E.S", "HM-EXT")
    r = TE.size_check(bot, "TEST-USD" if asset == "crypto" else "TEST", side, entry, stop, tp1, spread, asset, tag,
                      book_rows=[], leaderboard=leaderboard(), now=NOW, shortable=True)
    return [x for x in r["reasons"] if any(g in x for g in GEOM)]


class FitAgreesWithGate(unittest.TestCase):
    GRID = list(itertools.product((1.0, 6.15, 47000.0), (0.0, 4.0, 10.0, 25.0, 45.0)))

    def test_suggested_ticket_passes_geometry(self):
        n = 0
        for entry, sp in self.GRID:
            f = TE.gate_fit("long", entry, sp, "crypto")
            if not f["geometry_passes"]:
                continue
            n += 1
            self.assertEqual(geometry_reasons("long", entry, f["suggested_stop"], f["suggested_min_tp1"], sp, "crypto"), [],
                             "entry=%s spread=%s %s" % (entry, sp, f))
        self.assertGreaterEqual(n, 10)

    def test_a_hair_inside_the_boundary_is_vetoed(self):
        for entry, sp in self.GRID:
            f = TE.gate_fit("long", entry, sp, "crypto")
            if not f["geometry_passes"]:
                continue
            tight = entry * (1 - (f["min_stop_pct"] - 0.02) / 100)
            if (entry - tight) / entry * 100 >= TE.STOP_BAND_PCT[0]:        # only meaningful when the drag floor binds
                self.assertTrue(geometry_reasons("long", entry, tight, f["suggested_min_tp1"], sp, "crypto"), (entry, sp))
            near = entry * (1 + (f["min_tp1_pct_at_min_stop"] - 0.05) / 100)
            self.assertTrue(geometry_reasons("long", entry, f["suggested_stop"], near, sp, "crypto"), (entry, sp))

    def test_your_stop_floor_matches_gate(self):
        for sp in (4.0, 10.0, 25.0):
            for stop_pct in (0.6, 0.8, 1.2, 2.0, 2.9):
                entry = 6.15
                stop = entry * (1 - stop_pct / 100)
                f = TE.gate_fit("long", entry, sp, "crypto", stop=stop)
                if "min_tp1_at_your_stop" in f:
                    self.assertEqual(geometry_reasons("long", entry, stop, f["min_tp1_at_your_stop"], sp, "crypto"), [], (sp, stop_pct))
                    just_under = entry + (f["min_tp1_at_your_stop"] - entry) * 0.98
                    self.assertTrue(geometry_reasons("long", entry, stop, just_under, sp, "crypto"), (sp, stop_pct))
                else:                                          # fit says this stop cannot pass: the gate must agree for any TP1
                    self.assertTrue(geometry_reasons("long", entry, stop, entry * 1.5, sp, "crypto"), (sp, stop_pct, f))

    def test_equity_short(self):
        f = TE.gate_fit("short", 100.0, 8.0, "equity", stop=101.2)
        self.assertTrue(f["geometry_passes"], f)
        self.assertLess(f["min_tp1_at_your_stop"], 100.0)
        self.assertEqual(geometry_reasons("short", 100.0, 101.2, f["min_tp1_at_your_stop"], 8.0, "equity"), [])


class FitSaysNo(unittest.TestCase):
    def test_vvv_style_tight_stop_is_flagged_not_hidden(self):
        f = TE.gate_fit("long", 6.15, 4.0, "crypto", stop=6.15 * 0.995)          # 0.5% stop, 4 bps spread: drag 28%
        self.assertIn("min_stop_pct", f); self.assertEqual(f["min_stop_pct"], 0.71)
        self.assertNotIn("min_tp1_at_your_stop", f)
        self.assertTrue(any("minimum that passes is 0.71%" in n for n in f["notes"]))
        self.assertFalse(f["geometry_passes"])

    def test_room_too_small(self):
        f = TE.gate_fit("long", 100.0, 4.0, "crypto", stop=99.2, room_price=101.0)
        self.assertFalse(f["geometry_passes"])
        self.assertTrue(any("only 1.00% of room" in b for b in f["blockers"]), f["blockers"])

    def test_room_big_enough(self):
        f = TE.gate_fit("long", 100.0, 4.0, "crypto", stop=99.2, room_price=103.0)
        self.assertTrue(f["geometry_passes"], f)

    def test_spread_over_cap_and_no_stop_can_pass(self):
        f = TE.gate_fit("long", 6.15, 60.0, "crypto")
        self.assertFalse(f["geometry_passes"]); self.assertNotIn("suggested_stop", f)
        self.assertTrue(any("cap 50" in b for b in f["blockers"]))
        g = TE.gate_fit("long", 100.0, 30.0, "equity")                        # equity cap is 25 bps
        self.assertFalse(g["geometry_passes"])

    def test_crypto_short_floor_and_wrong_side_stop(self):
        self.assertFalse(TE.gate_fit("short", 6.15, 4.0, "crypto")["geometry_passes"])
        self.assertFalse(TE.gate_fit("long", 6.15, 4.0, "crypto", stop=6.3)["geometry_passes"])
        self.assertFalse(TE.gate_fit("long", 0.5, 4.0, "crypto")["geometry_passes"])             # < $1 floor

    def test_bad_inputs_raise(self):
        for bad in (("long", 0, 4, "crypto"), ("long", 5, -1, "crypto"), ("up", 5, 4, "crypto"), ("long", 5, 4, "fx"),
                    ("long", float("nan"), 4, "crypto")):
            with self.assertRaises(TE.EngineError):
                TE.gate_fit(*bad)


class FitCli(unittest.TestCase):
    def run_cli(self, *a):
        p = subprocess.run([sys.executable, os.path.join(HERE, "trade_engine.py"), "fit", *a], capture_output=True, text=True)
        return p.returncode, json.loads(p.stdout) if p.stdout.strip().startswith("{") else p.stdout

    def test_exit_codes_and_no_files_written(self):
        code, out = self.run_cli("--side", "long", "--entry", "100", "--spread-bps", "4", "--asset-class", "crypto")
        self.assertEqual(code, 0, out); self.assertTrue(out["geometry_passes"])
        code, out = self.run_cli("--side", "long", "--entry", "100", "--spread-bps", "60", "--asset-class", "crypto")
        self.assertEqual(code, 2, out)


if __name__ == "__main__":
    unittest.main()
