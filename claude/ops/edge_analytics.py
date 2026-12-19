#!/usr/bin/env python3
"""UNIVERSAL-Agent-Trader desk: self-learning edge & coaching analytics (PAPER_ONLY, stdlib only).

Reads paper-trade-book.csv + ops/bot_leaderboard.json and writes ops/edge_analytics.json with performance
slices by bot, strategy tag, asset class, and session window, plus automated coaching_flags.

    python3 ops/edge_analytics.py                       # write ops/edge_analytics.json, print summary
    python3 ops/edge_analytics.py --json                # also print the full JSON
    python3 ops/edge_analytics.py --book-csv X --leaderboard-json Y --out Z   # test overrides

Metrics per slice: closed/open, W/L/BE, win rate, gross profit/loss, profit factor, net P&L, expectancy ($ and R),
avg winner/loser R, payoff ratio, max drawdown (cumulative realized, ledger seq order), best/worst trade.
Coaching rule: any slice with >= 5 closed trades and (expectancy < 0 or PF < 1.0) is flagged for
P.L.A.T.O / K.A.R.E.N / J.A.R.V.I.S (HIGH when expectancy <= -0.25R or PF < 0.75). Clean-slate safe (0 trades).
Session windows use US/Eastern clock on opened_utc:
  pre_market 04:00-09:30 | orb 09:30-10:00 | midday 10:00-15:00 | power_hour 15:00-16:00 |
  after_hours 16:00-20:00 | overnight_247 20:00-04:00 and weekends (24/7 crypto, 23/5 overnight equities)
"""
import argparse, csv, json, os, re, sys, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import desk_paths as DP  # noqa: E402
UTC = dt.timezone.utc
try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:  # pragma: no cover
    ET = dt.timezone(dt.timedelta(hours=-5))

BOTS = ["V.I.S.I.O.N", "A.T.H.E.N.A", "A.P.O.L.L.O", "H.E.R.M.E.S", "P.L.A.T.O"]
ALPHA = {"V.I.S.I.O.N": ["VI-ORB", "VI-VWAP", "VI-HOD"], "A.T.H.E.N.A": ["PA"], "A.P.O.L.L.O": ["AP", "AP-CRYPTO"],
         "H.E.R.M.E.S": ["HM-EXT"], "P.L.A.T.O": ["PL"]}
TAGS = ["VI-ORB", "VI-VWAP", "VI-HOD", "PA", "AP-CRYPTO", "HM-EXT", "Track A"]
CLASSES = ["equity", "option", "crypto"]
SESSIONS = ["pre_market", "orb", "midday", "power_hour", "after_hours", "overnight_247"]
CLASS_MAP = {"stock": "equity", "equity": "equity", "etf": "equity", "option": "option", "crypto": "crypto"}
MIN_FLAG_SAMPLE = 5
OWNERS = ["P.L.A.T.O", "K.A.R.E.N", "J.A.R.V.I.S"]
META_RE = re.compile(r"(\w+)=([^|]*)")


def f(v):
    try:
        return float(v) if v not in (None, "") else 0.0
    except ValueError:
        return 0.0


def parse_ts(s):
    if not s or "T" not in s:
        return None
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=UTC)).astimezone(UTC)
    except ValueError:
        return None


def session_of(opened_utc):
    t = parse_ts(opened_utc)
    if t is None:
        return "unknown"
    e = t.astimezone(ET)
    if e.weekday() >= 5:
        return "overnight_247"
    m = e.hour * 60 + e.minute
    if 240 <= m < 570: return "pre_market"
    if 570 <= m < 600: return "orb"
    if 600 <= m < 900: return "midday"
    if 900 <= m < 960: return "power_hour"
    if 960 <= m < 1200: return "after_hours"
    return "overnight_247"


def tag_of(row):
    m = dict((k, v.strip()) for k, v in META_RE.findall(row.get("reason") or ""))
    t = m.get("tag") or row.get("batch") or "UNKNOWN"
    if t.upper() in ("TRACK A", "PL-TRACK-A"): return "Track A"
    if t == "AP": return "AP-CRYPTO"
    if t.upper().startswith("PA"): return "PA"
    return t


def metrics(rows):
    closed = sorted([r for r in rows if r["status"] == "closed"], key=lambda r: f(r.get("seq")))
    opened = [r for r in rows if r["status"] == "open"]
    pnl = [f(r["pnl_usd"]) for r in closed]
    rr = [f(r["r"]) for r in closed]
    wins = [i for i, p in enumerate(pnl) if p > 0]
    losses = [i for i, p in enumerate(pnl) if p < 0]
    gp = sum(pnl[i] for i in wins); gl = -sum(pnl[i] for i in losses)
    n = len(closed)
    cum = peak = mdd = 0.0
    for p in pnl:
        cum += p; peak = max(peak, cum); mdd = min(mdd, cum - peak)
    if gl > 0:
        pf = round(gp / gl, 3)
    else:
        pf = None  # undefined: no losses (None + pf_note)
    avg_w = sum(rr[i] for i in wins) / len(wins) if wins else 0.0
    avg_l = sum(rr[i] for i in losses) / len(losses) if losses else 0.0
    best = max(closed, key=lambda r: f(r["pnl_usd"]), default=None)
    worst = min(closed, key=lambda r: f(r["pnl_usd"]), default=None)
    return {
        "closed": n, "open": len(opened), "wins": len(wins), "losses": len(losses), "breakeven": n - len(wins) - len(losses),
        "win_rate_pct": round(100 * len(wins) / n, 1) if n else 0.0,
        "gross_profit_usd": round(gp, 2), "gross_loss_usd": round(gl, 2), "net_pnl_usd": round(sum(pnl), 2),
        "profit_factor": pf, "pf_note": None if gl > 0 else ("no losses yet" if wins else "no closed trades" if not n else "no wins or losses"),
        "expectancy_usd": round(sum(pnl) / n, 2) if n else 0.0,
        "expectancy_r": round(sum(rr) / n, 3) if n else 0.0,
        "avg_winner_r": round(avg_w, 3), "avg_loser_r": round(avg_l, 3),
        "payoff_ratio": round(avg_w / abs(avg_l), 3) if avg_l else None,
        "max_drawdown_usd": round(mdd, 2),
        "unrealized_pnl_usd": round(sum(f(r["pnl_usd"]) for r in opened), 2),
        "best_trade": {"id": best["id"], "pnl_usd": f(best["pnl_usd"])} if best else None,
        "worst_trade": {"id": worst["id"], "pnl_usd": f(worst["pnl_usd"])} if worst else None,
    }


ADVICE = {
    "bot": "Cut this bot to Tier 0 review: K.A.R.E.N audits rule adherence; P.L.A.T.O re-tests its entry filter on the losing sample.",
    "strategy_tag": "Tighten or pause this setup: require higher-quality triggers (volume/RVOL, catalyst) or widen TP1 vs cost; re-validate out-of-sample.",
    "asset_class": "Reduce exposure in this asset class: raise the spread/cost-drag bar and prefer only the highest-conviction tickets.",
    "session": "Stop trading this session window until reviewed: liquidity/spread or timing is likely eroding edge.",
}


def coaching(slices):
    flags = []
    for dim, d in slices.items():
        for key, m in d.items():
            if m["closed"] < MIN_FLAG_SAMPLE:
                continue
            pf = m["profit_factor"]
            why = []
            if m["expectancy_usd"] < 0 or m["expectancy_r"] < 0:
                why.append("negative expectancy %.3fR ($%.2f/trade)" % (m["expectancy_r"], m["expectancy_usd"]))
            if pf is not None and pf < 1.0:
                why.append("profit factor %.2f < 1.00" % pf)
            if not why:
                continue
            high = m["expectancy_r"] <= -0.25 or (pf is not None and pf < 0.75)
            flags.append({"id": "COACH-%s-%s" % (dim.upper(), re.sub(r"[^A-Za-z0-9]+", "", key).upper()),
                          "dimension": dim, "key": key, "severity": "HIGH" if high else "MEDIUM",
                          "closed": m["closed"], "win_rate_pct": m["win_rate_pct"], "profit_factor": pf,
                          "expectancy_r": m["expectancy_r"], "expectancy_usd": m["expectancy_usd"],
                          "max_drawdown_usd": m["max_drawdown_usd"], "why": why,
                          "recommendation": ADVICE["session" if dim == "session_window" else dim], "owners": OWNERS})
    flags.sort(key=lambda x: (x["severity"] != "HIGH", x["expectancy_r"]))
    return flags


def compute(book_csv, leaderboard_json):
    with open(book_csv, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    lb = {}
    try:
        with open(leaderboard_json, encoding="utf-8") as fh:
            lb = json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        lb = {}
    batch_to_bot = {b: n for n, bs in ALPHA.items() for b in bs}
    for b in lb.get("bots", []) or []:
        for t in b.get("batches", []) or []:
            batch_to_bot[t] = b.get("name")
    tiers = {b.get("name"): {"tier": b.get("tier"), "risk_multiplier": b.get("risk_multiplier"), "desk_score": b.get("desk_score")}
             for b in lb.get("bots", []) or [] if b.get("kind", "active_bot") == "active_bot"}
    groups = {"bot": {k: [] for k in BOTS}, "strategy_tag": {k: [] for k in TAGS},
              "asset_class": {k: [] for k in CLASSES}, "session_window": {k: [] for k in SESSIONS}}
    for r in rows:
        groups["bot"].setdefault(batch_to_bot.get(r["batch"], "UNATTRIBUTED"), []).append(r)
        groups["strategy_tag"].setdefault(tag_of(r), []).append(r)
        groups["asset_class"].setdefault(CLASS_MAP.get(r["asset_class"], r["asset_class"]), []).append(r)
        groups["session_window"].setdefault(session_of(r["opened_utc"]), []).append(r)
    slices = {dim: {k: metrics(v) for k, v in d.items()} for dim, d in groups.items()}
    for name, m in slices["bot"].items():
        if name in tiers: m["leaderboard"] = tiers[name]
    overall = metrics(rows)
    flags = coaching(slices)
    return {
        "schema_version": "1.0", "queue": "edge_analytics", "generated_utc": dt.datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated_by": "ops/edge_analytics.py", "mode": "PAPER_ONLY",
        "sources": {"paper-trade-book.csv": os.path.basename(book_csv), "bot_leaderboard.json": os.path.basename(leaderboard_json),
                    "leaderboard_rev": lb.get("rev")},
        "rules": {"min_sample_for_flag": MIN_FLAG_SAMPLE, "flag_if": "expectancy < 0 or profit_factor < 1.0",
                  "high_if": "expectancy_r <= -0.25 or profit_factor < 0.75", "session_clock": "America/New_York on opened_utc"},
        "clean_slate": overall["closed"] == 0 and overall["open"] == 0,
        "overall": overall, "slices": slices, "coaching_flags": flags,
        "summary": ("Clean slate: 0 closed / 0 open trades; analytics will populate after the first paper exits."
                    if overall["closed"] == 0 else
                    "%d closed trades, net $%.2f, expectancy %.3fR, %d coaching flag(s)." % (overall["closed"], overall["net_pnl_usd"], overall["expectancy_r"], len(flags))),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--book-csv", default=DP.input_path("paper-trade-book.csv", DESK))
    ap.add_argument("--leaderboard-json", default=DP.input_path("bot_leaderboard.json", HERE))
    ap.add_argument("--out", default=DP.output_path("edge_analytics.json", HERE))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    out = compute(a.book_csv, a.leaderboard_json)
    tmp = a.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2); fh.write("\n")
    os.replace(tmp, a.out)
    if a.json:
        print(json.dumps(out, indent=2))
    else:
        o = out["overall"]
        print("EDGE ANALYTICS  %s  -> %s" % (out["generated_utc"], a.out))
        print("  overall closed=%d open=%d win=%.1f%% PF=%s exp=$%.2f / %.3fR maxDD=$%.2f" % (
            o["closed"], o["open"], o["win_rate_pct"], o["profit_factor"], o["expectancy_usd"], o["expectancy_r"], o["max_drawdown_usd"]))
        for b in BOTS:
            m = out["slices"]["bot"][b]
            print("  bot %-12s closed=%d exp=%.3fR PF=%s" % (b, m["closed"], m["expectancy_r"], m["profit_factor"]))
        print("  coaching_flags=%d%s" % (len(out["coaching_flags"]), "" if not out["coaching_flags"] else ": " + ", ".join(x["id"] for x in out["coaching_flags"])))
        print("  " + out["summary"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
