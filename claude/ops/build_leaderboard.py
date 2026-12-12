#!/usr/bin/env python3
"""Compute ops/bot_leaderboard.json from paper-trade-book.csv + live-marks.json.

Implements ops/bot_rewards_policy.md v1.0 (risk_policy.md §10, v0.3). Stdlib only.
Rows are attributed ONLY by their batch column to the 5 active alpha bots.
Legacy sleeves (B1 / RL-1 / RL-X / RC-1) were retired in the 2026-12-11 owner-directed
P&L reset and archived under archive/legacy-pre-reset-20261211/; any row whose batch is not
an active bot tag is reported as an unknown batch and fails reconciliation.

Usage: python3 build_leaderboard.py [--print]     (writes ops/bot_leaderboard.json)
Import: from build_leaderboard import compute      (pure; no writes)
"""
import csv, json, os, sys, hashlib, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.dirname(HERE)
BOOK = os.path.join(DESK, "paper-trade-book.csv")
MARKS = os.path.join(DESK, "live-marks.json")
OUT = os.path.join(HERE, "bot_leaderboard.json")
UTC = dt.timezone.utc
REF_EQUITY = 10000.0
SLEEVE = 2000.0
HARD_CAP = {"RL-1": 25.0, "RL-X": 10.0}
BASE = {"RL-1": 16.0, "RL-X": 6.0, "options": 16.0}
BASE_OPEN_RISK = 32.0
TIERS = {  # key -> (label, multiplier, max concurrent positions, slot priority)
    "HALT":   ("HALT", 0.0, 0, 5),
    "TIER_0": ("Tier 0 - Probation / Cooldown", 0.5, 1, 4),
    "TIER_1": ("Tier 1 - Standard", 1.0, 2, 3),
    "TIER_2": ("Tier 2 - Proven", 1.25, 3, 2),
    "TIER_3": ("Tier 3 - Elite", 1.5, 4, 1),
}
ACTIVE_BOTS = [  # name, batch tags, mandate
    ("V.I.S.I.O.N", ["VI-ORB", "VI-VWAP", "VI-HOD"], "Intraday momentum & opening-range (equities/ETFs, long-only crypto)", "019423a3-7751-48e3-88c6-2d9008cd51f6"),
    ("A.T.H.E.N.A", ["PA"], "Intraday options & catalysts (defined-risk)", "702fd817-7da2-4bc9-8862-c8d65a2b287f"),
    ("A.P.O.L.L.O", ["AP", "AP-CRYPTO"], "24/7 long-only spot crypto trader (research/apollo_crypto_playbook.md)", "11a6634e-00a6-4eaf-a5c5-23c17655dcd5"),
    ("H.E.R.M.E.S", ["HM-EXT"], "Extended-hours & 24h market trader, RL-X only (research/hermes_extended_playbook.md)", "300e6c1e-b32a-4298-938b-69bcc42e766d"),
    ("P.L.A.T.O", ["PL"], "Track A swing / quant (shadow by default)", None),
]
RESET_UTC = "2026-12-11T23:33:43Z"  # clean $10,000.00 paper start; legacy history archived

def f(v):
    return float(v) if v not in (None, "") else 0.0

def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        h.update(fh.read())
    return h.hexdigest()

def fingerprint():
    return {"paper-trade-book.csv": sha(BOOK), "live-marks.json": sha(MARKS)}

def day_of(s):
    return s[:10] if s else None

def stats(rows, as_of_day):
    closed = sorted([r for r in rows if r["status"] == "closed"], key=lambda r: f(r["seq"]))
    opened = [r for r in rows if r["status"] == "open"]
    pn = [f(r["pnl_usd"]) for r in closed]
    wins = [p for p in pn if p > 0]; losses = [p for p in pn if p < 0]
    realized = round(sum(pn), 2); unreal = round(sum(f(r["pnl_usd"]) for r in opened), 2)
    gp = round(sum(wins), 2); gl = round(-sum(losses), 2)
    pf = round(gp / gl, 3) if gl > 0 else (None if wins else 0.0)  # None = no losses yet (infinite PF)
    avg_r = round(sum(f(r["r"]) for r in closed) / len(closed), 3) if closed else 0.0
    # equity curve: closed in seq order, then current unrealized as final mark
    def dd_of(events):
        cum, peak, mdd = 0.0, 0.0, 0.0
        for p in events:
            cum += p; peak = max(peak, cum); mdd = min(mdd, cum - peak)
        return round(mdd, 2)
    events = pn + ([unreal] if opened else [])
    mdd = dd_of(events)
    cutoff = (dt.date.fromisoformat(as_of_day) - dt.timedelta(days=7)).isoformat()
    recent = [f(r["pnl_usd"]) for r in closed if (day_of(r["closed_utc"]) or "") >= cutoff] + ([unreal] if opened else [])
    r5 = dd_of(recent)
    streak, max_streak = 0, 0
    for p in pn:
        streak = streak + 1 if p < 0 else 0
        max_streak = max(max_streak, streak)
    cur = 0
    for p in reversed(pn):
        if p < 0: cur += 1
        else: break
    last10 = (closed + opened)[-10:]
    viol = []
    for r in closed + opened:
        why = []
        if r["status"] == "closed" and f(r["r"]) < -1.06: why.append("loss beyond 6% R slack")
        if f(r["entry"]) < 1.0 and r["asset_class"] != "crypto": why.append("entry price < $1.00")
        if r["asset_class"] == "crypto" and r["side"] == "short": why.append("crypto short (non-executable on Robinhood spot)")
        if why: viol.append({"id": r["id"], "why": why, "in_last_10": r in last10})
    v10 = sum(1 for v in viol if v["in_last_10"])
    best = max(closed, key=lambda r: f(r["pnl_usd"]), default=None)
    worst = min(closed, key=lambda r: f(r["pnl_usd"]), default=None)
    return {
        "closed": len(closed), "open": len(opened), "wins": len(wins), "losses": len(losses),
        "win_rate_pct": round(100 * len(wins) / len(closed), 1) if closed else 0.0,
        "realized_pnl_usd": realized, "unrealized_pnl_usd": unreal, "total_pnl_usd": round(realized + unreal, 2),
        "gross_profit_usd": gp, "gross_loss_usd": gl, "profit_factor": pf,
        "avg_r": avg_r, "expectancy_usd": round(realized / len(closed), 2) if closed else 0.0,
        "max_drawdown_usd": mdd, "max_drawdown_pct_of_sleeve": round(100 * mdd / SLEEVE, 2),
        "rolling_5d_drawdown_usd": r5, "rolling_5d_drawdown_pct_of_sleeve": round(100 * r5 / SLEEVE, 2),
        "max_consecutive_losses": max_streak, "current_loss_streak": cur,
        "violations": viol, "violations_last_10": v10,
        "best_trade": {"id": best["id"], "symbol": best["symbol"], "pnl_usd": f(best["pnl_usd"])} if best else None,
        "worst_trade": {"id": worst["id"], "symbol": worst["symbol"], "pnl_usd": f(worst["pnl_usd"])} if worst else None,
        "trade_ids": [r["id"] for r in closed], "open_ids": [r["id"] for r in opened],
    }

def tier_of(s):
    reasons = []
    pf = s["profit_factor"]; pf_eff = pf if pf is not None else (99.0 if s["wins"] else None)
    if s["max_drawdown_pct_of_sleeve"] <= -3.5:
        return "HALT", ["bot drawdown %.2f%% <= -3.50%% of sleeve" % s["max_drawdown_pct_of_sleeve"]], False
    if s["rolling_5d_drawdown_pct_of_sleeve"] <= -2.0: reasons.append("rolling 5d drawdown %.2f%% <= -2.00%%" % s["rolling_5d_drawdown_pct_of_sleeve"])
    if s["max_consecutive_losses"] >= 5: reasons.append("%d consecutive losses" % s["max_consecutive_losses"])
    if s["closed"] >= 8 and pf_eff is not None and pf_eff < 0.75: reasons.append("PF %.2f < 0.75 over %d trades" % (pf_eff, s["closed"]))
    if s["violations"]: reasons.append("%d rule/venue violation(s)" % len(s["violations"]))
    if reasons: return "TIER_0", reasons, False
    exp = s["avg_r"] if s["avg_r"] is not None else 0.0
    dd = -s["max_drawdown_pct_of_sleeve"]
    if s["closed"] >= 20 and pf_eff is not None and pf_eff >= 1.5 and exp > 0.25 and dd < 2.5 and s["violations_last_10"] == 0:
        return "TIER_3", ["elite criteria met"], False
    if s["closed"] >= 10 and pf_eff is not None and pf_eff >= 1.25 and exp > 0.10 and dd < 3.0:
        return "TIER_2", ["proven criteria met"], False
    watch = s["closed"] >= 8 and pf_eff is not None and 0.75 <= pf_eff < 0.90
    if s["closed"] < 10: reasons = ["new / small sample (%d closed < 10)" % s["closed"]]
    else: reasons = ["neutral performance"]
    return "TIER_1", reasons, watch

def desk_score(s):
    if s["closed"] == 0:
        c = {"E": 50.0, "PF": 50.0, "C": 50.0,
             "X": max(0.0, 100 - 25 * s["violations_last_10"]) if s["open"] else 50.0}
    else:
        pf = s["profit_factor"]
        c = {
            "E": 100 * clamp(((s["avg_r"] or 0) + 0.5) / 1.0),
            "PF": 100.0 if pf is None and s["wins"] else 100 * clamp(((pf or 0) - 0.5) / 1.5),
            "C": 70 * clamp(1 + s["max_drawdown_pct_of_sleeve"] / 3.5) + 30 * clamp(1 - s["max_consecutive_losses"] / 5),
            "X": max(0.0, 100 - 25 * s["violations_last_10"] - 5 * max(0.0, 5.0 - 5.0)),
        }
    c = {k: round(v, 1) for k, v in c.items()}
    return round(0.35 * c["E"] + 0.25 * c["PF"] + 0.25 * c["C"] + 0.15 * c["X"], 1), c

def entry(name, kind, batches, rows, as_of_day, extra):
    s = stats(rows, as_of_day)
    tier, why, watch = tier_of(s)
    label, mult, maxpos, prio = TIERS[tier]
    score, comp = desk_score(s)
    alloc_mult = mult if kind == "active_bot" else 0.0
    e = {"name": name, "kind": kind, "batches": batches}
    e.update(extra)
    e.update(s)
    e.update({
        "tier": tier if kind == "active_bot" else tier, "tier_label": label, "tier_reasons": why, "watch_flag": watch,
        "tier_is_diagnostic_only": kind != "active_bot",
        "risk_multiplier": alloc_mult,
        "effective_risk_usd": {"RL-1": round(min(BASE["RL-1"] * alloc_mult, HARD_CAP["RL-1"]), 2),
                               "RL-X": round(min(BASE["RL-X"] * alloc_mult, HARD_CAP["RL-X"]), 2),
                               "options": round(min(BASE["options"] * alloc_mult, HARD_CAP["RL-1"]), 2)},
        "open_risk_budget_usd": round(BASE_OPEN_RISK * alloc_mult, 2),
        "max_concurrent_positions": maxpos if kind == "active_bot" else 0,
        "slot_priority": prio if kind == "active_bot" else None,
        "red_team_audit_required": tier in ("TIER_0", "HALT") and kind == "active_bot",
        "desk_score": score, "desk_score_components": comp,
    })
    return e

def compute():
    rows = list(csv.DictReader(open(BOOK, newline="", encoding="utf-8")))
    marks = json.load(open(MARKS, encoding="utf-8"))
    as_of = marks.get("as_of_utc") or dt.datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    as_of_day = as_of[:10]
    known = {b for _, tags, _, _ in ACTIVE_BOTS for b in tags}
    unknown = sorted({r["batch"] for r in rows} - known)
    bots = []
    for name, tags, mandate, aid in ACTIVE_BOTS:
        bots.append(entry(name, "active_bot", tags, [r for r in rows if r["batch"] in tags], as_of_day,
                          {"mandate": mandate, "agent_id": aid, "status": "ready_for_paper_attribution",
                           "sleeve_equity_usd": SLEEVE}))
    allx = bots
    tot = {k: round(sum(e[k] for e in allx), 2) for k in ("realized_pnl_usd", "unrealized_pnl_usd", "total_pnl_usd")}
    tot.update({"closed": sum(e["closed"] for e in allx), "open": sum(e["open"] for e in allx)})
    book_real = round(sum(f(r["pnl_usd"]) for r in rows if r["status"] == "closed"), 2)
    book_unr = round(sum(f(r["pnl_usd"]) for r in rows if r["status"] == "open"), 2)
    rs, os_ = marks.get("realized_summary", {}), marks.get("open_summary", {})
    recon = {
        "book_realized_usd": book_real, "book_unrealized_usd": book_unr, "book_total_usd": round(book_real + book_unr, 2),
        "marks_realized_usd": rs.get("realized_pnl_usd"), "marks_unrealized_usd": os_.get("unrealized_pnl_usd"), "marks_total_usd": marks.get("total_pnl_usd"),
        "book_rows": len(rows), "attributed_rows": tot["closed"] + tot["open"], "unknown_batches": unknown,
    }
    recon["ok"] = (not unknown and recon["attributed_rows"] == len(rows)
                   and abs(tot["realized_pnl_usd"] - book_real) < 0.005 and abs(tot["unrealized_pnl_usd"] - book_unr) < 0.005
                   and rs.get("realized_pnl_usd") is not None and abs(float(rs["realized_pnl_usd"]) - book_real) < 0.005
                   and os_.get("unrealized_pnl_usd") is not None and abs(float(os_["unrealized_pnl_usd"]) - book_unr) < 0.005
                   and marks.get("total_pnl_usd") is not None and abs(float(marks["total_pnl_usd"]) - (book_real + book_unr)) < 0.005)
    ranked = sorted(bots, key=lambda e: (e["slot_priority"], -e["desk_score"], e["name"]))
    return {
        "schema_version": "1.0", "queue": "bot_leaderboard", "rev": 1,
        "updated_utc": dt.datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "updated_by": "J.A.R.V.I.S (build_leaderboard.py)",
        "mode": "PAPER_ONLY", "policy": "ops/bot_rewards_policy.md v1.0 / risk_policy.md v0.3 §10",
        "marks_as_of_utc": as_of, "source_fingerprint": fingerprint(),
        "reference_equity_usd": REF_EQUITY, "sleeve_equity_usd": SLEEVE,
        "tier_table": [{"tier": k, "label": v[0], "multiplier": v[1], "rl1_risk_usd": round(min(BASE["RL-1"] * v[1], 25), 2),
                        "rlx_risk_usd": round(min(BASE["RL-X"] * v[1], 10), 2), "open_risk_budget_usd": round(BASE_OPEN_RISK * v[1], 2),
                        "max_concurrent_positions": v[2], "slot_priority": v[3]} for k, v in TIERS.items()],
        "capital_slot_order": [e["name"] for e in ranked],
        "reset_utc": RESET_UTC, "legacy_archive": "archive/legacy-pre-reset-20261211/",
        "bots": bots, "totals": tot, "reconciliation": recon,
    }

def main():
    lb = compute()
    if os.path.exists(OUT):
        try:
            lb["rev"] = int(json.load(open(OUT, encoding="utf-8")).get("rev", 0)) + 1
        except Exception:
            pass
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(lb, fh, indent=2); fh.write("\n")
    t = lb["totals"]
    print("bot_leaderboard.json written: %d active bots; realized=%.2f unrealized=%.2f total=%.2f; reconciled=%s"
          % (len(lb["bots"]), t["realized_pnl_usd"], t["unrealized_pnl_usd"], t["total_pnl_usd"], lb["reconciliation"]["ok"]))
    if "--print" in sys.argv:
        for e in lb["bots"]:
            print("  %-26s %-14s closed=%2d open=%d real=%8.2f unr=%7.2f tot=%8.2f PF=%s avgR=%s DD=%s%% %s x%.2f score=%.1f %s"
                  % (e["name"], e["kind"], e["closed"], e["open"], e["realized_pnl_usd"], e["unrealized_pnl_usd"], e["total_pnl_usd"],
                     e["profit_factor"], e["avg_r"], e["max_drawdown_pct_of_sleeve"], e["tier"], e["risk_multiplier"], e["desk_score"], "; ".join(e["tier_reasons"])))
    return 0 if lb["reconciliation"]["ok"] else 1

if __name__ == "__main__":
    sys.exit(main())
