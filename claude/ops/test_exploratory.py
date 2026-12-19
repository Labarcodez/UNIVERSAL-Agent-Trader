#!/usr/bin/env python3
"""Tests for the --exploratory flag on size-check / open-paper (half risk, max 2 open, every other gate unchanged).

    python3 claude/ops/test_exploratory.py -v
"""
import os, sys, tempfile, unittest
os.environ["DESK_MODE"] = "strict"      # these suites test the strict rulebook; the committed default is free

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trade_engine as TE  # noqa: E402
from test_desk_engine import Sandbox, leaderboard  # noqa: E402

NOW = TE.parse_ts("2026-12-19T15:00:00Z")
OK = dict(bot="A.P.O.L.L.O", symbol="AVAX-USD", side="long", entry=5.70, stop=5.60, tp1=5.95, spread_bps=3.7,
          asset_class="crypto", strategy_tag="AP-CRYPTO")


def run(rows=None, tiers=None, exploratory=False, **kw):
    t = dict(OK); t.update(kw)
    return TE.size_check(t["bot"], t["symbol"], t["side"], t["entry"], t["stop"], t["tp1"], t["spread_bps"], t["asset_class"],
                         t["strategy_tag"], rows or [], leaderboard(tiers), None, False, now=NOW, exploratory=exploratory)


def open_row(sym, expl):
    reason = "open | tag=AP-CRYPTO | bot=A.P.O.L.L.O | profile=RL-X | stop=1.0 | tp1=2.0 | risk_usd=3.00" + (" | exploratory=1" if expl else "")
    return {"id": "X-" + sym, "batch": "AP-CRYPTO", "asset_class": "crypto", "symbol": sym, "side": "long", "status": "open",
            "opened_utc": "2026-12-19T14:00:00Z", "entry": "1.0", "qty": "1", "reason": reason}


class Exploratory(unittest.TestCase):
    def test_halves_risk_for_tier1_and_never_raises(self):
        base, ex = run(), run(exploratory=True)
        self.assertEqual((base["decision"], ex["decision"]), ("PASS", "PASS"))
        self.assertEqual(base["allowed_risk_usd"], 6.0); self.assertEqual(ex["allowed_risk_usd"], 3.0)
        self.assertLessEqual(ex["risk_usd"], 3.0); self.assertTrue(ex["exploratory"])
        t0 = run(tiers={"A.P.O.L.L.O": "TIER_0"}, exploratory=True)          # already 0.5x: unchanged, not lowered further
        self.assertEqual(t0["allowed_risk_usd"], 3.0)
        t3 = run(tiers={"A.P.O.L.L.O": "TIER_3"}, exploratory=True)          # 1.5x tier is capped to 0.5x
        self.assertEqual(t3["allowed_risk_usd"], 3.0)

    def test_every_other_gate_still_applies(self):
        self.assertEqual(run(exploratory=True, tp1=5.72)["decision"], "VETO")                   # net R:R
        self.assertEqual(run(exploratory=True, spread_bps=60.0)["decision"], "VETO")            # spread cap
        self.assertEqual(run(exploratory=True, stop=5.69)["decision"], "VETO")                  # stop band
        self.assertEqual(run(exploratory=True, side="short", stop=5.80, tp1=5.4)["decision"], "VETO")   # crypto short
        h = run(tiers={"A.P.O.L.L.O": "HALT"}, exploratory=True)                                 # HALT is not bypassed
        self.assertEqual(h["decision"], "VETO"); self.assertTrue(any("HALT" in r for r in h["reasons"]))

    def test_concurrent_cap(self):
        one = [open_row("AAVE-USD", True)]
        self.assertEqual(run(rows=one, exploratory=True)["decision"], "PASS")
        two = one + [open_row("UNI-USD", True)]
        r = run(rows=two, exploratory=True)
        self.assertEqual(r["decision"], "VETO"); self.assertTrue(any("exploratory concurrent cap 2" in x for x in r["reasons"]), r["reasons"])
        normal_two = [open_row("AAVE-USD", False), open_row("UNI-USD", False)]             # ordinary positions do not use the cap
        has = lambda r: any("exploratory concurrent cap" in x for x in r["reasons"])       # (other caps, e.g. Tier 1 max 2 per bot, may also bind)
        self.assertFalse(has(run(rows=normal_two, exploratory=True)))
        self.assertFalse(has(run(rows=two, exploratory=False)))                             # the cap applies only to exploratory tickets

    def test_open_paper_tags_the_book(self):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            args = ["--bot", "A.P.O.L.L.O", "--symbol", "AVAX-USD", "--side", "long", "--entry", "5.70", "--stop", "5.60", "--tp1", "5.95",
                    "--spread-bps", "3.7", "--asset-class", "crypto", "--strategy-tag", "AP-CRYPTO", "--proposal-id", "PR-T-1",
                    "--opened-utc", "2026-12-19T15:00:00Z"]
            code, out = sb.cli("open-paper", *args, "--exploratory")
            self.assertEqual((code, out["result"]), (0, "OPENED"), out)
            meta = TE.parse_meta(sb.rows()[0]["reason"])
            self.assertEqual(meta.get("exploratory"), "1"); self.assertLessEqual(float(meta["risk_usd"]), 3.0)
            code, out = sb.cli("open-paper", *[a if a != "AVAX-USD" else "LINK-USD" for a in args], "--proposal-id", "PR-T-2")
            self.assertEqual(code, 0)
            self.assertNotIn("exploratory", TE.parse_meta(sb.rows()[1]["reason"]))             # ordinary open is not tagged


if __name__ == "__main__":
    unittest.main()
