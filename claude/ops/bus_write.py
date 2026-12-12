#!/usr/bin/env python3
"""Atomic flock-protected writer for /workspace/jarvis-desk/ops/ JSON queues and heartbeat."""
import fcntl, json, os, sys
from datetime import datetime, timezone

OPS_DIR = "/workspace/jarvis-desk/ops"

def stamp_heartbeat(bot_name: str, status: str = "active", note: str = ""):
    path = os.path.join(OPS_DIR, "desk_heartbeat.json")
    lock_path = path + ".lock"
    with open(lock_path, "w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        with open(path) as f:
            d = json.load(f)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for b in d.get("bots", []):
            if b.get("bot") == bot_name or b.get("name") == bot_name:
                b["last_seen_utc"] = now
                if status:
                    b["status"] = status
                if note:
                    b["last_note"] = note
                break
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
        rev = stamp_heartbeat(sys.argv[2], note=" ".join(sys.argv[3:]))
        print(f"Heartbeat stamped for {sys.argv[2]} (rev {rev})")
    else:
        print("Usage: bus_write.py heartbeat <BOT_NAME> [note]")
