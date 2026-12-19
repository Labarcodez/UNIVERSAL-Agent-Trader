#!/usr/bin/env python3
"""learn.py: how the desk's bots get better from their own record. Standard library only. PAPER ONLY, ADVISORY ONLY.

It reads claude/trade-journal.jsonl (plans, opens, closes, reflections) and claude/paper-trade-book.csv and produces, per bot:

  scorecard    trades, win rate, expectancy in R with a bootstrap 90% interval, profit factor, max drawdown, leverage used
  calibration  Brier score of the bot's own stated probabilities against what happened, and against a naive baseline
  rewards      the "risks and awards" ledger: points and a paper bankroll that rise and fall with results (formula in REWARDS below)
  model        a small logistic model of win probability from the numbers the bot recorded in its plans, trained walk-forward
               (each trade is predicted only from trades before it). It is called VALIDATED only if it beats the naive baseline
               out of sample on at least 15 predictions; otherwise it says so and gives no prediction.
  groups       expectancy by strategy tag / asset class / side / exit reason, flagged only when the interval excludes zero
               after a multiple-testing correction
  lessons      the bot's own recent reflections, quoted back to it

Nothing here blocks a trade or sets a limit. It is a mirror and a coach. With fewer than 30 closed journaled trades it says
"insufficient data" instead of guessing, because the earlier backtests (0 of 24 variants with a positive lower bound) show how
easily a small sample looks like an edge.

  python3 ops/learn.py report [--write]       whole-desk report (writes claude/learning-report.json and .md with --write)
  python3 ops/learn.py brief --bot A.P.O.L.L.O   the one-page brief a bot should read before it plans a trade
  python3 ops/learn.py predict --bot A.P.O.L.L.O --side long --asset-class crypto --features '{"rsi14": 38}'
"""
import argparse, csv, datetime as dt, json, math, os, random, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import desk_paths as DP  # noqa: E402
import trade_journal as TJ  # noqa: E402

SLEEVE_USD = 2000.0            # each bot's paper bankroll (the paper sleeve each alpha bot has had since the 2026-12-11 reset)
MIN_TRADES = 30                # below this: no verdicts, no model
MIN_OOS = 15                   # out-of-sample predictions needed before a model is called validated
BOOT = 2000
R_CLIP = (-3.0, 5.0)           # one outlier trade cannot dominate the points

REWARDS = {
    "points_per_R": 1.0,                     # +1 point per R earned, each trade clipped to R_CLIP
    "calibration_weight": 2.0,               # x Brier skill vs the naive baseline (needs >= 10 trades), can be negative
    "reflection_bonus": 0.25,                # per completed reflection
    "unreflected_penalty": 0.5,              # per closed trade with no reflection
    "drawdown_penalty_per_10pct": 1.0,       # per 10 percentage points of max drawdown on the $2,000 sleeve
    "leverage_penalty": 0.5,                 # per trade whose notional exceeded the whole sleeve
}


def out_path(name):
    return DP.output_path(name, DESK)


def read_book(path=None):
    path = path or DP.input_path("paper-trade-book.csv", DESK)
    return TJ.read_book(path)


def fnum(x, d=None):
    try:
        v = float(x)
        return v if math.isfinite(v) else d
    except (TypeError, ValueError):
        return d


# ------------------------------------------------------------------ dataset
def build_dataset(events, rows):
    by_id = {r.get("id"): r for r in rows}
    plans = {e["jid"]: e for e in events if e.get("event") == "plan"}
    voided = {e.get("trade_id") for e in events if e.get("event") == "void"}
    opens = {e["trade_id"]: e for e in events if e.get("event") == "open" and e.get("trade_id") not in voided}
    closes = {e["trade_id"]: e for e in events if e.get("event") == "close"}
    refl = {e["trade_id"]: e for e in events if e.get("event") == "reflection"}
    data = []
    for tid, o in opens.items():
        r = by_id.get(tid)
        if not r or r.get("status") != "closed":
            continue
        plan = plans.get(o.get("jid"), {})
        pnl, rr = fnum(r.get("pnl_usd")), fnum(r.get("r"))
        if pnl is None or rr is None:
            continue
        entry, qty = fnum(o.get("fill")), fnum(o.get("qty"))
        mult = 100.0 if r.get("asset_class") == "option" else 1.0
        c = closes.get(tid, {})
        data.append({"trade_id": tid, "bot": o.get("bot") or plan.get("bot"), "symbol": o.get("symbol"), "side": o.get("side"),
                     "asset_class": plan.get("asset_class") or r.get("asset_class"), "tag": plan.get("strategy_tag"),
                     "opened": o.get("ts") or r.get("opened_utc"), "closed": r.get("closed_utc") or c.get("ts"),
                     "p_win": plan.get("p_win"), "features": plan.get("features") or {}, "pnl": pnl, "r": rr, "win": 1 if pnl > 0 else 0,
                     "risk_usd": fnum(o.get("risk_usd")), "notional": (entry or 0) * (qty or 0) * mult,
                     "exit_reason": c.get("exit_reason"), "reflection": refl.get(tid)})
    data.sort(key=lambda d: (d["closed"] or "", d["trade_id"]))
    return data


# ------------------------------------------------------------------ statistics
def boot_ci(vals, seed=1234, lo=5, hi=95):
    if len(vals) < 2:
        return None
    rng = random.Random(seed)
    n = len(vals)
    means = sorted(sum(vals[rng.randrange(n)] for _ in range(n)) / n for _ in range(BOOT))
    return [round(means[int(BOOT * lo / 100)], 3), round(means[int(BOOT * hi / 100) - 1], 3)]


def max_drawdown(pnls):
    peak = cum = dd = 0.0
    for p in pnls:
        cum += p
        peak = max(peak, cum)
        dd = max(dd, peak - cum)
    return dd


def scorecard(ds):
    n = len(ds)
    if n == 0:
        return {"trades": 0, "verdict": "no closed journaled trades yet"}
    rs = [d["r"] for d in ds]
    pn = [d["pnl"] for d in ds]
    gp, gl = sum(p for p in pn if p > 0), -sum(p for p in pn if p < 0)
    ci = boot_ci(rs)
    out = {"trades": n, "win_rate": round(sum(d["win"] for d in ds) / n, 3), "expectancy_r": round(sum(rs) / n, 3),
           "expectancy_r_ci90": ci, "profit_factor": (round(gp / gl, 3) if gl > 0 else None), "total_pnl_usd": round(sum(pn), 2),
           "max_drawdown_usd": round(max_drawdown(pn), 2), "max_drawdown_pct_of_sleeve": round(100 * max_drawdown(pn) / SLEEVE_USD, 2),
           "avg_risk_usd": round(sum(d["risk_usd"] or 0 for d in ds) / n, 2),
           "avg_notional_pct_of_sleeve": round(100 * sum(d["notional"] for d in ds) / n / SLEEVE_USD, 1)}
    if n < MIN_TRADES:
        out["verdict"] = "insufficient data (%d of %d trades): no edge claim either way" % (n, MIN_TRADES)
    elif ci and ci[0] > 0:
        out["verdict"] = "positive edge at 90%% (lower bound %+.2fR). Confirm out of sample before scaling" % ci[0]
    elif ci and ci[1] < 0:
        out["verdict"] = "negative edge at 90%% (upper bound %+.2fR): change something or stop this setup" % ci[1]
    else:
        out["verdict"] = "no edge shown (interval spans zero)"
    return out


def calibration(ds):
    pairs = [(d["p_win"], d["win"]) for d in ds if d["p_win"] is not None]
    n = len(pairs)
    if n == 0:
        return {"n": 0, "verdict": "no stated probabilities yet"}
    brier = sum((p - y) ** 2 for p, y in pairs) / n
    base = sum(y for _, y in pairs) / n
    base_brier = sum((base - y) ** 2 for _, y in pairs) / n
    skill = (1 - brier / base_brier) if base_brier > 0 else None
    avg_p = sum(p for p, _ in pairs) / n
    bins = []
    for lo, hi, name in ((0, 0.4, "<40%"), (0.4, 0.6, "40-60%"), (0.6, 1.01, ">60%")):
        sel = [(p, y) for p, y in pairs if lo <= p < hi]
        if sel:
            bins.append({"bin": name, "n": len(sel), "stated": round(sum(p for p, _ in sel) / len(sel), 3),
                         "realized": round(sum(y for _, y in sel) / len(sel), 3)})
    out = {"n": n, "brier": round(brier, 4), "baseline_brier": round(base_brier, 4), "skill_vs_baseline": round(skill, 3) if skill is not None else None,
           "avg_stated": round(avg_p, 3), "realized_win_rate": round(base, 3), "bins": bins}
    if n < 10:
        out["verdict"] = "too few trades (%d) to judge calibration" % n
    elif avg_p - base > 0.10:
        out["verdict"] = "overconfident: states %.0f%% on average, wins %.0f%%. Shade stated probabilities down" % (100 * avg_p, 100 * base)
    elif base - avg_p > 0.10:
        out["verdict"] = "underconfident: states %.0f%% on average, wins %.0f%%" % (100 * avg_p, 100 * base)
    else:
        out["verdict"] = "average confidence matches the win rate; skill vs baseline %s" % (("%+.2f" % skill) if skill is not None else "n/a")
    return out


# ------------------------------------------------------------------ model: logistic regression, walk-forward
def feature_table(ds):
    """Numeric columns present in >= 70% of trades (plus small one-hots). Returns (names, rows-as-dicts)."""
    n = len(ds)
    cols = {}
    for d in ds:
        for k, v in d["features"].items():
            if isinstance(v, bool):
                v = 1.0 if v else 0.0
            if isinstance(v, (int, float)) and math.isfinite(v):
                cols.setdefault(k, 0)
                cols[k] += 1
    names = sorted(k for k, c in cols.items() if c >= 0.7 * n)
    cats = {}
    for d in ds:
        for k, v in d["features"].items():
            if isinstance(v, str):
                cats.setdefault(k, {}).setdefault(v, 0)
                cats[k][v] += 1
    onehots = [(k, v) for k, vs in cats.items() if len(vs) <= 4 for v, c in vs.items() if c >= 3]
    rows = []
    for d in ds:
        f = {}
        for k in names:
            v = d["features"].get(k)
            v = 1.0 if v is True else 0.0 if v is False else v
            f[k] = float(v) if isinstance(v, (int, float)) else None
        for k, v in onehots:
            f["%s=%s" % (k, v)] = 1.0 if d["features"].get(k) == v else 0.0
        f["side_long"] = 1.0 if d["side"] == "long" else 0.0
        f["stated_p_win"] = d["p_win"] if d["p_win"] is not None else None
        rows.append(f)
    allnames = sorted({k for r in rows for k in r})
    med = {}
    for k in allnames:
        v = sorted(r[k] for r in rows if r[k] is not None)
        med[k] = v[len(v) // 2] if v else 0.0
    mat = [[(r[k] if r[k] is not None else med[k]) for k in allnames] for r in rows]
    return allnames, mat


def _sig(z):
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def fit_logit(X, y, lam=0.5, iters=300, lr=0.2):
    n, k = len(X), len(X[0]) if X else 0
    mu = [sum(r[j] for r in X) / n for j in range(k)]
    sd = [(sum((r[j] - mu[j]) ** 2 for r in X) / n) ** 0.5 or 1.0 for j in range(k)]
    Z = [[(r[j] - mu[j]) / sd[j] for j in range(k)] for r in X]
    w, b = [0.0] * k, 0.0
    for _ in range(iters):
        gw, gb = [lam * wj / n for wj in w], 0.0
        for zi, yi in zip(Z, y):
            e = _sig(b + sum(wj * zj for wj, zj in zip(w, zi))) - yi
            gb += e / n
            for j in range(k):
                gw[j] += e * zi[j] / n
        b -= lr * gb
        w = [wj - lr * g for wj, g in zip(w, gw)]
    return {"w": w, "b": b, "mu": mu, "sd": sd}


def predict_logit(m, x):
    return _sig(m["b"] + sum(w * (xj - mu) / sd for w, xj, mu, sd in zip(m["w"], x, m["mu"], m["sd"])))


def model_report(ds):
    n = len(ds)
    if n < MIN_TRADES:
        return {"status": "insufficient data", "detail": "%d of %d closed journaled trades; no model is fitted" % (n, MIN_TRADES)}
    names, X = feature_table(ds)
    if not names:
        return {"status": "no features", "detail": "plans carry no numeric --features; add the numbers you looked at (rsi, funding, spread, distance to level, ...)"}
    y = [d["win"] for d in ds]
    k0 = max(20, n // 2)
    pm, pb, yy = [], [], []
    for i in range(k0, n):
        m = fit_logit(X[:i], y[:i])
        pm.append(predict_logit(m, X[i]))
        pb.append(sum(y[:i]) / i)
        yy.append(y[i])
    bm = sum((p - t) ** 2 for p, t in zip(pm, yy)) / len(yy)
    bb = sum((p - t) ** 2 for p, t in zip(pb, yy)) / len(yy)
    skill = 1 - bm / bb if bb > 0 else None
    final = fit_logit(X, y)
    weights = sorted(({"feature": nm, "std_weight": round(w, 3)} for nm, w in zip(names, final["w"])), key=lambda d: -abs(d["std_weight"]))[:8]
    ok = len(yy) >= MIN_OOS and skill is not None and skill > 0
    return {"status": "VALIDATED (advisory)" if ok else "not validated", "walk_forward_predictions": len(yy),
            "oos_brier_model": round(bm, 4), "oos_brier_baseline": round(bb, 4), "oos_skill": round(skill, 3) if skill is not None else None,
            "top_features": weights, "features_used": names,
            "detail": ("beats the naive baseline out of sample; use as a second opinion, never as the only reason" if ok else
                       "does not beat the naive baseline out of sample: treat the weights as noise and do not rely on predictions"),
            "_final": {"names": names, **final} if ok else None}


# ------------------------------------------------------------------ groups (hypotheses, with a multiple-testing correction)
def group_report(ds):
    out = []
    keys = (("tag", "strategy tag"), ("asset_class", "asset class"), ("side", "side"), ("exit_reason", "exit reason"))
    ngroups = 0
    cells = []
    for k, label in keys:
        vals = sorted({d[k] for d in ds if d[k]})
        for v in vals:
            sel = [d["r"] for d in ds if d[k] == v]
            cells.append((label, v, sel))
    ngroups = max(1, len(cells))
    z = 1.645 + 0.5 * math.log(ngroups) if ngroups > 1 else 1.645   # crude widening; the point is to avoid crowning noise
    for label, v, sel in cells:
        n = len(sel)
        m = sum(sel) / n
        sd = (sum((x - m) ** 2 for x in sel) / (n - 1)) ** 0.5 if n > 1 else 0.0
        half = z * sd / math.sqrt(n) if n > 1 else float("inf")
        flag = "n too small" if n < 10 else ("promising (hypothesis)" if m - half > 0 else "avoid (hypothesis)" if m + half < 0 else "no signal")
        out.append({"group": "%s=%s" % (label, v), "n": n, "mean_r": round(m, 3), "flag": flag})
    return sorted(out, key=lambda g: -g["n"])


# ------------------------------------------------------------------ rewards ("risks and awards")
def rewards(ds, cal, all_closed_unreflected):
    pts = 0.0
    parts = {}
    parts["results"] = sum(min(R_CLIP[1], max(R_CLIP[0], d["r"])) for d in ds) * REWARDS["points_per_R"]
    parts["calibration"] = (REWARDS["calibration_weight"] * cal["skill_vs_baseline"]
                            if cal.get("n", 0) >= 10 and cal.get("skill_vs_baseline") is not None else 0.0)
    parts["reflections"] = REWARDS["reflection_bonus"] * sum(1 for d in ds if d["reflection"])
    parts["unreflected"] = -REWARDS["unreflected_penalty"] * all_closed_unreflected
    dd_pct = 100 * max_drawdown([d["pnl"] for d in ds]) / SLEEVE_USD
    parts["drawdown"] = -REWARDS["drawdown_penalty_per_10pct"] * dd_pct / 10
    parts["leverage"] = -REWARDS["leverage_penalty"] * sum(1 for d in ds if d["notional"] > SLEEVE_USD)
    pts = sum(parts.values())
    bank = SLEEVE_USD + sum(d["pnl"] for d in ds)
    return {"points": round(pts, 2), "breakdown": {k: round(v, 2) for k, v in parts.items()},
            "bankroll_usd": round(bank, 2), "bankroll_change_pct": round(100 * (bank / SLEEVE_USD - 1), 2),
            "status": "BUSTED (bankroll <= 0)" if bank <= 0 else "ok"}


def risk_advice(sc, cal):
    """Advisory sizing guidance from evidence. Never a limit."""
    n = sc.get("trades", 0)
    if n < MIN_TRADES:
        return ("No measured edge yet, so there is nothing to scale. You may risk what you like; a size that makes each trade readable "
                "(about 0.1 to 0.5 percent of the $%d sleeve, $%.0f to $%.0f) keeps fees from dominating and one loss from ending the experiment."
                % (SLEEVE_USD, 0.001 * SLEEVE_USD, 0.005 * SLEEVE_USD))
    ci = sc.get("expectancy_r_ci90")
    if ci and ci[0] > 0:
        return "Measured edge lower bound %+.2fR: sizing up gradually is supported by the record (quarter-Kelly of the lower bound at most), but confirm out of sample first." % ci[0]
    if ci and ci[1] < 0:
        return "Measured edge is negative: cut size to the smallest readable size while you change the setup."
    return "Edge not shown: keep size where it is, or smaller, until the interval clears zero."


# ------------------------------------------------------------------ assembly
def lessons_for(ds, bot, n=5):
    rs = [d for d in ds if d["bot"] == bot and d["reflection"]]
    return [{"trade_id": d["trade_id"], "r": d["r"], "thesis_verdict": d["reflection"].get("thesis_verdict"),
             "luck_or_skill": d["reflection"].get("luck_or_skill"), "lesson": d["reflection"].get("lesson"),
             "do_differently": d["reflection"].get("do_differently")} for d in rs[-n:]]


def build_report(events, rows):
    ds_all = build_dataset(events, rows)
    bots = sorted({d["bot"] for d in ds_all if d["bot"]} | {e.get("bot") for e in events if e.get("bot")})
    per = {}
    for bot in bots:
        ds = [d for d in ds_all if d["bot"] == bot]
        sc, cal = scorecard(ds), calibration(ds)
        pend = [t for t, _, _ in TJ.unreflected(rows, events, bot)]
        per[bot] = {"scorecard": sc, "calibration": cal, "rewards": rewards(ds, cal, len(pend)), "risk_advice": risk_advice(sc, cal),
                    "model": {k: v for k, v in model_report(ds).items() if k != "_final"},
                    "groups": group_report(ds) if len(ds) >= 10 else "needs >= 10 trades", "pending_reflections": pend,
                    "recent_lessons": lessons_for(ds, bot), "plans": sum(1 for e in events if e.get("event") == "plan" and e.get("bot") == bot),
                    "skips": sum(1 for e in events if e.get("event") == "skip" and e.get("bot") == bot)}
    desk = {"closed_journaled_trades": len(ds_all), "scorecard": scorecard(ds_all), "calibration": calibration(ds_all),
            "model": {k: v for k, v in model_report(ds_all).items() if k != "_final"}}
    board = sorted(((b, per[b]["rewards"]["points"], per[b]["rewards"]["bankroll_usd"]) for b in per), key=lambda t: -t[1])
    return {"generated_utc": TJ.now_iso(), "mode": "ADVISORY_ONLY / PAPER_ONLY", "min_trades_for_verdicts": MIN_TRADES,
            "rewards_formula": REWARDS, "leaderboard": [{"bot": b, "points": p, "bankroll_usd": k} for b, p, k in board],
            "desk": desk, "bots": per}


def markdown(rep):
    L = ["# Learning report (advisory, paper only)", "", "Generated %s. Verdicts need >= %d closed journaled trades; below that the report says so instead of guessing."
         % (rep["generated_utc"], rep["min_trades_for_verdicts"]), ""]
    L += ["## Risks and awards", "", "| Bot | Points | Bankroll | Trades | Expectancy R | Verdict |", "|---|---:|---:|---:|---:|---|"]
    for row in rep["leaderboard"]:
        b = rep["bots"][row["bot"]]
        sc = b["scorecard"]
        L.append("| %s | %.2f | $%.2f | %s | %s | %s |" % (row["bot"], row["points"], row["bankroll_usd"], sc.get("trades", 0),
                                                       sc.get("expectancy_r", "-"), sc.get("verdict", "")))
    if not rep["leaderboard"]:
        L.append("| (no journaled trades yet) | | | | | |")
    d = rep["desk"]
    L += ["", "Points formula: " + json.dumps(rep["rewards_formula"]), "", "## Desk", "", "- Closed journaled trades: %d" % d["closed_journaled_trades"],
          "- Scorecard: %s" % d["scorecard"].get("verdict", ""), "- Calibration: %s" % d["calibration"].get("verdict", ""),
          "- Model: %s (%s)" % (d["model"].get("status"), d["model"].get("detail", ""))]
    for bot, b in rep["bots"].items():
        L += ["", "## " + bot, "", "- Scorecard: " + json.dumps(b["scorecard"]), "- Calibration: " + b["calibration"].get("verdict", ""),
              "- Rewards: " + json.dumps(b["rewards"]), "- Sizing advice (not a limit): " + b["risk_advice"],
              "- Model: %s. %s" % (b["model"].get("status"), b["model"].get("detail", ""))]
        if b["pending_reflections"]:
            L.append("- **Reflections owed**: " + ", ".join(b["pending_reflections"]))
        if isinstance(b["groups"], list):
            L.append("- Groups: " + "; ".join("%s n=%d meanR=%+.2f %s" % (g["group"], g["n"], g["mean_r"], g["flag"]) for g in b["groups"][:8]))
        for ls in b["recent_lessons"]:
            L.append("- Lesson from %s (%+.2fR, thesis %s, %s): %s" % (ls["trade_id"], ls["r"], ls["thesis_verdict"], ls["luck_or_skill"], ls["lesson"]))
    return "\n".join(L) + "\n"


def predict(events, rows, bot, side, asset_class, features, tag=None):
    ds = [d for d in build_dataset(events, rows) if d["bot"] == bot]
    m = model_report(ds)
    if not str(m.get("status", "")).startswith("VALIDATED"):
        return {"bot": bot, "model": m.get("status"), "p_win": None,
                "why": m.get("detail"), "fallback": "use your own judgment and state your honest probability in the plan; "
                                                    "past win rate for this bot: %s" % (scorecard(ds).get("win_rate", "n/a"))}
    d = {"features": features or {}, "side": side, "p_win": None}
    names, X = feature_table(ds + [d])
    fin = fit_logit(X[:-1], [x["win"] for x in ds])
    return {"bot": bot, "model": m["status"], "p_win": round(predict_logit(fin, X[-1]), 3), "oos_skill": m.get("oos_skill"),
            "note": "second opinion only; your plan still needs your thesis"}


# ------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(prog="learn.py", description="Advisory learning loop for the paper desk.")
    ap.add_argument("--journal-jsonl", default=None); ap.add_argument("--book-csv", default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("report"); p.add_argument("--write", action="store_true")
    p = sub.add_parser("brief"); p.add_argument("--bot", required=True)
    p = sub.add_parser("predict"); p.add_argument("--bot", required=True); p.add_argument("--side", default="long")
    p.add_argument("--asset-class", default=""); p.add_argument("--features", default="{}")
    a = ap.parse_args(argv)
    events = TJ.read_events(a.journal_jsonl or TJ.DEFAULT_JOURNAL)
    rows = read_book(a.book_csv)
    if a.cmd == "report":
        rep = build_report(events, rows)
        if a.write:
            with open(out_path("learning-report.json"), "w") as fh:
                json.dump(rep, fh, indent=2)
            with open(out_path("learning-report.md"), "w") as fh:
                fh.write(markdown(rep))
        print(json.dumps(rep, indent=2))
    elif a.cmd == "brief":
        rep = build_report(events, rows)
        b = rep["bots"].get(a.bot)
        print(markdown({**rep, "bots": {a.bot: b}, "leaderboard": [r for r in rep["leaderboard"] if r["bot"] == a.bot]}) if b else
              "# %s\n\nNo journal entries yet. Write your first plan with ops/trade_journal.py plan; there is nothing to learn from until you do.\n" % a.bot)
    else:
        print(json.dumps(predict(events, rows, a.bot, a.side, a.asset_class, json.loads(a.features)), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
