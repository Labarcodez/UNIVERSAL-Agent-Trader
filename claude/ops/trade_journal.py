#!/usr/bin/env python3
"""trade_journal.py: the desk's learning record. Standard library only. PAPER ONLY (it never touches a broker).

Every paper trade gets four journal events, written by the bot that took it:

  plan        BEFORE the trade: thesis, what the bot expects, its probability of winning (0-1), what would prove it wrong,
              and the numeric features it saw (so learn.py can study them later). Returns a journal id (TJ-<bot>-NNN).
  open        written by `trade_engine.py open-paper --journal-id TJ-...` (links the plan to the book trade id).
  close       written by `trade_engine.py close-paper` (exit reason, exit price, P&L, R).
  reflection  AFTER the trade: what happened, whether the thesis was right, luck or skill, what to do differently, one lesson.

  skip        optional: a setup the bot looked at and decided not to take, with why (also data for learn.py).

The file is claude/trade-journal.jsonl: append-only, one JSON object per line, flock-protected. Nothing here is a trading
limit. The two rules are about the record, not the risk: a trade needs a plan to open, and a bot with two closed trades it
has not reflected on writes its reflections before it opens a third (`pending` lists them).

  python3 ops/trade_journal.py plan --bot A.P.O.L.L.O --symbol SOL-USD --side long --asset-class crypto \\
      --strategy-tag AP-CRYPTO --entry 140 --stop 136 --tp1 150 --risk-usd 20 --p-win 0.45 \\
      --thesis "..." --expectation "..." --invalidation "..." --features '{"rsi14":38,"funding":0.01}'
  python3 ops/trade_journal.py skip     --bot ... --symbol ... --side long --thesis "..." --why-passed "..." --p-win 0.4
  python3 ops/trade_journal.py reflect  --trade-id AP-001 --thesis-verdict partly --luck-or-skill mixed \\
      --what-happened "..." --what-worked "..." --what-went-wrong "..." --do-differently "..." --lesson "..."
  python3 ops/trade_journal.py pending  [--bot A.P.O.L.L.O]     closed trades still waiting for a reflection
  python3 ops/trade_journal.py audit                            K.A.R.E.N: plans never opened, trades without a reflection
  python3 ops/trade_journal.py show     --trade-id AP-001       the whole story of one trade
"""
import argparse, csv, datetime as dt, fcntl, json, math, os, sys
from contextlib import contextmanager

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import desk_paths as DP  # noqa: E402

DEFAULT_JOURNAL = os.environ.get("TRADE_JOURNAL") or DP.output_path("trade-journal.jsonl", DESK)
DEFAULT_BOOK = DP.input_path("paper-trade-book.csv", DESK)
ID_PREFIX = {"V.I.S.I.O.N": "VI", "A.T.H.E.N.A": "PA", "A.P.O.L.L.O": "AP", "H.E.R.M.E.S": "HM", "P.L.A.T.O": "PL"}
MAX_UNREFLECTED = 2            # a bot with this many closed, un-reflected trades writes reflections before opening another
VERDICTS = ("right", "wrong", "partly")
LUCK = ("skill", "luck", "mixed")
MIN_LEN = {"thesis": 30, "expectation": 15, "invalidation": 10, "what_happened": 15, "what_went_wrong": 8,
           "what_worked": 8, "do_differently": 20, "lesson": 20, "why_passed": 10}


class JournalError(Exception):
    pass


def now_iso():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def locked(path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path + ".lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def read_events(path=None):
    path = path or DEFAULT_JOURNAL
    out = []
    if not os.path.exists(path):
        return out
    with open(path) as fh:
        for n, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                raise JournalError("%s line %d is not valid JSON; the journal is append-only, fix that line by hand" % (path, n))
    return out


def append_event(ev, path=None):
    path = path or DEFAULT_JOURNAL
    ev = dict(ev)
    ev.setdefault("ts", now_iso())
    with locked(path):
        with open(path, "a") as fh:
            fh.write(json.dumps(ev, sort_keys=True) + "\n")
            fh.flush(); os.fsync(fh.fileno())
    return ev


def _meta(reason):
    out = {}
    for part in (reason or "").split("|"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            out.setdefault(k.strip(), v.strip())
    return out


def _need(name, value):
    v = (value or "").strip()
    if len(v) < MIN_LEN[name]:
        raise JournalError("--%s needs a real sentence (at least %d characters); got %d" % (name.replace("_", "-"), MIN_LEN[name], len(v)))
    return v


def _p(value):
    try:
        p = float(value)
    except (TypeError, ValueError):
        raise JournalError("--p-win must be a number between 0 and 1")
    if not (0.0 < p < 1.0) or not math.isfinite(p):
        raise JournalError("--p-win must be strictly between 0 and 1 (your honest probability that this trade ends in profit)")
    return p


def _features(raw):
    if raw in (None, ""):
        return {}
    try:
        f = json.loads(raw) if isinstance(raw, str) else dict(raw)
    except ValueError:
        raise JournalError("--features must be a JSON object, e.g. '{\"rsi14\": 38, \"funding_pct\": 0.01, \"btc_trend\": \"down\"}'")
    if not isinstance(f, dict):
        raise JournalError("--features must be a JSON object")
    return f


def next_jid(events, bot):
    pre = ID_PREFIX.get(bot) or "".join(c for c in bot if c.isalpha())[:2].upper() or "XX"
    n = sum(1 for e in events if e.get("event") in ("plan", "skip") and e.get("bot") == bot) + 1
    return "TJ-%s-%03d" % (pre, n)


# ------------------------------------------------------------------ the four writers
def plan(args, path=None):
    side = (args.side or "").lower()
    if side not in ("long", "short"):
        raise JournalError("--side must be long or short")
    ev = {"event": "plan", "bot": args.bot, "symbol": args.symbol.upper(), "side": side,
          "asset_class": (args.asset_class or "").lower(), "strategy_tag": args.strategy_tag,
          "thesis": _need("thesis", args.thesis), "expectation": _need("expectation", args.expectation),
          "invalidation": _need("invalidation", args.invalidation), "p_win": _p(args.p_win),
          "planned": {"entry": args.entry, "stop": args.stop, "tp1": args.tp1, "risk_usd": args.risk_usd},
          "features": _features(args.features)}
    with locked((path or DEFAULT_JOURNAL) + ".jid"):          # serialise id allocation across bots
        evs = read_events(path)
        ev["jid"] = next_jid(evs, args.bot)
        append_event(ev, path)
    return ev


def skip(args, path=None):
    side = (args.side or "").lower()
    if side not in ("long", "short"):
        raise JournalError("--side must be long or short")
    ev = {"event": "skip", "bot": args.bot, "symbol": args.symbol.upper(), "side": side,
          "asset_class": (args.asset_class or "").lower(), "strategy_tag": args.strategy_tag,
          "thesis": _need("thesis", args.thesis), "why_passed": _need("why_passed", args.why_passed),
          "p_win": _p(args.p_win), "planned": {"entry": args.entry, "stop": args.stop, "tp1": args.tp1},
          "features": _features(args.features)}
    with locked((path or DEFAULT_JOURNAL) + ".jid"):
        evs = read_events(path)
        ev["jid"] = next_jid(evs, args.bot)
        append_event(ev, path)
    return ev


def check_plan_for_open(jid, bot, symbol, side, events):
    """Used by trade_engine open-paper in free mode. Returns the plan event or raises JournalError."""
    if not jid:
        raise JournalError("free mode needs --journal-id: write the plan first (ops/trade_journal.py plan ...): thesis, expectation, "
                           "p-win, what would prove you wrong. It is the record the desk learns from, not a limit on your risk.")
    plan_ev = next((e for e in events if e.get("event") == "plan" and e.get("jid") == jid), None)
    if plan_ev is None:
        raise JournalError("journal id %s has no plan event" % jid)
    if plan_ev.get("bot") != bot or plan_ev.get("symbol") != symbol.upper() or plan_ev.get("side") != side:
        raise JournalError("plan %s is for %s %s %s, not %s %s %s" % (jid, plan_ev.get("bot"), plan_ev.get("symbol"), plan_ev.get("side"),
                                                                    bot, symbol.upper(), side))
    live = [e for e in events if e.get("event") == "open" and e.get("jid") == jid]
    voided = {e.get("trade_id") for e in events if e.get("event") == "void"}
    if any(e.get("trade_id") not in voided for e in live):
        raise JournalError("plan %s was already used to open a trade; write a new plan for each trade" % jid)
    return plan_ev


def unreflected(book_rows, events, bot=None):
    """Closed trades that went through the journal and have no reflection yet: [(trade_id, bot, closed_utc)]."""
    voided = {e.get("trade_id") for e in events if e.get("event") == "void"}
    opened = {e["trade_id"]: e for e in events if e.get("event") == "open" and e.get("trade_id") not in voided}
    reflected = {e.get("trade_id") for e in events if e.get("event") == "reflection"}
    out = []
    for r in book_rows:
        tid = r.get("id")
        if r.get("status") != "closed" or tid not in opened or tid in reflected:
            continue
        b = _meta(r.get("reason")).get("bot") or opened[tid].get("bot")
        if bot and b != bot:
            continue
        out.append((tid, b, r.get("closed_utc")))
    return out


def reflect(args, path=None, book=None):
    path = path or DEFAULT_JOURNAL
    rows = read_book(book or DEFAULT_BOOK)
    row = next((r for r in rows if r.get("id") == args.trade_id), None)
    if row is None:
        raise JournalError("trade %s is not in the book" % args.trade_id)
    if row.get("status") != "closed":
        raise JournalError("trade %s is %s: reflect after it closes (use `skip` or wait for the exit)" % (args.trade_id, row.get("status")))
    evs = read_events(path)
    if any(e.get("event") == "reflection" and e.get("trade_id") == args.trade_id for e in evs):
        raise JournalError("trade %s already has a reflection (the journal is append-only; add a new lesson to lessons instead)" % args.trade_id)
    opn = next((e for e in evs if e.get("event") == "open" and e.get("trade_id") == args.trade_id), None)
    bot = _meta(row.get("reason")).get("bot") or (opn or {}).get("bot") or args.bot
    ev = {"event": "reflection", "trade_id": args.trade_id, "jid": (opn or {}).get("jid"), "bot": bot,
          "thesis_verdict": args.thesis_verdict, "luck_or_skill": args.luck_or_skill,
          "what_happened": _need("what_happened", args.what_happened),
          "what_worked": _need("what_worked", args.what_worked), "what_went_wrong": _need("what_went_wrong", args.what_went_wrong),
          "do_differently": _need("do_differently", args.do_differently), "lesson": _need("lesson", args.lesson),
          "outcome": {"pnl_usd": row.get("pnl_usd"), "r": row.get("r")}}
    if args.thesis_verdict not in VERDICTS or args.luck_or_skill not in LUCK:
        raise JournalError("--thesis-verdict is one of %s and --luck-or-skill is one of %s" % ("/".join(VERDICTS), "/".join(LUCK)))
    if args.p_win_next is not None:
        ev["p_win_next_time"] = _p(args.p_win_next)
    append_event(ev, path)
    return ev


# ------------------------------------------------------------------ reading helpers
def read_book(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def story(events, trade_id):
    opn = next((e for e in events if e.get("event") == "open" and e.get("trade_id") == trade_id), None)
    jid = (opn or {}).get("jid")
    return [e for e in events if e.get("trade_id") == trade_id or (jid and e.get("jid") == jid)]


def audit(events, book_rows):
    voided = {e.get("trade_id") for e in events if e.get("event") == "void"}
    plans = [e for e in events if e.get("event") == "plan"]
    opened_j = {e.get("jid") for e in events if e.get("event") == "open" and e.get("trade_id") not in voided}
    no_open = [e["jid"] for e in plans if e["jid"] not in opened_j]
    book_ids = {r.get("id") for r in book_rows}
    traded = {e["trade_id"] for e in events if e.get("event") == "open" and e.get("trade_id") not in voided}
    return {"plans": len(plans), "plans_never_opened": no_open,
            "journal_trades": len(traded), "journal_trades_missing_from_book": sorted(traded - book_ids),
            "book_trades_without_journal": sorted(r["id"] for r in book_rows
                                                  if r.get("id") not in traded and _meta(r.get("reason")).get("bot")
                                                  and r.get("opened_utc", "") >= _first_plan_ts(events)),
            "closed_without_reflection": [t for t, _, _ in unreflected(book_rows, events)],
            "skips": sum(1 for e in events if e.get("event") == "skip"),
            "reflections": sum(1 for e in events if e.get("event") == "reflection")}


def _first_plan_ts(events):
    ts = [e.get("ts", "") for e in events if e.get("event") == "plan"]
    return min(ts) if ts else "9999"


# ------------------------------------------------------------------ CLI
def build_parser():
    ap = argparse.ArgumentParser(prog="trade_journal.py", description="Trade journal: plan before, reflect after (PAPER ONLY).")
    ap.add_argument("--journal-jsonl", default=None)
    ap.add_argument("--book-csv", default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def setup(p, pw_required=True):
        p.add_argument("--bot", required=True); p.add_argument("--symbol", required=True)
        p.add_argument("--side", required=True, choices=["long", "short"])
        p.add_argument("--asset-class", default=""); p.add_argument("--strategy-tag", default="")
        p.add_argument("--entry", type=float, default=None); p.add_argument("--stop", type=float, default=None)
        p.add_argument("--tp1", type=float, default=None)
        p.add_argument("--p-win", required=True, type=float, help="honest probability (0-1) that this ends in profit")
        p.add_argument("--thesis", required=True); p.add_argument("--features", default=None, help="JSON object of the numbers you saw")
    p = sub.add_parser("plan"); setup(p)
    p.add_argument("--risk-usd", type=float, default=None); p.add_argument("--expectation", required=True)
    p.add_argument("--invalidation", required=True)
    p = sub.add_parser("skip"); setup(p); p.add_argument("--why-passed", required=True)
    p = sub.add_parser("reflect"); p.add_argument("--trade-id", required=True); p.add_argument("--bot", default=None)
    p.add_argument("--thesis-verdict", required=True, choices=list(VERDICTS)); p.add_argument("--luck-or-skill", required=True, choices=list(LUCK))
    for k in ("what-happened", "what-worked", "what-went-wrong", "do-differently", "lesson"):
        p.add_argument("--" + k, required=True)
    p.add_argument("--p-win-next", type=float, default=None, help="optional: the probability you would give the same setup next time")
    p = sub.add_parser("pending"); p.add_argument("--bot", default=None)
    sub.add_parser("audit")
    p = sub.add_parser("show"); p.add_argument("--trade-id", required=True)
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    jp = a.journal_jsonl or DEFAULT_JOURNAL
    bp = a.book_csv or DEFAULT_BOOK
    try:
        if a.cmd == "plan":
            ev = plan(a, jp); out = {"result": "PLANNED", "journal_id": ev["jid"],
                                     "next": "open it with: trade_engine.py open-paper ... --journal-id %s" % ev["jid"]}
        elif a.cmd == "skip":
            ev = skip(a, jp); out = {"result": "SKIP_LOGGED", "journal_id": ev["jid"]}
        elif a.cmd == "reflect":
            ev = reflect(a, jp, bp); out = {"result": "REFLECTED", "trade_id": a.trade_id}
        elif a.cmd == "pending":
            rows = unreflected(read_book(bp), read_events(jp), a.bot)
            out = {"pending_reflections": [{"trade_id": t, "bot": b, "closed_utc": c} for t, b, c in rows], "count": len(rows),
                   "blocks_new_opens_at": MAX_UNREFLECTED,
                   "how": "trade_journal.py reflect --trade-id ID --thesis-verdict right|wrong|partly --luck-or-skill skill|luck|mixed "
                          "--what-happened ... --what-worked ... --what-went-wrong ... --do-differently ... --lesson ..."}
        elif a.cmd == "audit":
            out = audit(read_events(jp), read_book(bp))
        else:
            out = {"trade_id": a.trade_id, "events": story(read_events(jp), a.trade_id)}
    except JournalError as e:
        print(json.dumps({"error": str(e)}, indent=2)); return 1
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
