#!/usr/bin/env python3
"""UNIVERSAL-Agent-Trader desk: ops/ bus validator + pipeline summary.

Zero dependencies (stdlib only). Writes only ops/dashboard_data.json, and rebuilds
ops/bot_leaderboard.json (via build_leaderboard.py) when its source fingerprint is stale.
Also cross-checks risk_policy.md v0.3, mercury_execution_guard.md v1.1, risk_rulings,
heartbeat (12 bots) and the A.P.O.L.L.O / H.E.R.M.E.S role mapping.

Usage:  python3 pipeline_status.py [--json] [--strict] [--no-write]
Exit:   0 = all JSON valid and cross-references consistent (warnings allowed)
        1 = validation errors (or warnings with --strict)
        2 = unexpected failure
"""
import csv, json, os, sys, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import desk_paths as DP  # noqa: E402
EQUITY = 10000.0
UTC = dt.timezone.utc
try:
    from zoneinfo import ZoneInfo
    MT = ZoneInfo("America/Denver")
except Exception:  # pragma: no cover
    MT = dt.timezone(dt.timedelta(hours=-7))

EXPECTED_BOTS = ["J.A.R.V.I.S", "F.R.I.D.A.Y", "E.D.I.T.H", "V.I.S.I.O.N", "A.T.H.E.N.A",
                 "P.L.A.T.O", "M.E.R.C.U.R.Y", "V.E.R.O.N.I.C.A", "H.O.M.E.R", "K.A.R.E.N",
                 "A.P.O.L.L.O", "H.E.R.M.E.S"]
FILES = {  # file -> (queue name, required item fields, status enum field, enum)
    "signals_queue.json":   ("signals_queue",   ["id", "created_utc", "source_bot", "symbol", "asset_class", "status", "ttl_utc"],
                             ("status", {"watch", "actionable", "consumed", "expired", "rejected"})),
    "proposals_queue.json": ("proposals_queue", ["id", "created_utc", "source_bot", "signal_ids", "symbol", "asset_class", "side", "profile", "mode", "status"],
                             ("status", {"pending_guard", "guard_pass", "guard_fail", "approved", "approved_with_changes", "vetoed", "logged", "expired", "withdrawn"})),
    "guard_checks.json":    ("guard_checks",    ["id", "check_type", "checked_utc", "checker_bot", "result"],
                             ("result", {"PASS", "FAIL"})),
    "risk_rulings.json":    ("risk_rulings",    ["id", "ruled_utc", "proposal_id", "ruling"],
                             ("ruling", {"APPROVE", "APPROVE_WITH_CHANGES", "VETO"})),
    "execution_log.json":   ("execution_log",   ["id", "logged_utc", "proposal_id", "trade_id", "event"],
                             ("event", {"entry", "exit", "mark_refresh"})),
}
ENVELOPE = ["schema_version", "queue", "updated_utc", "rev"]

errors, warnings = [], []
def err(m): errors.append(m)
def warn(m): warnings.append(m)

def parse_ts(s):
    if not isinstance(s, str): return None
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC) if "T" in s else \
               dt.datetime.fromisoformat(s + "T00:00:00+00:00")
    except ValueError:
        return None

def load(name):
    p = DP.input_path(name, HERE)
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        err(name + ": missing"); return None
    except json.JSONDecodeError as e:
        err(name + ": invalid JSON (" + str(e) + ")"); return None

def validate_queue(name, data, spec):
    qname, req, (efield, enum) = spec
    if not isinstance(data, dict): err(name + ": top level must be an object"); return []
    for k in ENVELOPE:
        if k not in data: err(name + ": missing envelope field '" + k + "'")
    if data.get("queue") != qname: err(name + ": queue must be '" + qname + "'")
    if parse_ts(data.get("updated_utc")) is None: err(name + ": updated_utc not ISO-8601")
    items = data.get("items")
    if not isinstance(items, list): err(name + ": 'items' must be a list"); return []
    seen = set()
    for i, it in enumerate(items):
        tag = name + " items[" + str(i) + "]"
        if not isinstance(it, dict): err(tag + ": must be an object"); continue
        for k in req:
            if k not in it: err(tag + " (" + str(it.get("id")) + "): missing '" + k + "'")
        if it.get("id") in seen: err(tag + ": duplicate id " + str(it.get("id")))
        seen.add(it.get("id"))
        if it.get(efield) not in enum: err(tag + ": " + efield + "=" + repr(it.get(efield)) + " not in " + str(sorted(enum)))
    return items

def book_metrics():
    out = {"available": False}
    p = DP.input_path("paper-trade-book.csv", DESK)
    try:
        rows = list(csv.DictReader(open(p, newline="", encoding="utf-8")))
    except Exception as e:
        err("paper-trade-book.csv: " + str(e)); return out
    f = lambda v: float(v) if v not in (None, "") else 0.0
    closed = [r for r in rows if r["status"] == "closed"]
    opened = [r for r in rows if r["status"] == "open"]
    wins = [r for r in closed if f(r["pnl_usd"]) > 0]
    losses = [r for r in closed if f(r["pnl_usd"]) < 0]
    realized = round(sum(f(r["pnl_usd"]) for r in closed), 2)
    unreal = round(sum(f(r["pnl_usd"]) for r in opened), 2)
    gp = sum(f(r["pnl_usd"]) for r in wins); gl = -sum(f(r["pnl_usd"]) for r in losses)
    by = {}
    for r in closed:
        d = by.setdefault(r["asset_class"], {"closed": 0, "pnl_usd": 0.0}); d["closed"] += 1; d["pnl_usd"] = round(d["pnl_usd"] + f(r["pnl_usd"]), 2)
    # realized curve in seq order (seq is the ledger's cumulative ordering)
    cum, peak, mdd = 0.0, 0.0, 0.0
    for r in sorted((r for r in closed if r.get("seq")), key=lambda r: f(r["seq"])):
        cum += f(r["pnl_usd"]); peak = max(peak, cum); mdd = min(mdd, cum - peak)
    # Mountain-time day P&L (rows with date-only timestamps are ambiguous and counted separately)
    today = dt.datetime.now(MT).date(); day_pnl, ambiguous = 0.0, 0
    for r in closed:
        c = r["closed_utc"]
        if len(c) == 10:
            if c == today.isoformat(): ambiguous += 1
            continue
        t = parse_ts(c)
        if t and t.astimezone(MT).date() == today: day_pnl += f(r["pnl_usd"])
    day_pnl = round(day_pnl, 2)
    out.update({
        "available": True, "rows": len(rows), "closed": len(closed), "open": len(opened), "wins": len(wins), "losses": len(losses),
        "win_rate_pct": round(100 * len(wins) / len(closed), 1) if closed else 0.0,
        "realized_pnl_usd": realized, "unrealized_pnl_usd": unreal, "total_pnl_usd": round(realized + unreal, 2),
        "total_pnl_pct_of_10k": round(100 * (realized + unreal) / EQUITY, 2),
        "profit_factor": round(gp / gl, 2) if gl else (None if wins else 0.0),
        "avg_r_closed": round(sum(f(r["r"]) for r in closed) / len(closed), 3) if closed else 0.0,
        "by_asset_class": by,
        "open_positions": [{"id": r["id"], "symbol": r["symbol"], "side": r["side"], "pnl_usd": f(r["pnl_usd"]), "r": f(r["r"])} for r in opened],
        "realized_curve_max_drawdown_usd": round(mdd, 2),
        "realized_curve_max_drawdown_pct": round(100 * mdd / EQUITY, 2),
        "mt_day_realized_pnl_usd": day_pnl, "mt_day_ambiguous_rows": ambiguous,
    })
    return out

def marks_info(book):
    p = DP.input_path("live-marks.json", DESK)
    try:
        with open(p, encoding="utf-8") as fh:
            m = json.load(fh)
    except Exception as e:
        err("live-marks.json: " + str(e)); return {"available": False}
    t = parse_ts(m.get("as_of_utc"))
    age = int((dt.datetime.now(UTC) - t).total_seconds()) if t else None
    if t is None:
        err("live-marks.json: as_of_utc missing or not ISO-8601 (stale/unknown marks cannot be trusted)")
    ops = m.get("open_positions") or []
    def num(v, default=0.0):
        try:
            x = float(v)
        except (TypeError, ValueError):
            return default
        return x if x == x and abs(x) != float("inf") else default
    info = {"available": True, "as_of_utc": m.get("as_of_utc"), "age_seconds": age, "mode": m.get("mode"),
            "open_risk_usd": round(sum(num(o.get("risk_usd")) for o in ops), 2), "open_count": len(ops),
            "nearest_stop": None}
    ranked = [o for o in ops if o.get("dist_to_stop_pct") is not None and num(o.get("dist_to_stop_pct"), None) is not None]
    if ranked:
        n = min(ranked, key=lambda o: num(o.get("dist_to_stop_pct")))
        info["nearest_stop"] = {"id": n.get("id"), "symbol": n.get("symbol"), "dist_to_stop_pct": n.get("dist_to_stop_pct")}
    elif ops:
        err("live-marks.json: open positions present but none has a numeric dist_to_stop_pct (no confirmed protective stop distance)")
    if book.get("available"):
        rs, os_ = m.get("realized_summary", {}), m.get("open_summary", {})
        for label, a, b in (("closed_count", rs.get("closed_count"), book["closed"]), ("realized_pnl_usd", rs.get("realized_pnl_usd"), book["realized_pnl_usd"]),
                            ("open_count", os_.get("open_count"), book["open"]), ("unrealized_pnl_usd", os_.get("unrealized_pnl_usd"), book["unrealized_pnl_usd"])):
            if a is None or abs(float(a) - float(b)) > 0.011:
                err("book vs live-marks mismatch on " + label + ": marks=" + str(a) + " csv=" + str(b))
    return info


# ===================== v0.3 additions: leaderboard, consistency, dashboard =====================
sys.path.insert(0, HERE)
import build_leaderboard as BL  # noqa: E402

DASH = DP.output_path("dashboard_data.json", HERE)
AGENT_IDS = {"V.I.S.I.O.N": "019423a3-7751-48e3-88c6-2d9008cd51f6", "A.T.H.E.N.A": "702fd817-7da2-4bc9-8862-c8d65a2b287f",
             "M.E.R.C.U.R.Y": "33c0acee-85a6-4b25-8641-59c22107e74b", "V.E.R.O.N.I.C.A": "6ca1b467-ddb3-4c29-a876-f7f37d949824",
             "A.P.O.L.L.O": "11a6634e-00a6-4eaf-a5c5-23c17655dcd5", "H.E.R.M.E.S": "300e6c1e-b32a-4298-938b-69bcc42e766d"}
ALPHA = {"V.I.S.I.O.N": ["VI-ORB", "VI-VWAP", "VI-HOD"], "A.T.H.E.N.A": ["PA"], "A.P.O.L.L.O": ["AP", "AP-CRYPTO"],
         "H.E.R.M.E.S": ["HM-EXT"], "P.L.A.T.O": ["PL"]}
LB_KEYS = ("closed", "open", "wins", "losses", "realized_pnl_usd", "unrealized_pnl_usd", "total_pnl_usd", "profit_factor",
           "avg_r", "max_drawdown_usd", "tier", "risk_multiplier", "desk_score")

def validate_leaderboard(book, write_ok=True):
    p = DP.input_path("bot_leaderboard.json", HERE)
    lb = None
    try:
        lb = json.load(open(p, encoding="utf-8"))
    except FileNotFoundError:
        warn("bot_leaderboard.json missing")
    except json.JSONDecodeError as e:
        err("bot_leaderboard.json: invalid JSON (" + str(e) + ")")
    fresh = BL.compute()
    if lb is None or lb.get("source_fingerprint") != fresh["source_fingerprint"]:
        if write_ok:
            # Rebuild through build_leaderboard.build(): it persists the tier state together with the leaderboard and writes to the
            # output location (never into the published mirror), so a rebuild here cannot leave the two files disagreeing.
            built, _wrote = BL.build()
            p = BL.resolve_paths()["out"]
            warn("bot_leaderboard.json was stale vs paper-trade-book.csv/live-marks.json; rebuilt (rev " + str(built.get("rev")) + ")")
            lb = json.load(open(p, encoding="utf-8"))
            fresh = built
        else:
            err("bot_leaderboard.json stale vs book/marks (run ops/build_leaderboard.py)")
            return fresh
    for k in ("schema_version", "queue", "updated_utc", "rev", "bots", "totals", "reconciliation"):
        if k not in lb: err("bot_leaderboard.json: missing '" + k + "'")
    if "legacy_sleeves" in lb: err("bot_leaderboard.json: legacy_sleeves must be removed (retired in 2026-12-11 reset)")
    names = [b.get("name") for b in lb.get("bots", [])]
    if sorted(names) != sorted(ALPHA): err("bot_leaderboard.json: active bots must be exactly " + str(sorted(ALPHA)) + "; got " + str(names))
    for b in lb.get("bots", []):
        if b.get("name") in ALPHA and b.get("batches") != ALPHA[b["name"]]: err("bot_leaderboard.json: " + b["name"] + " batches " + str(b.get("batches")) + " != " + str(ALPHA[b["name"]]))
        if b.get("name") in AGENT_IDS and b.get("agent_id") != AGENT_IDS[b["name"]]: err("bot_leaderboard.json: " + b["name"] + " agent_id mismatch")
    want = {e["name"]: e for e in fresh["bots"]}
    for e in lb.get("bots", []):
        w = want.get(e.get("name"))
        if not w: err("bot_leaderboard.json: unexpected entry " + str(e.get("name"))); continue
        for k in LB_KEYS:
            if e.get(k) != w.get(k): err("bot_leaderboard.json: " + e["name"] + "." + k + "=" + repr(e.get(k)) + " but recompute=" + repr(w.get(k)))
    t = lb.get("totals", {})
    if not lb.get("reconciliation", {}).get("ok"): err("bot_leaderboard.json: reconciliation not ok " + str(lb.get("reconciliation")))
    if book.get("available"):
        for a, b in (("realized_pnl_usd", "realized_pnl_usd"), ("unrealized_pnl_usd", "unrealized_pnl_usd"), ("total_pnl_usd", "total_pnl_usd")):
            if abs(float(t.get(a, 1e9)) - float(book[b])) > 0.005: err("bot_leaderboard totals." + a + "=" + str(t.get(a)) + " != book " + str(book[b]))
        if t.get("closed") != book["closed"] or t.get("open") != book["open"]: err("bot_leaderboard trade counts do not match book")
    return lb

def consistency_checks(rr, hb):
    def txt(p):
        # A doc that is absent from this checkout (risk_policy.md and research/ live in the owner's desk workspace, not in the
        # repo) cannot be checked: say so as a WARNING and skip its checks. A doc that exists but is wrong is still an ERROR,
        # and any other read failure stays an ERROR.
        try: return open(os.path.join(DESK, p), encoding="utf-8").read()
        except FileNotFoundError: warn(p + ": not in this checkout; its consistency checks were skipped"); return None
        except Exception as e: err(p + ": " + str(e)); return ""
    BQ = chr(96)
    rp = txt("risk_policy.md")
    for needle in (("**Version**: " + BQ + "v0.3" + BQ, "## 10. Bot Risk & Reward Allocation", "ops/bot_rewards_policy.md", "## 11. Changelog") if rp is not None else ()):
        if needle not in rp: err("risk_policy.md: missing '" + needle + "' (expected v0.3 with §10)")
    mg = txt("research/mercury_execution_guard.md")
    if mg is not None:
        opt_rows = [l for l in mg.splitlines() if l.startswith("| **US Equity/ETF Options")]
        if len(opt_rows) < 2: err("mercury_execution_guard.md: §1 needs single-leg and vertical options rows")
        joined = " ".join(opt_rows)
        for needle in (">= 500", ">= 1,000", "$0.05", "$0.03", "10.0%", "$0.10", "5.0%"):
            if needle not in joined: err("mercury_execution_guard.md §1 options rows missing '" + needle + "' (risk_policy.md §1.1)")
        if ">= 250" in joined: err("mercury_execution_guard.md §1 still cites stale OI >= 250")
        if "ALL 0DTEs" not in mg or "15:00 ET" not in mg: err("mercury_execution_guard.md: missing 15:00 ET all-0DTE flatten")
        if "v1.1" not in mg: err("mercury_execution_guard.md: version must be v1.1")
    if isinstance(rr, dict):
        want = {"RISK-RULING-INTRA-01A": "APPROVED_WITH_CHANGES", "RISK-RULING-INTRA-01B": "APPROVED_WITH_CHANGES", "RISK-RULING-INTRA-01C": "APPROVED"}
        got = {x.get("id"): x.get("status") for x in rr.get("policy_rulings", [])}
        for k, v in want.items():
            if got.get(k) != v: err("risk_rulings.json: " + k + " status=" + repr(got.get(k)) + " expected " + v)
        for x in rr.get("policy_rulings", []):
            if x.get("status") not in ("APPROVED", "APPROVED_WITH_CHANGES", "ADOPTED", "VETOED"): err("risk_rulings.json: bad policy ruling status " + repr(x.get("status")))
        for lst in ("pending_policy_rulings", "additional_open_items"):
            for x in rr.get(lst, []):
                if x.get("id") in {y.get("id") for y in rr.get("resolved_items", [])}: err("risk_rulings.json: " + str(x.get("id")) + " is both resolved and in " + lst)
        if "v0.3" not in str(rr.get("policy_version")): err("risk_rulings.json: policy_version should be risk_policy.md v0.3")
    if isinstance(hb, dict):
        bots = hb.get("bots", [])
        if hb.get("bot_count") != len(bots) or len(bots) != 12: err("desk_heartbeat.json: bot_count must equal 12 rows")
        for b in bots:
            n = b.get("name")
            if n in AGENT_IDS and b.get("agent_id") != AGENT_IDS[n]: err("desk_heartbeat.json: " + n + " agent_id should be " + AGENT_IDS[n])
            if n in ALPHA and (not b.get("alpha_bot") or b.get("batch_tags") != ALPHA[n]): err("desk_heartbeat.json: " + n + " alpha_bot/batch_tags mismatch")
        roles = {b.get("name"): b.get("role", "").lower() for b in bots}
        if "crypto" not in roles.get("A.P.O.L.L.O", ""): err("desk_heartbeat.json: A.P.O.L.L.O must be the 24/7 spot crypto trader")
        if "extended" not in roles.get("H.E.R.M.E.S", ""): err("desk_heartbeat.json: H.E.R.M.E.S must be the extended & 24h market trader")
    nm = txt("ops/new_bot_mandates.md") or ""
    if "## A.P.O.L.L.O — 24/7 Spot Crypto" not in nm or "## H.E.R.M.E.S — Extended & 24h" not in nm: err("ops/new_bot_mandates.md: A.P.O.L.L.O/H.E.R.M.E.S role mapping wrong")
    gc = json.load(open(DP.input_path("guard_checks.json", HERE), encoding="utf-8"))
    if gc.get("spread_caps_bps", {}).get("option_min_oi") != 500: err("guard_checks.json: spread_caps_bps.option_min_oi must be 500")

def _mt(ts):
    t = parse_ts(ts)
    return t.astimezone(MT).strftime("%Y-%m-%d %H:%M %Z") if t and isinstance(ts, str) and "T" in ts else ts

# ===================== schedule (single source of truth for the 4 routines; mirrors the live cron triggers) =====================
HB_STALE_SECONDS = 3 * 3600  # legacy hourly-cadence value; live checks use the schedule: see heartbeat_stale_seconds()
# Lean 36-run/week schedule (cut from 173 on 2026-12-19 to save weekly usage). Planned gaps run up to 13 h 15 min.
ROUTINES = [  # cron fields: minute, hours, dow (0=Sun). All CRON_TZ=America/Denver
    {"id": "overnight", "label": "Overnight & Evening 24/7 Crypto + 24h Market Cycle", "cron": "0 20 * * *",
     "minute": 0, "hours": [20], "dow": [0, 1, 2, 3, 4, 5, 6], "window": "Daily 8:00 PM MT (includes the P.L.A.T.O Track A check)"},
    {"id": "weekday", "label": "Weekday Trading Desk Cycle", "cron": "15 6,14 * * 1-5",
     "minute": 15, "hours": [6, 14], "dow": [1, 2, 3, 4, 5], "window": "Mon-Fri 6:15 AM MT (pre-market) and 2:15 PM MT (post-close)"},
    {"id": "intraday", "label": "Intraday Day-Trading Pipeline", "cron": "45 7,10,13 * * 1-5",
     "minute": 45, "hours": [7, 10, 13], "dow": [1, 2, 3, 4, 5], "window": "Mon-Fri 7:45 AM, 10:45 AM and 1:45 PM MT"},
    {"id": "weekend", "label": "Weekend 24/7 Crypto Trading Cycle", "cron": "0 9,15 * * 0,6",
     "minute": 0, "hours": [9, 15], "dow": [0, 6], "window": "Sat-Sun 9:00 AM and 3:00 PM MT"},
]
RUNS_PER_WEEK = sum(len(r["hours"]) * len(r["dow"]) for r in ROUTINES)   # 36
GRACE = dt.timedelta(minutes=30)   # cron jitter (+/-15 min) + run time before a cycle counts as missed
NYSE_HOLIDAYS = {  # approximate full-day closures (early closes ignored)
    "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05",
    "2027-09-06", "2027-11-25", "2027-12-24"}

def _cron_runs(now, days=9):
    out = []
    base = now.astimezone(MT).date()
    for off in range(days):
        d = base + dt.timedelta(days=off)
        cron_dow = (d.weekday() + 1) % 7
        for r in ROUTINES:
            if cron_dow not in r["dow"]:
                continue
            for h in r["hours"]:
                t = dt.datetime(d.year, d.month, d.day, h, r["minute"], tzinfo=MT).astimezone(UTC)
                if t > now:
                    out.append((t, r))
    out.sort(key=lambda x: x[0])
    return out

def next_runs(now, n=6):
    return [{"at_utc": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "at_mt": t.astimezone(MT).strftime("%a %Y-%m-%d %H:%M %Z"), "routine": r["id"], "label": r["label"]}
            for t, r in _cron_runs(now)[:n]]

def schedule_gaps(now):
    """Planned gaps between consecutive lean-schedule cycles longer than 75 min (informational, expected on 36 runs/week)."""
    runs = [t for t, _ in _cron_runs(now, days=8)]
    return [{"from_utc": a.strftime("%Y-%m-%dT%H:%M:%SZ"), "to_utc": b.strftime("%Y-%m-%dT%H:%M:%SZ"), "minutes": int((b - a).total_seconds() // 60)}
            for a, b in zip(runs, runs[1:]) if (b - a).total_seconds() > 75 * 60]

def _cron_runs_between(start, end):
    out = []
    base = start.astimezone(MT).date()
    days = (end.astimezone(MT).date() - base).days + 1
    for off in range(days):
        d = base + dt.timedelta(days=off)
        cron_dow = (d.weekday() + 1) % 7
        for r in ROUTINES:
            if cron_dow not in r["dow"]:
                continue
            for h in r["hours"]:
                t = dt.datetime(d.year, d.month, d.day, h, r["minute"], tzinfo=MT).astimezone(UTC)
                if start <= t <= end:
                    out.append(t)
    return sorted(set(out))

def last_due_run(now):
    """Most recent scheduled cycle that should already have finished (scheduled time + GRACE <= now)."""
    runs = _cron_runs_between(now - dt.timedelta(days=9), now - GRACE)
    return runs[-1] if runs else None

def heartbeat_stale_seconds(now=None):
    """Heartbeat is stale once the most recent due desk cycle (minus jitter) is newer than the stamp:
    threshold = seconds since that cycle + 15 min jitter. Adapts to the lean schedule's 30 min - 13 h gaps."""
    now = now or dt.datetime.now(UTC)
    due = last_due_run(now)
    if due is None:
        return 14 * 3600
    return (now - due).total_seconds() + 15 * 60

def next_regular_session(now):
    """Next 9:30 ET (7:30 MT) weekday open that is not an NYSE holiday; 'open now' while 9:30-16:00 ET."""
    et = ZoneInfo("America/New_York") if "ZoneInfo" in globals() else dt.timezone(dt.timedelta(hours=-5))
    e = now.astimezone(et)
    mins = e.hour * 60 + e.minute
    def is_day(d): return d.weekday() < 5 and d.isoformat() not in NYSE_HOLIDAYS
    if is_day(e.date()) and 570 <= mins < 960:
        return "open now (closes 14:00 MT / 16:00 ET)"
    d = e.date() if (is_day(e.date()) and mins < 570) else e.date() + dt.timedelta(days=1)
    while not is_day(d):
        d += dt.timedelta(days=1)
    t = dt.datetime(d.year, d.month, d.day, 9, 30, tzinfo=et).astimezone(MT)
    return t.strftime("%a %Y-%m-%d %H:%M %Z")

SIGNAL_CLASSES = {"stock", "equity", "etf", "crypto", "option"}
SIGNAL_BIAS = {"long", "short", "neutral", "neutral_event", "avoid_long", "avoid", "watch"}

def validate_signals(sig):
    """Malformed-signal screen: ISO timestamps, TTL after creation, known asset class, no crypto shorts, no duplicate live symbols."""
    live = {}
    for s in sig:
        sid = str(s.get("id"))
        c, t = parse_ts(s.get("created_utc")), parse_ts(s.get("ttl_utc"))
        if c is None: err("signal " + sid + ": created_utc is not ISO-8601")
        if t is None: err("signal " + sid + ": ttl_utc is not ISO-8601")
        if c and t and t <= c: err("signal " + sid + ": ttl_utc must be after created_utc")
        sym = str(s.get("symbol") or "").strip()
        if not sym: err("signal " + sid + ": empty symbol")
        ac = str(s.get("asset_class") or "").lower()
        if ac not in SIGNAL_CLASSES: err("signal " + sid + ": asset_class " + repr(s.get("asset_class")) + " not in " + str(sorted(SIGNAL_CLASSES)))
        for k in ("direction_bias", "side"):
            v = s.get(k)
            if v is not None and str(v).lower() not in SIGNAL_BIAS: warn("signal " + sid + ": " + k + "=" + repr(v) + " is not a known direction")
        biases = {str(s.get(k) or "").lower() for k in ("direction_bias", "side")}
        if ac == "crypto" and "short" in biases:
            err("signal " + sid + ": crypto short is non-executable (Robinhood spot is long-only)")
        if s.get("status") in ("watch", "actionable"):
            live.setdefault((sym.upper().replace("-USD", ""), s.get("source_bot")), []).append(sid)
    for (sym, bot), ids in live.items():   # different bots may watch the same name; the same bot re-queuing it is a dupe
        if len(ids) > 1: warn("duplicate live signals for " + sym + " from " + str(bot) + ": " + ", ".join(ids))

def build_dashboard(out, book, marks, lb, data, hb, now):
    rows = list(csv.DictReader(open(DP.input_path("paper-trade-book.csv", DESK), newline="", encoding="utf-8")))
    m = json.load(open(DP.input_path("live-marks.json", DESK), encoding="utf-8"))
    fl = lambda v: float(v) if v not in (None, "") else 0.0
    sleeve_of = {}
    for e in lb.get("bots", []):
        for b in e.get("batches", []): sleeve_of[b] = e["name"]
    closed = sorted([r for r in rows if r["status"] == "closed"], key=lambda r: fl(r["seq"]))
    trades, series = [], [{"seq": 0, "id": None, "label": "start", "pnl_usd": 0.0, "cum_pnl_usd": 0.0, "equity_usd": EQUITY, "drawdown_usd": 0.0, "drawdown_pct": 0.0}]
    cum, peak = 0.0, 0.0
    for r in closed:
        p = fl(r["pnl_usd"]); cum = round(cum + p, 2); peak = max(peak, cum)
        series.append({"seq": int(fl(r["seq"])), "id": r["id"], "label": r["symbol"], "closed_utc": r["closed_utc"], "closed_mt": _mt(r["closed_utc"]),
                       "pnl_usd": p, "cum_pnl_usd": cum, "equity_usd": round(EQUITY + cum, 2),
                       "drawdown_usd": round(cum - peak, 2), "drawdown_pct": round(100 * (cum - peak) / (EQUITY + peak), 3)})
        trades.append({"id": r["id"], "sleeve": sleeve_of.get(r["batch"], "UNATTRIBUTED"), "batch": r["batch"], "asset_class": r["asset_class"],
                       "symbol": r["symbol"], "side": r["side"], "opened_utc": r["opened_utc"], "closed_utc": r["closed_utc"], "closed_mt": _mt(r["closed_utc"]),
                       "entry": fl(r["entry"]), "exit": fl(r["mark_or_exit"]), "qty": fl(r["qty"]), "pnl_usd": fl(r["pnl_usd"]), "pnl_pct": fl(r["pnl_pct"]),
                       "r": fl(r["r"]), "result": "win" if fl(r["pnl_usd"]) > 0 else ("loss" if fl(r["pnl_usd"]) < 0 else "flat"), "exit_reason": r["reason"], "seq": int(fl(r["seq"]))})
    unreal = book.get("unrealized_pnl_usd", 0.0); tot = round(cum + unreal, 2); peak2 = max(peak, tot)
    if m.get("open_positions"): series.append({"seq": None, "id": "MARK", "label": "open marks", "closed_utc": m.get("as_of_utc"), "closed_mt": _mt(m.get("as_of_utc")),
                   "pnl_usd": unreal, "cum_pnl_usd": tot, "equity_usd": round(EQUITY + tot, 2), "drawdown_usd": round(tot - peak2, 2),
                   "drawdown_pct": round(100 * (tot - peak2) / (EQUITY + peak2), 3), "mark_to_market": True})
    def brk(key):
        d = {}
        for t in trades:
            x = d.setdefault(t[key], {"closed": 0, "wins": 0, "losses": 0, "flat": 0, "pnl_usd": 0.0, "gp": 0.0, "gl": 0.0, "sum_r": 0.0})
            x["closed"] += 1; x["pnl_usd"] = round(x["pnl_usd"] + t["pnl_usd"], 2); x["sum_r"] += t["r"]
            if t["pnl_usd"] > 0: x["wins"] += 1; x["gp"] += t["pnl_usd"]
            elif t["pnl_usd"] < 0: x["losses"] += 1; x["gl"] -= t["pnl_usd"]
            else: x["flat"] += 1          # a scratch is neither a win nor a loss (matches book_metrics)
        return [{"key": k, "closed": v["closed"], "wins": v["wins"], "losses": v["losses"], "flat": v["flat"], "win_rate_pct": round(100 * v["wins"] / v["closed"], 1),
                 "pnl_usd": v["pnl_usd"], "profit_factor": round(v["gp"] / v["gl"], 3) if v["gl"] else None, "avg_r": round(v["sum_r"] / v["closed"], 3)}
                for k, v in sorted(d.items(), key=lambda kv: kv[1]["pnl_usd"], reverse=True)]
    best = max(trades, key=lambda t: t["pnl_usd"]) if trades else None
    worst = min(trades, key=lambda t: t["pnl_usd"]) if trades else None
    opens = []
    for o in m.get("open_positions", []):
        opens.append({k: o.get(k) for k in ("id", "symbol", "side", "entry", "qty", "stop", "tp1", "time_stop_utc", "live_bid", "live_ask", "mark_or_exit",
                                             "unrealized_pnl_usd", "unrealized_pnl_pct", "r", "risk_usd", "dist_to_stop_pct", "dist_to_tp1_pct", "mark_source", "mark_timestamp_utc")})
        opens[-1]["time_stop_mt"] = _mt(o.get("time_stop_utc"))
        row = next((r for r in rows if r["id"] == o.get("id")), None)
        opens[-1]["sleeve"] = sleeve_of.get(row["batch"], "UNATTRIBUTED") if row else None
        opens[-1]["robinhood_executable"] = not (row and row["asset_class"] == "crypto" and row["side"] == "short")
        if o.get("live_bid") and o.get("live_ask"):
            mid = (o["live_bid"] + o["live_ask"]) / 2; opens[-1]["spread_bps"] = round(10000 * (o["live_ask"] - o["live_bid"]) / mid, 2)
    sig = (data.get("signals_queue.json") or {}).get("items", [])
    watch = [{k: s.get(k) for k in ("id", "symbol", "asset_class", "direction_bias", "status", "profile_hint", "priority", "metrics", "levels", "news_tag", "notes", "ttl_utc", "source_bot")} for s in sig]
    rr = data.get("risk_rulings.json") or {}
    st = out["stages"]
    def health(pending): return "OK" if pending == 0 else "QUEUED"
    pipeline = [
        {"stage": 1, "name": "Scan", "owner": st["1_scan"]["owner"], "metrics": st["1_scan"], "health": "WARN" if st["1_scan"]["ttl_expired_unmarked"] else "OK"},
        {"stage": 2, "name": "Setup", "owner": "V.I.S.I.O.N / A.T.H.E.N.A / A.P.O.L.L.O / H.E.R.M.E.S / P.L.A.T.O", "metrics": st["2_setup"], "health": health(st["2_setup"]["pending_in"])},
        {"stage": 3, "name": "Execution Guard", "owner": st["3_guard"]["owner"], "metrics": st["3_guard"], "health": "ALERT" if st["3_guard"]["fail"] else health(st["3_guard"]["pending_in"])},
        {"stage": 4, "name": "Risk", "owner": st["4_risk"]["owner"], "metrics": st["4_risk"], "health": health(st["4_risk"]["pending_in"] + st["4_risk"]["pending_policy_rulings"])},
        {"stage": 5, "name": "Execution / Ledger", "owner": st["5_execution"]["owner"], "metrics": st["5_execution"], "health": health(st["5_execution"]["pending_in"])},
        {"stage": 6, "name": "Review / Leaderboard", "owner": "K.A.R.E.N + J.A.R.V.I.S", "metrics": st.get("6_review", {}), "health": "OK" if out["valid"] else "ALERT"},
    ]
    roster = []
    lbmap = {e["name"]: e for e in lb.get("bots", [])}
    for b in (hb or {}).get("bots", []):
        e = lbmap.get(b["name"])
        roster.append({"name": b["name"], "role": b.get("role"), "stage": b.get("stage"), "agent_id": b.get("agent_id"), "status": b.get("status"),
                       "alpha_bot": bool(b.get("alpha_bot")), "batch_tags": b.get("batch_tags"), "artifacts": b.get("latest_artifacts"),
                       "tier": e["tier"] if e else None, "pnl_total_usd": e["total_pnl_usd"] if e else None, "last_seen_utc": b.get("last_seen_utc")})
    kpis = {
        "reference_equity_usd": EQUITY, "equity_usd": round(EQUITY + book["total_pnl_usd"], 2),
        "realized_pnl_usd": book["realized_pnl_usd"], "unrealized_pnl_usd": book["unrealized_pnl_usd"], "total_pnl_usd": book["total_pnl_usd"],
        "total_return_pct": book["total_pnl_pct_of_10k"], "closed_trades": book["closed"], "open_positions": book["open"],
        "wins": book["wins"], "losses": book["losses"], "win_rate_pct": book["win_rate_pct"], "profit_factor": book["profit_factor"],
        "avg_r": book["avg_r_closed"], "expectancy_usd": round(book["realized_pnl_usd"] / book["closed"], 2) if book["closed"] else 0.0,
        "max_drawdown_usd": book["realized_curve_max_drawdown_usd"], "max_drawdown_pct": book["realized_curve_max_drawdown_pct"],
        "current_drawdown_pct": series[-1]["drawdown_pct"],
        "open_risk_usd": marks.get("open_risk_usd") or 0.0,
        "mt_day_realized_pnl_usd": book["mt_day_realized_pnl_usd"],
        "best_trade": {k: best[k] for k in ("id", "symbol", "pnl_usd")} if best else None,
        "worst_trade": {k: worst[k] for k in ("id", "symbol", "pnl_usd")} if worst else None,
        "active_bots": len(lb.get("bots", [])), "desk_bots": len(roster),
    }
    dash = {
        "schema_version": "1.0", "generated_utc": out["generated_utc"], "generated_mt": out["generated_mt"], "mode": "PAPER_ONLY",
        "desk": "UNIVERSAL-Agent-Trader", "venue_scope": "Robinhood only (US equities, ETFs, options, long-only spot crypto)",
        "dashboard_page": (hb or {}).get("dashboard_page"),
        "versions": {"risk_policy": "v0.3", "bot_rewards_policy": "v1.0.1", "mercury_execution_guard": "v1.1", "automation_flow": "v1.1", "leaderboard_rev": lb.get("rev")},
        "validation": {"valid": out["valid"], "errors": out["errors"], "warnings": out["warnings"]},
        "kpis": kpis, "equity_series": series,
        "reset": {"reset_utc": lb.get("reset_utc"), "legacy_archive": lb.get("legacy_archive"), "note": "Clean $10,000.00 paper start; legacy sleeves B1/RL-1/RL-X/RC-1 retired"},
        "leaderboard": {"capital_slot_order": lb.get("capital_slot_order"), "bots": lb.get("bots"),
                        "totals": lb.get("totals"), "reconciliation": lb.get("reconciliation"), "tier_table": lb.get("tier_table"),
                        "desk_score_weights": {"net_expectancy": 0.35, "profit_factor": 0.25, "consistency_drawdown": 0.25, "execution_discipline": 0.15}},
        "breakdowns": {"by_sleeve": brk("sleeve"), "by_asset_class": brk("asset_class"), "by_side": brk("side"),
                       "by_exit": brk("exit_kind") if False else None},
        "open_positions": opens, "watchlist": watch, "closed_trades": trades,
        "pipeline": pipeline, "tripwires": out["tripwires"], "escalations": out["escalate_now"], "wake_jarvis": out["wake_jarvis"],
        "risk": {"policy_rulings": rr.get("policy_rulings", []), "pending_policy_rulings": rr.get("pending_policy_rulings", []),
                 "owner_decisions_open": rr.get("owner_decisions_open", []),
                 "hard_caps": {"rl1_risk_usd": 25.0, "rlx_risk_usd": 10.0, "max_open_risk_usd": 100.0, "asset_class_open_risk_usd": 75.0,
                               "daily_loss_halt_usd": -100.0, "rolling_5d_cut_usd": -250.0, "max_dd_halt_usd": -500.0}},
        "roster": roster,
        "schedule": {"timezone": "America/Denver (%s, UTC%s)" % (now.astimezone(MT).strftime("%Z"), now.astimezone(MT).strftime("%z")[:3]),
                     "coverage": "lean 24/7 schedule: %d desk cycles per week across all sessions (cron below, CRON_TZ=America/Denver)" % RUNS_PER_WEEK,
                     "routines": [{k: r[k] for k in ("id", "label", "cron", "window")} for r in ROUTINES],
                     "next_runs": next_runs(now, 6),
                     "gaps_over_75min": schedule_gaps(now),
                     "planned_gaps_note": "gaps over 75 min are expected on the lean 36-run/week schedule",
                     "session_mt": {"premarket": "02:00-07:30", "regular": "07:30-14:00", "after_hours": "14:00-18:00",
                                    "rl1_entry_cutoff": "13:00", "losing_0dte_exit": "12:00", "all_0dte_flat": "13:00", "rl1_flatten": "13:55"},
                     "next_regular_session": next_regular_session(now),
                     "upcoming": [{"what": o["id"] + " " + o["symbol"] + " 24h time-stop", "at_mt": o["time_stop_mt"]} for o in opens if o.get("time_stop_mt")]},
    }
    by_exit = {}
    for t in trades:
        k = "TP1" if t["exit_reason"].startswith("TP1") else ("stop" if t["exit_reason"].startswith("stop") else "time stop")
        x = by_exit.setdefault(k, {"key": k, "closed": 0, "pnl_usd": 0.0}); x["closed"] += 1; x["pnl_usd"] = round(x["pnl_usd"] + t["pnl_usd"], 2)
    dash["breakdowns"]["by_exit"] = sorted(by_exit.values(), key=lambda x: -x["closed"])
    if len(trades) != book["closed"]: err("dashboard: closed_trades count mismatch")
    if abs(sum(t["pnl_usd"] for t in trades) - book["realized_pnl_usd"]) > 0.005: err("dashboard: closed_trades P&L does not sum to realized")
    return dash

def main():
    as_json = "--json" in sys.argv
    strict = "--strict" in sys.argv
    now = dt.datetime.now(UTC)
    data, items = {}, {}
    for name, spec in FILES.items():
        data[name] = load(name)
        items[name] = validate_queue(name, data[name], spec) if data[name] is not None else []
    sig, prop, grd, rul, exe = (items[n] for n in FILES)

    # --- heartbeat
    hb = load("desk_heartbeat.json")
    if isinstance(hb, dict):
        for k in ENVELOPE:
            if k not in hb: err("desk_heartbeat.json: missing envelope field '" + k + "'")
        bots = hb.get("bots")
        if not isinstance(bots, list): err("desk_heartbeat.json: 'bots' must be a list"); bots = []
        names = [b.get("name") for b in bots if isinstance(b, dict)]
        if sorted(names) != sorted(EXPECTED_BOTS): err("desk_heartbeat.json: bots must be exactly the 12 desk bots; got " + str(names))
        for b in bots:
            for k in ("name", "role", "stage", "latest_artifacts", "output_queue"):
                if k not in b: err("desk_heartbeat.json: bot " + str(b.get("name")) + " missing '" + k + "'")
            for a in b.get("latest_artifacts", []):
                if not os.path.exists(os.path.join(DESK, a)): warn("heartbeat: artifact not found for " + b["name"] + ": " + a)
        stale_hb = []
        now0 = dt.datetime.now(UTC)
        hb_limit = heartbeat_stale_seconds(now0)
        for b in bots:
            ls = b.get("last_seen_utc")
            if not ls:
                continue
            t = parse_ts(ls)
            if t is None:
                err("desk_heartbeat.json: " + str(b.get("name")) + " last_seen_utc " + repr(ls) + " is not ISO-8601")
            elif (now0 - t).total_seconds() > hb_limit:
                stale_hb.append(str(b.get("name")))
        if stale_hb:
            warn("stale heartbeat (no stamp since the last due desk cycle, limit %.1fh): %s" % (hb_limit / 3600, ", ".join(stale_hb)))
        hbt = parse_ts(hb.get("updated_utc"))
        if hbt is not None and (now0 - hbt).total_seconds() > hb_limit:
            warn("desk_heartbeat.json itself last updated %s (> %.1fh ago, before the last due desk cycle): no bot has stamped since" % (hb.get("updated_utc"), hb_limit / 3600))
    else:
        bots = []
        stale_hb = []

    # --- cross-references (errors)
    sig_ids = {s["id"] for s in sig if "id" in s}
    prop_by = {p["id"]: p for p in prop if "id" in p}
    guard_prop = {}
    for g in grd:
        pid = g.get("proposal_id")
        if g.get("check_type") == "proposal_prelisting":
            if pid not in prop_by: err("guard " + str(g.get("id")) + ": unknown proposal_id " + str(pid))
            guard_prop.setdefault(pid, []).append(g)
        elif g.get("check_type") == "open_position_monitor":
            if not g.get("position_id"): err("guard " + str(g.get("id")) + ": open_position_monitor needs position_id")
        else:
            err("guard " + str(g.get("id")) + ": unknown check_type " + str(g.get("check_type")))
    ruled = {}
    for r in rul:
        if r.get("proposal_id") not in prop_by: err("ruling " + str(r.get("id")) + ": unknown proposal_id")
        else:
            ruled.setdefault(r["proposal_id"], []).append(r)
            if not any(g.get("result") == "PASS" for g in guard_prop.get(r["proposal_id"], [])):
                err("ruling " + str(r.get("id")) + ": proposal has no guard PASS (Stage 3 must precede Stage 4)")
    logged = {}
    for e in exe:
        if str(e.get("proposal_id") or "").startswith("TJ-"):
            continue      # free-play trade (2026-12-19): the journal plan TJ-... stands in for the proposal/guard/ruling chain
        if e.get("proposal_id") not in prop_by: err("execution_log " + str(e.get("id")) + ": unknown proposal_id")
        else:
            logged.setdefault(e["proposal_id"], []).append(e)
            if not any(r.get("ruling") in ("APPROVE", "APPROVE_WITH_CHANGES") for r in ruled.get(e["proposal_id"], [])):
                err("execution_log " + str(e.get("id")) + ": proposal has no APPROVE ruling (Stage 4 must precede Stage 5)")
    for p in prop:
        for sid in p.get("signal_ids", []) or []:
            if sid not in sig_ids: err("proposal " + str(p.get("id")) + ": unknown signal_id " + str(sid))
        if p.get("mode") not in ("paper", "shadow"): err("proposal " + str(p.get("id")) + ": mode must be paper|shadow")

    validate_signals(sig)

    # --- per-stage counts
    consumed_sigs = {sid for p in prop if p.get("status") not in ("withdrawn", "expired") for sid in (p.get("signal_ids") or [])}
    expired_sigs = [s["id"] for s in sig if s.get("status") in ("watch", "actionable") and (parse_ts(s.get("ttl_utc")) or now) < now]
    stage = {
        "1_scan":      {"owner": "F.R.I.D.A.Y + E.D.I.T.H", "signals_total": len(sig), "watch": sum(s.get("status") == "watch" for s in sig),
                        "actionable": sum(s.get("status") == "actionable" for s in sig), "ttl_expired_unmarked": len(expired_sigs)},
        "2_setup":     {"owner": "V.I.S.I.O.N / A.T.H.E.N.A / P.L.A.T.O", "pending_in": sum(1 for s in sig if s.get("status") == "actionable" and s["id"] not in consumed_sigs),
                        "proposals_total": len(prop)},
        "3_guard":     {"owner": "M.E.R.C.U.R.Y", "pending_in": sum(1 for p in prop if p.get("status") == "pending_guard" and p["id"] not in guard_prop),
                        "proposal_checks": sum(1 for g in grd if g.get("check_type") == "proposal_prelisting"),
                        "position_monitors": sum(1 for g in grd if g.get("check_type") == "open_position_monitor"),
                        "pass": sum(g.get("result") == "PASS" for g in grd), "fail": sum(g.get("result") == "FAIL" for g in grd)},
        "4_risk":      {"owner": "V.E.R.O.N.I.C.A", "pending_in": sum(1 for p in prop if p.get("status") == "guard_pass" and p["id"] not in ruled),
                        "rulings": len(rul), "approve": sum(r.get("ruling", "").startswith("APPROVE") for r in rul), "veto": sum(r.get("ruling") == "VETO" for r in rul),
                        "pending_policy_rulings": sum(1 for r in (data["risk_rulings.json"] or {}).get("pending_policy_rulings", []) if r.get("status") == "pending"),
                        "additional_open_items": sum(1 for r in (data["risk_rulings.json"] or {}).get("additional_open_items", []) if r.get("status") == "pending")},
        "5_execution": {"owner": "H.O.M.E.R", "pending_in": sum(1 for p in prop if p.get("status") in ("approved", "approved_with_changes") and p.get("mode") == "paper" and p["id"] not in logged),
                        "log_entries": len(exe)},
    }
    escalate = []  # reasons to wake J.A.R.V.I.S now
    for g in grd:
        if g.get("alert_level") == "red" or g.get("result") == "FAIL" and g.get("check_type") == "open_position_monitor":
            escalate.append({"level": "P1", "why": "red/FAIL on open position", "ref": g.get("id")})
        if g.get("p0"): escalate.append({"level": "P0", "why": "guard flagged P0", "ref": g.get("id")})
    for r in rul:
        if r.get("ruling") == "VETO" and r.get("needs_escalation"): escalate.append({"level": "P1", "why": "veto needing escalation", "ref": r.get("id")})
    for p in prop:
        if p.get("status") in ("approved", "approved_with_changes") and p.get("mode") == "paper" and p["id"] not in logged:
            escalate.append({"level": "ready", "why": "approved setup ready to log", "ref": p["id"]})

    book = book_metrics()
    marks = marks_info(book)
    no_write = "--no-write" in sys.argv
    lb = validate_leaderboard(book, write_ok=not no_write)
    consistency_checks(data["risk_rulings.json"], hb if isinstance(hb, dict) else None)
    stage["6_review"] = {"owner": "K.A.R.E.N + J.A.R.V.I.S", "leaderboard_rev": lb.get("rev"), "reconciled": bool(lb.get("reconciliation", {}).get("ok")),
                         "tier_counts": {t: sum(1 for b in lb.get("bots", []) if b.get("tier") == t) for t in ("TIER_3", "TIER_2", "TIER_1", "TIER_0", "HALT")},
                         "red_team_audits_required": [b["name"] for b in lb.get("bots", []) if b.get("red_team_audit_required")]}
    trip = {}
    if book.get("available"):
        tot = book["total_pnl_usd"]
        day_total = round(book["mt_day_realized_pnl_usd"] + book["unrealized_pnl_usd"], 2)
        trip = {
            "tier1_daily_loss": {"limit_usd": -100.0, "mt_day_realized_plus_unrealized_usd": day_total, "yellow_at_usd": -75.0,
                                 "state": "HALT" if day_total <= -100 else ("YELLOW" if day_total <= -75 else "OK")},
            "tier2_rolling_5d": {"limit_usd": -250.0, "approx_window_pnl_usd": tot, "note": "book restarted clean at the 2026-12-11 reset, so the whole book is inside the 5-day window",
                                 "state": "CUT_RISK_50" if tot <= -250 else "OK"},
            "tier3_drawdown": {"limit_usd": -500.0, "realized_curve_max_drawdown_usd": book["realized_curve_max_drawdown_usd"],
                               "state": "FULL_HALT" if min(tot, book["realized_curve_max_drawdown_usd"]) <= -500 else "OK"},
            "open_risk": {"cap_usd": 100.0, "asset_class_cap_usd": 75.0, "open_risk_usd": marks.get("open_risk_usd"),
                          "state": "OK" if (marks.get("open_risk_usd") or 0) <= 75 else "CHECK"},
        }
        for k, v in trip.items():
            if v.get("state") not in ("OK",): escalate.append({"level": "P1", "why": "tripwire " + k + " = " + v["state"], "ref": k})
    for b in lb.get("bots", []):
        if b.get("tier") in ("TIER_0", "HALT"): escalate.append({"level": "P1", "why": b["name"] + " demoted to " + b["tier"] + ": " + "; ".join(b.get("tier_reasons", [])), "ref": "bot_leaderboard.json"})
    # staleness
    inflight = any(p.get("status") in ("pending_guard", "guard_pass", "approved", "approved_with_changes") for p in prop)
    age = marks.get("age_seconds")
    if age is not None:
        if inflight and age > 60:
            escalate.append({"level": "P0", "why": "stale marks (>60s) with a proposal in flight - integrity breaker", "ref": "live-marks.json"})
        elif book.get("open") and age > 3600:
            escalate.append({"level": "P1", "why": "open positions but marks are %d min old (> 60 min): stops cannot be trusted - refresh via H.O.M.E.R" % (age // 60), "ref": "live-marks.json"})
        elif age > (900 if book.get("open") else 3900):
            warn("live-marks.json is " + str(age // 60) + " min old (as_of " + str(marks.get("as_of_utc")) + "); H.O.M.E.R must refresh before any new entry or guard check")
    if expired_sigs: warn("signals past ttl but not marked expired: " + ", ".join(expired_sigs))

    out = {
        "generated_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "generated_mt": now.astimezone(MT).strftime("%Y-%m-%d %H:%M %Z"),
        "mode": "PAPER_ONLY", "valid": not errors, "errors": errors, "warnings": warnings,
        "stages": stage, "escalate_now": escalate, "wake_jarvis": bool(escalate),
        "book": book, "marks": marks, "tripwires": trip,
        "heartbeat": {"bots": len(bots), "silent_never_stamped": [b["name"] for b in bots if not b.get("last_seen_utc")], "stale": stale_hb},
    }
    out["leaderboard"] = {"rev": lb.get("rev"), "totals": lb.get("totals"), "reconciled": bool(lb.get("reconciliation", {}).get("ok")),
                          "bots": [{"name": b["name"], "tier": b["tier"], "x": b["risk_multiplier"], "closed": b["closed"], "total_pnl_usd": b["total_pnl_usd"], "desk_score": b["desk_score"]} for b in lb.get("bots", [])]}
    if book.get("available") and not no_write:
        dash = build_dashboard(out, book, marks, lb, data, hb if isinstance(hb, dict) else None, now)
        out["valid"] = not errors; dash["validation"] = {"valid": out["valid"], "errors": errors, "warnings": warnings}
        with open(DASH, "w", encoding="utf-8") as fh:
            json.dump(dash, fh, indent=2); fh.write("\n")
        out["dashboard_data"] = DASH
    if as_json:
        print(json.dumps(out, indent=2))
    else:
        L = []
        L.append("DESK PIPELINE STATUS  " + out["generated_mt"] + "  (" + out["generated_utc"] + ")  PAPER_ONLY")
        L.append("validation: " + ("OK" if not errors else "FAILED") + "  errors=" + str(len(errors)) + " warnings=" + str(len(warnings)))
        for e in errors: L.append("  ERROR  " + e)
        for w in warnings: L.append("  WARN   " + w)
        L.append("")
        L.append("STAGES (pending_in = work waiting for that stage)")
        s = stage
        L.append("  1 scan     signals=%d watch=%d actionable=%d" % (s["1_scan"]["signals_total"], s["1_scan"]["watch"], s["1_scan"]["actionable"]))
        L.append("  2 setup    pending_in=%d proposals=%d" % (s["2_setup"]["pending_in"], s["2_setup"]["proposals_total"]))
        L.append("  3 guard    pending_in=%d position_monitors=%d pass=%d fail=%d" % (s["3_guard"]["pending_in"], s["3_guard"]["position_monitors"], s["3_guard"]["pass"], s["3_guard"]["fail"]))
        L.append("  4 risk     pending_in=%d rulings=%d policy_rulings_pending=%d (+%d open item)" % (s["4_risk"]["pending_in"], s["4_risk"]["rulings"], s["4_risk"]["pending_policy_rulings"], s["4_risk"]["additional_open_items"]))
        L.append("  5 execute  pending_in=%d log_entries=%d" % (s["5_execution"]["pending_in"], s["5_execution"]["log_entries"]))
        L.append("")
        if book.get("available"):
            L.append("PAPER BOOK  closed=%d (W%d/L%d, %s%% win)  open=%d  realized=$%.2f  unrealized=$%.2f  total=$%.2f (%.2f%% of $10k)" % (
                book["closed"], book["wins"], book["losses"], book["win_rate_pct"], book["open"], book["realized_pnl_usd"], book["unrealized_pnl_usd"], book["total_pnl_usd"], book["total_pnl_pct_of_10k"]))
            L.append("            profit_factor=%s avg_R=%s  by class: %s" % (book["profit_factor"], book["avg_r_closed"], ", ".join(k + " $" + str(v["pnl_usd"]) + "/" + str(v["closed"]) for k, v in book["by_asset_class"].items())))
            for o in book["open_positions"]: L.append("  open %s %s %s  pnl=$%.2f  R=%.3f" % (o["id"], o["symbol"], o["side"], o["pnl_usd"], o["r"]))
        if marks.get("available"):
            L.append("MARKS       as_of=%s age=%ss open_risk=$%s nearest_stop=%s" % (marks["as_of_utc"], marks["age_seconds"], marks["open_risk_usd"], marks["nearest_stop"]))
        for k, v in trip.items(): L.append("TRIPWIRE    %-18s %s" % (k, v["state"]))
        L.append("")
        L.append("WAKE J.A.R.V.I.S NOW: " + ("YES" if escalate else "no"))
        for e in escalate: L.append("  [%s] %s (%s)" % (e["level"], e["why"], e["ref"]))
        L.append("HEARTBEAT   bots=%d never-stamped=%d" % (out["heartbeat"]["bots"], len(out["heartbeat"]["silent_never_stamped"])))
        lbo = out["leaderboard"]
        L.append("LEADERBOARD rev=%s reconciled=%s totals realized=$%.2f unrealized=$%.2f total=$%.2f" % (lbo["rev"], lbo["reconciled"], lbo["totals"]["realized_pnl_usd"], lbo["totals"]["unrealized_pnl_usd"], lbo["totals"]["total_pnl_usd"]))
        for b in lbo["bots"]: L.append("  bot    %-14s %-7s x%.2f closed=%d pnl=$%.2f score=%.1f" % (b["name"], b["tier"], b["x"], b["closed"], b["total_pnl_usd"], b["desk_score"]))
        if out.get("dashboard_data"): L.append("DASHBOARD   " + out["dashboard_data"])
        print("\n".join(L))
    return 1 if errors or (strict and warnings) else 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as ex:
        print("pipeline_status.py: unexpected failure: " + repr(ex), file=sys.stderr)
        sys.exit(2)
