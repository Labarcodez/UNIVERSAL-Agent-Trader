#!/usr/bin/env python3
"""UNIVERSAL-Agent-Trader desk: one-shot live dashboard sync.

Every desk routine calls this ONE script after it updates ops/ files or live-marks.json:

    python3 /workspace/jarvis-desk/ops/sync_live_dashboard.py            # validate, copy, commit, push
    python3 /workspace/jarvis-desk/ops/sync_live_dashboard.py --no-push  # stage + commit locally only
    python3 /workspace/jarvis-desk/ops/sync_live_dashboard.py --force    # sync even if pipeline_status.py reports errors

Steps
  1. Run ops/pipeline_status.py (validates the bus, rewrites ops/dashboard_data.json + bot_leaderboard.json).
  2. Prepare the sync-only checkout (default /workspace/uat-dashboard-repo): clone if missing, fetch,
     fast-forward to origin/main (refuses to run if the checkout has unrelated local edits).
  3. Copy paper-trade-book.csv -> claude/paper-trade-book.csv and the JSON feeds -> web-dashboard/public/data/
        live-marks.json, signals_queue.json, proposals_queue.json, guard_checks.json, risk_rulings.json,
        desk_heartbeat.json, bot_leaderboard.json, execution_log.json
        ops/dashboard_data.json -> ops_dashboard_data.json   (the web build owns public/data/dashboard_data.json,
                                                              which it regenerates from the CSV; names must not collide)
     plus a manifest.json (sha256 per file + data_as_of_utc). Then regenerates dashboard_data.json
     via web-dashboard/scripts/generate-dashboard-data.mjs (pure node, no npm install needed).
  4. Commit only if something changed and push to origin main (GitHub Actions then redeploys Pages).

Push auth: set GITHUB_TOKEN (or GH_TOKEN) with contents:write on Labarcodez/UNIVERSAL-Agent-Trader, or have
git credentials configured. If the push is not possible the commit stays local, the changed paths are listed in
ops/.sync_pending_push.json, and the script exits 3 (with commit message; file bodies live under repo_path) so the calling agent can
publish them with its GitHub connector (pushFiles) instead. Read bodies with bot/box read(), not shell stdout.

Exit codes: 0 ok / nothing to do, 1 validation errors (no sync), 2 sync failure, 3 committed but push not possible.
Stdlib only.
"""
import argparse, base64, datetime as dt, fcntl, hashlib, json, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.dirname(HERE)
REPO_URL = "https://github.com/Labarcodez/UNIVERSAL-Agent-Trader.git"
REPO = os.environ.get("UAT_DASHBOARD_REPO", "/workspace/uat-dashboard-repo")
PENDING = os.path.join(HERE, ".sync_pending_push.json")
LOCK = os.path.join(HERE, ".sync_live_dashboard.lock")

CSV_SRC = (os.path.join(DESK, "paper-trade-book.csv"), "claude/paper-trade-book.csv")
DATA_DIR = "web-dashboard/public/data"
JSON_FEEDS = [  # (source relative to DESK, destination file name in public/data)
    ("live-marks.json", "live-marks.json"),
    ("ops/dashboard_data.json", "ops_dashboard_data.json"),
    ("ops/signals_queue.json", "signals_queue.json"),
    ("ops/proposals_queue.json", "proposals_queue.json"),
    ("ops/guard_checks.json", "guard_checks.json"),
    ("ops/risk_rulings.json", "risk_rulings.json"),
    ("ops/desk_heartbeat.json", "desk_heartbeat.json"),
    ("ops/bot_leaderboard.json", "bot_leaderboard.json"),
    ("ops/execution_log.json", "execution_log.json"),
]
MANAGED = ["claude/paper-trade-book.csv", DATA_DIR, "web-dashboard/src/data/dashboard_data.json"]


def say(msg):
    print("[sync] " + msg, flush=True)


def run(cmd, cwd=None, check=True, env=None):
    r = subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True)
    if check and r.returncode != 0:
        raise RuntimeError("%s -> exit %d\n%s%s" % (" ".join(cmd), r.returncode, r.stdout, r.stderr))
    return r


def git(*args, check=True, extra=None):
    cmd = ["git"] + (extra or []) + list(args)
    return run(cmd, cwd=REPO, check=check)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def copy_if_changed(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst) and sha256(src) == sha256(dst):
        return False
    shutil.copyfile(src, dst)
    return True


def same_ignoring_stamps(a, b):
    def load(p):
        d = json.load(open(p))
        for k in ("generated_utc", "generated_mt"):
            d.pop(k, None)
        return d
    try:
        return load(a) == load(b)
    except Exception:
        return False


def auth_args():
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not tok:
        return []
    basic = base64.b64encode(("x-access-token:" + tok).encode()).decode()
    return ["-c", "http.https://github.com/.extraheader=AUTHORIZATION: basic " + basic]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--no-push", action="store_true", help="commit locally, do not push")
    ap.add_argument("--force", action="store_true", help="sync even if pipeline_status.py exits non-zero")
    ap.add_argument("--no-validate", action="store_true", help="skip pipeline_status.py")
    args = ap.parse_args()

    lock = open(LOCK, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        say("another sync is already running; exiting")
        return 0

    # 1. validate + rebuild ops/dashboard_data.json
    if not args.no_validate:
        r = run([sys.executable, os.path.join(HERE, "pipeline_status.py")], check=False)
        tail = (r.stdout.strip().splitlines() or [""])[-1]
        say("pipeline_status.py exit %d  %s" % (r.returncode, tail))
        if r.returncode != 0 and not args.force:
            sys.stderr.write(r.stdout + r.stderr)
            say("validation failed; not syncing (use --force to override)")
            return 1

    # 2. repo checkout
    if not os.path.isdir(os.path.join(REPO, ".git")):
        say("cloning %s -> %s" % (REPO_URL, REPO))
        run(["git", "clone", REPO_URL, REPO])
    status = git("status", "--porcelain").stdout.splitlines()
    unrelated = [l for l in status if not any(l[3:].startswith(m.rstrip("/")) for m in MANAGED)]
    if unrelated:
        say("checkout has unrelated local edits; refusing to reset:\n  " + "\n  ".join(unrelated))
        return 2
    git("fetch", "origin", "main", extra=auth_args())
    git("checkout", "-q", "main")
    git("reset", "--hard", "-q", "origin/main")

    # 3. copy data
    changed = []
    if copy_if_changed(CSV_SRC[0], os.path.join(REPO, CSV_SRC[1])):
        changed.append(CSV_SRC[1])
    manifest = {"files": {}}
    for src_rel, dst_name in JSON_FEEDS:
        src = os.path.join(DESK, src_rel)
        if not os.path.exists(src):
            say("skip (missing): " + src_rel)
            continue
        json.load(open(src))  # must be valid JSON
        dst = os.path.join(REPO, DATA_DIR, dst_name)
        if dst_name == "ops_dashboard_data.json" and os.path.exists(dst) and same_ignoring_stamps(src, dst):
            pass  # only the volatile generated_* stamps differ; avoid a commit per run
        else:
            copy_if_changed(src, dst)
        manifest["files"][dst_name] = sha256(dst)
    marks = json.load(open(os.path.join(DESK, "live-marks.json")))
    manifest["data_as_of_utc"] = marks.get("as_of_utc")
    manifest["source"] = "jarvis-desk/ops/sync_live_dashboard.py"
    mpath = os.path.join(REPO, DATA_DIR, "manifest.json")
    with open(mpath, "w") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
        f.write("\n")

    # regenerate CSV-derived dashboard_data.json (+ bundled fallback) so the repo snapshot matches
    node = shutil.which("node")
    if node:
        r = run([node, "scripts/generate-dashboard-data.mjs"], cwd=os.path.join(REPO, "web-dashboard"), check=False)
        if r.returncode != 0:
            say("generate-dashboard-data failed:\n" + r.stdout + r.stderr)
            return 2
    else:
        say("node not found; dashboard_data.json will be regenerated by the Pages build")

    # 4. commit + push
    git("add", "-A", "--", *MANAGED)
    if git("diff", "--cached", "--quiet", check=False).returncode == 0:
        say("no changes to publish")
        if os.path.exists(PENDING):
            os.remove(PENDING)
        return 0
    paths = git("diff", "--cached", "--name-only").stdout.split()
    stamp = manifest.get("data_as_of_utc") or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    msg = "data: live desk sync %s (%d files)" % (stamp, len(paths))
    git("commit", "-q", "-m", msg, extra=["-c", "user.name=J.A.R.V.I.S", "-c", "user.email=jarvis-desk@users.noreply.github.com"])
    sha = git("rev-parse", "HEAD").stdout.strip()
    say("committed %s: %s" % (sha[:9], msg))
    if args.no_push:
        say("--no-push: leaving commit local")
        return 0
    r = git("push", "origin", "HEAD:main", check=False, extra=auth_args())
    if r.returncode == 0:
        say("pushed to origin/main; GitHub Actions will redeploy Pages")
        if os.path.exists(PENDING):
            os.remove(PENDING)
        return 0
    json.dump({"commit": sha, "repo_path": REPO, "message": msg, "paths": paths, "push_error": (r.stderr or r.stdout).strip()[-400:]},
              open(PENDING, "w"), indent=2)
    say("COMMITTED BUT NOT PUSHED (no git credentials / GITHUB_TOKEN). Changed paths listed in " + PENDING)
    say("publish with the GitHub connector: pushFiles(owner=Labarcodez, repo=UNIVERSAL-Agent-Trader, branch=main, message, files=[{path, content}])")
    say("read each path under %s with bot/box read() in a TS cell (shell stdout truncates files >32KB)" % REPO)
    return 3


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # pragma: no cover
        sys.stderr.write("[sync] FAILED: %s\n" % e)
        sys.exit(2)
