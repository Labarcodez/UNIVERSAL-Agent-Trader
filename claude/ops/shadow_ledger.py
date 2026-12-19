#!/usr/bin/env python3
"""shadow_ledger.py: counterfactual ledger for the J.A.R.V.I.S. paper desk. Standard library only. PAPER ONLY.

Why it exists
  ops/trade_engine.py size-check returns PASS or VETO on stdout and nothing else is written. A vetoed or
  never-consumed signal therefore leaves no record, and a desk that places few paper trades has no sample to learn
  from. This ledger records every ticket the desk looked at, taken or not, with the reasons, then scores what the
  trade would have done under the desk's own cost model. It answers three questions with data instead of opinion:
    1. Are the signals themselves worth anything after costs? (all rows)
    2. Which gate is costing us winners, and which one is saving us from losers? (VETO rows, per reason)
    3. How many more rows are needed before any answer is believable? (sample-size line)
  It never places, previews or cancels an order and holds no credentials.

Commands
  log      --source BOT --symbol S --side long|short --entry P --stop P --tp1 P --spread-bps X
           --asset-class equity|crypto|option --decision PASS|VETO|WATCH|EXPIRED [--reasons "a; b"] [--hours H] [--ts ISO]
  ingest   reads ONE ops/trade_engine.py size-check JSON object on stdin and logs it (decision and reasons included)
             python3 ops/trade_engine.py size-check ... | python3 shadow_ledger.py ingest [--hours H] [--ts ISO]
  resolve  [--bars bars.json] [--now ISO]   score open rows. Crypto bars come from Coinbase public candles;
           equities need --bars {"SYM": [[epoch_s, open, high, low, close], ...]} (for example from Robinhood historicals)
  report   [--min-n N]                        per decision and per veto reason: n, mean net R, win rate, cluster-bootstrap 95% CI
  selftest

Scoring rules (same cost model as ops/trade_engine.py)
  * The quoted entry counts as filled only if a bar that starts at or after the log time trades through it (low <= entry <= high)
    within 1 hour. If none does, the row becomes 'unfilled' and is excluded from the statistics. This guards against stale or
    wrong quotes and limit entries that never printed. The fill is assumed at the quoted entry (optimistic for limit entries).
  * Round-trip cost = entry * (spread_bps + 10) / 10000, charged once. net_R = gross_R - cost / risk_per_unit.
  * Stop checked before target when one bar touches both, including the bar that fills the entry. A bar that opens beyond the stop exits at that open (gap).
  * Time stop: first bar that starts at or after logged_utc + hours exits at its open.
  * Rows whose bars do not yet cover the time stop stay 'open'. Options are logged but never scored (no premium bars).
  * Row counts are not independent trades: same-day crypto signals move together, so the CI resamples calendar days.
"""
import argparse, contextlib, csv, fcntl, json, math, os, random, re, statistics, sys, urllib.request, urllib.parse
import datetime as dt

UTC = dt.timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import desk_paths as DP  # noqa: E402
# Ledger location: $SHADOW_LEDGER (explicit file), else $JARVIS_DESK_DATA/shadow-ledger.csv, else claude/shadow-ledger.csv.
LEDGER = os.environ.get("SHADOW_LEDGER") or DP.output_path("shadow-ledger.csv", DESK)
FIELDS = ["id", "logged_utc", "source", "symbol", "asset_class", "side", "entry", "stop", "tp1", "spread_bps",
          "decision", "reasons", "hours", "status", "exit_reason", "exit_price", "gross_r", "cost_r", "net_r",
          "resolved_utc"]
RT_SLIPPAGE_BPS = 10.0
ENTRY_WINDOW_H = 1.0          # the quoted entry must trade within this long of the log time, or the row is 'unfilled'
DEDUP_H = 24.0                # the same levels re-checked within this long are ONE hypothetical trade, not two
DEFAULT_HOURS = {"crypto": 24.0, "equity": 6.0, "option": 6.0}
UA = {"User-Agent": "jarvis-shadow-ledger/1.0"}


def now():
    return dt.datetime.now(UTC)


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s):
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def read_rows(path=None):
    path = path or LEDGER
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@contextlib.contextmanager
def locked(path=None):
    """Exclusive lock around read-modify-write so two cycles cannot both pick the same row id."""
    path = path or LEDGER
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def write_rows(rows, path=None):
    path = path or LEDGER
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def validate(side, entry, stop, tp1, spread_bps):
    vals = (entry, stop, tp1, spread_bps)
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vals):
        raise ValueError("entry/stop/tp1/spread_bps must be finite numbers")
    if entry <= 0 or spread_bps < 0:
        raise ValueError("entry must be > 0 and spread_bps >= 0")
    ok = (stop < entry < tp1) if side == "long" else (tp1 < entry < stop)
    if not ok:
        raise ValueError("levels invalid for %s: need %s" % (side, "stop < entry < tp1" if side == "long" else "tp1 < entry < stop"))


def add_row(rows, source, symbol, asset_class, side, entry, stop, tp1, spread_bps, decision, reasons, hours, ts):
    side = side.lower()
    asset_class = asset_class.lower()
    if side not in ("long", "short"):
        raise ValueError("side must be long|short")
    if asset_class not in DEFAULT_HOURS:
        raise ValueError("asset_class must be equity|crypto|option")
    if decision not in ("PASS", "VETO", "WATCH", "EXPIRED"):
        raise ValueError("decision must be PASS|VETO|WATCH|EXPIRED")
    validate(side, entry, stop, tp1, spread_bps)
    day = ts.strftime("%Y%m%d")
    n = 1 + sum(1 for r in rows if r["id"].startswith("SH-" + day))
    row = {"id": "SH-%s-%03d" % (day, n), "logged_utc": iso(ts), "source": source, "symbol": symbol.upper(),
           "asset_class": asset_class, "side": side, "entry": repr(entry), "stop": repr(stop), "tp1": repr(tp1),
           "spread_bps": repr(spread_bps), "decision": decision, "reasons": reasons or "",
           "hours": repr(hours if hours else DEFAULT_HOURS[asset_class]),
           "status": "skipped" if asset_class == "option" else "open"}
    rows.append(row)
    return row


def _same_ticket(r, symbol, asset_class, side, entry, stop, tp1):
    try:
        return (r["symbol"] == symbol.upper() and r["asset_class"] == asset_class.lower() and r["side"] == side.lower()
                and float(r["entry"]) == entry and float(r["stop"]) == stop and float(r["tp1"]) == tp1)
    except (KeyError, ValueError, TypeError):
        return False


def find_duplicate(rows, symbol, asset_class, side, entry, stop, tp1, ts):
    """The first row with identical symbol, class, side, entry, stop and tp1 logged within DEDUP_H of ts, else None.
    Two bots size-checking one ticket (a proposer, then the risk manager) are one hypothetical trade: counting both
    would double the sample size without adding an independent observation."""
    for r in rows:
        if _same_ticket(r, symbol, asset_class, side, entry, stop, tp1):
            try:
                gap_h = abs((ts - parse_ts(r["logged_utc"])).total_seconds()) / 3600.0
            except (KeyError, ValueError, AttributeError):
                continue
            if gap_h < DEDUP_H:
                return r
    return None


def record_ticket(out, ts=None, hours=None, path=None):
    """Log one trade_engine.size_check() result (dict). Returns the new row, or, when the same ticket (identical levels) was
    already logged within DEDUP_H, the EXISTING row with an extra key 'duplicate_of' and nothing written (the first
    decision stands, even if a re-check at a different spread would decide differently). Raises ValueError on a malformed
    ticket. Callers that must not fail because of logging (the size-check CLI) catch the exception."""
    ac = out.get("asset_class", "")
    with locked(path):
        rows = read_rows(path)
        t = ts or now()
        try:
            validate(str(out.get("side", "")).lower(), float(out["entry"]), float(out["stop"]), float(out["tp1"]), float(out["spread_bps"]))
        except (KeyError, TypeError, ValueError):
            pass  # add_row below raises the precise error
        else:
            dup = find_duplicate(rows, out["symbol"], ac, out["side"], float(out["entry"]), float(out["stop"]), float(out["tp1"]), t)
            if dup is not None:
                return dict(dup, duplicate_of=dup["id"])
        r = add_row(rows, out.get("bot", "unknown"), out["symbol"], ac, out["side"], float(out["entry"]), float(out["stop"]),
                    float(out["tp1"]), float(out["spread_bps"]), out["decision"], "; ".join(out.get("reasons") or []), hours,
                    t)
        write_rows(rows, path)
    return r


# ------------------------------------------------------------------ scoring
def score(row, bars, now_t):
    """bars: list of (epoch_s, open, high, low, close) ascending. Returns dict of result fields, or None if still open."""
    side = row["side"]
    entry, stop, tp1 = float(row["entry"]), float(row["stop"]), float(row["tp1"])
    spread = float(row["spread_bps"])
    t0 = parse_ts(row["logged_utc"])
    deadline = t0 + dt.timedelta(hours=float(row["hours"]))
    risk = abs(entry - stop)
    cost = entry * (spread + RT_SLIPPAGE_BPS) / 1e4
    long_ = side == "long"
    fill_deadline = t0 + dt.timedelta(hours=ENTRY_WINDOW_H)
    exit_px = reason = None
    filled = False
    for ts, o, h, l, c in bars:
        bt = dt.datetime.fromtimestamp(ts, UTC)
        if bt < t0:
            continue
        if not filled:
            # The quoted entry only counts as a fill if a bar actually trades through it inside the entry window.
            # Otherwise the quote was stale or wrong, or a limit entry never printed: not a trade, so not scored.
            # A bar that starts at or after the window's end is outside it, even if it touches the entry (checked FIRST:
            # with sparse bars the first touching bar can be hours late).
            if bt >= fill_deadline:
                return {"status": "unfilled", "exit_reason": "no_fill", "resolved_utc": iso(now_t)}
            if l <= entry <= h:
                filled = True
                # Same bar as the fill: order inside the bar is unknown, so test the stop first (conservative).
                if (l <= stop) if long_ else (h >= stop):
                    exit_px, reason = stop, "stop"
                elif (h >= tp1) if long_ else (l <= tp1):
                    exit_px, reason = tp1, "tp1"
                if reason:
                    break
                continue
            continue
        if bt >= deadline:
            exit_px, reason = o, "time_stop"
            break
        if long_:
            if o <= stop: exit_px, reason = o, "stop_gap"
            elif l <= stop: exit_px, reason = stop, "stop"
            elif h >= tp1: exit_px, reason = tp1, "tp1"
        else:
            if o >= stop: exit_px, reason = o, "stop_gap"
            elif h >= stop: exit_px, reason = stop, "stop"
            elif l <= tp1: exit_px, reason = tp1, "tp1"
        if reason:
            break
    if reason is None:
        return None            # not enough bars yet to decide
    gross = ((exit_px - entry) if long_ else (entry - exit_px)) / risk
    cost_r = cost / risk
    return {"status": "resolved", "exit_reason": reason, "exit_price": repr(round(exit_px, 10)),
            "gross_r": "%.4f" % gross, "cost_r": "%.4f" % cost_r, "net_r": "%.4f" % (gross - cost_r),
            "resolved_utc": iso(now_t)}


def coinbase_bars(symbol, start, end):
    span_h = (end - start).total_seconds() / 3600
    gran = 300 if span_h <= 24 else 900 if span_h <= 72 else 3600
    if span_h * 3600 / gran > 290:
        end = start + dt.timedelta(seconds=gran * 290)       # one request only; longer holds resolve in later passes
    q = urllib.parse.urlencode({"granularity": gran, "start": iso(start), "end": iso(end)})
    req = urllib.request.Request("https://api.exchange.coinbase.com/products/%s/candles?%s" % (symbol, q), headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.load(r)
    # Coinbase rows: [time, low, high, open, close, volume], newest first
    return sorted((int(t), float(o), float(h), float(l), float(c)) for t, l, h, o, c, _v in data)


def resolve(rows, bars_by_symbol, now_t, fetch=coinbase_bars):
    changed = errors = 0
    for r in rows:
        if r["status"] != "open":
            continue
        t0 = parse_ts(r["logged_utc"])
        deadline = t0 + dt.timedelta(hours=float(r["hours"]))
        sym = r["symbol"]
        bars = bars_by_symbol.get(sym)
        if bars is None and r["asset_class"] == "crypto":
            try:
                bars = fetch(sym, t0, min(now_t, deadline + dt.timedelta(hours=1)))
            except Exception as e:                       # a failed fetch leaves the row open; never guess
                print("resolve: %s %s fetch failed: %s" % (r["id"], sym, e), file=sys.stderr)
                errors += 1
                continue
        if not bars:
            continue
        res = score(r, [tuple(b) for b in bars], now_t)
        if res:
            r.update(res)
            changed += 1
    return changed, errors


# ------------------------------------------------------------------ report
def cluster_boot(vals_by_day, B=2000, seed=7):
    days = list(vals_by_day)
    if len(days) < 2:
        return None, None
    rng = random.Random(seed)
    means = []
    for _ in range(B):
        pick = [rng.choice(days) for _ in days]
        allv = [v for d in pick for v in vals_by_day[d]]
        means.append(sum(allv) / len(allv))
    means.sort()
    return means[int(0.025 * B)], means[int(0.975 * B) - 1]


def summarize(rows):
    vals = [float(r["net_r"]) for r in rows]
    if not vals:
        return None
    by_day = {}
    for r in rows:
        by_day.setdefault(r["logged_utc"][:10], []).append(float(r["net_r"]))
    lo, hi = cluster_boot(by_day)
    sd = statistics.pstdev(vals) if len(vals) > 1 else float("nan")
    need = math.ceil(((1.645 + 0.84) * sd / 0.15) ** 2) if sd == sd and sd > 0 else None
    return {"n": len(vals), "days": len(by_day), "mean_net_r": sum(vals) / len(vals),
            "win_rate": sum(v > 0 for v in vals) / len(vals), "sum_net_r": sum(vals), "lo": lo, "hi": hi,
            "tp": sum(r["exit_reason"] == "tp1" for r in rows),
            "stop": sum(r["exit_reason"] in ("stop", "stop_gap") for r in rows),
            "time": sum(r["exit_reason"] == "time_stop" for r in rows), "need_n_for_0.15R": need}


def fmt(name, s, min_n):
    if not s:
        return "%-44s n=0" % name
    ci = ("[%+.3f, %+.3f]" % (s["lo"], s["hi"])) if s["lo"] is not None else "[needs >= 2 days]"
    flag = "" if s["n"] >= min_n else "  (n < %d: anecdote)" % min_n
    return ("%-44s n=%-4d days=%-3d meanR=%+.3f 95%%CI %-18s win=%3.0f%% TP/SL/time=%d/%d/%d sumR=%+.2f%s"
            % (name[:44], s["n"], s["days"], s["mean_net_r"], ci, 100 * s["win_rate"], s["tp"], s["stop"], s["time"],
               s["sum_net_r"], flag))


def report(rows, min_n=30):
    done = [r for r in rows if r["status"] == "resolved"]
    out = ["shadow ledger: %d rows, %d resolved, %d unfilled, %d open, %d skipped (options)" % (
        len(rows), len(done), sum(r["status"] == "unfilled" for r in rows), sum(r["status"] == "open" for r in rows),
        sum(r["status"] == "skipped" for r in rows))]
    out.append("\nBY DECISION (net R after the desk cost model)")
    for d in ("PASS", "VETO", "WATCH", "EXPIRED"):
        out.append(fmt(d, summarize([r for r in done if r["decision"] == d]), min_n))
    out.append("\nBY SOURCE")
    for s in sorted({r["source"] for r in done}):
        out.append(fmt(s, summarize([r for r in done if r["source"] == s]), min_n))
    vetoed = [r for r in done if r["decision"] == "VETO"]
    reasons = {}
    for r in vetoed:
        for why in [x.strip() for x in r["reasons"].split(";") if x.strip()]:
            key = re.sub(r"(?<![A-Za-z])\d+(\.\d+)?", "#", why.split(" (")[0])[:44]
            reasons.setdefault(key, []).append(r)
    out.append("\nGATE VALUE: VETO rows grouped by reason (a row with several reasons counts under each)")
    out.append("  sumR < 0 means the gate saved that much R; sumR > 0 means it blocked winners.")
    for k, v in sorted(reasons.items(), key=lambda kv: -len(kv[1])):
        out.append(fmt(k, summarize(v), min_n))
    s = summarize(done)
    if s and s["n"] < 10:
        out.append("\nSAMPLE SIZE: %d resolved rows is too few to estimate how many are needed. Re-run at 10 or more." % s["n"])
    elif s and s["need_n_for_0.15R"]:
        out.append("\nSAMPLE SIZE: at the observed spread of outcomes (sd of R), detecting a true +0.15R edge needs about %d independent"
                   " rows (95%% confidence, 80%% power). You have %d resolved rows on %d days." % (s["need_n_for_0.15R"], s["n"], s["days"]))
    out.append("Caveat: assumed fills at the quoted entry; same-day signals are correlated; no row here is a trade that was placed.")
    return "\n".join(out)


# ------------------------------------------------------------------ selftest
def selftest():
    t0 = dt.datetime(2026, 12, 14, 15, 0, tzinfo=UTC)
    e = int(t0.timestamp())
    base = {"id": "x", "logged_utc": iso(t0), "source": "T", "symbol": "TST", "asset_class": "crypto", "side": "long",
            "entry": "100.0", "stop": "98.0", "tp1": "104.0", "spread_bps": "10.0", "hours": "1", "status": "open",
            "decision": "VETO", "reasons": "net R:R too low"}

    def run(side, bars, **kw):
        r = dict(base, side=side, **kw)
        if side == "short":
            r.update(stop="102.0", tp1="96.0")
        return r, score(r, bars, t0 + dt.timedelta(hours=3))

    # long, target hit: gross +2R, cost = 100*(10+10)/1e4 = 0.2 -> 0.1R, net 1.9R
    r, s = run("long", [(e, 100, 101, 99.5, 100.5), (e + 300, 100.5, 104.5, 100, 104)])
    assert s["exit_reason"] == "tp1" and abs(float(s["gross_r"]) - 2.0) < 1e-9 and abs(float(s["net_r"]) - 1.9) < 1e-9, s
    # long, stop: gross -1R, net -1.1R
    r, s = run("long", [(e, 100, 100.5, 97.9, 98)])
    assert s["exit_reason"] == "stop" and abs(float(s["net_r"]) + 1.1) < 1e-9, s
    # both touched in one bar: stop wins
    r, s = run("long", [(e, 100, 105, 97, 101)])
    assert s["exit_reason"] == "stop", s
    # gap through the stop exits at the open (worse than -1R)
    r, s = run("long", [(e, 100, 101, 99.5, 100), (e + 300, 96.0, 97, 95, 96)])
    assert s["exit_reason"] == "stop_gap" and float(s["gross_r"]) == -2.0, s
    # quoted entry never trades inside the entry window: unfilled, not scored
    r, s = run("long", [(e, 90, 91, 89, 90), (e + 3600, 90, 91, 89, 90)])
    assert s["status"] == "unfilled" and "net_r" not in s, s
    # a bar that touches the entry only AFTER the entry window (sparse bars) is not a fill: unfilled, not scored
    r, s = run("long", [(e, 90, 91, 89, 90), (e + 7200, 100, 105, 99, 104)])
    assert s["status"] == "unfilled" and "net_r" not in s, s
    r, s = run("long", [(e, 90, 91, 89, 90), (e + 3600, 100, 105, 99, 104)])   # a bar starting exactly at the window end is outside it
    assert s["status"] == "unfilled", s
    # a bar inside the window that touches the entry is still a fill
    r, s = run("long", [(e, 90, 91, 89, 90), (e + 3599, 100, 105, 99, 104)])
    assert s["exit_reason"] == "tp1", s
    # entry not yet touched but the window has not elapsed: stays open
    r, s = run("long", [(e, 90, 91, 89, 90)])
    assert s is None
    # short, target hit
    r, s = run("short", [(e, 100, 100.5, 95.9, 96)])
    assert s["exit_reason"] == "tp1" and abs(float(s["gross_r"]) - 2.0) < 1e-9, s
    # time stop at the first bar at/after the deadline, exits at that bar's open
    r, s = run("long", [(e, 100, 101, 99.5, 100), (e + 3600, 101.0, 101.5, 100.5, 101)])
    assert s["exit_reason"] == "time_stop" and abs(float(s["gross_r"]) - 0.5) < 1e-9, s
    # not enough bars: stays open, never guessed
    r, s = run("long", [(e, 100, 101, 99.5, 100)])
    assert s is None
    # bars before the log time are ignored
    r, s = run("long", [(e - 300, 100, 90, 90, 90), (e, 100, 101, 99.5, 100)])
    assert s is None
    # validation
    for bad in (("long", 100, 101, 104, 5), ("short", 100, 98, 96, 5), ("long", 100, 98, 104, float("nan"))):
        try:
            validate(*bad)
            raise SystemExit("validate accepted %r" % (bad,))
        except ValueError:
            pass
    # ledger round trip + report on a small synthetic set
    rows = []
    for i in range(6):
        add_row(rows, "T", "TST", "crypto", "long", 100.0, 98.0, 104.0, 10.0, "VETO" if i % 2 else "PASS",
                "spread over cap; net R:R" if i % 2 else "", None, t0 + dt.timedelta(days=i))
    assert rows[0]["id"] == "SH-20261214-001" and rows[0]["hours"] == "24.0"
    bars = {"TST": [(int((t0 + dt.timedelta(days=i)).timestamp()), 100, 104.5 if i % 3 else 100.5, 97.5 if i % 3 == 0 else 99.9, 100)
                    for i in range(6)]}
    ch, er = resolve(rows, {}, t0 + dt.timedelta(days=10), fetch=lambda s, a, b: bars["TST"] + [])
    assert ch >= 1 and er == 0
    p = "/tmp/shadow-selftest.csv"
    write_rows(rows, p)
    assert len(read_rows(p)) == 6
    os.remove(p)
    txt = report(rows, 3)
    assert "GATE VALUE" in txt and "BY DECISION" in txt
    print("selftest OK")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("log")
    p.add_argument("--source", required=True); p.add_argument("--symbol", required=True)
    p.add_argument("--side", required=True); p.add_argument("--asset-class", required=True)
    p.add_argument("--entry", type=float, required=True); p.add_argument("--stop", type=float, required=True)
    p.add_argument("--tp1", type=float, required=True); p.add_argument("--spread-bps", type=float, required=True)
    p.add_argument("--decision", required=True); p.add_argument("--reasons", default="")
    p.add_argument("--hours", type=float); p.add_argument("--ts")
    p = sub.add_parser("ingest"); p.add_argument("--hours", type=float); p.add_argument("--ts")
    p = sub.add_parser("resolve"); p.add_argument("--bars"); p.add_argument("--now")
    p = sub.add_parser("report"); p.add_argument("--min-n", type=int, default=30)
    sub.add_parser("selftest")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "selftest":
            selftest(); return 0
        if a.cmd == "report":
            print(report(read_rows(), a.min_n)); return 0
        if a.cmd == "resolve":
            return _resolve_cmd(a)
        with locked():
            return _mutate(a)
    except (ValueError, KeyError, json.JSONDecodeError) as e:
        print("error: %s" % e, file=sys.stderr); return 2


def _mutate(a):
    rows = read_rows()
    if a.cmd == "log":
        r = add_row(rows, a.source, a.symbol, a.asset_class, a.side, a.entry, a.stop, a.tp1, a.spread_bps, a.decision,
                    a.reasons, a.hours, parse_ts(a.ts) if a.ts else now())
        write_rows(rows); print(json.dumps(r)); return 0
    if a.cmd == "ingest":
        j = json.load(sys.stdin)
        ac = j.get("asset_class", "")
        r = add_row(rows, j.get("bot", "unknown"), j["symbol"], ac, j["side"], float(j["entry"]), float(j["stop"]),
                    float(j["tp1"]), float(j["spread_bps"]), j["decision"], "; ".join(j.get("reasons") or []), a.hours,
                    parse_ts(a.ts) if a.ts else now())
        write_rows(rows); print(json.dumps(r)); return 0
    return 2


def _resolve_cmd(a):
    """Two phases so the ledger lock is never held across network fetches (a size-check logging a row must not wait on Coinbase):
    1) score a private copy of the rows with no lock held; 2) under the lock, re-read the file and apply the results to the rows that
    are still open (rows added meanwhile are kept, a row resolved meanwhile is not overwritten)."""
    bars = {}
    if a.bars:
        with open(a.bars, encoding="utf-8") as fh:
            bars = json.load(fh)
    snapshot = read_rows()
    work = [dict(r) for r in snapshot]
    ch, er = resolve(work, bars, parse_ts(a.now) if a.now else now())
    results = {w["id"]: w for w, r in zip(work, snapshot) if w != r}
    with locked():
        rows = read_rows()
        applied = 0
        for r in rows:
            w = results.get(r["id"])
            if w is not None and r["status"] == "open":
                r.update({k: w[k] for k in FIELDS if k in w and w[k] != r.get(k)})
                applied += 1
        write_rows(rows)
    print("resolved %d row(s), %d fetch error(s), %d still open" % (applied, er, sum(r["status"] == "open" for r in rows)))
    return 0 if er == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
