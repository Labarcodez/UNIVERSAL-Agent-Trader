#!/usr/bin/env python3
"""Unit + end-to-end tests for ops/trade_engine.py and ops/edge_analytics.py (stdlib unittest).

Every test runs inside tempfile.TemporaryDirectory(); the live paper-trade-book.csv, execution_log.json,
bot_leaderboard.json and live-marks.json are never written (verified by sha256 before/after).

    python3 /workspace/jarvis-desk/ops/test_desk_engine.py -v
"""
import copy, csv, hashlib, json, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import trade_engine as TE  # noqa: E402
import edge_analytics as EA  # noqa: E402

LIVE_FILES = [os.path.join(DESK, "paper-trade-book.csv"), os.path.join(HERE, "execution_log.json"),
              os.path.join(HERE, "bot_leaderboard.json"), os.path.join(DESK, "live-marks.json")]


def jload(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def jdump(obj, p):
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


def sha(p):
    if not os.path.exists(p):
        return None
    with open(p, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def leaderboard(tiers=None):
    """Minimal bot_leaderboard.json with the live schema; tiers = {bot: TIER_x}."""
    tiers = tiers or {}
    bots = []
    for name, batches in TE.ALPHA.items():
        t = tiers.get(name, "TIER_1")
        bots.append({"name": name, "kind": "active_bot", "batches": batches, "tier": t,
                     "risk_multiplier": TE.TIER_MULT[t], "max_concurrent_positions": TE.TIER_MAX_POS[t],
                     "open_risk_budget_usd": TE.TIER_OPEN_RISK[t]})
    return {"schema_version": "1.0", "queue": "bot_leaderboard", "rev": 1, "bots": bots}


class Sandbox:
    def __init__(self, d, tiers=None):
        self.d = d
        self.book = os.path.join(d, "paper-trade-book.csv")
        self.lb = os.path.join(d, "bot_leaderboard.json")
        self.log = os.path.join(d, "execution_log.json")
        self.marks = os.path.join(d, "live-marks.json")
        with open(self.book, "w", newline="") as f:
            f.write(",".join(TE.BOOK_HEADER) + "\n")
        jdump(leaderboard(tiers), self.lb)
        jdump({"schema_version": "1.0", "queue": "execution_log", "updated_utc": "2026-12-11T23:33:43Z", "rev": 2,
                   "mode": "PAPER_ONLY", "stage": 5, "writers": ["H.O.M.E.R"], "consumers": ["K.A.R.E.N", "J.A.R.V.I.S"], "items": []},
              self.log)
        self.set_marks({})

    def set_marks(self, quotes, as_of="2026-12-14T15:00:00Z"):
        crypto = [{"symbol": s, "bid": str(b), "ask": str(a), "mark": str((b + a) / 2)} for s, (b, a) in quotes.items() if s.endswith("-USD")]
        eq = [{"symbol": s, "bid": str(b), "ask": str(a)} for s, (b, a) in quotes.items() if not s.endswith("-USD")]
        jdump({"as_of_utc": as_of, "open_positions": [], "reference_quotes": {"crypto": crypto, "equity_etf": eq}}, self.marks)

    def cli(self, *args):
        cmd = [sys.executable, os.path.join(HERE, "trade_engine.py")] + list(args)
        if args[0] in ("size-check", "open-paper", "close-paper", "check-stops"):
            cmd += ["--book-csv", self.book, "--leaderboard-json", self.lb, "--exec-log-json", self.log]
        if args[0] == "check-stops":
            cmd += ["--marks-json", self.marks]
        p = subprocess.run(cmd, capture_output=True, text=True)
        return p.returncode, json.loads(p.stdout)

    def rows(self):
        with open(self.book, newline="") as fh:
            return list(csv.DictReader(fh))


def chk(tiers=None, rows=None, **kw):
    t = dict(bot="V.I.S.I.O.N", symbol="NVDA", side="long", entry=100.0, stop=99.0, tp1=103.0, spread_bps=4.0,
             asset_class="equity", strategy_tag="VI-ORB")
    t.update(kw)
    return TE.size_check(t["bot"], t["symbol"], t["side"], t["entry"], t["stop"], t["tp1"], t["spread_bps"],
                         t["asset_class"], t["strategy_tag"], rows or [], leaderboard(tiers), t.get("profile"), t.get("shortable", False))


AVAX = dict(bot="A.P.O.L.L.O", symbol="AVAX-USD", side="long", entry=5.70, stop=5.60, tp1=5.95, spread_bps=3.7,
            asset_class="crypto", strategy_tag="AP-CRYPTO")


class T1CryptoShortVeto(unittest.TestCase):
    def test_crypto_short_hard_veto(self):
        r = chk(**dict(AVAX, side="short", stop=5.80, tp1=5.45))
        self.assertEqual(r["decision"], "VETO")
        self.assertTrue(any("crypto short HARD VETO" in x for x in r["reasons"]))

    def test_crypto_short_veto_even_at_tier3(self):
        r = chk(tiers={"A.P.O.L.L.O": "TIER_3"}, **dict(AVAX, side="short", stop=5.80, tp1=5.45))
        self.assertEqual(r["decision"], "VETO")


class T2CostDragVeto(unittest.TestCase):
    def test_orca_like_39pct_cost_drag(self):
        # ORCA-style: 26.13 bps spread + 10 bps slippage vs a tight 0.925% stop -> ~39% cost drag
        r = chk(**dict(AVAX, symbol="ORCA-USD", entry=2.00, stop=1.9815, tp1=2.10, spread_bps=26.13))
        self.assertEqual(r["decision"], "VETO")
        self.assertAlmostEqual(r["cost_drag_pct"], 39.06, places=2)
        self.assertAlmostEqual(r["round_trip_cost_bps"], 36.13, places=4)
        self.assertEqual(len(r["reasons"]), 1, r["reasons"])
        self.assertIn("cost drag", r["reasons"][0])

    def test_cost_drag_just_under_cap_passes(self):
        # 1.0% stop, 10 bps spread -> 20 bps round trip -> exactly 20.00% drag (cap is > 20%)
        r = chk(entry=100.0, stop=99.0, tp1=104.0, spread_bps=10.0)
        self.assertAlmostEqual(r["cost_drag_pct"], 20.0, places=6)
        self.assertEqual(r["decision"], "PASS", r["reasons"])


class T3NetRRVeto(unittest.TestCase):
    def test_net_rr_below_150(self):
        r = chk(tp1=101.2, spread_bps=5.0)  # (1.2-0.15)/(1+0.15) = 0.913
        self.assertEqual(r["decision"], "VETO")
        self.assertAlmostEqual(r["net_rr_tp1"], 0.913, places=3)
        self.assertTrue(any("net post-cost R:R" in x for x in r["reasons"]))

    def test_gross_2r_but_net_below_150(self):
        # gross 1.6R but costs push net to (1.6-0.3)/(1+0.3)=1.0 -> VETO
        r = chk(tp1=101.6, spread_bps=20.0)
        self.assertEqual(r["decision"], "VETO")
        self.assertAlmostEqual(r["net_rr_tp1"], 1.0, places=3)


class T4PassAndTierScaling(unittest.TestCase):
    def test_equity_tier1_pass(self):
        r = chk()
        self.assertEqual(r["decision"], "PASS", r["reasons"])
        self.assertEqual((r["tier"], r["risk_multiplier"], r["profile"]), ("TIER_1", 1.0, "RL-1"))
        self.assertEqual(r["allowed_risk_usd"], 16.0)
        self.assertAlmostEqual(r["cost_drag_pct"], 14.0, places=6)
        self.assertAlmostEqual(r["net_rr_tp1"], 2.509, places=3)
        self.assertEqual(r["qty"], 14.035)  # 16 / 1.14 floored to 4 dp
        self.assertAlmostEqual(r["notional_usd"], 1403.5, places=2)

    def test_equity_tier0_half(self):
        r = chk(tiers={"V.I.S.I.O.N": "TIER_0"})
        self.assertEqual((r["decision"], r["risk_multiplier"], r["allowed_risk_usd"]), ("PASS", 0.5, 8.0))
        self.assertEqual(r["qty"], 7.0175)

    def test_equity_tier2(self):
        r = chk(tiers={"V.I.S.I.O.N": "TIER_2"})
        self.assertEqual((r["decision"], r["risk_multiplier"], r["allowed_risk_usd"]), ("PASS", 1.25, 20.0))

    def test_equity_tier3_and_notional_clip(self):
        r = chk(tiers={"V.I.S.I.O.N": "TIER_3"})
        self.assertEqual((r["decision"], r["risk_multiplier"], r["allowed_risk_usd"]), ("PASS", 1.5, 24.0))
        self.assertEqual(r["qty"], 20.0)  # 21.0526 x $100 > $2,000 RL-1 max notional -> clipped
        self.assertLessEqual(r["notional_usd"], 2000.0)
        self.assertTrue(any("max notional" in n for n in r["notes"]))

    def test_halt_zero(self):
        r = chk(tiers={"V.I.S.I.O.N": "HALT"})
        self.assertEqual((r["decision"], r["risk_multiplier"], r["allowed_risk_usd"], r["qty"]), ("VETO", 0.0, 0.0, 0.0))
        self.assertTrue(any("HALT" in x for x in r["reasons"]))

    def test_crypto_pass_rlx_tiers(self):
        exp = {"TIER_0": 3.0, "TIER_1": 6.0, "TIER_2": 7.5, "TIER_3": 9.0}
        for tier, risk in exp.items():
            r = chk(tiers={"A.P.O.L.L.O": tier}, **AVAX)
            self.assertEqual(r["decision"], "PASS", (tier, r["reasons"]))
            self.assertEqual((r["profile"], r["allowed_risk_usd"], r["risk_multiplier"]), ("RL-X", risk, TE.TIER_MULT[tier]))
            per_unit = 0.10 + 5.70 * 13.7 / 1e4
            self.assertAlmostEqual(r["qty"], int(risk / per_unit * 1e4) / 1e4, places=4)
        self.assertAlmostEqual(chk(**AVAX)["qty"], 55.6539, places=4)

    def test_spread_caps(self):
        self.assertEqual(chk(spread_bps=25.0, stop=98.0, tp1=104)["decision"], "PASS")
        r = chk(spread_bps=25.5, stop=98.0, tp1=104)
        self.assertTrue(any("spread 25.50 bps > equity cap 25" in x for x in r["reasons"]), r["reasons"])
        r = chk(**dict(AVAX, spread_bps=51.0, stop=5.53, tp1=6.2))
        self.assertTrue(any("crypto cap 50" in x for x in r["reasons"]), r["reasons"])

    def test_stop_band_price_and_shorts(self):
        self.assertTrue(any("outside 0.50%-3.00%" in x for x in chk(stop=96.0, tp1=110)["reasons"]))
        self.assertTrue(any("shortable" in x for x in chk(side="short", stop=101, tp1=97)["reasons"]))
        self.assertEqual(chk(side="short", stop=101, tp1=97, shortable=True)["decision"], "PASS")
        self.assertTrue(any("$1.00 minimum" in x for x in chk(entry=0.9, stop=0.89, tp1=0.95, spread_bps=1)["reasons"]))

    def test_tag_and_bot_validation(self):
        self.assertTrue(any("not one of" in x for x in chk(strategy_tag="AP-CRYPTO")["reasons"]))
        self.assertTrue(any("unknown alpha bot" in x for x in chk(bot="T.O.N.Y")["reasons"]))
        self.assertEqual(chk(bot="P.L.A.T.O", strategy_tag="Track A")["batch"], "PL")

    def test_option_sizing_and_small_account(self):
        # $1.20 premium, 2% spread (200 bps), TP1 $2.00: per contract (1.20 + 1.20*0.021)*100 = 122.52 > $16 -> NOT-EXECUTABLE
        r = chk(bot="A.T.H.E.N.A", strategy_tag="PA", asset_class="option", symbol="SPY261218C00710000",
                entry=1.20, stop=0.60, tp1=2.00, spread_bps=200.0)
        self.assertEqual(r["decision"], "VETO")
        self.assertTrue(any("NOT-EXECUTABLE-SMALL-ACCOUNT" in x for x in r["reasons"]), r["reasons"])
        r = chk(bot="A.T.H.E.N.A", strategy_tag="PA", asset_class="option", symbol="XYZ",
                entry=0.10, stop=0.05, tp1=0.30, spread_bps=200.0)  # $0.002 spread, 10.2 per contract -> 1 contract
        self.assertEqual(r["decision"], "PASS", r["reasons"])
        self.assertEqual(r["qty"], 1.0)
        self.assertEqual(chk(bot="A.T.H.E.N.A", strategy_tag="PA", asset_class="option", side="short",
                             entry=0.10, stop=0.05, tp1=0.30, spread_bps=200.0)["decision"], "VETO")

    def test_exposure_caps_and_duplicates(self):
        open_row = {"id": "VI-001", "batch": "VI-ORB", "asset_class": "stock", "symbol": "NVDA", "status": "open",
                    "reason": "open | tag=VI-ORB | profile=RL-1 | stop=99.0 | tp1=103.0 | risk_usd=16.00"}
        r = chk(rows=[open_row])
        self.assertTrue(any("duplicate symbol" in x for x in r["reasons"]))
        r = chk(rows=[open_row, dict(open_row, id="VI-002", symbol="AMD")], symbol="MU")
        self.assertTrue(any("concurrent cap 2 reached" in x for x in r["reasons"]), r["reasons"])
        r = chk(rows=[dict(open_row, symbol="AMD", reason=open_row["reason"].replace("16.00", "20.00"))], symbol="MU")
        self.assertEqual(r["decision"], "PASS")
        self.assertEqual(r["allowed_risk_usd"], 12.0)  # bot tier budget $32 - $20 open
        self.assertTrue(any("clipped" in n for n in r["notes"]))


class T5EndToEnd(unittest.TestCase):
    def test_open_check_close_analytics(self):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            # VETO is refused and writes nothing
            code, out = sb.cli("open-paper", "--bot", "A.P.O.L.L.O", "--symbol", "AVAX-USD", "--side", "short", "--entry", "5.70",
                               "--stop", "5.80", "--tp1", "5.45", "--spread-bps", "3.7", "--asset-class", "crypto",
                               "--strategy-tag", "AP-CRYPTO", "--proposal-id", "PR-TEST-000")
            self.assertEqual((code, out["result"]), (2, "REFUSED"))
            self.assertEqual(sb.rows(), [])

            code, out = sb.cli("open-paper", "--bot", "A.P.O.L.L.O", "--symbol", "AVAX-USD", "--side", "long", "--entry", "5.70",
                               "--stop", "5.60", "--tp1", "5.95", "--spread-bps", "3.7", "--asset-class", "crypto",
                               "--strategy-tag", "AP-CRYPTO", "--proposal-id", "PR-TEST-001", "--opened-utc", "2026-12-12T03:00:00Z")
            self.assertEqual((code, out["result"], out["trade_id"]), (0, "OPENED", "AP-001"))
            with open(sb.book) as f:
                self.assertEqual(f.readline().strip().split(","), TE.BOOK_HEADER)
            row = sb.rows()[0]
            self.assertEqual((row["batch"], row["asset_class"], row["side"], row["status"]), ("AP-CRYPTO", "crypto", "long", "open"))
            self.assertAlmostEqual(float(row["entry"]), 5.70 * 1.0005, places=8)
            self.assertEqual(row["qty"], "55.6539")
            log = jload(sb.log)
            self.assertEqual((log["rev"], log["items"][0]["event"], log["items"][0]["trade_id"]), (3, "entry", "AP-001"))

            # check-stops: hold, stop breach, TP1 hit, 24h time stop, missing mark
            sb.set_marks({"AVAX-USD": (5.75, 5.751)})
            self.assertEqual(sb.cli("check-stops", "--now-utc", "2026-12-12T04:00:00Z")[1]["positions"][0]["action"], "HOLD")
            sb.set_marks({"AVAX-USD": (5.599, 5.601)})
            out = sb.cli("check-stops", "--now-utc", "2026-12-12T04:00:00Z")[1]
            self.assertEqual(out["alerts"][0]["flags"], ["STOP_BREACH"]); self.assertTrue(out["action_required"])
            sb.set_marks({"AVAX-USD": (5.96, 5.961)})
            self.assertEqual(sb.cli("check-stops", "--now-utc", "2026-12-12T04:00:00Z")[1]["alerts"][0]["flags"], ["TP1_HIT"])
            sb.set_marks({"AVAX-USD": (5.75, 5.751)})
            self.assertEqual(sb.cli("check-stops", "--now-utc", "2026-12-13T03:00:01Z")[1]["alerts"][0]["flags"], ["TIME_STOP"])
            sb.set_marks({})
            self.assertEqual(sb.cli("check-stops", "--now-utc", "2026-12-12T04:00:00Z")[1]["alerts"][0]["flags"], ["NO_MARK"])

            # close at TP1: exact net P&L after 5 bps entry + 5 bps exit slippage
            code, out = sb.cli("close-paper", "--trade-id", "AP-001", "--exit-price", "5.95", "--exit-reason", "TP1",
                               "--closed-utc", "2026-12-12T05:00:00Z")
            self.assertEqual(code, 0, out)
            exp = round((5.95 * 0.9995 - 5.70 * 1.0005) * 55.6539, 2)
            self.assertEqual(exp, 13.59)
            self.assertEqual(out["pnl_usd"], exp)
            row = sb.rows()[0]
            self.assertEqual((row["status"], row["pnl_usd"], row["seq"], row["cum_pnl_usd"]), ("closed", "13.59", "1.0", "13.59"))
            self.assertTrue(row["reason"].startswith("TP1 |"))
            self.assertAlmostEqual(float(row["r"]), 13.59 / float(TE.parse_meta(row["reason"])["risk_usd"]), places=3)
            self.assertEqual(jload(sb.log)["items"][1]["event"], "exit")
            with self.assertRaises(SystemExit):
                pass_ = TE.main(["close-paper", "--trade-id", "AP-001", "--exit-price", "1", "--exit-reason", "BOGUS",
                                 "--book-csv", sb.book, "--exec-log-json", sb.log])
            self.assertEqual(TE.main(["close-paper", "--trade-id", "AP-001", "--exit-price", "1", "--exit-reason", "STOP",
                                      "--book-csv", sb.book, "--exec-log-json", sb.log]), 1)  # already closed

            # five losing V.I.S.I.O.N ORB trades -> coaching flags
            syms = ["AMD", "MU", "AVGO", "META", "SHOP"]
            for i, s in enumerate(syms):
                code, out = sb.cli("open-paper", "--bot", "V.I.S.I.O.N", "--symbol", s, "--side", "long", "--entry", "100",
                                   "--stop", "99", "--tp1", "103", "--spread-bps", "4", "--asset-class", "equity",
                                   "--strategy-tag", "VI-ORB", "--proposal-id", "PR-TEST-1%02d" % i,
                                   "--opened-utc", "2026-12-14T14:3%d:00Z" % i)
                self.assertEqual(code, 0, out)
                code, out = sb.cli("close-paper", "--trade-id", out["trade_id"], "--exit-price", "99",
                                   "--exit-reason", "STOP", "--closed-utc", "2026-12-14T15:0%d:00Z" % i)
                exp = round((99 * 0.9995 - 100 * 1.0005) * 14.035, 2)
                self.assertEqual(out["pnl_usd"], exp)
            self.assertEqual(exp, -15.43)
            outp = os.path.join(d, "edge_analytics.json")
            self.assertEqual(EA.main(["--book-csv", sb.book, "--leaderboard-json", sb.lb, "--out", outp]), 0)
            ea = jload(outp)
            v = ea["slices"]["bot"]["V.I.S.I.O.N"]
            self.assertEqual((v["closed"], v["wins"], v["losses"], v["win_rate_pct"]), (5, 0, 5, 0.0))
            self.assertAlmostEqual(v["max_drawdown_usd"], -77.15, places=2)
            self.assertEqual(ea["slices"]["session_window"]["orb"]["closed"], 5)
            self.assertEqual(ea["slices"]["session_window"]["overnight_247"]["closed"], 1)  # 22:00 ET AVAX
            self.assertEqual(ea["slices"]["bot"]["A.P.O.L.L.O"]["profit_factor"], None)
            flags = {(x["dimension"], x["key"]): x for x in ea["coaching_flags"]}
            for k in [("bot", "V.I.S.I.O.N"), ("strategy_tag", "VI-ORB"), ("asset_class", "equity"), ("session_window", "orb")]:
                self.assertIn(k, flags)
                self.assertEqual(flags[k]["severity"], "HIGH")
                self.assertEqual(flags[k]["owners"], ["P.L.A.T.O", "K.A.R.E.N", "J.A.R.V.I.S"])
            self.assertNotIn(("bot", "A.P.O.L.L.O"), flags)
            self.assertEqual(ea["overall"]["closed"], 6)
            self.assertEqual(ea["overall"]["net_pnl_usd"], round(13.59 + 5 * -15.43, 2))

    def test_edge_analytics_clean_slate(self):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            outp = os.path.join(d, "ea.json")
            self.assertEqual(EA.main(["--book-csv", sb.book, "--leaderboard-json", sb.lb, "--out", outp]), 0)
            ea = jload(outp)
            self.assertTrue(ea["clean_slate"])
            self.assertEqual(ea["coaching_flags"], [])
            self.assertEqual(set(ea["slices"]["bot"]), set(EA.BOTS))
            self.assertEqual(set(ea["slices"]["session_window"]), set(EA.SESSIONS))


class T6LiveFilesUntouched(unittest.TestCase):
    """Runs last (alphabetical class order T6) and compares to hashes taken at import."""
    def test_live_files_unchanged(self):
        for p in LIVE_FILES:
            self.assertEqual(sha(p), BEFORE[p], "live file mutated: " + p)


BEFORE = {p: sha(p) for p in LIVE_FILES}

if __name__ == "__main__":
    unittest.main(verbosity=2)
