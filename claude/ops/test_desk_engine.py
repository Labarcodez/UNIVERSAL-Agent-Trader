#!/usr/bin/env python3
"""Unit + end-to-end tests for ops/trade_engine.py and ops/edge_analytics.py (stdlib unittest).

Every test runs inside tempfile.TemporaryDirectory(); the live paper-trade-book.csv, execution_log.json,
bot_leaderboard.json and live-marks.json are never written (verified by sha256 before/after).

    python3 /workspace/jarvis-desk/ops/test_desk_engine.py -v
"""
import copy, csv, hashlib, json, os, subprocess, sys, tempfile, unittest
os.environ["DESK_MODE"] = "strict"      # these suites test the strict rulebook; the committed default is free

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import trade_engine as TE  # noqa: E402
import edge_analytics as EA  # noqa: E402
import pipeline_status as PS  # noqa: E402
import sync_live_dashboard as SYNC  # noqa: E402
import datetime as dt  # noqa: E402

# Deterministic desk clock for session-window checks: Mon 2026-12-14 11:00 ET / 09:00 MST (RL-1 regular session open).
FIXED_NOW_ISO = "2026-12-14T16:00:00Z"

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
        if args[0] == "size-check" and "--now-utc" not in args:
            cmd += ["--now-utc", FIXED_NOW_ISO]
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
                         t["asset_class"], t["strategy_tag"], rows or [], leaderboard(tiers), t.get("profile"), t.get("shortable", False),
                         now=t.get("now", TE.parse_ts(FIXED_NOW_ISO)))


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


def mkrow(**kw):
    base = dict(id="X-001", batch="VI-ORB", asset_class="stock", symbol="AAA", side="long", status="closed",
                opened_utc="2026-12-10T15:00:00Z", closed_utc="", entry="100", mark_or_exit="100", qty="1", pnl_usd="0",
                r="0", reason="open | tag=VI-ORB | bot=V.I.S.I.O.N | profile=RL-1 | stop=99.0 | tp1=103.0 | risk_usd=1.00",
                pnl_pct="0", cum_pnl_usd="", seq="")
    base.update(kw)
    return base


def T(iso):
    return TE.parse_ts(iso)


class T5bEngineRegressions(unittest.TestCase):
    """One regression test per bug fixed in the 2026-12-11 gap audit (trade_engine.py)."""

    def test_non_finite_inputs_are_vetoed_not_passed(self):
        # BUG: NaN/inf sailed through every '<' comparison and could PASS.
        for kw in (dict(entry=float("nan")), dict(tp1=float("inf")), dict(stop=float("nan")), dict(spread_bps=float("nan"))):
            out = chk(**kw)
            self.assertEqual(out["decision"], "VETO", kw)
            self.assertTrue(any("finite" in r for r in out["reasons"]))

    def test_rl1_entry_cutoff_and_weekend(self):
        # GAP: risk_policy.md 5.3 - RL-1 enters no new trades after 15:00 ET.
        self.assertEqual(chk(now=T("2026-12-14T20:00:00Z"))["decision"], "PASS")                  # 15:00:00 ET still allowed
        late = chk(now=T("2026-12-14T20:01:00Z"))                                                 # 15:01 ET
        self.assertEqual(late["decision"], "VETO"); self.assertTrue(any("cutoff" in r for r in late["reasons"]))
        wk = chk(now=T("2026-12-12T16:00:00Z"))                                                   # Saturday
        self.assertEqual(wk["decision"], "VETO"); self.assertTrue(any("weekends" in r for r in wk["reasons"]))
        # RL-X (24/7 crypto, H.E.R.M.E.S extended) is exempt from the regular-session window
        self.assertEqual(chk(now=T("2026-12-12T16:00:00Z"), **AVAX)["decision"], "PASS")
        hm = chk(now=T("2026-12-14T23:30:00Z"), bot="H.E.R.M.E.S", strategy_tag="HM-EXT")
        self.assertEqual((hm["decision"], hm["profile"]), ("PASS", "RL-X"))

    def test_tier1_daily_loss_halts_new_entries(self):
        # GAP: size-check enforced no daily-loss tripwire (risk_policy.md section 4).
        rows = [mkrow(id="VI-001", pnl_usd="-60.00", closed_utc="2026-12-14T15:00:00Z", seq="1", batch="VI-ORB"),
                mkrow(id="VI-002", symbol="BBB", pnl_usd="-45.00", closed_utc="2026-12-14T15:30:00Z", seq="2", batch="VI-ORB")]
        out = chk(rows=rows)
        self.assertEqual(out["decision"], "VETO"); self.assertTrue(any("Tier 1" in r for r in out["reasons"]))
        self.assertTrue(out["tripwires"]["tier1_halt"])
        # the same losses booked on the previous MT day do not halt today
        prev = [dict(r, closed_utc="2026-12-13T15:00:00Z") for r in rows]
        self.assertEqual(chk(rows=prev)["decision"], "PASS")
        # a close stamped after the evaluation clock is not history yet
        fut = [dict(r, closed_utc="2026-12-14T23:00:00Z") for r in rows]
        self.assertEqual(chk(rows=fut)["decision"], "PASS")
        # unrealized loss on an open position counts toward the day
        opn = [mkrow(id="VI-009", symbol="CCC", status="open", pnl_usd="-100.00", batch="VI-VWAP", reason="open | tag=VI-VWAP | stop=99 | risk_usd=0.50")]
        self.assertEqual(chk(rows=opn)["decision"], "VETO")

    def test_tier3_drawdown_halts_desk(self):
        rows = [mkrow(id="VI-001", pnl_usd="100.00", closed_utc="2026-11-01T15:00:00Z", seq="1"),
                mkrow(id="VI-002", symbol="BBB", pnl_usd="-650.00", closed_utc="2026-11-02T15:00:00Z", seq="2")]
        out = chk(rows=rows)
        self.assertEqual(out["decision"], "VETO"); self.assertTrue(any("Tier 3" in r for r in out["reasons"]))
        self.assertEqual(out["tripwires"]["drawdown_usd"], -650.0)

    def test_tier2_rolling_loss_halves_risk(self):
        rows = [mkrow(id="VI-001", pnl_usd="-130.00", closed_utc="2026-12-10T15:00:00Z", seq="1"),
                mkrow(id="VI-002", symbol="BBB", pnl_usd="-130.00", closed_utc="2026-12-11T15:00:00Z", seq="2")]
        out = chk(rows=rows)
        self.assertEqual(out["decision"], "PASS")
        self.assertTrue(out["tripwires"]["tier2_cut"])
        self.assertEqual(out["allowed_risk_usd"], 8.0)            # RL-1 Tier 1 base $16 halved
        self.assertTrue(any("Tier 2" in n for n in out["notes"]))

    def test_duplicate_symbol_is_canonical(self):
        # BUG: BTC / BTC-USD / BTCUSD and an option vs its underlying evaded the one-position-per-underlying rule.
        meta = "open | tag=AP-CRYPTO | stop=5 | risk_usd=5.00"
        book = [mkrow(id="AP-001", batch="AP-CRYPTO", asset_class="crypto", symbol="BTC-USD", status="open", reason=meta)]
        for sym in ("BTC", "BTC-USD", "BTCUSD", "BTC/USD"):
            out = chk(rows=book, **dict(AVAX, symbol=sym))
            self.assertTrue(any("duplicate" in r for r in out["reasons"]), sym)
        self.assertFalse(any("duplicate" in r for r in chk(rows=book, **AVAX)["reasons"]))   # AVAX is a different asset
        opt = [mkrow(id="PA-001", batch="PA", asset_class="option", symbol="SPY 261218C00600000", status="open",
                     reason="open | tag=PA | stop=1 | risk_usd=5.00")]
        out = chk(rows=opt, symbol="SPY")
        self.assertTrue(any("duplicate" in r for r in out["reasons"]))

    def test_invalid_inputs_fail_cleanly_and_leave_book_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            args = ["open-paper", "--bot", "A.P.O.L.L.O", "--symbol", "AVAX-USD", "--side", "long", "--entry", "5.70", "--stop", "5.60",
                    "--tp1", "5.95", "--spread-bps", "3.7", "--asset-class", "crypto", "--strategy-tag", "AP-CRYPTO", "--proposal-id", "PR-T"]
            code, out = sb.cli(*args, "--opened-utc", "not-a-time")        # BUG: AttributeError traceback (no JSON, exit 1 via crash)
            self.assertEqual(code, 1); self.assertIn("ISO-8601", out["error"]); self.assertEqual(sb.rows(), [])
            code, out = sb.cli(*args, "--opened-utc", "2026-12-14T16:00:00Z")
            self.assertEqual(code, 0, out)
            before = sha(sb.book)
            for bad in ("0", "-1", "nan", "inf"):
                code, out = sb.cli("close-paper", "--trade-id", "AP-001", "--exit-price", bad, "--exit-reason", "MANUAL")
                self.assertEqual(code, 1, bad); self.assertIn("exit-price", out["error"])
            code, out = sb.cli("close-paper", "--trade-id", "AP-001", "--exit-price", "5.8", "--exit-reason", "MANUAL",
                               "--closed-utc", "2026-12-14T15:00:00Z")      # before it opened
            self.assertEqual(code, 1); self.assertIn("before opened_utc", out["error"])
            code, out = sb.cli("close-paper", "--trade-id", "AP-001", "--exit-price", "5.8", "--exit-reason", "MANUAL", "--closed-utc", "bogus")
            self.assertEqual(code, 1)
            self.assertEqual(sha(sb.book), before)

    def test_execution_log_collision_never_desyncs_book(self):
        # BUG: book was written first; a duplicate execution_log id then raised AFTER the fill, leaving book != log.
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            log = jload(sb.log)
            log["items"].append({"id": "EX-AP-001-ENTRY", "event": "entry", "proposal_id": "OLD", "trade_id": "AP-001", "logged_utc": "2026-12-01T00:00:00Z"})
            jdump(log, sb.log)
            args = ["open-paper", "--bot", "A.P.O.L.L.O", "--symbol", "AVAX-USD", "--side", "long", "--entry", "5.70", "--stop", "5.60",
                    "--tp1", "5.95", "--spread-bps", "3.7", "--asset-class", "crypto", "--strategy-tag", "AP-CRYPTO", "--proposal-id", "PR-T",
                    "--opened-utc", "2026-12-14T16:00:00Z"]
            code, out = sb.cli(*args)
            self.assertEqual(code, 1); self.assertIn("execution_log already has", out["error"]); self.assertEqual(sb.rows(), [])
            # same for close: log already has the EXIT id -> row stays open
            log["items"] = []
            jdump(log, sb.log)
            self.assertEqual(sb.cli(*args)[0], 0)
            log = jload(sb.log); log["items"].append({"id": "EX-AP-001-EXIT", "event": "exit", "proposal_id": "OLD", "trade_id": "AP-001", "logged_utc": "2026-12-14T16:30:00Z"})
            jdump(log, sb.log)
            code, out = sb.cli("close-paper", "--trade-id", "AP-001", "--exit-price", "5.9", "--exit-reason", "MANUAL", "--closed-utc", "2026-12-14T17:00:00Z")
            self.assertEqual(code, 1); self.assertEqual(sb.rows()[0]["status"], "open")

    def test_short_equity_round_trip_math(self):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            base = ["--bot", "V.I.S.I.O.N", "--symbol", "AMD", "--side", "short", "--entry", "100", "--stop", "101", "--tp1", "98",
                    "--spread-bps", "4", "--asset-class", "equity", "--strategy-tag", "VI-ORB"]
            code, out = sb.cli("open-paper", *base, "--proposal-id", "PR-S", "--opened-utc", FIXED_NOW_ISO)
            self.assertEqual((code, out["size_check"]["reasons"]), (2, ["equity short requires venue-confirmed shortable: true (pass --shortable)"]))
            code, out = sb.cli("open-paper", *base, "--shortable", "--proposal-id", "PR-S", "--opened-utc", FIXED_NOW_ISO)
            self.assertEqual(code, 0, out)
            row = sb.rows()[0]
            self.assertEqual((row["side"], float(row["entry"])), ("short", 99.95))           # sells 5 bps below the reference
            qty = float(row["qty"])
            code, out = sb.cli("close-paper", "--trade-id", "VI-001", "--exit-price", "98", "--exit-reason", "TP1", "--closed-utc", "2026-12-14T17:00:00Z")
            self.assertEqual(code, 0, out)
            self.assertEqual(out["pnl_usd"], round((99.95 - 98 * 1.0005) * qty, 2))         # buys back 5 bps ABOVE the reference
            self.assertGreater(out["pnl_usd"], 0)
            code, out = sb.cli("open-paper", *base, "--shortable", "--proposal-id", "PR-S2", "--opened-utc", FIXED_NOW_ISO)
            code, out = sb.cli("close-paper", "--trade-id", "VI-002", "--exit-price", "101", "--exit-reason", "STOP", "--closed-utc", "2026-12-14T17:30:00Z")
            self.assertLess(out["pnl_usd"], 0)
            self.assertAlmostEqual(out["r"], out["pnl_usd"] / float(TE.parse_meta(sb.rows()[1]["reason"].split("exit_ref")[0] + sb.rows()[1]["reason"].split("exit_ref=101.0 |")[-1])["risk_usd"]), places=2)

    def test_check_stops_exact_boundaries_and_integrity_flags(self):
        now = T("2026-12-14T18:00:00Z")                                   # 13:00 ET
        def marks(bid, ask, age=60, sym="AAA"):
            return {"as_of_utc": TE.iso(now - dt.timedelta(seconds=age)), "open_positions": [],
                    "reference_quotes": {"equity_etf": [{"symbol": sym, "bid": str(bid), "ask": str(ask)}], "crypto": []}}
        def flags(row, m, at=now):
            return TE.check_stops([row], m, at)["positions"][0]
        long_ = mkrow(id="VI-001", status="open", opened_utc="2026-12-14T15:00:00Z")
        self.assertEqual(flags(long_, marks(99.0, 99.1))["flags"], ["STOP_BREACH"])          # exactly at the stop = breached
        self.assertEqual(flags(long_, marks(99.01, 99.1))["action"], "HOLD")
        self.assertEqual(flags(long_, marks(103.0, 103.1))["flags"], ["TP1_HIT"])            # exactly at TP1 = hit
        self.assertEqual(flags(long_, marks(102.99, 103.1))["action"], "HOLD")
        short = mkrow(id="VI-002", symbol="AAA", side="short", status="open", opened_utc="2026-12-14T15:00:00Z",
                      reason="open | tag=VI-ORB | bot=V.I.S.I.O.N | profile=RL-1 | stop=101.0 | tp1=98.0 | risk_usd=1.00")
        self.assertEqual(flags(short, marks(100.9, 101.0))["flags"], ["STOP_BREACH"])         # shorts exit on the ASK
        self.assertEqual(flags(short, marks(97.9, 98.0))["flags"], ["TP1_HIT"])
        self.assertEqual(flags(short, marks(100.9, 100.99))["action"], "HOLD")
        # zero / negative quote is a feed fault, not a price (BUG: 0 would read as a stop breach / TP1)
        self.assertEqual(flags(long_, marks(0, 0))["flags"], ["NO_MARK"])
        # GAP: an open position without a protective stop is an integrity breaker
        nostop = mkrow(id="VI-003", status="open", opened_utc="2026-12-14T15:00:00Z", reason="open | tag=VI-ORB | profile=RL-1 | tp1=103")
        p = flags(nostop, marks(100, 100.1))
        self.assertIn("NO_STOP", p["flags"]); self.assertTrue(p["action"].startswith("P0 INTEGRITY"))
        # GAP: stale marks (> one missed hourly cycle) must not be trusted for stops
        res = TE.check_stops([long_], marks(100, 100.1, age=2 * 3600), now)
        self.assertIn("STALE_MARKS", res["positions"][0]["flags"]); self.assertTrue(res["marks_stale"]); self.assertTrue(res["action_required"])
        self.assertFalse(TE.check_stops([long_], marks(100, 100.1, age=600), now)["marks_stale"])
        self.assertFalse(TE.check_stops([], marks(100, 100.1, age=7200), now)["marks_stale"])   # nothing open: nothing to protect

    def test_check_stops_eod_flatten_rl1_only(self):
        # GAP: RL-1 intraday positions must be flat by 15:55 ET (13:55 MST) / may not be held past their session.
        rl1 = mkrow(id="VI-001", status="open", opened_utc="2026-12-14T15:00:00Z")
        def run(row, iso):
            n = T(iso)
            m = {"as_of_utc": TE.iso(n), "open_positions": [], "reference_quotes": {"equity_etf": [{"symbol": row["symbol"], "bid": "100", "ask": "100.1"}], "crypto": []}}
            return TE.check_stops([row], m, n)["positions"][0]
        self.assertEqual(run(rl1, "2026-12-14T20:54:00Z")["flags"], [])                      # 15:54 ET
        p = run(rl1, "2026-12-14T20:55:00Z")                                                 # 15:55 ET
        self.assertEqual((p["flags"], p["action"]), (["EOD_FLATTEN"], "CLOSE EOD_FLATTEN"))
        self.assertEqual(run(rl1, "2026-12-15T15:00:00Z")["flags"], ["EOD_FLATTEN"])         # held overnight
        rlx = mkrow(id="HM-001", batch="HM-EXT", status="open", opened_utc="2026-12-14T15:00:00Z",
                    reason="open | tag=HM-EXT | profile=RL-X | stop=99.0 | tp1=103.0 | risk_usd=1.00")
        self.assertEqual(run(rlx, "2026-12-15T15:00:00Z")["flags"], [])
        crypto = mkrow(id="AP-001", batch="AP-CRYPTO", asset_class="crypto", symbol="AVAX-USD", status="open", opened_utc="2026-12-14T15:00:00Z",
                       reason="open | tag=AP-CRYPTO | profile=RL-X | stop=99.0 | tp1=103.0 | risk_usd=1.00")
        n = T("2026-12-14T21:00:00Z")
        m = {"as_of_utc": TE.iso(n), "open_positions": [], "reference_quotes": {"crypto": [{"symbol": "AVAX-USD", "bid": "100", "ask": "100.1"}], "equity_etf": []}}
        self.assertEqual(TE.check_stops([crypto], m, n)["positions"][0]["flags"], [])


class T5cOpsRegressions(unittest.TestCase):
    """edge_analytics / bus_write / pipeline_status / sync_live_dashboard / jarvis_gate regressions."""

    def test_edge_analytics_edge_cases(self):
        one_win = [mkrow(id="VI-001", pnl_usd="12.00", r="1.2", seq="1", closed_utc="2026-12-14T16:00:00Z")]
        m = EA.metrics(one_win)
        self.assertEqual((m["closed"], m["profit_factor"], m["pf_note"], m["payoff_ratio"], m["win_rate_pct"]), (1, None, "no losses yet", None, 100.0))
        one_loss = EA.metrics([mkrow(id="VI-001", pnl_usd="-8.00", r="-0.8", seq="1")])
        self.assertEqual((one_loss["profit_factor"], one_loss["losses"], one_loss["expectancy_r"]), (0.0, 1, -0.8))
        be = EA.metrics([mkrow(id="VI-001", pnl_usd="0.00", r="0", seq="1")])
        self.assertEqual((be["breakeven"], be["wins"], be["losses"], be["profit_factor"], be["pf_note"]), (1, 0, 0, None, "no wins or losses"))
        zero = EA.metrics([])
        self.assertEqual((zero["closed"], zero["expectancy_usd"], zero["profit_factor"], zero["best_trade"], zero["max_drawdown_usd"]), (0, 0.0, None, None, 0.0))
        with tempfile.TemporaryDirectory() as d:                         # published JSON must not leak box-local absolute paths
            sb = Sandbox(d); outp = os.path.join(d, "ea.json")
            self.assertEqual(EA.main(["--book-csv", sb.book, "--leaderboard-json", sb.lb, "--out", outp]), 0)
            self.assertEqual(jload(outp)["sources"]["paper-trade-book.csv"], "paper-trade-book.csv")

    def test_bus_write_unknown_bot_is_an_error_not_a_fake_heartbeat(self):
        with tempfile.TemporaryDirectory() as d:
            hb = {"queue": "desk_heartbeat", "rev": 5, "updated_utc": "2026-12-11T00:00:00Z", "bots": [{"name": "J.A.R.V.I.S", "last_seen_utc": None, "status": "active"}]}
            jdump(hb, os.path.join(d, "desk_heartbeat.json"))
            env = dict(os.environ, JARVIS_OPS_DIR=d)
            before = sha(os.path.join(d, "desk_heartbeat.json"))
            p = subprocess.run([sys.executable, os.path.join(HERE, "bus_write.py"), "heartbeat", "NOPE"], capture_output=True, text=True, env=env)
            self.assertEqual(p.returncode, 1); self.assertIn("unknown bot", p.stderr)
            self.assertEqual(sha(os.path.join(d, "desk_heartbeat.json")), before)      # rev / updated_by untouched
            p = subprocess.run([sys.executable, os.path.join(HERE, "bus_write.py"), "heartbeat", "J.A.R.V.I.S", "ok"], capture_output=True, text=True, env=env)
            self.assertEqual(p.returncode, 0, p.stderr)
            got = jload(os.path.join(d, "desk_heartbeat.json"))
            self.assertEqual((got["rev"], got["bots"][0]["last_note"]), (6, "ok")); self.assertTrue(got["bots"][0]["last_seen_utc"])

    def _signals(self, items):
        PS.errors.clear(); PS.warnings.clear()
        PS.validate_signals(items)
        return list(PS.errors), list(PS.warnings)

    def test_signal_validation_catches_malformed_and_crypto_shorts(self):
        base = dict(id="S1", created_utc="2026-12-11T23:00:00Z", ttl_utc="2026-12-12T23:00:00Z", source_bot="A.P.O.L.L.O", symbol="BTC-USD",
                    asset_class="crypto", status="watch", direction_bias="long")
        errs, warns = self._signals([base]); self.assertEqual((errs, warns), ([], []))
        errs, _ = self._signals([dict(base, direction_bias="short")]); self.assertTrue(any("crypto short" in e for e in errs))
        errs, _ = self._signals([dict(base, side="short")]); self.assertTrue(any("crypto short" in e for e in errs))
        errs, _ = self._signals([dict(base, ttl_utc="garbage")]); self.assertTrue(any("ttl_utc is not ISO" in e for e in errs))
        errs, _ = self._signals([dict(base, ttl_utc="2026-12-11T22:00:00Z")]); self.assertTrue(any("after created_utc" in e for e in errs))
        errs, _ = self._signals([dict(base, asset_class="forex")]); self.assertTrue(any("asset_class" in e for e in errs))
        errs, _ = self._signals([dict(base, symbol=" ")]); self.assertTrue(any("empty symbol" in e for e in errs))
        _, warns = self._signals([base, dict(base, id="S2")]); self.assertTrue(any("duplicate live signals" in w for w in warns))
        _, warns = self._signals([base, dict(base, id="S2", source_bot="H.E.R.M.E.S")]); self.assertEqual(warns, [])   # two bots may watch one name
        errs, _ = self._signals([dict(base, asset_class="stock", symbol="TSLA", direction_bias="short")]); self.assertEqual(errs, [])  # equity shorts are legal watches

    def test_schedule_is_lean_36_per_week_and_dst_aware(self):
        utc = dt.timezone.utc
        now = dt.datetime(2026, 12, 19, 13, 40, tzinfo=utc)                            # Sat 6:40 AM MST
        runs = PS.next_runs(now, 3)
        self.assertEqual([r["at_utc"] for r in runs], ["2026-12-19T16:00:00Z", "2026-12-19T22:00:00Z", "2026-12-20T03:00:00Z"])
        self.assertEqual([r["routine"] for r in runs], ["weekend", "weekend", "overnight"]); self.assertTrue(runs[0]["at_mt"].endswith("MST"))
        mon = PS.next_runs(dt.datetime(2026, 12, 21, 12, 0, tzinfo=utc), 7)             # Mon 5:00 AM MST
        self.assertEqual([r["at_mt"].split()[2] for r in mon], ["06:15", "07:45", "10:45", "13:45", "14:15", "20:00", "06:15"])
        self.assertEqual(PS.RUNS_PER_WEEK, 36)
        # spring-forward Sun 2027-03-14 and fall-back Sun 2026-11-01: wall-clock times stay put, UTC shifts
        self.assertEqual(PS.next_runs(dt.datetime(2027, 3, 14, 8, 0, tzinfo=utc), 1)[0]["at_utc"], "2027-03-14T15:00:00Z")   # 9:00 MDT
        self.assertEqual(PS.next_runs(dt.datetime(2026, 11, 1, 8, 0, tzinfo=utc), 1)[0]["at_utc"], "2026-11-01T16:00:00Z")   # 9:00 MST
        mdt = PS.next_runs(dt.datetime(2027, 7, 1, 12, 0, tzinfo=utc), 1)[0]
        self.assertTrue(mdt["at_mt"].endswith("MDT"))                                  # summer wall-clock label flips to MDT
        crons = {r["id"]: r["cron"] for r in PS.ROUTINES}
        self.assertEqual(crons, {"overnight": "0 20 * * *", "weekday": "15 6,14 * * 1-5",
                                 "intraday": "45 7,10,13 * * 1-5", "weekend": "0 9,15 * * 0,6"})
        # heartbeat staleness follows the schedule: Sat 6:40 AM MST, last due cycle is Fri 8:00 PM MST
        self.assertEqual(PS.last_due_run(now), dt.datetime(2026, 12, 19, 3, 0, tzinfo=utc))
        self.assertAlmostEqual(PS.heartbeat_stale_seconds(now) / 3600, 10.667 + 0.25, places=2)
        just_after = dt.datetime(2026, 12, 19, 16, 20, tzinfo=utc)                      # 20 min after Sat 9:00: not due yet
        self.assertEqual(PS.last_due_run(just_after), dt.datetime(2026, 12, 19, 3, 0, tzinfo=utc))

    def test_next_regular_session_is_computed_not_hardcoded(self):
        utc = dt.timezone.utc
        # BUG: pipeline_status published the literal 'Mon 2026-12-14 07:30 MST' forever.
        self.assertEqual(PS.next_regular_session(dt.datetime(2026, 12, 12, 1, 0, tzinfo=utc)), "Mon 2026-12-14 07:30 MST")   # Fri evening
        self.assertEqual(PS.next_regular_session(dt.datetime(2026, 12, 14, 15, 0, tzinfo=utc)), "open now (closes 14:00 MT / 16:00 ET)")
        self.assertEqual(PS.next_regular_session(dt.datetime(2026, 12, 15, 11, 0, tzinfo=utc)), "Tue 2026-12-15 07:30 MST")   # before the open
        self.assertEqual(PS.next_regular_session(dt.datetime(2026, 12, 25, 1, 0, tzinfo=utc)), "Mon 2026-12-28 07:30 MST")   # Fri 12/25 holiday

    def test_marks_info_tolerates_null_stop_distance(self):
        # BUG: min(key=dist_to_stop_pct) raised TypeError on None, crashing pipeline_status for every consumer.
        with tempfile.TemporaryDirectory() as d:
            jdump({"as_of_utc": "2026-12-14T16:00:00Z", "open_positions": [{"id": "A", "symbol": "X", "risk_usd": None, "dist_to_stop_pct": None},
                                                                         {"id": "B", "symbol": "Y", "risk_usd": "3.5", "dist_to_stop_pct": 0.8}]},
                  os.path.join(d, "live-marks.json"))
            old = PS.DESK
            PS.DESK = d; PS.errors.clear()
            try:
                info = PS.marks_info({"available": False})
            finally:
                PS.DESK = old
            self.assertEqual((info["open_risk_usd"], info["nearest_stop"]["id"]), (3.5, "B"))
            PS.errors.clear()

    def test_sync_contract_rejects_feeds_the_dashboard_cannot_render(self):
        good_sig = {"items": [{"id": "S", "symbol": "X", "asset_class": "stock", "source_bot": "V", "status": "watch", "ttl_utc": "2026-12-12T00:00:00Z"}], "updated_utc": "x"}
        self.assertEqual(SYNC.contract_errors("signals_queue.json", good_sig), [])
        bad = json.loads(json.dumps(good_sig)); del bad["items"][0]["ttl_utc"]
        self.assertTrue(any("ttl_utc" in e for e in SYNC.contract_errors("signals_queue.json", bad)))
        self.assertTrue(SYNC.contract_errors("live-marks.json", {"as_of_utc": "x", "reference_quotes": []}))
        lb = {"updated_utc": "x", "bots": [{"name": "B", "closed": 0, "open": 0, "win_rate_pct": 0, "total_pnl_usd": 0, "realized_pnl_usd": 0,
                                           "unrealized_pnl_usd": 0, "profit_factor": "n/a", "tier_label": "t", "risk_multiplier": 1, "desk_score": 50}]}
        self.assertTrue(any("profit_factor" in e for e in SYNC.contract_errors("bot_leaderboard.json", lb)))
        for src, dst in SYNC.JSON_FEEDS:                                               # every live feed currently satisfies the contract
            path = os.path.join(DESK, src)
            if os.path.exists(path):
                self.assertEqual(SYNC.contract_errors(dst, jload(path)), [], dst)

    def test_gate_catches_crypto_shorts_low_net_rr_cost_drag_and_nan(self):
        sys.path.insert(0, DESK)   # jarvis_gate.py lives in claude/, one level above ops/
        import jarvis_gate as G
        G.selftest()
        good = {"id": "T", "symbol": "SOL-USD", "side": "long", "entry": 50, "stop": 48.5, "tp1": 53, "qty": 10, "bid": 49.9, "ask": 50.1,
                "asset_class": "crypto"}
        self.assertEqual(G.check_ticket(good, {}, [], set())[0], "PASS")
        v, why, _ = G.check_ticket(dict(good, side="short", stop=51.5, tp1=47), {}, [], set())
        self.assertTrue(v == "BLOCK" and any("crypto short" in w for w in why), why)
        v, why, _ = G.check_ticket(dict(good, tp1=51.8), {}, [], set())             # ~1.2R gross
        self.assertTrue(v == "BLOCK" and any("net post-cost" in w for w in why), why)
        v, why, _ = G.check_ticket(dict(good, bid=48.6, ask=51.4), {"max_spread_pct": 10}, [], set())   # ~570 bps spread
        self.assertTrue(v == "BLOCK" and any("cost drag" in w for w in why), why)
        for bad in (float("nan"), float("inf")):
            self.assertEqual(G.check_ticket(dict(good, qty=bad), {}, [], set())[0], "BLOCK")


class T6LiveFilesUntouched(unittest.TestCase):
    """Runs last (alphabetical class order T6) and compares to hashes taken at import."""
    def test_live_files_unchanged(self):
        for p in LIVE_FILES:
            self.assertEqual(sha(p), BEFORE[p], "live file mutated: " + p)


BEFORE = {p: sha(p) for p in LIVE_FILES}

if __name__ == "__main__":
    unittest.main(verbosity=2)
