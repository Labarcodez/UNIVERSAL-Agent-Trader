#!/usr/bin/env python3
"""Tests for free mode (trade_engine), the trade journal and the learning loop. Every call passes its mode explicitly,
so this file does not depend on (or disturb) DESK_MODE when several suites run in one process."""
import json, math, os, random, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trade_engine as TE  # noqa: E402
import trade_journal as TJ  # noqa: E402
import learn as LN  # noqa: E402
from test_desk_engine import Sandbox  # noqa: E402

NOW = "2026-12-12T03:00:00Z"


def sc(**kw):
    t = dict(bot="A.P.O.L.L.O", symbol="SOL-USD", side="long", entry=140.0, stop=139.9, tp1=140.5, spread_bps=90.0,
             asset_class="crypto", strategy_tag="AP-CRYPTO")
    t.update(kw)
    return TE.size_check(t["bot"], t["symbol"], t["side"], t["entry"], t["stop"], t["tp1"], t["spread_bps"], t["asset_class"],
                         t["strategy_tag"], [], {}, None, False, now=TE.parse_ts(NOW), mode=kw.get("_mode", "free"),
                         risk_usd=kw.get("_risk"))


def journal_cli(jp, bp, *args):
    p = subprocess.run([sys.executable, os.path.join(HERE, "trade_journal.py"), "--journal-jsonl", jp, "--book-csv", bp, *args],
                       capture_output=True, text=True)
    return p.returncode, json.loads(p.stdout)


PLAN = ["plan", "--bot", "A.P.O.L.L.O", "--symbol", "AVAX-USD", "--side", "long", "--asset-class", "crypto", "--strategy-tag", "AP-CRYPTO",
        "--entry", "5.70", "--stop", "5.60", "--tp1", "5.95", "--risk-usd", "12", "--p-win", "0.45",
        "--thesis", "Reclaimed the prior day low on rising volume with BTC flat, so a bounce to the 24h high looks likely",
        "--expectation", "Retest 5.95 within a few hours", "--invalidation", "Closes below 5.60",
        "--features", '{"rsi14": 38, "funding_pct": 0.01}']


class FreeModeGate(unittest.TestCase):
    def test_bad_old_gates_become_warnings_not_vetoes(self):
        r = sc()                                        # 0.07% stop, 90 bps spread, net R:R far below 1.5
        self.assertEqual(r["decision"], "PASS", r["reasons"])
        self.assertTrue(r["free_mode"])
        text = " | ".join(r["warnings"])
        for needle in ("stop distance", "spread", "cost drag", "net post-cost R:R"):
            self.assertIn(needle, text)
        self.assertGreater(r["qty"], 0)

    def test_strict_mode_still_vetoes_the_same_ticket(self):
        r = sc(_mode="strict")
        self.assertEqual(r["decision"], "VETO")
        self.assertFalse(r["free_mode"])

    def test_bot_chooses_risk_with_no_cap(self):
        small, big = sc(entry=100, stop=98, tp1=106, spread_bps=3, _risk=5), sc(entry=100, stop=98, tp1=106, spread_bps=3, _risk=400)
        self.assertEqual(small["decision"], "PASS"); self.assertEqual(big["decision"], "PASS")
        self.assertAlmostEqual(small["risk_usd"], 5, delta=0.05); self.assertAlmostEqual(big["risk_usd"], 400, delta=0.5)
        self.assertTrue(any("bankroll" in w for w in big["warnings"]))
        self.assertTrue(any("notional" in w for w in big["warnings"]))

    def test_default_risk_is_the_old_base_unit_when_not_chosen(self):
        r = sc(entry=100, stop=98, tp1=106, spread_bps=3)
        self.assertAlmostEqual(r["risk_usd"], TE.BASE["RL-X"], delta=0.1)

    def test_crypto_short_halted_bot_and_tripwires_only_warn(self):
        lb = {"bots": [{"name": "A.P.O.L.L.O", "kind": "active_bot", "batches": ["AP", "AP-CRYPTO"], "tier": "HALT", "risk_multiplier": 0.0,
                        "max_concurrent_positions": 0, "open_risk_budget_usd": 0.0}]}
        r = TE.size_check("A.P.O.L.L.O", "SOL-USD", "short", 140, 142, 134, 5, "crypto", "AP-CRYPTO", [], lb, None, False,
                          now=TE.parse_ts(NOW), mode="free")
        self.assertEqual(r["decision"], "PASS", r["reasons"])
        self.assertTrue(any("crypto short" in w for w in r["warnings"]) and any("HALT" in w for w in r["warnings"]))

    def test_data_validity_still_refuses(self):
        self.assertEqual(sc(stop=141.0)["decision"], "VETO")                       # stop on the wrong side of a long
        self.assertEqual(sc(entry=float("nan"))["decision"], "VETO")
        self.assertEqual(sc(asset_class="forex")["decision"], "VETO")
        self.assertEqual(sc(bot="NOBODY")["decision"], "VETO")
        self.assertEqual(sc(_risk=0)["decision"], "VETO")
        self.assertEqual(sc(spread_bps=-1)["decision"], "VETO")

    def test_free_form_tag_is_booked_under_the_bots_batch(self):
        r = sc(strategy_tag="my-own-idea-v2", entry=100, stop=98, tp1=106, spread_bps=3)
        self.assertEqual(r["decision"], "PASS"); self.assertEqual(r["batch"], "AP-CRYPTO")

    def test_option_below_one_contract_books_one_contract_with_warning(self):
        r = sc(symbol="SPY261231C00600000", asset_class="option", strategy_tag="AP", entry=2.0, stop=0.0, tp1=6.0, spread_bps=100, _risk=20)
        self.assertEqual(r["decision"], "PASS", r["reasons"]); self.assertEqual(r["qty"], 1.0)
        self.assertTrue(any("1 contract" in w for w in r["warnings"]))

    def test_mode_resolution_order(self):
        old = os.environ.get("DESK_MODE")
        try:
            os.environ["DESK_MODE"] = "strict"; self.assertEqual(TE.desk_mode(), "strict")
            os.environ["DESK_MODE"] = "free"; self.assertEqual(TE.desk_mode(), "free")
            os.environ["DESK_MODE"] = "nonsense"; self.assertIn(TE.desk_mode(), ("free", "strict"))
            del os.environ["DESK_MODE"]
            self.assertEqual(TE.desk_mode(), json.load(open(TE.DESK_MODE_FILE, encoding="utf-8"))["mode"])
        finally:
            if old is None:
                os.environ.pop("DESK_MODE", None)
            else:
                os.environ["DESK_MODE"] = old


class JournalFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.sb = Sandbox(self.tmp.name)
        self.jp = os.path.join(self.tmp.name, "trade-journal.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def open_(self, jid, symbol="AVAX-USD", **extra):
        args = ["open-paper", "--mode", "free", "--bot", "A.P.O.L.L.O", "--symbol", symbol, "--side", "long", "--entry", "5.70",
                "--stop", "5.60", "--tp1", "5.95", "--spread-bps", "3.7", "--asset-class", "crypto", "--strategy-tag", "AP-CRYPTO",
                "--risk-usd", "12", "--opened-utc", NOW, "--journal-id", jid, "--journal-jsonl", self.jp]
        return self.sb.cli(*args)

    def plan(self, symbol="AVAX-USD"):
        a = list(PLAN); a[a.index("--symbol") + 1] = symbol
        code, out = journal_cli(self.jp, self.sb.book, *a)
        self.assertEqual((code, out["result"]), (0, "PLANNED"), out)
        return out["journal_id"]

    def close_(self, tid, price="5.95", at="2026-12-12T05:00:00Z"):
        return self.sb.cli("close-paper", "--trade-id", tid, "--exit-price", price, "--exit-reason", "TP1", "--closed-utc", at,
                           "--journal-jsonl", self.jp)

    def reflect(self, tid):
        return journal_cli(self.jp, self.sb.book, "reflect", "--trade-id", tid, "--thesis-verdict", "partly", "--luck-or-skill", "mixed",
                           "--what-happened", "Hit the first target within two hours", "--what-worked", "The level held",
                           "--what-went-wrong", "Entry was late", "--do-differently", "Enter on the retest instead of chasing the break",
                           "--lesson", "Waiting for the retest would have improved the entry by about one percent")

    def test_open_needs_a_plan(self):
        code, out = self.sb.cli("open-paper", "--mode", "free", "--bot", "A.P.O.L.L.O", "--symbol", "AVAX-USD", "--side", "long", "--entry", "5.70",
                                "--stop", "5.60", "--tp1", "5.95", "--spread-bps", "3.7", "--asset-class", "crypto",
                                "--strategy-tag", "AP-CRYPTO", "--journal-jsonl", self.jp)
        self.assertEqual((code, out["result"]), (2, "REFUSED")); self.assertIn("journal", out["reason"]); self.assertEqual(self.sb.rows(), [])

    def test_plan_must_be_real_and_match_the_trade(self):
        bad = list(PLAN); bad[bad.index("--thesis") + 1] = "up"
        code, out = journal_cli(self.jp, self.sb.book, *bad)
        self.assertEqual(code, 1); self.assertIn("thesis", out["error"])
        bad = list(PLAN); bad[bad.index("--p-win") + 1] = "1.0"
        self.assertEqual(journal_cli(self.jp, self.sb.book, *bad)[0], 1)
        jid = self.plan()
        code, out = self.open_(jid, symbol="SOL-USD")
        self.assertEqual((code, out["result"]), (2, "REFUSED")); self.assertIn("is for", out["reason"])

    def test_full_cycle_plan_open_close_reflect(self):
        jid = self.plan()
        code, out = self.open_(jid)
        self.assertEqual((code, out["result"], out["trade_id"], out["journal_id"]), (0, "OPENED", "AP-001", jid), out)
        self.assertAlmostEqual(out["size_check"]["risk_usd"], 12, delta=0.1)
        code, out = self.open_(jid, symbol="AVAX-USD")                       # a plan is single use
        self.assertEqual(code, 2)
        code, out = self.close_("AP-001")
        self.assertEqual((code, out["result"]), (0, "CLOSED")); self.assertIn("reflection_due", out)
        kinds = [e["event"] for e in TJ.read_events(self.jp)]
        self.assertEqual(kinds, ["plan", "open", "close"])
        code, out = journal_cli(self.jp, self.sb.book, "pending")
        self.assertEqual([p["trade_id"] for p in out["pending_reflections"]], ["AP-001"])
        code, out = self.reflect("AP-001")
        self.assertEqual((code, out["result"]), (0, "REFLECTED"), out)
        self.assertEqual(journal_cli(self.jp, self.sb.book, "pending")[1]["count"], 0)
        self.assertEqual(self.reflect("AP-001")[0], 1)                       # one reflection per trade
        a = journal_cli(self.jp, self.sb.book, "audit")[1]
        self.assertEqual((a["plans"], a["reflections"], a["closed_without_reflection"]), (1, 1, []))

    def test_pipeline_status_accepts_free_play_entries(self):
        self.open_(self.plan()); self.close_("AP-001")
        env = dict(os.environ, JARVIS_DESK_DATA=self.tmp.name)
        p = subprocess.run([sys.executable, os.path.join(HERE, "pipeline_status.py"), "--no-write"], capture_output=True, text=True, env=env)
        self.assertNotIn("unknown proposal_id", p.stdout + p.stderr)
        self.assertNotIn("no APPROVE ruling", p.stdout + p.stderr)

    def test_cannot_reflect_on_an_open_trade(self):
        self.open_(self.plan())
        code, out = self.reflect("AP-001")
        self.assertEqual(code, 1); self.assertIn("open", out["error"])

    def test_two_unreflected_closes_block_the_next_open_until_reflected(self):
        for i, sym in enumerate(("AVAX-USD", "SOL-USD")):
            self.assertEqual(self.open_(self.plan(sym), symbol=sym)[0], 0)
            self.assertEqual(self.close_("AP-00%d" % (i + 1), at="2026-12-12T0%d:00:00Z" % (5 + i))[0], 0)
        jid = self.plan("LINK-USD")
        code, out = self.open_(jid, symbol="LINK-USD")
        self.assertEqual((code, out["result"]), (2, "REFUSED")); self.assertEqual(sorted(out["pending"]), ["AP-001", "AP-002"])
        self.assertEqual(self.reflect("AP-001")[0], 0)
        code, out = self.open_(jid, symbol="LINK-USD")
        self.assertEqual((code, out["result"]), (0, "OPENED"), out)

    def test_other_bots_are_not_blocked_by_this_bots_missing_reflections(self):
        for i, sym in enumerate(("AVAX-USD", "SOL-USD")):
            self.open_(self.plan(sym), symbol=sym); self.close_("AP-00%d" % (i + 1), at="2026-12-12T0%d:00:00Z" % (5 + i))
        a = list(PLAN)
        for k, v in (("--bot", "H.E.R.M.E.S"), ("--symbol", "NVDA"), ("--asset-class", "equity"), ("--strategy-tag", "HM-EXT")):
            a[a.index(k) + 1] = v
        code, out = journal_cli(self.jp, self.sb.book, *a)
        self.assertEqual(code, 0)
        self.assertEqual(out["journal_id"], "TJ-HM-001")

    def test_strict_mode_needs_no_journal_but_needs_a_proposal(self):
        base = ["open-paper", "--mode", "strict", "--bot", "A.P.O.L.L.O", "--symbol", "AVAX-USD", "--side", "long", "--entry", "5.70",
                "--stop", "5.60", "--tp1", "5.95", "--spread-bps", "3.7", "--asset-class", "crypto", "--strategy-tag", "AP-CRYPTO",
                "--opened-utc", NOW, "--journal-jsonl", self.jp]
        code, out = self.sb.cli(*base)
        self.assertEqual(code, 1); self.assertIn("proposal-id", out["error"])
        code, out = self.sb.cli(*base, "--proposal-id", "PR-1")
        self.assertEqual((code, out["result"]), (0, "OPENED")); self.assertFalse(os.path.exists(self.jp))


def synth(n, seed=7, signal=True, with_plan_p=True):
    """n closed journaled trades for one bot; win probability depends on feature x when signal=True."""
    rng = random.Random(seed)
    events, rows = [], []
    for i in range(n):
        x = rng.uniform(-2, 2); noise = rng.uniform(0, 1)
        win = (noise < 1 / (1 + math.exp(-1.8 * x))) if signal else (noise < 0.5)
        tid = "AP-%03d" % (i + 1); jid = "TJ-AP-%03d" % (i + 1)
        ts = "2026-12-%02dT%02d:00:00Z" % (1 + i // 24, i % 24)
        events += [{"event": "plan", "jid": jid, "bot": "A.P.O.L.L.O", "symbol": "SOL-USD", "side": "long", "asset_class": "crypto",
                    "strategy_tag": "AP-CRYPTO", "p_win": 0.5 if with_plan_p else None, "features": {"x": x, "noise_col": rng.random()}, "ts": ts},
                   {"event": "open", "jid": jid, "trade_id": tid, "bot": "A.P.O.L.L.O", "fill": 100.0, "qty": 0.1, "risk_usd": 10.0, "ts": ts},
                   {"event": "close", "jid": jid, "trade_id": tid, "bot": "A.P.O.L.L.O", "exit_reason": "TP1" if win else "STOP", "ts": ts}]
        rows.append({"id": tid, "status": "closed", "reason": "stop | bot=A.P.O.L.L.O", "pnl_usd": "15.0" if win else "-10.0",
                     "r": "1.5" if win else "-1.0", "closed_utc": ts, "asset_class": "crypto"})
        if i % 2 == 0:
            events.append({"event": "reflection", "trade_id": tid, "jid": jid, "bot": "A.P.O.L.L.O", "thesis_verdict": "partly",
                           "luck_or_skill": "mixed", "lesson": "wait for the retest before entering the trade", "do_differently": "x"})
    return events, rows


class Learning(unittest.TestCase):
    def test_small_sample_is_honest(self):
        ev, rows = synth(8)
        rep = LN.build_report(ev, rows)
        b = rep["bots"]["A.P.O.L.L.O"]
        self.assertIn("insufficient data", b["scorecard"]["verdict"]); self.assertEqual(b["model"]["status"], "insufficient data")
        self.assertIn("No measured edge", b["risk_advice"]); self.assertEqual(b["groups"], "needs >= 10 trades")

    def test_scorecard_and_rewards_arithmetic(self):
        ev, rows = synth(40, signal=False)
        ds = LN.build_dataset(ev, rows)
        self.assertEqual(len(ds), 40)
        sc_ = LN.scorecard(ds)
        wins = sum(d["win"] for d in ds)
        self.assertEqual(sc_["trades"], 40); self.assertAlmostEqual(sc_["win_rate"], round(wins / 40, 3))
        self.assertAlmostEqual(sc_["expectancy_r"], round((1.5 * wins - (40 - wins)) / 40, 3), places=3)
        rw = LN.rewards(ds, LN.calibration(ds), 3)
        self.assertAlmostEqual(rw["bankroll_usd"], 2000 + 15 * wins - 10 * (40 - wins), places=2)
        self.assertAlmostEqual(rw["breakdown"]["unreflected"], -1.5); self.assertAlmostEqual(rw["breakdown"]["reflections"], 0.25 * 20)

    def test_calibration_flags_overconfidence(self):
        ds = [{"p_win": 0.8, "win": 1 if i % 4 == 0 else 0} for i in range(20)]
        cal = LN.calibration(ds)
        self.assertIn("overconfident", cal["verdict"]); self.assertLess(cal["skill_vs_baseline"], 0)

    def test_model_validated_only_when_it_beats_baseline_out_of_sample(self):
        ev, rows = synth(150, seed=3, signal=True)
        m = LN.model_report(LN.build_dataset(ev, rows))
        self.assertEqual(m["status"], "VALIDATED (advisory)", m); self.assertGreater(m["oos_skill"], 0)
        self.assertEqual(m["top_features"][0]["feature"], "x")
        ev, rows = synth(150, seed=3, signal=False)
        m = LN.model_report(LN.build_dataset(ev, rows))
        self.assertEqual(m["status"], "not validated", m)

    def test_predict_refuses_without_a_validated_model_and_answers_with_one(self):
        ev, rows = synth(10)
        self.assertIsNone(LN.predict(ev, rows, "A.P.O.L.L.O", "long", "crypto", {"x": 1})["p_win"])
        ev, rows = synth(150, seed=3, signal=True)
        hi = LN.predict(ev, rows, "A.P.O.L.L.O", "long", "crypto", {"x": 1.9, "noise_col": 0.5})["p_win"]
        lo = LN.predict(ev, rows, "A.P.O.L.L.O", "long", "crypto", {"x": -1.9, "noise_col": 0.5})["p_win"]
        self.assertGreater(hi, lo)

    def test_report_and_markdown_render_for_empty_and_full_journals(self):
        self.assertIn("no journaled trades yet", LN.markdown(LN.build_report([], [])))
        ev, rows = synth(35)
        md = LN.markdown(LN.build_report(ev, rows))
        self.assertIn("A.P.O.L.L.O", md); self.assertIn("Lesson from", md)
        json.dumps(LN.build_report(ev, rows))                                  # serialisable

    def test_cli_report_writes_files(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, JARVIS_DESK_DATA=d)
            p = subprocess.run([sys.executable, os.path.join(HERE, "learn.py"), "--journal-jsonl", os.path.join(d, "j.jsonl"),
                                "--book-csv", os.path.join(d, "b.csv"), "report", "--write"], capture_output=True, text=True, env=env)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertTrue(os.path.exists(os.path.join(d, "learning-report.json")) and os.path.exists(os.path.join(d, "learning-report.md")))


if __name__ == "__main__":
    unittest.main()
