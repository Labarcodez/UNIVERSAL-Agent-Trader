#!/usr/bin/env python3
"""Tests for ops/trade_engine.py (the rule-free paper engine), ops/edge_analytics.py and the ops helpers (stdlib unittest).

Every test runs inside tempfile.TemporaryDirectory(); the live paper-trade-book.csv, execution_log.json and live-marks.json
are never written (verified by sha256 before/after).

    python3 claude/ops/test_desk_engine.py -v
"""
import csv, hashlib, json, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import trade_engine as TE  # noqa: E402
import edge_analytics as EA  # noqa: E402
import pipeline_status as PS  # noqa: E402
import sync_live_dashboard as SYNC  # noqa: E402
import datetime as dt  # noqa: E402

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


def leaderboard():
    """Minimal bot_leaderboard.json (edge_analytics reads the bot list from it)."""
    return {"schema_version": "1.0", "queue": "bot_leaderboard", "rev": 1,
            "bots": [{"name": n, "kind": "active_bot", "batches": b} for n, b in TE.ALPHA.items()]}


class Sandbox:
    def __init__(self, d):
        self.d = d
        self.book = os.path.join(d, "paper-trade-book.csv")
        self.lb = os.path.join(d, "bot_leaderboard.json")
        self.log = os.path.join(d, "execution_log.json")
        self.marks = os.path.join(d, "live-marks.json")
        self.jp = os.path.join(d, "trade-journal.jsonl")
        with open(self.book, "w", newline="") as f:
            f.write(",".join(TE.BOOK_HEADER) + "\n")
        jdump(leaderboard(), self.lb)
        jdump({"schema_version": "1.0", "queue": "execution_log", "updated_utc": "2026-12-11T23:33:43Z", "rev": 2,
               "mode": "PAPER_ONLY", "stage": 5, "writers": ["H.O.M.E.R"], "consumers": ["K.A.R.E.N", "J.A.R.V.I.S"], "items": []}, self.log)
        self.set_marks({})

    def set_marks(self, quotes, as_of="2026-12-14T15:00:00Z"):
        crypto = [{"symbol": s, "bid": str(b), "ask": str(a), "mark": str((b + a) / 2)} for s, (b, a) in quotes.items() if s.endswith("-USD")]
        eq = [{"symbol": s, "bid": str(b), "ask": str(a)} for s, (b, a) in quotes.items() if not s.endswith("-USD")]
        jdump({"as_of_utc": as_of, "open_positions": [], "reference_quotes": {"crypto": crypto, "equity_etf": eq}}, self.marks)

    def cli(self, *args):
        cmd = [sys.executable, os.path.join(HERE, "trade_engine.py")] + list(args)
        if args[0] in ("size-check", "open-paper", "close-paper", "check-stops"):
            cmd += ["--book-csv", self.book, "--exec-log-json", self.log]
        if args[0] in ("open-paper", "close-paper") and "--journal-jsonl" not in args:
            cmd += ["--journal-jsonl", self.jp]
        if args[0] == "size-check":
            cmd += ["--no-shadow"]
        if args[0] == "check-stops":
            cmd += ["--marks-json", self.marks]
        p = subprocess.run(cmd, capture_output=True, text=True)
        return p.returncode, json.loads(p.stdout)

    def journal(self, *args):
        p = subprocess.run([sys.executable, os.path.join(HERE, "trade_journal.py"), "--journal-jsonl", self.jp, "--book-csv", self.book, *args],
                           capture_output=True, text=True)
        return p.returncode, json.loads(p.stdout)

    def plan(self, bot, symbol, side, asset_class, tag, entry, stop, tp1, risk):
        code, out = self.journal("plan", "--bot", bot, "--symbol", symbol, "--side", side, "--asset-class", asset_class, "--strategy-tag", tag,
                                 "--entry", str(entry), "--stop", str(stop), "--tp1", str(tp1), "--risk-usd", str(risk), "--p-win", "0.45",
                                 "--thesis", "Test thesis with enough words to be a real reason for taking this trade today",
                                 "--expectation", "Moves toward the first target", "--invalidation", "Closes beyond the stop")
        assert code == 0, out
        return out["journal_id"]

    def open_(self, bot, symbol, side, asset_class, tag, entry, stop, tp1, spread, risk, opened=FIXED_NOW_ISO, jid=None):
        jid = jid or self.plan(bot, symbol, side, asset_class, tag, entry, stop, tp1, risk)
        return self.cli("open-paper", "--bot", bot, "--symbol", symbol, "--side", side, "--entry", str(entry), "--stop", str(stop),
                        "--tp1", str(tp1), "--spread-bps", str(spread), "--asset-class", asset_class, "--strategy-tag", tag,
                        "--risk-usd", str(risk), "--opened-utc", opened, "--journal-id", jid)

    def rows(self):
        with open(self.book, newline="") as fh:
            return list(csv.DictReader(fh))


def chk(risk=50.0, rows=None, **kw):
    t = dict(bot="V.I.S.I.O.N", symbol="NVDA", side="long", entry=100.0, stop=99.0, tp1=103.0, spread_bps=4.0,
             asset_class="equity", strategy_tag="VI-ORB")
    t.update(kw)
    return TE.size_check(t["bot"], t["symbol"], t["side"], t["entry"], t["stop"], t["tp1"], t["spread_bps"],
                         t["asset_class"], t["strategy_tag"], rows or [], risk_usd=risk)


AVAX = dict(bot="A.P.O.L.L.O", symbol="AVAX-USD", side="long", entry=5.70, stop=5.60, tp1=5.95, spread_bps=3.7,
            asset_class="crypto", strategy_tag="AP-CRYPTO")


class SizingHasNoRules(unittest.TestCase):
    def test_bot_chooses_risk_and_nothing_caps_it(self):
        for risk in (1.0, 50.0, 400.0, 5000.0):
            r = chk(risk=risk)
            self.assertEqual(r["decision"], "PASS", r["reasons"])
            self.assertAlmostEqual(r["risk_usd"], risk, delta=max(0.05, risk * 0.001))
        self.assertGreater(chk(risk=5000.0)["notional_usd"], 10000)          # bigger than the whole reference bankroll: still booked

    def test_the_old_rules_are_gone(self):
        wide = chk(entry=140.0, stop=139.9, tp1=140.5, spread_bps=90.0, asset_class="crypto", bot="A.P.O.L.L.O", strategy_tag="AP-CRYPTO")
        self.assertEqual(wide["decision"], "PASS")                            # 0.07% stop, 90 bps spread, net R:R below 1
        self.assertLess(wide["net_rr_tp1"], 1.5)
        self.assertGreater(wide["cost_drag_pct"], 20)
        short = chk(side="short", entry=140.0, stop=142.0, tp1=134.0, asset_class="crypto", bot="A.P.O.L.L.O", strategy_tag="AP-CRYPTO")
        self.assertEqual(short["decision"], "PASS")                           # crypto short, equity short without a shortable flag: both fine
        self.assertEqual(chk(side="short", stop=101.0, tp1=97.0)["decision"], "PASS")
        self.assertEqual(chk(entry=0.4, stop=0.39, tp1=0.43)["decision"], "PASS")   # sub-dollar price
        self.assertEqual(chk(strategy_tag="my-own-idea-v2")["batch"], "VI-ORB")      # free-form tag booked under the bot's batch
        book = [mkrow(id="VI-001", status="open", symbol="NVDA")]
        self.assertEqual(chk(rows=book)["decision"], "PASS")                  # same name twice, no duplicate rule
        self.assertFalse(any(hasattr(TE, n) for n in ("HARD_CAP", "TIER_MULT", "MIN_NET_RR_TP1", "SPREAD_CAP_BPS", "desk_tripwires", "gate_fit")))

    def test_sizing_arithmetic_and_cost_facts(self):
        r = chk(risk=100.0, entry=100.0, stop=98.0, tp1=106.0, spread_bps=10.0, asset_class="crypto", bot="A.P.O.L.L.O", strategy_tag="AP-CRYPTO")
        cost = 100.0 * (10.0 + 10.0) / 1e4
        self.assertAlmostEqual(r["qty"], 100.0 / (2.0 + cost), places=3)
        self.assertEqual(r["round_trip_cost_bps"], 20.0)
        self.assertAlmostEqual(r["facts"]["cost_drag_pct_of_risk"], 100 * cost / 2.0, places=2)
        self.assertAlmostEqual(r["net_rr_tp1"], (6.0 - cost) / (2.0 + cost), places=3)
        self.assertAlmostEqual(r["facts"]["risk_pct_of_bankroll"], 1.0, places=2)
        self.assertNotIn("warnings", r)

    def test_options_whole_contracts_at_least_one(self):
        r = chk(symbol="SPY261231C00600000", asset_class="option", strategy_tag="PA", bot="A.T.H.E.N.A", entry=2.0, stop=0.0, tp1=6.0, spread_bps=100, risk=500)
        self.assertEqual((r["decision"], r["qty"]), ("PASS", float(int(500 // (2.0 * (1 + 0.011) * 100)))))
        small = chk(symbol="SPY261231C00600000", asset_class="option", strategy_tag="PA", bot="A.T.H.E.N.A", entry=2.0, stop=0.0, tp1=6.0, spread_bps=100, risk=20)
        self.assertEqual((small["decision"], small["qty"]), ("PASS", 1.0)); self.assertTrue(small["notes"])

    def test_data_validity_still_refuses(self):
        for kw in (dict(stop=101.0), dict(entry=float("nan")), dict(tp1=float("inf")), dict(stop=float("nan")), dict(spread_bps=float("nan")),
                   dict(asset_class="forex"), dict(bot="NOBODY"), dict(risk=0), dict(risk=-5), dict(risk=float("nan")), dict(risk=None),
                   dict(spread_bps=-1), dict(entry=0.0, stop=-1, tp1=1), dict(side="sideways")):
            self.assertEqual(chk(**kw)["decision"], "VETO", kw)
        self.assertTrue(any("finite" in r for r in chk(entry=float("nan"))["reasons"]))
        self.assertEqual(chk(side="short", stop=99.0, tp1=97.0)["decision"], "VETO")   # short with the stop below entry


class T5EndToEnd(unittest.TestCase):
    def test_open_check_close_analytics(self):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            # a ticket that cannot be booked is refused and writes nothing
            code, out = sb.cli("open-paper", "--bot", "A.P.O.L.L.O", "--symbol", "AVAX-USD", "--side", "long", "--entry", "5.70",
                               "--stop", "5.80", "--tp1", "5.95", "--spread-bps", "3.7", "--asset-class", "crypto",
                               "--strategy-tag", "AP-CRYPTO", "--risk-usd", "20", "--journal-id", "TJ-NOPE")
            self.assertEqual((code, out["result"]), (2, "REFUSED"))
            self.assertEqual(sb.rows(), [])

            code, out = sb.open_("A.P.O.L.L.O", "AVAX-USD", "long", "crypto", "AP-CRYPTO", 5.70, 5.60, 5.95, 3.7, 20, opened="2026-12-12T03:00:00Z")
            self.assertEqual((code, out["result"], out["trade_id"]), (0, "OPENED", "AP-001"), out)
            with open(sb.book) as f:
                self.assertEqual(f.readline().strip().split(","), TE.BOOK_HEADER)
            row = sb.rows()[0]
            self.assertEqual((row["batch"], row["asset_class"], row["side"], row["status"]), ("AP-CRYPTO", "crypto", "long", "open"))
            self.assertAlmostEqual(float(row["entry"]), 5.70 * 1.0005, places=8)
            self.assertNotIn("time_stop_utc", row["reason"])                  # no default time stop
            log = jload(sb.log)
            self.assertEqual((log["rev"], log["items"][0]["event"], log["items"][0]["trade_id"]), (3, "entry", "AP-001"))
            qty = float(row["qty"])

            # check-stops: hold, stop breach, TP1 hit, missing mark. No time stop was set, so a day later it still holds.
            sb.set_marks({"AVAX-USD": (5.75, 5.751)})
            self.assertEqual(sb.cli("check-stops", "--now-utc", "2026-12-12T04:00:00Z")[1]["positions"][0]["action"], "HOLD")
            sb.set_marks({"AVAX-USD": (5.599, 5.601)})
            out = sb.cli("check-stops", "--now-utc", "2026-12-12T04:00:00Z")[1]
            self.assertEqual(out["alerts"][0]["flags"], ["STOP_BREACH"]); self.assertTrue(out["action_required"])
            sb.set_marks({"AVAX-USD": (5.96, 5.961)})
            self.assertEqual(sb.cli("check-stops", "--now-utc", "2026-12-12T04:00:00Z")[1]["alerts"][0]["flags"], ["TP1_HIT"])
            sb.set_marks({"AVAX-USD": (5.75, 5.751)}, as_of="2026-12-13T03:00:00Z")
            self.assertEqual(sb.cli("check-stops", "--now-utc", "2026-12-13T03:00:01Z")[1]["positions"][0]["flags"], [])
            sb.set_marks({})
            self.assertEqual(sb.cli("check-stops", "--now-utc", "2026-12-12T04:00:00Z")[1]["alerts"][0]["flags"], ["NO_MARK"])

            code, out = sb.cli("close-paper", "--trade-id", "AP-001", "--exit-price", "5.95", "--exit-reason", "TP1",
                               "--closed-utc", "2026-12-12T05:00:00Z")
            self.assertEqual(code, 0, out)
            exp = round((5.95 * 0.9995 - 5.70 * 1.0005) * qty, 2)
            self.assertEqual(out["pnl_usd"], exp); self.assertGreater(exp, 0)
            row = sb.rows()[0]
            self.assertEqual((row["status"], row["pnl_usd"], row["seq"]), ("closed", "%.2f" % exp, "1.0"))
            self.assertTrue(row["reason"].startswith("TP1 |"))
            self.assertEqual(jload(sb.log)["items"][1]["event"], "exit")
            with self.assertRaises(SystemExit):
                TE.main(["close-paper", "--trade-id", "AP-001", "--exit-price", "1", "--exit-reason", "BOGUS",
                         "--book-csv", sb.book, "--exec-log-json", sb.log])
            self.assertEqual(TE.main(["close-paper", "--trade-id", "AP-001", "--exit-price", "1", "--exit-reason", "STOP",
                                      "--book-csv", sb.book, "--exec-log-json", sb.log, "--journal-jsonl", sb.jp]), 1)  # already closed

            # a bot that loses five trades gets coaching flags (reflections are written so the journal never blocks the loop)
            syms = ["AMD", "MU", "AVGO", "META", "SHOP"]
            for i, s in enumerate(syms):
                code, out = sb.open_("V.I.S.I.O.N", s, "long", "equity", "VI-ORB", 100, 99, 103, 4, 15, opened="2026-12-14T14:3%d:00Z" % i)
                self.assertEqual(code, 0, out)
                tid = out["trade_id"]
                code, out = sb.cli("close-paper", "--trade-id", tid, "--exit-price", "99", "--exit-reason", "STOP", "--closed-utc", "2026-12-14T15:0%d:00Z" % i)
                self.assertEqual(code, 0, out)
                code, rf = sb.journal("reflect", "--trade-id", tid, "--thesis-verdict", "wrong", "--luck-or-skill", "mixed",
                                      "--what-happened", "Stopped out right away", "--what-worked", "Nothing worked here",
                                      "--what-went-wrong", "The opening range broke the other way", "--do-differently", "Wait for the second break",
                                      "--lesson", "A one percent stop on an opening range trade gets run over quickly")
                self.assertEqual(code, 0, rf)
            outp = os.path.join(d, "edge_analytics.json")
            self.assertEqual(EA.main(["--book-csv", sb.book, "--leaderboard-json", sb.lb, "--out", outp]), 0)
            ea = jload(outp)
            v = ea["slices"]["bot"]["V.I.S.I.O.N"]
            self.assertEqual((v["closed"], v["wins"], v["losses"], v["win_rate_pct"]), (5, 0, 5, 0.0))
            self.assertEqual(ea["overall"]["closed"], 6)
            self.assertEqual(ea["slices"]["bot"]["A.P.O.L.L.O"]["profit_factor"], None)
            flags = {(x["dimension"], x["key"]) for x in ea["coaching_flags"]}
            for k in [("bot", "V.I.S.I.O.N"), ("strategy_tag", "VI-ORB")]:
                self.assertIn(k, flags)
            self.assertNotIn(("bot", "A.P.O.L.L.O"), flags)

    def test_edge_analytics_clean_slate(self):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            outp = os.path.join(d, "ea.json")
            self.assertEqual(EA.main(["--book-csv", sb.book, "--leaderboard-json", sb.lb, "--out", outp]), 0)
            ea = jload(outp)
            self.assertTrue(ea["clean_slate"]); self.assertEqual(ea["coaching_flags"], [])
            self.assertEqual(set(ea["slices"]["bot"]), set(EA.BOTS))


def mkrow(**kw):
    base = dict(id="X-001", batch="VI-ORB", asset_class="stock", symbol="AAA", side="long", status="closed",
                opened_utc="2026-12-10T15:00:00Z", closed_utc="", entry="100", mark_or_exit="100", qty="1", pnl_usd="0",
                r="0", reason="open | tag=VI-ORB | bot=V.I.S.I.O.N | stop=99.0 | tp1=103.0 | risk_usd=1.00",
                pnl_pct="0", cum_pnl_usd="", seq="")
    base.update(kw)
    return base


def T(iso):
    return TE.parse_ts(iso)


class T5bEngineRegressions(unittest.TestCase):
    def test_time_stop_is_opt_in(self):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            jid = sb.plan("A.P.O.L.L.O", "AVAX-USD", "long", "crypto", "AP-CRYPTO", 5.70, 5.60, 5.95, 20)
            code, out = sb.cli("open-paper", "--bot", "A.P.O.L.L.O", "--symbol", "AVAX-USD", "--side", "long", "--entry", "5.70", "--stop", "5.60",
                               "--tp1", "5.95", "--spread-bps", "3.7", "--asset-class", "crypto", "--strategy-tag", "AP-CRYPTO", "--risk-usd", "20",
                               "--opened-utc", "2026-12-12T03:00:00Z", "--journal-id", jid, "--time-stop-hours", "6")
            self.assertEqual(code, 0, out)
            self.assertIn("time_stop_utc=2026-12-12T09:00:00Z", sb.rows()[0]["reason"])
            sb.set_marks({"AVAX-USD": (5.75, 5.751)}, as_of="2026-12-12T09:00:00Z")
            self.assertEqual(sb.cli("check-stops", "--now-utc", "2026-12-12T09:00:01Z")[1]["alerts"][0]["flags"], ["TIME_STOP"])

    def test_invalid_inputs_fail_cleanly_and_leave_book_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            jid = sb.plan("A.P.O.L.L.O", "AVAX-USD", "long", "crypto", "AP-CRYPTO", 5.70, 5.60, 5.95, 20)
            code, out = sb.open_("A.P.O.L.L.O", "AVAX-USD", "long", "crypto", "AP-CRYPTO", 5.70, 5.60, 5.95, 3.7, 20, opened="not-a-time", jid=jid)
            self.assertEqual(code, 1); self.assertIn("ISO-8601", out["error"]); self.assertEqual(sb.rows(), [])
            code, out = sb.open_("A.P.O.L.L.O", "AVAX-USD", "long", "crypto", "AP-CRYPTO", 5.70, 5.60, 5.95, 3.7, 20, opened="2026-12-14T16:00:00Z", jid=jid)
            self.assertEqual(code, 0, out)
            before = sha(sb.book)
            for bad in ("0", "-1", "nan", "inf"):
                code, out = sb.cli("close-paper", "--trade-id", "AP-001", "--exit-price", bad, "--exit-reason", "MANUAL")
                self.assertEqual(code, 1, bad); self.assertIn("exit-price", out["error"])
            code, out = sb.cli("close-paper", "--trade-id", "AP-001", "--exit-price", "5.8", "--exit-reason", "MANUAL", "--closed-utc", "2026-12-14T15:00:00Z")
            self.assertEqual(code, 1); self.assertIn("before opened_utc", out["error"])
            code, out = sb.cli("close-paper", "--trade-id", "AP-001", "--exit-price", "5.8", "--exit-reason", "MANUAL", "--closed-utc", "bogus")
            self.assertEqual(code, 1)
            self.assertEqual(sha(sb.book), before)

    def test_execution_log_collision_never_desyncs_book(self):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            log = jload(sb.log)
            log["items"].append({"id": "EX-AP-001-ENTRY", "event": "entry", "proposal_id": "OLD", "trade_id": "AP-001", "logged_utc": "2026-12-01T00:00:00Z"})
            jdump(log, sb.log)
            code, out = sb.open_("A.P.O.L.L.O", "AVAX-USD", "long", "crypto", "AP-CRYPTO", 5.70, 5.60, 5.95, 3.7, 20, opened="2026-12-14T16:00:00Z")
            self.assertEqual(code, 1); self.assertIn("execution_log already has", out["error"]); self.assertEqual(sb.rows(), [])
            log["items"] = []
            jdump(log, sb.log)
            self.assertEqual(sb.open_("A.P.O.L.L.O", "AVAX-USD", "long", "crypto", "AP-CRYPTO", 5.70, 5.60, 5.95, 3.7, 20, opened="2026-12-14T16:00:00Z")[0], 0)
            log = jload(sb.log); log["items"].append({"id": "EX-AP-001-EXIT", "event": "exit", "proposal_id": "OLD", "trade_id": "AP-001", "logged_utc": "2026-12-14T16:30:00Z"})
            jdump(log, sb.log)
            code, out = sb.cli("close-paper", "--trade-id", "AP-001", "--exit-price", "5.9", "--exit-reason", "MANUAL", "--closed-utc", "2026-12-14T17:00:00Z")
            self.assertEqual(code, 1); self.assertEqual(sb.rows()[0]["status"], "open")

    def test_short_equity_round_trip_math(self):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            code, out = sb.open_("V.I.S.I.O.N", "AMD", "short", "equity", "VI-ORB", 100, 101, 98, 4, 30)
            self.assertEqual(code, 0, out)                                    # no shortable flag exists any more
            row = sb.rows()[0]
            self.assertEqual((row["side"], float(row["entry"])), ("short", 99.95))
            qty = float(row["qty"])
            code, out = sb.cli("close-paper", "--trade-id", "VI-001", "--exit-price", "98", "--exit-reason", "TP1", "--closed-utc", "2026-12-14T17:00:00Z")
            self.assertEqual(code, 0, out)
            self.assertEqual(out["pnl_usd"], round((99.95 - 98 * 1.0005) * qty, 2)); self.assertGreater(out["pnl_usd"], 0)

    def test_check_stops_exact_boundaries_and_integrity_flags(self):
        now = T("2026-12-14T18:00:00Z")
        def marks(bid, ask, age=60, sym="AAA"):
            return {"as_of_utc": TE.iso(now - dt.timedelta(seconds=age)), "open_positions": [],
                    "reference_quotes": {"equity_etf": [{"symbol": sym, "bid": str(bid), "ask": str(ask)}], "crypto": []}}
        def flags(row, m, at=now):
            return TE.check_stops([row], m, at)["positions"][0]
        long_ = mkrow(id="VI-001", status="open", opened_utc="2026-12-14T15:00:00Z")
        self.assertEqual(flags(long_, marks(99.0, 99.1))["flags"], ["STOP_BREACH"])
        self.assertEqual(flags(long_, marks(99.01, 99.1))["action"], "HOLD")
        self.assertEqual(flags(long_, marks(103.0, 103.1))["flags"], ["TP1_HIT"])
        self.assertEqual(flags(long_, marks(102.99, 103.1))["action"], "HOLD")
        short = mkrow(id="VI-002", symbol="AAA", side="short", status="open", opened_utc="2026-12-14T15:00:00Z",
                      reason="open | tag=VI-ORB | bot=V.I.S.I.O.N | stop=101.0 | tp1=98.0 | risk_usd=1.00")
        self.assertEqual(flags(short, marks(100.9, 101.0))["flags"], ["STOP_BREACH"])
        self.assertEqual(flags(short, marks(97.9, 98.0))["flags"], ["TP1_HIT"])
        self.assertEqual(flags(short, marks(100.9, 100.99))["action"], "HOLD")
        self.assertEqual(flags(long_, marks(0, 0))["flags"], ["NO_MARK"])
        nostop = mkrow(id="VI-003", status="open", opened_utc="2026-12-14T15:00:00Z", reason="open | tag=VI-ORB | tp1=103")
        p = flags(nostop, marks(100, 100.1))
        self.assertIn("NO_STOP", p["flags"]); self.assertTrue(p["action"].startswith("P0 INTEGRITY"))
        res = TE.check_stops([long_], marks(100, 100.1, age=2 * 3600), now)
        self.assertIn("STALE_MARKS", res["positions"][0]["flags"]); self.assertTrue(res["marks_stale"])
        self.assertFalse(TE.check_stops([long_], marks(100, 100.1, age=600), now)["marks_stale"])
        self.assertFalse(TE.check_stops([], marks(100, 100.1, age=7200), now)["marks_stale"])

    def test_no_forced_flatten_and_no_default_time_stop(self):
        stock = mkrow(id="VI-001", status="open", opened_utc="2026-12-14T15:00:00Z")
        n = T("2026-12-16T21:30:00Z")                                          # two days later, after the close
        m = {"as_of_utc": TE.iso(n), "open_positions": [], "reference_quotes": {"equity_etf": [{"symbol": "AAA", "bid": "100", "ask": "100.1"}], "crypto": []}}
        self.assertEqual(TE.check_stops([stock], m, n)["positions"][0]["flags"], [])
        crypto = mkrow(id="AP-001", batch="AP-CRYPTO", asset_class="crypto", symbol="AVAX-USD", status="open", opened_utc="2026-12-10T15:00:00Z",
                       reason="open | tag=AP-CRYPTO | stop=99.0 | tp1=103.0 | risk_usd=1.00")
        m = {"as_of_utc": TE.iso(n), "open_positions": [], "reference_quotes": {"crypto": [{"symbol": "AVAX-USD", "bid": "100", "ask": "100.1"}], "equity_etf": []}}
        self.assertEqual(TE.check_stops([crypto], m, n)["positions"][0]["flags"], [])


class T5cOpsRegressions(unittest.TestCase):
    """edge_analytics / bus_write / pipeline_status / sync_live_dashboard regressions."""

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


class T6LiveFilesUntouched(unittest.TestCase):
    """Runs last (alphabetical class order T6) and compares to hashes taken at import."""
    def test_live_files_unchanged(self):
        for p in LIVE_FILES:
            self.assertEqual(sha(p), BEFORE[p], "live file mutated: " + p)


BEFORE = {p: sha(p) for p in LIVE_FILES}

if __name__ == "__main__":
    unittest.main(verbosity=2)
