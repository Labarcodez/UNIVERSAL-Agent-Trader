#!/usr/bin/env python3
"""Tests for the size-check -> shadow-ledger wiring and for shadow_ledger's own file handling. Standard library only.

Run: python3 claude/ops/test_shadow_wiring.py
Every test writes under a temp dir; nothing touches the repo tree.
"""
import contextlib, csv, io, json, os, sys, tempfile, threading, unittest
os.environ["DESK_MODE"] = "strict"      # these suites test the strict rulebook; the committed default is free

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import shadow_ledger as SL  # noqa: E402
import trade_engine as TE  # noqa: E402

PASS_ARGS = ["size-check", "--bot", "A.P.O.L.L.O", "--symbol", "BTC-USD", "--side", "long", "--entry", "100000",
             "--stop", "98500", "--tp1", "103500", "--spread-bps", "8", "--asset-class", "crypto", "--strategy-tag", "AP-CRYPTO"]
VETO_ARGS = ["size-check", "--bot", "A.P.O.L.L.O", "--symbol", "ETH-USD", "--side", "long", "--entry", "100",
             "--stop", "99", "--tp1", "100.5", "--spread-bps", "8", "--asset-class", "crypto", "--strategy-tag", "AP-CRYPTO"]


def run_main(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = TE.main(argv)
    return code, out.getvalue(), err.getvalue()


class Wiring(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = os.path.join(self.tmp.name, "sl.csv")
        # an empty book and an explicit book path keep the gate independent of whatever is checked in
        self.book = os.path.join(self.tmp.name, "book.csv")

    def tearDown(self):
        self.tmp.cleanup()

    def rows(self):
        with open(self.ledger, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def test_pass_and_veto_are_both_recorded_and_stdout_stays_one_json_object(self):
        code, out, _ = run_main(PASS_ARGS + ["--shadow-ledger", self.ledger, "--book-csv", self.book])
        self.assertEqual(code, 0); self.assertEqual(json.loads(out)["decision"], "PASS")
        code, out, _ = run_main(VETO_ARGS + ["--shadow-ledger", self.ledger, "--book-csv", self.book])
        self.assertEqual(code, 2); self.assertEqual(json.loads(out)["decision"], "VETO")
        r = self.rows()
        self.assertEqual([x["decision"] for x in r], ["PASS", "VETO"])
        self.assertEqual([x["symbol"] for x in r], ["BTC-USD", "ETH-USD"])
        self.assertTrue(r[1]["reasons"], "a VETO must carry its reasons")
        self.assertEqual(r[0]["status"], "open")

    def test_no_shadow_flag_writes_nothing(self):
        run_main(PASS_ARGS + ["--no-shadow", "--shadow-ledger", self.ledger, "--book-csv", self.book])
        self.assertFalse(os.path.exists(self.ledger))

    def test_logging_failure_never_changes_the_gate_answer(self):
        bad = os.path.join(self.tmp.name, "is_a_dir"); os.mkdir(bad)       # open(...,"w") on a directory raises
        code, out, err = run_main(PASS_ARGS + ["--shadow-ledger", bad, "--book-csv", self.book])
        self.assertEqual(code, 0); self.assertEqual(json.loads(out)["decision"], "PASS")
        self.assertIn("shadow-ledger: not recorded", err)

    def test_env_var_selects_the_ledger(self):
        old = os.environ.get("SHADOW_LEDGER")
        os.environ["SHADOW_LEDGER"] = self.ledger
        try:
            import importlib; importlib.reload(SL)
            run_main(PASS_ARGS + ["--book-csv", self.book])
            self.assertEqual(len(self.rows()), 1)
        finally:
            if old is None: os.environ.pop("SHADOW_LEDGER", None)
            else: os.environ["SHADOW_LEDGER"] = old
            importlib.reload(SL)

    def test_concurrent_writers_get_distinct_ids_and_lose_no_rows(self):
        n, errs = 12, []
        def one(i):
            try:
                SL.record_ticket({"bot": "T", "symbol": "BTC-USD", "side": "long", "asset_class": "crypto", "entry": 100.0 + i,
                                  "stop": 98.0 + i, "tp1": 104.0 + i, "spread_bps": 8, "decision": "PASS", "reasons": []},
                                 path=self.ledger)
            except Exception as e:  # noqa: BLE001
                errs.append(e)
        ts = [threading.Thread(target=one, args=(i,)) for i in range(n)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(errs, [])
        ids = [r["id"] for r in self.rows()]
        self.assertEqual(len(ids), n); self.assertEqual(len(set(ids)), n)

    def test_malformed_ticket_is_rejected_not_logged(self):
        with self.assertRaises(ValueError):
            SL.record_ticket({"bot": "T", "symbol": "X", "side": "long", "asset_class": "crypto", "entry": 100.0, "stop": 101.0,
                              "tp1": 104.0, "spread_bps": 8, "decision": "PASS", "reasons": []}, path=self.ledger)
        self.assertFalse(os.path.exists(self.ledger))



class DuplicateTickets(unittest.TestCase):
    """The same ticket checked by two bots (proposer, then risk manager) is one hypothetical trade, not two."""
    def setUp(self):
        import datetime as dt
        self.dt = dt
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = os.path.join(self.tmp.name, "sl.csv")
        self.t0 = dt.datetime(2026, 12, 19, 14, 0, tzinfo=dt.timezone.utc)

    def tearDown(self):
        self.tmp.cleanup()

    def rows(self):
        with open(self.ledger, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def ticket(self, **kw):
        t = {"bot": "A.P.O.L.L.O", "symbol": "BTC-USD", "side": "long", "asset_class": "crypto", "entry": 100.0, "stop": 98.0,
             "tp1": 104.0, "spread_bps": 8, "decision": "PASS", "reasons": []}
        t.update(kw)
        return t

    def test_same_levels_by_a_second_bot_log_one_row(self):
        a = SL.record_ticket(self.ticket(), ts=self.t0, path=self.ledger)
        b = SL.record_ticket(self.ticket(bot="V.E.R.O.N.I.C.A"), ts=self.t0 + self.dt.timedelta(minutes=20), path=self.ledger)
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(b.get("duplicate_of"), a["id"])
        self.assertEqual(self.rows()[0]["source"], "A.P.O.L.L.O", "the first record stands")

    def test_first_decision_stands_when_a_recheck_decides_differently(self):
        SL.record_ticket(self.ticket(decision="PASS"), ts=self.t0, path=self.ledger)
        SL.record_ticket(self.ticket(decision="VETO", spread_bps=60, reasons=["spread"]), ts=self.t0 + self.dt.timedelta(hours=1), path=self.ledger)
        rows = self.rows()
        self.assertEqual(len(rows), 1); self.assertEqual(rows[0]["decision"], "PASS")

    def test_any_changed_level_or_field_is_a_new_ticket(self):
        SL.record_ticket(self.ticket(), ts=self.t0, path=self.ledger)
        for kw in ({"stop": 97.9}, {"entry": 100.1}, {"tp1": 104.5}, {"symbol": "ETH-USD"}, {"asset_class": "equity"}):
            SL.record_ticket(self.ticket(**kw), ts=self.t0, path=self.ledger)
        self.assertEqual(len(self.rows()), 6)

    def test_same_levels_a_day_later_are_a_new_observation(self):
        SL.record_ticket(self.ticket(), ts=self.t0, path=self.ledger)
        SL.record_ticket(self.ticket(), ts=self.t0 + self.dt.timedelta(hours=23, minutes=59), path=self.ledger)
        self.assertEqual(len(self.rows()), 1)
        SL.record_ticket(self.ticket(), ts=self.t0 + self.dt.timedelta(hours=24, minutes=1), path=self.ledger)
        self.assertEqual(len(self.rows()), 2)

    def test_malformed_ticket_still_raises_and_is_not_logged(self):
        with self.assertRaises(ValueError):
            SL.record_ticket(self.ticket(stop=101.0), ts=self.t0, path=self.ledger)
        with self.assertRaises(ValueError):
            SL.record_ticket(self.ticket(side="up"), ts=self.t0, path=self.ledger)
        self.assertFalse(os.path.exists(self.ledger))

    def test_cli_reports_the_duplicate_on_stderr_and_keeps_one_row(self):
        book = os.path.join(self.tmp.name, "book.csv")
        args = PASS_ARGS + ["--book-csv", book, "--shadow-ledger", self.ledger, "--now-utc", "2026-12-19T14:00:00Z"]
        c1, o1, e1 = run_main(args)
        c2, o2, e2 = run_main(args)
        self.assertEqual((c1, c2), (0, 0)); self.assertEqual(json.loads(o1), json.loads(o2))
        self.assertEqual(e1, ""); self.assertIn("already logged as SH-20261219-001", e2)
        self.assertEqual(len(self.rows()), 1)


class ResolveLocking(unittest.TestCase):
    """`resolve` must not hold the ledger lock while it fetches candles, and must not lose rows added meanwhile."""
    def setUp(self):
        import datetime as dt, signal
        self.dt, self.signal = dt, signal
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = os.path.join(self.tmp.name, "sl.csv")
        self._old = (SL.LEDGER, SL.resolve)
        SL.LEDGER = self.ledger

    def tearDown(self):
        SL.LEDGER, SL.resolve = self._old
        self.tmp.cleanup()

    def test_lock_free_during_fetch_and_new_rows_survive(self):
        t0 = self.dt.datetime(2026, 12, 14, 15, 0, tzinfo=self.dt.timezone.utc)
        first = SL.record_ticket({"bot": "A.P.O.L.L.O", "symbol": "TST-USD", "asset_class": "crypto", "side": "long", "entry": 100, "stop": 98,
                                  "tp1": 104, "spread_bps": 10, "decision": "VETO", "reasons": ["x"]}, ts=t0, path=self.ledger)
        e = int(t0.timestamp())
        bars_file = os.path.join(self.tmp.name, "bars.json")
        json.dump({"TST-USD": [[e, 100, 101, 99.5, 100.5], [e + 300, 100.5, 104.5, 100, 104]]}, open(bars_file, "w"))
        real = self._old[1]
        added = []

        def slow_resolve(rows, bars, now_t, **kw):
            # stands in for the network fetch: another writer needs the lock right now. If resolve held it, this would block.
            self.signal.alarm(10)
            added.append(SL.record_ticket({"bot": "A.P.O.L.L.O", "symbol": "NEW-USD", "asset_class": "crypto", "side": "long", "entry": 10,
                                           "stop": 9.8, "tp1": 10.4, "spread_bps": 8, "decision": "PASS", "reasons": []}, ts=t0, path=self.ledger))
            self.signal.alarm(0)
            return real(rows, bars, now_t, **kw)
        SL.resolve = slow_resolve
        self.signal.signal(self.signal.SIGALRM, lambda *a: (_ for _ in ()).throw(AssertionError("ledger lock was held during resolve")))
        code = SL.main(["resolve", "--bars", bars_file, "--now", "2026-12-14T18:00:00Z"])
        self.assertEqual(code, 0)
        with open(self.ledger, newline="", encoding="utf-8") as f:
            rows = {r["id"]: r for r in csv.DictReader(f)}
        self.assertEqual(rows[first["id"]]["status"], "resolved")
        self.assertEqual(rows[first["id"]]["exit_reason"], "tp1")
        self.assertIn(added[0]["id"], rows, "a row added while resolving must survive")
        self.assertEqual(rows[added[0]["id"]]["status"], "open")

if __name__ == "__main__":
    unittest.main(verbosity=2)
