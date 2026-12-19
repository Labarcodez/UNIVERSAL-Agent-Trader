#!/usr/bin/env python3
"""Atomic flock-protected writer for /workspace/jarvis-desk/ops/ JSON queues and heartbeat."""
import fcntl, json, os, sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import desk_paths as DP  # noqa: E402

OPS_DIR = os.environ.get("JARVIS_OPS_DIR") or HERE

def stamp_heartbeat(bot_name: str, status: str = "active", note: str = ""):
    # JARVIS_OPS_DIR (explicit) wins; otherwise a working copy beside this script, else the published copy in a clone.
    path = os.path.join(OPS_DIR, "desk_heartbeat.json") if os.environ.get("JARVIS_OPS_DIR") else DP.input_path("desk_heartbeat.json", OPS_DIR)
    lock_path = path + ".lock"
    with open(lock_path, "w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        with open(path) as f:
            d = json.load(f)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        found = False
        for b in d.get("bots", []):
            if b.get("bot") == bot_name or b.get("name") == bot_name:
                b["last_seen_utc"] = now
                if status:
                    b["status"] = status
                if note:
                    b["last_note"] = note
                found = True
                break
        if not found:
            # never bump rev / updated_by for a bot that has no row: that would fake a heartbeat
            raise KeyError("unknown bot %r (heartbeat rows: %s)" % (bot_name, ", ".join(str(b.get("name")) for b in d.get("bots", []))))
        d["rev"] = int(d.get("rev", 0)) + 1
        d["updated_utc"] = now
        d["updated_by"] = bot_name
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(d, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
        return d["rev"]

if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "heartbeat":
        try:
            rev = stamp_heartbeat(sys.argv[2], note=" ".join(sys.argv[3:]))
        except KeyError as e:
            print("bus_write.py: " + str(e.args[0]), file=sys.stderr)
            sys.exit(1)
        print(f"Heartbeat stamped for {sys.argv[2]} (rev {rev})")
    else:
        print("Usage: bus_write.py heartbeat <BOT_NAME> [note]")
