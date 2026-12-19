#!/usr/bin/env python3
"""signals_maintenance.py: expire stale signals in signals_queue.json. Standard library only. PAPER ONLY, no market access.

Why: a signal is a time-boxed observation. The seeded queue still showed 25 `watch` items days after their TTL, so every
dashboard and scan counted dead ideas as live. automation_flow.md already defines `expired` as a signal exit state; nothing
ever applied it.

    python3 claude/ops/signals_maintenance.py expire [--now ISO] [--dry-run] [--queue PATH] [--by NAME]

Rules
  * Only items whose status is `watch` or `actionable` and whose ttl_utc is strictly before now become `expired`.
    Items with a missing or unparsable ttl_utc are reported and left alone (never guessed).
  * `consumed`, `rejected` and `expired` are never touched. Fields other than status/expired_utc are preserved.
  * Writes are flock-protected and atomic (tmp + replace); rev and updated_utc advance only when something changed.
  * Expired signals are NOT sent to the shadow ledger: they carry trigger and invalidation levels but no stop/TP1, and a
    stop/target is not invented for them. Only tickets that went through size-check are scored.
Exit codes: 0 ok (including nothing to do), 2 unreadable or invalid queue.
"""
import argparse, fcntl, json, os, sys
import datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import desk_paths as DP  # noqa: E402

UTC = dt.timezone.utc
LIVE = ("watch", "actionable")


def parse(ts):
    if not isinstance(ts, str) or not ts.strip():
        return None
    try:
        t = dt.datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def expire_items(doc, now):
    """Mutates doc in place. Returns (expired_ids, skipped) where skipped lists (id, why) for items left alone."""
    expired, skipped = [], []
    for it in doc.get("items", []):
        if not isinstance(it, dict) or it.get("status") not in LIVE:
            continue
        ttl = parse(it.get("ttl_utc"))
        if ttl is None:
            skipped.append((it.get("id"), "ttl_utc missing or unparsable: %r" % (it.get("ttl_utc"),)))
            continue
        if ttl < now:
            it["status"] = "expired"
            it["expired_utc"] = iso(now)
            expired.append(it.get("id"))
    return expired, skipped


def expire(queue_path, now, dry_run=False, by="J.A.R.V.I.S"):
    with open(queue_path + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        with open(queue_path, encoding="utf-8") as f:
            doc = json.load(f)
        if not isinstance(doc, dict) or not isinstance(doc.get("items"), list):
            raise ValueError("%s: expected an object with an 'items' list" % queue_path)
        expired, skipped = expire_items(doc, now)
        if expired and not dry_run:
            doc["rev"] = int(doc.get("rev", 0)) + 1
            doc["updated_utc"] = iso(now)
            doc["updated_by"] = by
            tmp = queue_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(doc, f, indent=2); f.write("\n"); f.flush(); os.fsync(f.fileno())
            os.replace(tmp, queue_path)
        left = {}
        for it in doc["items"]:
            st = it.get("status") if isinstance(it, dict) else "(not an object)"
            left[st] = left.get(st, 0) + 1
    return {"queue": queue_path, "now_utc": iso(now), "dry_run": dry_run, "expired": expired, "skipped": skipped, "status_counts": left}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("expire")
    p.add_argument("--queue", default=DP.input_path("signals_queue.json", HERE))
    p.add_argument("--now", default=None, help="ISO-8601 clock override (tests)")
    p.add_argument("--dry-run", action="store_true"); p.add_argument("--by", default="J.A.R.V.I.S")
    a = ap.parse_args(argv)
    now = parse(a.now) if a.now else dt.datetime.now(UTC)
    if now is None:
        print(json.dumps({"error": "--now %r is not ISO-8601" % a.now})); return 2
    try:
        out = expire(a.queue, now, a.dry_run, a.by)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        print(json.dumps({"error": str(e)})); return 2
    print(json.dumps(out, indent=2)); return 0


if __name__ == "__main__":
    sys.exit(main())
