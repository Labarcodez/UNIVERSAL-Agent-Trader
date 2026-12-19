#!/usr/bin/env python3
"""Tests for signals_maintenance.py, desk_paths.py and bus_write's path resolution. Standard library only.

Run: python3 claude/ops/test_ops_maintenance.py   (temp dirs only; nothing in the repo is touched)
"""
import contextlib, io, json, os, sys, tempfile, unittest
import datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import desk_paths as DP  # noqa: E402
import signals_maintenance as SM  # noqa: E402

NOW = "2026-12-18T04:30:00Z"


def sig(i, status, ttl):
    return {"id": "SIG-%03d" % i, "created_utc": "2026-12-11T23:00:00Z", "source_bot": "V.I.S.I.O.N", "symbol": "BTC-USD",
            "asset_class": "crypto", "status": status, "ttl_utc": ttl, "notes": "keep me", "levels": {"invalidation_below": 1.0}}


class Expiry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.q = os.path.join(self.tmp.name, "signals_queue.json")
        self.doc = {"queue": "signals_queue", "rev": 6, "updated_utc": "2026-12-12T00:27:55Z", "updated_by": "x",
                    "items": [sig(1, "watch", "2026-12-12T23:00:00Z"),          # stale watch -> expired
                              sig(2, "actionable", "2026-12-18T04:29:59Z"),     # one second stale -> expired
                              sig(3, "watch", "2026-12-18T04:30:00Z"),          # ttl == now is not yet stale
                              sig(4, "watch", "2026-12-20T00:00:00Z"),          # live
                              sig(5, "consumed", "2026-12-01T00:00:00Z"),       # terminal: untouched
                              sig(6, "rejected", "2026-12-01T00:00:00Z"),
                              sig(7, "watch", None),                            # no ttl: reported, untouched
                              sig(8, "watch", "garbage")]}
        json.dump(self.doc, open(self.q, "w"))

    def tearDown(self):
        self.tmp.cleanup()

    def run_expire(self, **kw):
        return SM.expire(self.q, SM.parse(NOW), **kw)

    def load(self):
        return json.load(open(self.q))

    def test_only_stale_live_items_expire(self):
        out = self.run_expire()
        self.assertEqual(out["expired"], ["SIG-001", "SIG-002"])
        st = {i["id"]: i["status"] for i in self.load()["items"]}
        self.assertEqual([st["SIG-%03d" % n] for n in range(1, 9)],
                         ["expired", "expired", "watch", "watch", "consumed", "rejected", "watch", "watch"])

    def test_bad_ttl_is_reported_and_left_alone(self):
        out = self.run_expire()
        self.assertEqual(sorted(i for i, _ in out["skipped"]), ["SIG-007", "SIG-008"])

    def test_other_fields_preserved_and_rev_advances(self):
        self.run_expire()
        d = self.load()
        it = d["items"][0]
        self.assertEqual(it["notes"], "keep me"); self.assertEqual(it["levels"], {"invalidation_below": 1.0})
        self.assertEqual(it["expired_utc"], NOW)
        self.assertEqual((d["rev"], d["updated_utc"], d["updated_by"]), (7, NOW, "J.A.R.V.I.S"))

    def test_idempotent_second_run_changes_nothing(self):
        self.run_expire(); before = open(self.q).read()
        out = self.run_expire()
        self.assertEqual(out["expired"], []); self.assertEqual(open(self.q).read(), before)

    def test_dry_run_writes_nothing(self):
        before = open(self.q).read()
        out = self.run_expire(dry_run=True)
        self.assertEqual(out["expired"], ["SIG-001", "SIG-002"]); self.assertEqual(open(self.q).read(), before)

    def test_invalid_queue_is_an_error_not_a_crash(self):
        json.dump({"items": "nope"}, open(self.q, "w"))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = SM.main(["expire", "--queue", self.q, "--now", NOW])
        self.assertEqual(code, 2); self.assertIn("error", json.loads(buf.getvalue()))

    def test_naive_timestamps_are_treated_as_utc(self):
        self.assertEqual(SM.parse("2026-12-18T04:30:00"), SM.parse("2026-12-18T04:30:00Z"))
        self.assertIsNone(SM.parse("")); self.assertIsNone(SM.parse(None)); self.assertIsNone(SM.parse("nope"))


class ExpiryOddItems(unittest.TestCase):
    def test_non_object_item_does_not_crash_the_summary(self):
        import json as _j, signals_maintenance as SM, datetime as _dt
        with tempfile.TemporaryDirectory() as td:
            q = os.path.join(td, "q.json")
            _j.dump({"items": ["oops", {"id": "a", "status": "watch", "ttl_utc": "2020-01-01T00:00:00Z"}], "rev": 1, "updated_utc": "x"}, open(q, "w"))
            res = SM.expire(q, _dt.datetime(2026, 12, 19, tzinfo=_dt.timezone.utc))
            self.assertEqual(res["expired"], ["a"])
            self.assertEqual(res["status_counts"].get("(not an object)"), 1)


class Paths(unittest.TestCase):
    def test_explicit_env_dir_wins_then_default_then_mirror(self):
        with tempfile.TemporaryDirectory() as env, tempfile.TemporaryDirectory() as dflt:
            old = os.environ.get(DP.ENV)
            try:
                os.environ.pop(DP.ENV, None)
                # nothing anywhere -> a clear default path, never the mirror
                self.assertEqual(DP.input_path("zzz-nope.json", dflt), os.path.join(dflt, "zzz-nope.json"))
                open(os.path.join(dflt, "a.json"), "w").write("{}")
                self.assertEqual(DP.input_path("a.json", dflt), os.path.join(dflt, "a.json"))
                os.environ[DP.ENV] = env
                self.assertEqual(DP.input_path("a.json", dflt), os.path.join(dflt, "a.json"))      # env file absent -> falls through
                open(os.path.join(env, "a.json"), "w").write("{}")
                self.assertEqual(DP.input_path("a.json", dflt), os.path.join(env, "a.json"))       # env file present -> wins
                self.assertEqual(DP.input_path("zzz-nope.json", dflt), os.path.join(env, "zzz-nope.json"))
                self.assertEqual(DP.output_path("out.json", dflt), os.path.join(env, "out.json"))
                os.environ.pop(DP.ENV)
                self.assertEqual(DP.output_path("out.json", dflt), os.path.join(dflt, "out.json"))
            finally:
                if old is None: os.environ.pop(DP.ENV, None)
                else: os.environ[DP.ENV] = old

    def test_mirror_is_found_in_a_clone(self):
        # the repo ships web-dashboard/public/data/live-marks.json; a nonexistent default dir must fall through to it
        p = DP.input_path("live-marks.json", "/nonexistent-desk-dir")
        self.assertTrue(p.endswith(os.path.join("web-dashboard", "public", "data", "live-marks.json")), p)



class AbsentPolicyDocs(unittest.TestCase):
    """pipeline_status must not fail a fresh clone because risk_policy.md and research/ (kept in the owner's desk workspace) are absent,
    but a policy doc that is present and wrong must still be an error."""
    def setUp(self):
        import pipeline_status as PS
        self.PS = PS
        self.tmp = tempfile.TemporaryDirectory()
        self._desk, self._errs, self._warns = PS.DESK, list(PS.errors), list(PS.warnings)
        PS.DESK = self.tmp.name; PS.errors.clear(); PS.warnings.clear()

    def tearDown(self):
        self.PS.DESK = self._desk
        self.PS.errors[:] = self._errs; self.PS.warnings[:] = self._warns
        self.tmp.cleanup()

    def test_absent_docs_warn_not_error(self):
        self.PS.consistency_checks(None, None)
        bad = [e for e in self.PS.errors if "risk_policy.md" in e or "mercury_execution_guard" in e]
        self.assertEqual(bad, [])
        self.assertTrue(any("risk_policy.md" in w and "not in this checkout" in w for w in self.PS.warnings))
        self.assertTrue(any("mercury_execution_guard.md" in w and "not in this checkout" in w for w in self.PS.warnings))

    def test_present_but_wrong_doc_is_still_an_error(self):
        open(os.path.join(self.tmp.name, "risk_policy.md"), "w").write("# wrong\n")
        self.PS.consistency_checks(None, None)
        self.assertTrue(any(e.startswith("risk_policy.md: missing") for e in self.PS.errors))


class StaleLeaderboardRebuild(unittest.TestCase):
    """pipeline_status rebuilding a stale leaderboard must write to the output location (never the published mirror) and persist tier state."""
    def test_rebuild_writes_outside_mirror_and_saves_state(self):
        import hashlib, json, pipeline_status as PS, desk_paths as DP
        mirror = os.path.join(DP.MIRROR, "bot_leaderboard.json")
        before = hashlib.sha256(open(mirror, "rb").read()).hexdigest() if os.path.exists(mirror) else None
        with tempfile.TemporaryDirectory() as td:
            json.dump({"source_fingerprint": {"stale": "x"}, "rev": 7, "schema_version": 1, "queue": "q", "updated_utc": "t",
                       "bots": [], "totals": {}, "reconciliation": {}}, open(os.path.join(td, "bot_leaderboard.json"), "w"))
            old = os.environ.get(DP.ENV); os.environ[DP.ENV] = td
            errs, warns = list(PS.errors), list(PS.warnings); PS.errors.clear(); PS.warnings.clear()
            try:
                lb = PS.validate_leaderboard({"available": False}, write_ok=True)
                self.assertTrue(any("rebuilt" in w for w in PS.warnings), PS.warnings)
                self.assertTrue(os.path.exists(os.path.join(td, "tier_state.json")), os.listdir(td))
                self.assertGreater(json.load(open(os.path.join(td, "bot_leaderboard.json")))["rev"], 7)
            finally:
                if old is None: os.environ.pop(DP.ENV, None)
                else: os.environ[DP.ENV] = old
                PS.errors[:] = errs; PS.warnings[:] = warns
        after = hashlib.sha256(open(mirror, "rb").read()).hexdigest() if os.path.exists(mirror) else None
        self.assertEqual(before, after, "the published mirror file must not be rewritten by a rebuild")

if __name__ == "__main__":
    unittest.main(verbosity=2)
