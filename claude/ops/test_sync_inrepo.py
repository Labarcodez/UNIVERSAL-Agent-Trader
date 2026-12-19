#!/usr/bin/env python3
"""Regression tests for `sync_live_dashboard.py --in-repo` against a throwaway clone and a local bare origin.
No network. Covers: (1) a staged non-data file must not ride along in the data commit (its edit stays in the working tree); (2) a local code commit must never be
pushed by the sync script. Run: python3 claude/ops/test_sync_inrepo.py"""
import os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
BR = "sync-test"


def sh(cmd, cwd, env=None, check=True):
    r = subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True)
    if check and r.returncode != 0:
        raise AssertionError("%s -> %d\n%s%s" % (" ".join(cmd), r.returncode, r.stdout, r.stderr))
    return r


class InRepoSync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = os.path.join(self.tmp.name, "clone")
        self.origin = os.path.join(self.tmp.name, "origin.git")
        shutil.copytree(REPO, self.work, ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__", ".pytest_cache", "*.lock"))
        self.env = {k: v for k, v in os.environ.items() if k not in ("JARVIS_DESK_DATA", "GITHUB_TOKEN", "GH_TOKEN", "UAT_DASHBOARD_REPO", "SHADOW_LEDGER")}
        g = lambda *a, **k: sh(["git"] + list(a), self.work, self.env, **k)
        g("init", "-q", "-b", BR); g("config", "user.email", "t@t"); g("config", "user.name", "t")
        g("add", "-A"); g("commit", "-q", "-m", "base")
        sh(["git", "init", "-q", "--bare", self.origin], self.tmp.name)
        g("remote", "add", "origin", self.origin); g("push", "-q", "origin", BR)
        self.g = g
        # a data change that the sync script is allowed to publish
        sh([sys.executable, "claude/ops/bus_write.py", "heartbeat", "J.A.R.V.I.S", "sync test"], self.work, self.env)

    def tearDown(self):
        self.tmp.cleanup()

    def origin_head(self):
        return sh(["git", "--git-dir", self.origin, "rev-parse", BR], self.tmp.name).stdout.strip()

    def sync(self):
        return sh([sys.executable, "claude/ops/sync_live_dashboard.py", "--in-repo", "--branch", BR, "--no-validate"], self.work, self.env, check=False)

    def test_staged_non_data_file_is_not_committed(self):
        with open(os.path.join(self.work, "README.md"), "a") as fh:
            fh.write("\nstray staged edit\n")
        self.g("add", "README.md")
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        files = self.g("show", "--name-only", "--format=", "HEAD").stdout.split()
        self.assertTrue(files, "the sync made no commit")
        self.assertNotIn("README.md", files)
        self.assertIn("README.md", [l[3:] for l in self.g("status", "--short").stdout.splitlines()], "the stray edit must survive in the working tree")
        self.assertEqual(self.origin_head(), self.g("rev-parse", "HEAD").stdout.strip())

    def test_local_code_commit_is_never_pushed(self):
        before = self.origin_head()
        with open(os.path.join(self.work, "claude", "ops", "localcode.py"), "w") as fh:
            fh.write("# local code that must not be published by the sync script\n")
        self.g("add", "claude/ops/localcode.py"); self.g("commit", "-q", "-m", "local code")
        r = self.sync()
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("NOT PUSHED", r.stdout + r.stderr)
        self.assertEqual(self.origin_head(), before, "nothing may reach the remote")


if __name__ == "__main__":
    unittest.main(verbosity=2)
