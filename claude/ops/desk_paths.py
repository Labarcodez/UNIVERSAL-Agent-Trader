#!/usr/bin/env python3
"""desk_paths.py: one place that says where the desk's data files live. Standard library only.

The ops scripts were written for a working desk at /workspace/jarvis-desk (ops/ next to paper-trade-book.csv and
live-marks.json). In a plain clone of the repo the same files sit in different places: the live feeds are mirrored
into web-dashboard/public/data/. These helpers keep one rule for every script:

  input_path(name, default_dir)   first match wins:
      1. $JARVIS_DESK_DATA/<name>            explicit override, for tests and for a custom layout
      2. <default_dir>/<name>                the original desk layout
      3. <repo>/web-dashboard/public/data/<name>   the mirror inside a clone
  output_path(name, default_dir)  $JARVIS_DESK_DATA/<name> if set, else <default_dir>/<name>. It never falls back to the
                                  mirror: generated working copies (leaderboard, dashboard data, edge analytics) are written
                                  next to the code and published by sync_live_dashboard.py. A few scripts pass the mirror
                                  itself as their default_dir because that file IS the published feed (execution_log.json
                                  from trade_engine open/close-paper, desk_heartbeat.json from bus_write, signals_queue.json
                                  from signals_maintenance); in a clone those edits land in web-dashboard/public/data/.

An explicit command-line flag in a script always beats these defaults.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))     # claude/ops
DESK = os.path.dirname(HERE)                          # claude/
REPO = os.path.dirname(DESK)                          # repo root in a clone
MIRROR = os.path.join(REPO, "web-dashboard", "public", "data")
ENV = "JARVIS_DESK_DATA"


def override_dir():
    d = os.environ.get(ENV, "").strip()
    return d or None


def input_path(name, default_dir):
    cands = []
    if override_dir():
        cands.append(os.path.join(override_dir(), name))
    cands.append(os.path.join(default_dir, name))
    cands.append(os.path.join(MIRROR, name))
    for c in cands:
        if os.path.exists(c):
            return c
    return cands[0] if override_dir() else os.path.join(default_dir, name)   # a clear "not found" path for the error message


def output_path(name, default_dir):
    return os.path.join(override_dir() or default_dir, name)
