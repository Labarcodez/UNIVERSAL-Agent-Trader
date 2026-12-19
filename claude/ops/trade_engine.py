#!/usr/bin/env python3
"""UNIVERSAL-Agent-Trader desk: paper-execution engine. PAPER_ONLY. Stdlib only. Never places, previews, or routes a real order.

There are no trading rules in this file. The bot decides what to trade and how much to risk; the engine books it, charges
realistic costs, honors the bot's own stop, and keeps the record straight.

Subcommands
  size-check   Turn a ticket plus the dollars the bot chose to risk into a quantity, and report the cost facts (spread, round-trip
               cost, cost as a share of risk, net reward:risk, notional). Facts only, no pass/fail on any threshold. It refuses only
               when the ticket cannot be booked at all (see "Refuses" below).
  open-paper   size-check -> flock-atomic append of an 'open' row to paper-trade-book.csv -> 'open' event in the trade journal
               -> 'entry' event in execution_log.json. Needs a journal plan (--journal-id, from ops/trade_journal.py plan).
  close-paper  flock-atomic close of an open trade id at --exit-price/--exit-reason (net of 5 bps entry + 5 bps exit slippage)
               -> 'exit' event in execution_log.json and a 'close' event in the journal.
  check-stops  Compare every open row to live-marks.json: stop breach, TP1 hit, optional time stop, missing mark.

Cost model (per unit, round trip)   cost = entry * (spread_bps + 10) / 10000   (5 bps entry + 5 bps exit slippage)
Net reward:risk to TP1              (reward_per_unit - cost) / (risk_per_unit + cost)
Size                                qty = risk_usd / (risk_per_unit + cost)       (options: whole contracts, at least 1)

Refuses (data validity, not risk): non-finite numbers, an asset class other than equity/option/crypto, a side other than long/short,
levels on the wrong side of entry for that side, entry <= 0, negative spread, a bot that is not one of the five alpha bots,
risk_usd missing or <= 0, no journal plan, a plan already used, and a bot with 2 closed trades it has not reflected on.
check-stops flags: STOP_BREACH | TP1_HIT | TIME_STOP (only if the trade was opened with --time-stop-hours) | NO_MARK |
  NO_STOP (position without a stop) | STALE_MARKS (live-marks.json older than one hour).
See claude/ops/FREE-PLAY-2026-12-19.md.
"""
import argparse, csv, fcntl, io, json, math, os, re, subprocess, sys, datetime as dt
from contextlib import contextmanager

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import desk_paths as DP  # noqa: E402
# Data files: $JARVIS_DESK_DATA first, then the original desk layout, then the web-dashboard/public/data mirror in a clone.
DEFAULT_BOOK = DP.input_path("paper-trade-book.csv", DESK)
DEFAULT_EXEC_LOG = DP.input_path("execution_log.json", HERE)
DEFAULT_MARKS = DP.input_path("live-marks.json", DESK)
UTC = dt.timezone.utc

BOOK_HEADER = ["id", "batch", "asset_class", "symbol", "side", "status", "opened_utc", "closed_utc", "entry",
               "mark_or_exit", "qty", "pnl_usd", "r", "reason", "pnl_pct", "cum_pnl_usd", "seq"]

REF_EQUITY = 10000.0                       # reference paper bankroll, used only to express risk and notional as a percentage
SLIPPAGE_BPS_PER_SIDE = 5.0
ROUND_TRIP_SLIPPAGE_BPS = 2 * SLIPPAGE_BPS_PER_SIDE
STALE_MARKS_SECONDS = 3600                 # one missed hourly desk cycle: stops can no longer be trusted
OPTION_MULTIPLIER = 100.0

ALPHA = {"V.I.S.I.O.N": ["VI-ORB", "VI-VWAP", "VI-HOD"], "A.T.H.E.N.A": ["PA"], "A.P.O.L.L.O": ["AP", "AP-CRYPTO"],
         "H.E.R.M.E.S": ["HM-EXT"], "P.L.A.T.O": ["PL"]}
ID_PREFIX = {"V.I.S.I.O.N": "VI", "A.T.H.E.N.A": "PA", "A.P.O.L.L.O": "AP", "H.E.R.M.E.S": "HM", "P.L.A.T.O": "PL"}
TAG_ALIASES = {"TRACK A": "PL", "TRACK B": "PL", "PL-TRACK-A": "PL"}   # P.L.A.T.O research tracks book under batch PL
BOOK_CLASS = {"equity": "stock", "option": "option", "crypto": "crypto"}
CLASS_FROM_BOOK = {"stock": "equity", "equity": "equity", "etf": "equity", "option": "option", "crypto": "crypto"}
EXIT_LABEL = {"STOP": "stop", "TP1": "TP1", "TIME_STOP": "time stop", "MANUAL": "manual exit"}

class EngineError(Exception):
    pass


def now_utc():
    return dt.datetime.now(UTC)


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s):
    if not isinstance(s, str) or not s:
        return None
    try:
        if "T" not in s:
            return dt.datetime.fromisoformat(s + "T00:00:00+00:00")
        s2 = s.replace("Z", "+00:00")
        m = re.match(r"^(.*T\d\d:\d\d:\d\d)\.(\d+)(.*)$", s2)   # trim >6 fractional digits (Robinhood nanos)
        if m:
            s2 = m.group(1) + "." + m.group(2)[:6] + m.group(3)
        t = dt.datetime.fromisoformat(s2)
        return (t if t.tzinfo else t.replace(tzinfo=UTC)).astimezone(UTC)
    except ValueError:
        return None


def fnum(v, default=0.0):
    try:
        return float(v) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default


def canon_symbol(sym, asset_class=""):
    """Duplicate-position key: BTC / BTC-USD / BTC/USD / BTCUSD are one crypto underlying; an option's key is its
    underlying (first token of 'SPY 261218C00600000'); equities are the plain upper-case ticker."""
    s = (sym or "").strip().upper()
    ac = CLASS_FROM_BOOK.get((asset_class or "").lower(), (asset_class or "").lower())
    if ac == "crypto" or re.search(r"[-/](USD|USDT|USDC)$", s):
        s = re.sub(r"[-/ ]?(USDT|USDC|USD)$", "", s) if len(s) > 3 else s
    elif ac == "option":
        s = s.split()[0] if s.split() else s
    return s


def r2(x): return round(x + 0.0, 2)


# ------------------------------------------------------------------ io helpers
@contextmanager
def locked(path):
    """Exclusive fcntl.flock on <path>.lock (same convention as ops/bus_write.py)."""
    with open(path + ".lock", "a+") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def read_book(path):
    with open(path, newline="", encoding="utf-8") as f:
        rd = csv.DictReader(f)
        if rd.fieldnames != BOOK_HEADER:
            raise EngineError("paper-trade-book.csv header mismatch: %s" % rd.fieldnames)
        return list(rd)


def write_book(path, rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=BOOK_HEADER, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in BOOK_HEADER})
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        f.write(buf.getvalue())
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)


def atomic_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2); f.write("\n"); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


META_RE = re.compile(r"(\w+)=([^|]*)")


def parse_meta(reason):
    """Open-row metadata lives in the reason column: 'open | tag=VI-ORB | stop=.. | tp1=.. | risk_usd=..'."""
    return {k: v.strip() for k, v in META_RE.findall(reason or "")}


def row_risk_usd(row):
    m = parse_meta(row.get("reason"))
    if "risk_usd" in m:
        return fnum(m["risk_usd"])
    stop = fnum(m.get("stop"), None) if m.get("stop") else None
    if stop is None:
        return 0.0
    mult = OPTION_MULTIPLIER if row.get("asset_class") == "option" else 1.0
    return abs(fnum(row["entry"]) - stop) * fnum(row["qty"]) * mult


def resolve_batch(bot, tag):
    t = (tag or "").strip()
    batch = TAG_ALIASES.get(t.upper(), t)
    if batch.upper().startswith("PA-") or batch.upper() == "PA":
        batch = "PA"
    return batch


# ------------------------------------------------------------------ ticket -> quantity (facts, no rules)
def size_check(bot, symbol, side, entry, stop, tp1, spread_bps, asset_class, strategy_tag, book_rows=None, risk_usd=None, now=None):
    reasons, notes = [], []
    side = (side or "").lower(); asset_class = (asset_class or "").lower(); symbol = (symbol or "").upper()
    entry, stop, tp1, spread_bps = float(entry), float(stop), float(tp1), float(spread_bps)
    base = {"bot": bot, "symbol": symbol, "side": side, "asset_class": asset_class, "strategy_tag": strategy_tag,
            "qty": 0.0, "risk_usd": 0.0, "mode": "PAPER_ONLY"}
    if not all(math.isfinite(x) for x in (entry, stop, tp1, spread_bps)):
        return dict(base, decision="VETO", reasons=["entry/stop/tp1/spread_bps must be finite numbers"], notes=[])
    book_rows = book_rows or []
    if risk_usd is None:
        reasons.append("--risk-usd is required: choose how many dollars this trade risks")
    else:
        risk_usd = float(risk_usd)
        if not math.isfinite(risk_usd) or risk_usd <= 0:
            reasons.append("--risk-usd must be a finite number > 0 (got %r)" % risk_usd)
    if asset_class not in BOOK_CLASS:
        reasons.append("asset_class %r not in equity/option/crypto" % asset_class)
    if side not in ("long", "short"):
        reasons.append("side %r must be long|short" % side)
    if bot not in ALPHA:
        reasons.append("unknown alpha bot %r (expected one of %s)" % (bot, ", ".join(ALPHA)))
    batch = resolve_batch(bot, strategy_tag)
    if bot in ALPHA and batch not in ALPHA[bot]:
        # the book attributes P&L to a bot by its batch column, so a free-form tag is booked under the bot's own batch
        fb = "AP-CRYPTO" if (asset_class == "crypto" and "AP-CRYPTO" in ALPHA[bot]) else ALPHA[bot][0]
        notes.append("tag %r is booked under batch %s (the tag is kept in the row)" % (strategy_tag, fb))
        batch = fb

    mult_unit = OPTION_MULTIPLIER if asset_class == "option" else 1.0
    if entry <= 0:
        reasons.append("entry must be > 0")
        entry = 1e-12
    long_ = side != "short"
    if asset_class == "option":
        if not (0 <= stop < entry < tp1):
            reasons.append("option premium levels must satisfy 0 <= stop < entry < tp1")
        risk_per_unit = entry            # a long option can lose 100% of the premium paid
    else:
        ok = (stop < entry < tp1) if long_ else (tp1 < entry < stop)
        if not ok:
            reasons.append("levels invalid for %s: need %s" % (side, "stop < entry < tp1" if long_ else "tp1 < entry < stop"))
        risk_per_unit = abs(entry - stop)
    reward_per_unit = abs(tp1 - entry)
    if spread_bps < 0:
        reasons.append("spread_bps must be >= 0")

    rt_cost_bps = spread_bps + ROUND_TRIP_SLIPPAGE_BPS
    cost = entry * rt_cost_bps / 1e4
    per_unit_total = (risk_per_unit + cost) * mult_unit
    qty = 0.0
    if risk_usd and risk_usd > 0 and per_unit_total > 0:
        if asset_class == "option":
            qty = float(int(risk_usd // per_unit_total))
            if qty < 1:
                qty = 1.0
                notes.append("1 contract costs $%.2f premium+costs, more than the chosen risk $%.2f: booked as 1 contract" % (per_unit_total, risk_usd))
        else:
            qty = int(risk_usd / per_unit_total * 1e4) / 1e4
    if qty <= 0 and not reasons:
        reasons.append("computed qty is 0")
    notional = qty * entry * mult_unit
    actual_risk = qty * per_unit_total

    def fin(x, nd):
        return round(x, nd) if x not in (float("inf"), float("-inf")) else None
    cost_drag = 100 * cost / risk_per_unit if risk_per_unit > 0 else float("inf")
    net_rr = (reward_per_unit - cost) / (risk_per_unit + cost) if (risk_per_unit + cost) > 0 else float("-inf")
    return dict(base, decision="VETO" if reasons else "PASS", reasons=reasons, notes=notes, batch=batch,
                qty=qty, notional_usd=round(notional, 2), risk_usd=round(actual_risk, 2),
                entry=entry, stop=stop, tp1=tp1, spread_bps=spread_bps, risk_per_unit=round(risk_per_unit, 8),
                round_trip_cost_bps=round(rt_cost_bps, 4), round_trip_cost_per_unit=round(cost, 8),
                facts={"stop_distance_pct": fin(100 * risk_per_unit / entry, 3), "cost_drag_pct_of_risk": fin(cost_drag, 2),
                       "net_rr_tp1": fin(net_rr, 3), "risk_pct_of_bankroll": round(100 * actual_risk / REF_EQUITY, 3),
                       "notional_pct_of_bankroll": round(100 * notional / REF_EQUITY, 2)},
                cost_drag_pct=fin(cost_drag, 2), net_rr_tp1=fin(net_rr, 3),
                policy="no trading rules: the bot chose its own risk (claude/ops/FREE-PLAY-2026-12-19.md)")


# ------------------------------------------------------------------ execution log
def append_exec_log(path, item, actor):
    with locked(path):
        if os.path.exists(path):
            d = load_json(path)
        else:
            d = {"schema_version": "1.0", "queue": "execution_log", "updated_utc": item["logged_utc"], "updated_by": actor,
                 "rev": 0, "mode": "PAPER_ONLY", "stage": 5, "writers": ["H.O.M.E.R"], "consumers": ["K.A.R.E.N", "J.A.R.V.I.S"], "items": []}
        items = d.setdefault("items", [])
        if any(i.get("id") == item["id"] for i in items):
            raise EngineError("execution_log already has id %s" % item["id"])
        items.append(item)
        d["rev"] = int(d.get("rev", 0)) + 1
        d["updated_utc"] = item["logged_utc"]
        d["updated_by"] = actor
        d["note"] = "Paper fills logged by ops/trade_engine.py (5 bps per-side slippage model)."
        atomic_json(path, d)
        return d["rev"]


def exec_log_has(path, item_id):
    if not os.path.exists(path):
        return False
    with locked(path):
        return any(i.get("id") == item_id for i in load_json(path).get("items", []))


def next_trade_id(rows, bot):
    pref = ID_PREFIX.get(bot, "PT") + "-"
    n = 0
    for r in rows:
        if r["id"].startswith(pref):
            try:
                n = max(n, int(r["id"][len(pref):]))
            except ValueError:
                pass
    return "%s%03d" % (pref, n + 1)


def _journal():
    import trade_journal as TJ
    return TJ


def open_paper(args):
    book, logp = args.book_csv, args.exec_log_json
    opened = parse_ts(args.opened_utc) if args.opened_utc else now_utc()
    if opened is None:
        raise EngineError("--opened-utc %r is not an ISO-8601 timestamp" % args.opened_utc)
    TJ = _journal()
    jpath = args.journal_jsonl or TJ.DEFAULT_JOURNAL
    try:
        jevents = TJ.read_events(jpath)
        plan_ev = TJ.check_plan_for_open(args.journal_id, args.bot, args.symbol, args.side, jevents)
    except TJ.JournalError as e:
        return 2, {"action": "open-paper", "result": "REFUSED", "reason": "journal: " + str(e)}
    proposal_id = args.proposal_id or args.journal_id
    with locked(book):
        rows = read_book(book)
        pend = TJ.unreflected(rows, jevents, args.bot)
        if len(pend) >= TJ.MAX_UNREFLECTED:
            return 2, {"action": "open-paper", "result": "REFUSED",
                       "reason": "journal: %s has %d closed trades with no reflection (%s). Write them first: "
                                 "ops/trade_journal.py reflect --trade-id ID ...  (it is how the desk learns, not a risk limit)"
                                 % (args.bot, len(pend), ", ".join(t for t, _, _ in pend)),
                       "pending": [t for t, _, _ in pend]}
        chk = size_check(args.bot, args.symbol, args.side, args.entry, args.stop, args.tp1, args.spread_bps,
                         args.asset_class, args.strategy_tag, rows, risk_usd=args.risk_usd, now=opened)
        if chk["decision"] != "PASS":
            return 2, {"action": "open-paper", "result": "REFUSED", "size_check": chk}
        long_ = chk["side"] == "long"
        slip = SLIPPAGE_BPS_PER_SIDE / 1e4
        fill = round(chk["entry"] * (1 + slip if long_ else 1 - slip), 8)
        tid = next_trade_id(rows, args.bot)
        if exec_log_has(logp, "EX-%s-ENTRY" % tid):   # refuse BEFORE touching the book so book and log cannot diverge
            raise EngineError("execution_log already has EX-%s-ENTRY (id collision with a previous book); refusing to open" % tid)
        meta = ["open", "tag=" + args.strategy_tag, "bot=" + args.bot,
                "stop=%s" % repr(chk["stop"]), "tp1=%s" % repr(chk["tp1"]), "risk_usd=%.2f" % chk["risk_usd"],
                "ref_entry=%s" % repr(chk["entry"]), "spread_bps=%s" % repr(chk["spread_bps"]),
                "proposal=" + proposal_id]
        if args.time_stop_hours:
            meta.append("time_stop_utc=" + iso(opened + dt.timedelta(hours=args.time_stop_hours)))
        row = {"id": tid, "batch": chk["batch"], "asset_class": BOOK_CLASS[chk["asset_class"]], "symbol": chk["symbol"],
               "side": chk["side"], "status": "open", "opened_utc": iso(opened), "closed_utc": "", "entry": "%.8g" % fill,
               "mark_or_exit": "%.8g" % fill, "qty": "%.4f" % chk["qty"] if chk["asset_class"] != "option" else "%d" % chk["qty"],
               "pnl_usd": "0.0", "r": "0.0", "reason": " | ".join(meta), "pnl_pct": "0.0", "cum_pnl_usd": "", "seq": ""}
        original_rows = [dict(r) for r in rows]
        rows.append(row)
        write_book(book, rows)
        try:      # link the plan to the trade BEFORE the execution log; a failure here rolls the book back
            TJ.append_event({"event": "open", "jid": plan_ev["jid"], "trade_id": tid, "bot": args.bot,
                             "symbol": chk["symbol"], "side": chk["side"], "ts": iso(opened), "fill": fill,
                             "qty": chk["qty"], "risk_usd": chk["risk_usd"], "facts": chk["facts"]}, jpath)
        except Exception:
            write_book(book, original_rows)
            raise
    item = {"id": "EX-%s-ENTRY" % tid, "logged_utc": iso(opened), "proposal_id": proposal_id, "trade_id": tid,
            "event": "entry", "mode": "paper", "bot": args.bot, "symbol": chk["symbol"], "side": chk["side"],
            "asset_class": chk["asset_class"], "strategy_tag": args.strategy_tag, "qty": chk["qty"],
            "ref_price": chk["entry"], "fill_price": fill, "slippage_bps": SLIPPAGE_BPS_PER_SIDE, "stop": chk["stop"],
            "tp1": chk["tp1"], "risk_usd": chk["risk_usd"], "logged_by": "ops/trade_engine.py"}
    try:
        rev = append_exec_log(logp, item, args.bot + " via trade_engine.py")
    except Exception:
        with locked(book):          # roll the book back: a fill with no execution_log entry would break reconciliation
            write_book(book, original_rows)
        try:
            TJ.append_event({"event": "void", "jid": plan_ev["jid"], "trade_id": tid, "why": "execution_log write failed"}, jpath)
        except Exception:  # noqa: BLE001
            pass
        raise
    return 0, {"action": "open-paper", "result": "OPENED", "trade_id": tid, "row": row, "execution_log_rev": rev,
               "size_check": chk, "journal_id": plan_ev["jid"],
               "after_close": "ops/trade_journal.py reflect --trade-id %s ... (required before this bot's third open)" % tid,
               "next": "H.O.M.E.R must refresh live-marks.json (open_summary/open_positions) before pipeline_status.py reconciles"}


def close_paper(args):
    book, logp = args.book_csv, args.exec_log_json
    reason_key = args.exit_reason.upper()
    if reason_key not in EXIT_LABEL:
        raise EngineError("--exit-reason must be one of %s" % ", ".join(EXIT_LABEL))
    closed_t = parse_ts(args.closed_utc) if args.closed_utc else now_utc()
    if closed_t is None:
        raise EngineError("--closed-utc %r is not an ISO-8601 timestamp" % args.closed_utc)
    if not math.isfinite(args.exit_price) or args.exit_price <= 0:
        raise EngineError("--exit-price must be a finite number > 0 (got %r)" % args.exit_price)
    with locked(book):
        rows = read_book(book)
        row = next((r for r in rows if r["id"] == args.trade_id), None)
        if row is None:
            raise EngineError("trade id %s not found" % args.trade_id)
        if row["status"] != "open":
            raise EngineError("trade %s is %s, not open" % (args.trade_id, row["status"]))
        meta = parse_meta(row["reason"])
        opened_t = parse_ts(row.get("opened_utc"))
        if opened_t is not None and closed_t < opened_t:
            raise EngineError("closed_utc %s is before opened_utc %s" % (iso(closed_t), row["opened_utc"]))
        if exec_log_has(logp, "EX-%s-EXIT" % args.trade_id):
            raise EngineError("execution_log already has EX-%s-EXIT; refusing to close" % args.trade_id)
        original_rows = [dict(r) for r in rows]
        long_ = row["side"] == "long"
        slip = SLIPPAGE_BPS_PER_SIDE / 1e4
        exit_ref = float(args.exit_price)
        exit_fill = exit_ref * (1 - slip if long_ else 1 + slip)
        entry = fnum(row["entry"]); qty = fnum(row["qty"])
        mult = OPTION_MULTIPLIER if row["asset_class"] == "option" else 1.0
        pnl = ((exit_fill - entry) if long_ else (entry - exit_fill)) * qty * mult
        risk = row_risk_usd(row)
        rmult = pnl / risk if risk > 0 else 0.0
        closed_rows = [r for r in rows if r["status"] == "closed" and r.get("seq")]
        last = max(closed_rows, key=lambda r: fnum(r["seq"]), default=None)
        seq = (fnum(last["seq"]) if last else 0.0) + 1.0
        cum = (fnum(last["cum_pnl_usd"]) if last else 0.0) + round(pnl, 2)
        tail = " | ".join(p.strip() for p in row["reason"].split("|")[1:])
        row.update({"status": "closed", "closed_utc": iso(closed_t), "mark_or_exit": "%.8g" % round(exit_fill, 8),
                    "pnl_usd": "%.2f" % round(pnl, 2), "r": "%.3f" % round(rmult, 3),
                    "reason": EXIT_LABEL[reason_key] + " | exit_ref=%s | " % repr(exit_ref) + tail,
                    "pnl_pct": "%.2f" % round(100 * pnl / (entry * qty * mult), 2) if entry * qty else "0.0",
                    "cum_pnl_usd": "%.2f" % round(cum, 2), "seq": "%.1f" % seq})
        write_book(book, rows)
    item = {"id": "EX-%s-EXIT" % args.trade_id, "logged_utc": iso(closed_t), "proposal_id": meta.get("proposal"),
            "trade_id": args.trade_id, "event": "exit", "mode": "paper", "bot": meta.get("bot"), "symbol": row["symbol"],
            "side": row["side"], "exit_reason": reason_key, "ref_price": exit_ref, "fill_price": round(exit_fill, 8),
            "slippage_bps": SLIPPAGE_BPS_PER_SIDE, "qty": qty, "pnl_usd": round(pnl, 2), "r": round(rmult, 3),
            "logged_by": "ops/trade_engine.py"}
    try:
        rev = append_exec_log(logp, item, str(meta.get("bot")) + " via trade_engine.py")
    except Exception:
        with locked(book):
            write_book(book, original_rows)
        raise
    out = {"action": "close-paper", "result": "CLOSED", "trade_id": args.trade_id, "row": row, "pnl_usd": round(pnl, 2),
           "r": round(rmult, 3), "execution_log_rev": rev}
    try:
        TJ = _journal()
        jpath = args.journal_jsonl or TJ.DEFAULT_JOURNAL
        jev = TJ.read_events(jpath) if os.path.exists(jpath) else []
        opn = next((e for e in jev if e.get("event") == "open" and e.get("trade_id") == args.trade_id), None)
        if opn:
            TJ.append_event({"event": "close", "jid": opn["jid"], "trade_id": args.trade_id, "bot": opn.get("bot"), "ts": iso(closed_t),
                             "exit_reason": reason_key, "exit_price": exit_ref, "exit_fill": round(exit_fill, 8),
                             "pnl_usd": round(pnl, 2), "r": round(rmult, 3)}, jpath)
            out["reflection_due"] = ("ops/trade_journal.py reflect --trade-id %s --thesis-verdict right|wrong|partly --luck-or-skill "
                                     "skill|luck|mixed --what-happened ... --what-worked ... --what-went-wrong ... --do-differently ... "
                                     "--lesson ..." % args.trade_id)
    except Exception as e:  # noqa: BLE001 - the book and execution log are already correct; never fail a close on the journal
        out["journal_warning"] = "close event not written (%s: %s); reflection is still due" % (type(e).__name__, e)
    if args.run_pipeline:
        p = subprocess.run([sys.executable, os.path.join(HERE, "pipeline_status.py"), "--no-write"], capture_output=True, text=True)
        out["pipeline_status"] = {"exit": p.returncode, "tail": p.stdout.strip().splitlines()[:3]}
    return 0, out


# ------------------------------------------------------------------ check-stops
def quote_for(marks, row):
    """Exit-side quote: open_positions[id] first, then reference_quotes by symbol. long -> bid, short -> ask."""
    long_ = row["side"] == "long"
    for o in marks.get("open_positions", []) or []:
        if o.get("id") == row["id"]:
            v = o.get("live_bid" if long_ else "live_ask")
            if v not in (None, ""):
                return fnum(v), "live-marks.open_positions[%s].%s" % (row["id"], "live_bid" if long_ else "live_ask")
    rq = marks.get("reference_quotes", {}) or {}
    for bucket in ("crypto", "equity_etf", "options"):
        for q in rq.get(bucket, []) or []:
            if str(q.get("symbol", "")).upper() == row["symbol"].upper():
                v = q.get("bid" if long_ else "ask") or q.get("mark") or q.get("last_ext_trade") or q.get("last_reg_trade")
                if v not in (None, ""):
                    return fnum(v), "live-marks.reference_quotes.%s[%s]" % (bucket, row["symbol"])
    return None, None


def check_stops(book_rows, marks, now=None):
    now = now or now_utc()
    mt0 = parse_ts(marks.get("as_of_utc"))
    marks_age = int((now - mt0).total_seconds()) if mt0 else None
    marks_stale = marks_age is None or marks_age > STALE_MARKS_SECONDS
    out = []
    for row in (r for r in book_rows if r["status"] == "open"):
        meta = parse_meta(row["reason"])
        stop = fnum(meta.get("stop"), None) if meta.get("stop") else None
        tp1 = fnum(meta.get("tp1"), None) if meta.get("tp1") else None
        mark, src = quote_for(marks, row)
        long_ = row["side"] == "long"
        flags = []
        if mark is not None and mark <= 0:
            mark = None            # a zero/negative quote is a feed fault, not a price
        if mark is None:
            flags.append("NO_MARK")
        else:
            if stop is not None and ((long_ and mark <= stop) or (not long_ and mark >= stop)):
                flags.append("STOP_BREACH")
            if tp1 is not None and ((long_ and mark >= tp1) or (not long_ and mark <= tp1)):
                flags.append("TP1_HIT")
        if stop is None or stop <= 0:
            flags.append("NO_STOP")        # risk_policy.md section 4 integrity breaker: no confirmed protective stop
        if marks_stale:
            flags.append("STALE_MARKS")
        ts = parse_ts(meta.get("time_stop_utc"))
        opened = parse_ts(row["opened_utc"])
        if ts is not None and now >= ts:          # only a time stop the bot set when it opened the trade
            flags.append("TIME_STOP")
        action = ("CLOSE STOP" if "STOP_BREACH" in flags else "CLOSE TP1" if "TP1_HIT" in flags else
                  "CLOSE TIME_STOP" if "TIME_STOP" in flags else
                  "P0 INTEGRITY: re-quote / halt entries" if ({"NO_MARK", "NO_STOP", "STALE_MARKS"} & set(flags)) else "HOLD")
        out.append({"id": row["id"], "symbol": row["symbol"], "side": row["side"], "asset_class": row["asset_class"],
                    "entry": fnum(row["entry"]), "stop": stop, "tp1": tp1, "mark": mark, "mark_source": src,
                    "time_stop_utc": iso(ts) if ts else None, "flags": flags, "action": action,
                    "dist_to_stop_pct": round(100 * ((mark - stop) if long_ else (stop - mark)) / mark, 3) if (mark and stop is not None) else None})
    return {"checked_utc": iso(now), "marks_as_of_utc": marks.get("as_of_utc"),
            "marks_age_seconds": marks_age, "marks_stale": bool(out) and marks_stale,
            "open_positions": len(out), "alerts": [p for p in out if p["flags"]], "positions": out,
            "action_required": any(p["flags"] for p in out), "mode": "PAPER_ONLY"}


def build_parser():
    ap = argparse.ArgumentParser(prog="trade_engine.py", description="Paper execution engine (PAPER_ONLY). No trading rules.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--book-csv", default=DEFAULT_BOOK)
        p.add_argument("--exec-log-json", default=DEFAULT_EXEC_LOG)

    def ticket(p):
        p.add_argument("--bot", required=True); p.add_argument("--symbol", required=True)
        p.add_argument("--side", required=True, choices=["long", "short"])
        p.add_argument("--entry", required=True, type=float); p.add_argument("--stop", required=True, type=float)
        p.add_argument("--tp1", required=True, type=float); p.add_argument("--spread-bps", required=True, type=float)
        p.add_argument("--asset-class", required=True, choices=["equity", "option", "crypto"])
        p.add_argument("--strategy-tag", required=True)
        p.add_argument("--risk-usd", required=True, type=float, help="the dollars YOU choose to risk on this trade (no cap)")
        p.add_argument("--now-utc", default=None, help="clock override (tests); open-paper uses --opened-utc")

    p = sub.add_parser("size-check"); ticket(p); common(p)
    p.add_argument("--no-shadow", action="store_true",
                   help="do not record this outcome in the shadow ledger (default: every PASS and VETO is recorded)")
    p.add_argument("--shadow-ledger", default=None, help="ledger CSV path (default: $SHADOW_LEDGER, else claude/shadow-ledger.csv)")
    p = sub.add_parser("open-paper"); ticket(p); common(p)
    p.add_argument("--journal-id", required=True, help="the TJ-... id returned by ops/trade_journal.py plan")
    p.add_argument("--journal-jsonl", default=None)
    p.add_argument("--proposal-id", default=None, help="optional; defaults to the journal id")
    p.add_argument("--opened-utc", default=None)
    p.add_argument("--time-stop-hours", type=float, default=None, help="optional: have check-stops flag TIME_STOP after this many hours")
    p = sub.add_parser("close-paper"); common(p)
    p.add_argument("--trade-id", required=True); p.add_argument("--exit-price", required=True, type=float)
    p.add_argument("--exit-reason", required=True, type=str.upper, choices=list(EXIT_LABEL))
    p.add_argument("--closed-utc", default=None); p.add_argument("--run-pipeline", action="store_true")
    p.add_argument("--journal-jsonl", default=None)
    p = sub.add_parser("check-stops"); common(p)
    p.add_argument("--marks-json", default=DEFAULT_MARKS); p.add_argument("--now-utc", default=None)
    return ap


def shadow_record(out, clock, path=None):
    """Persist a size-check outcome so vetoed and untaken tickets are not lost. Never raises: logging must not change the gate's answer.
    Warnings go to stderr so stdout stays a single JSON object."""
    try:
        import shadow_ledger as SL
        r = SL.record_ticket(out, ts=clock, path=path)
        if r.get("duplicate_of"):
            print("shadow-ledger: same ticket already logged as %s; not logged again" % r["duplicate_of"], file=sys.stderr)
    except Exception as e:  # noqa: BLE001 - deliberately broad, see docstring
        print("shadow-ledger: not recorded (%s: %s)" % (type(e).__name__, e), file=sys.stderr)


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "size-check":
            rows = read_book(args.book_csv) if os.path.exists(args.book_csv) else []
            clock = parse_ts(args.now_utc) if args.now_utc else None
            if args.now_utc and clock is None:
                raise EngineError("--now-utc %r is not an ISO-8601 timestamp" % args.now_utc)
            out = size_check(args.bot, args.symbol, args.side, args.entry, args.stop, args.tp1, args.spread_bps,
                             args.asset_class, args.strategy_tag, rows, risk_usd=args.risk_usd, now=clock)
            code = 0 if out["decision"] == "PASS" else 2
            if not args.no_shadow:
                shadow_record(out, clock, args.shadow_ledger)
        elif args.cmd == "open-paper":
            code, out = open_paper(args)
        elif args.cmd == "close-paper":
            code, out = close_paper(args)
        else:
            now = parse_ts(args.now_utc) if args.now_utc else None
            out = check_stops(read_book(args.book_csv), load_json(args.marks_json), now)
            code = 0
    except (EngineError, FileNotFoundError, json.JSONDecodeError) as e:
        print(json.dumps({"error": str(e)}, indent=2)); return 1
    print(json.dumps(out, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
