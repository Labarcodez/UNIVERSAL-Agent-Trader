#!/usr/bin/env python3
"""jarvis_gate.py: pre-trade gate for the J.A.R.V.I.S. paper desk. Standard library only.

Two jobs, both read-only. It never places or touches an order.

  1. risk   : check a proposed paper ticket against the desk's risk policy and return
              PASS or BLOCK with every reason (day-trading aware: stops, shorts, caps).
  2. news   : look up recent SEC 8-K filings and Yahoo Finance headlines for a ticker and
              flag catalysts that make a momentum entry unsafe (bankruptcy, delisting,
              earnings, officer change, impairment, cyber incident, restatement).

Usage
  python3 jarvis_gate.py risk  tickets.json [--policy policy.json] [--open open.json] [--json]
  python3 jarvis_gate.py news  AAPL MSFT ... [--hours 48] [--json]
  python3 jarvis_gate.py check tickets.json [--policy ...] [--open ...]   # risk, then news on PASSes
  python3 jarvis_gate.py selftest

tickets.json: a list of objects (see TICKET_FIELDS). open.json: a list of open paper trades
with symbol, side, risk_usd. The SEC wants a real contact in the User-Agent: set
SEC_USER_AGENT="Name email" (a placeholder is used otherwise and may be rate limited).

Exit code 0 = everything passed, 1 = at least one BLOCK or a blocking catalyst, 2 = usage error.
Idea credit: the PASS/BLOCK gate and the 8-K item flags follow the structure of the MIT-licensed
trader-skill pack (github.com/jakeschincariol/trader-skill); this file is a separate implementation.
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

# --- default policy: matches paper ledger RL-1 / RL-X (change only through the ledger) -----------
DEFAULT_POLICY = {
    "equity": 10000.0,
    "max_risk_usd": 25.0,          # RL-1 risk per trade; RL-X sets 10
    "risk_tolerance": 0.06,        # sizing rounding slack: risk may exceed target by 6%
    "max_notional_usd": 2000.0,    # RL-X sets 1000
    "max_total_open_risk_pct": 1.0,  # of equity
    "max_open": 12,                # RL-X sets 6
    "min_price": 1.0,
    "max_spread_pct": 0.8,         # RL-X sets 0.5
    "min_stop_pct": 0.5,
    "max_stop_pct": 3.0,
    "min_rr_tp1": 0.9,
    "no_entry_after_et": "15:00",  # regular-session batch only; set null for RL-X
    "blocked": [],
    "block_leveraged_etf": True,
}
LEVERAGED = re.compile(r"\b(2X|3X|-2X|-3X|ULTRA|INVERSE|BULL|BEAR|LEVERAGE|DAILY TARGET|DAILY ETF)\b", re.I)
TICKET_FIELDS = ("id", "symbol", "name", "side", "entry", "stop", "tp1", "tp2", "qty", "risk_usd",
                 "notional", "bid", "ask", "shortable", "time_et")

# 8-K item numbers that should stop a momentum entry (see SEC Form 8-K instructions)
BLOCK_ITEMS = {"1.03": "bankruptcy", "3.01": "delisting notice", "4.02": "financials no longer reliable",
               "1.05": "cyber incident", "2.06": "material impairment"}
WATCH_ITEMS = {"2.02": "earnings results", "5.02": "officer/director change", "1.01": "material agreement",
               "2.01": "acquisition/disposal", "3.02": "unregistered equity sale (dilution)",
               "8.01": "other events", "7.01": "Reg FD disclosure", "4.01": "auditor change",
               "2.05": "restructuring costs", "2.04": "debt acceleration"}


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ risk
def check_ticket(t, policy, open_trades, seen_syms):
    """Return (verdict, reasons, warnings) for one ticket. Pure function, no network."""
    p = dict(DEFAULT_POLICY, **(policy or {}))
    why, warn = [], []
    sym = str(t.get("symbol", "")).upper().strip()
    side = str(t.get("side", "")).lower().strip()
    entry, stop, tp1, tp2 = (_f(t.get(k)) for k in ("entry", "stop", "tp1", "tp2"))
    qty = _f(t.get("qty"))
    if not re.match(r"^[A-Z]{1,5}([.\-][A-Z]{1,2})?$", sym):
        why.append("format: symbol %r is not a plain US stock/ETF ticker" % sym)
    if side not in ("long", "short"):
        why.append("format: side must be long or short")
    if None in (entry, stop, tp1, qty) or any(v is not None and v <= 0 for v in (entry, stop, tp1, qty)):
        why.append("format: entry, stop, tp1 and qty must all be positive numbers")
        return "BLOCK", why, warn
    if sym in {b.upper() for b in p["blocked"]}:
        why.append("blocked: %s is on the blocked list" % sym)
    if entry < p["min_price"]:
        why.append("price: entry %.4f below minimum %.2f" % (entry, p["min_price"]))
    # stop and target on the right side
    if side == "long" and not (stop < entry < tp1):
        why.append("geometry: a long needs stop < entry < tp1")
    if side == "short" and not (tp1 < entry < stop):
        why.append("geometry: a short needs tp1 < entry < stop")
    if tp2 is not None and ((side == "long" and tp2 <= tp1) or (side == "short" and tp2 >= tp1)):
        why.append("geometry: tp2 must be beyond tp1")
    stop_pct = abs(entry - stop) / entry * 100
    if not p["min_stop_pct"] <= stop_pct <= p["max_stop_pct"]:
        why.append("stop: distance %.2f%% outside %.1f-%.1f%%" % (stop_pct, p["min_stop_pct"], p["max_stop_pct"]))
    rr = abs(tp1 - entry) / abs(entry - stop) if entry != stop else 0
    if rr < p["min_rr_tp1"]:
        why.append("reward: tp1 R:R %.2f below %.2f" % (rr, p["min_rr_tp1"]))
    risk = abs(entry - stop) * qty
    notional = entry * qty
    if risk > p["max_risk_usd"] * (1 + p["risk_tolerance"]):
        why.append("risk: $%.2f exceeds max $%.2f" % (risk, p["max_risk_usd"]))
    claimed = _f(t.get("risk_usd"))
    if claimed is not None and abs(claimed - risk) > max(0.5, 0.05 * risk):
        why.append("risk: ticket says $%.2f but entry/stop/qty give $%.2f" % (claimed, risk))
    if notional > p["max_notional_usd"] * (1 + 1e-9):
        why.append("size: notional $%.2f exceeds cap $%.2f" % (notional, p["max_notional_usd"]))
    bid, ask = _f(t.get("bid")), _f(t.get("ask"))
    if bid and ask and ask >= bid:
        spread = (ask - bid) / ((ask + bid) / 2) * 100
        if spread > p["max_spread_pct"]:
            why.append("spread: %.2f%% exceeds %.2f%%" % (spread, p["max_spread_pct"]))
    else:
        warn.append("no valid bid/ask supplied: spread not checked")
    if side == "short" and t.get("shortable") is not True:
        why.append("short: shortable not confirmed true (get_equity_tradability)")
    if p["block_leveraged_etf"] and LEVERAGED.search(str(t.get("name", ""))):
        why.append("instrument: leveraged/inverse product (%s)" % t.get("name"))
    # time of day (regular-session batch)
    cutoff = p.get("no_entry_after_et")
    tm = str(t.get("time_et") or "")
    if cutoff and re.match(r"^\d{1,2}:\d{2}$", tm):
        if tuple(map(int, tm.split(":"))) > tuple(map(int, cutoff.split(":"))):
            why.append("time: %s ET is after the %s ET cutoff" % (tm, cutoff))
    # portfolio state: duplicates, count, total open risk (each passed ticket counts as filled)
    if sym in seen_syms or any(str(o.get("symbol", "")).upper() == sym for o in open_trades):
        why.append("duplicate: %s already open or already in this batch" % sym)
    if len(open_trades) + len(seen_syms) >= p["max_open"]:
        why.append("count: %d open already at the max of %d" % (len(open_trades) + len(seen_syms), p["max_open"]))
    open_risk = sum(_f(o.get("risk_usd")) or 0 for o in open_trades)
    cap = p["equity"] * p["max_total_open_risk_pct"] / 100
    if open_risk + risk > cap * (1 + p["risk_tolerance"] * 0) + 1e-9:
        why.append("exposure: open risk $%.2f + $%.2f exceeds %.1f%% of equity ($%.2f)" %
                   (open_risk, risk, p["max_total_open_risk_pct"], cap))
    return ("BLOCK" if why else "PASS"), why, warn


def run_risk(tickets, policy, open_trades):
    out, seen = [], set()
    open_sim = list(open_trades)
    for t in tickets:
        v, why, warn = check_ticket(t, policy, open_sim, seen)
        r = {"id": t.get("id"), "symbol": str(t.get("symbol", "")).upper(), "verdict": v,
             "reasons": why, "warnings": warn}
        if v == "PASS":
            seen.add(r["symbol"])
            open_sim.append({"symbol": r["symbol"], "risk_usd": abs(_f(t["entry"]) - _f(t["stop"])) * _f(t["qty"])})
            seen.discard(r["symbol"])  # now tracked in open_sim, avoid double count
        out.append(r)
    return out


# ------------------------------------------------------------------ news
def _ua():
    return os.environ.get("SEC_USER_AGENT") or "JarvisPaperResearch jarvis-paper@example.com"


def _get(url, timeout=20, retries=2):
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _ua(), "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # network errors are data, not crashes
            last = e
            time.sleep(0.6 * (i + 1))
    raise RuntimeError("fetch failed %s: %s" % (url, last))


_CIK = {}


def cik_for(sym):
    if not _CIK:
        data = json.loads(_get("https://www.sec.gov/files/company_tickers.json", timeout=40))
        for row in data.values():
            _CIK[row["ticker"].upper()] = "%010d" % int(row["cik_str"])
    return _CIK.get(sym.upper().replace("-", "."), _CIK.get(sym.upper()))


def parse_8k_atom(xml_bytes, since):
    """Parse an EDGAR company Atom feed into [{'date','items','title','link'}] newer than since."""
    ns = {"a": "http://www.w3.org/2005/Atom"}
    rows = []
    root = ET.fromstring(xml_bytes)
    for e in root.findall("a:entry", ns):
        upd = (e.findtext("a:updated", default="", namespaces=ns) or "")[:19]
        try:
            when = dt.datetime.strptime(upd, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc)
        except ValueError:
            continue
        if when < since:
            continue
        summary = e.findtext("a:summary", default="", namespaces=ns) or ""
        items = re.findall(r"Item\s+(\d\.\d{2})", summary)
        link = e.find("a:link", ns)
        rows.append({"date": when.isoformat(), "items": sorted(set(items)),
                     "title": (e.findtext("a:title", default="", namespaces=ns) or "").strip(),
                     "link": link.get("href") if link is not None else ""})
    return rows


def parse_headlines(xml_bytes, since):
    rows = []
    root = ET.fromstring(xml_bytes)
    for it in root.iter("item"):
        pd = it.findtext("pubDate") or ""
        try:
            when = dt.datetime.strptime(pd, "%a, %d %b %Y %H:%M:%S %z")
        except ValueError:
            continue
        if when >= since:
            rows.append({"date": when.isoformat(), "title": (it.findtext("title") or "").strip(),
                         "link": it.findtext("link") or ""})
    return rows


def classify(filings, headlines):
    """Pure function. Returns (level, notes): level BLOCK / WATCH / CLEAR."""
    level, notes = "CLEAR", []
    for f in filings:
        for i in f["items"]:
            if i in BLOCK_ITEMS:
                level = "BLOCK"
                notes.append("8-K item %s (%s) on %s" % (i, BLOCK_ITEMS[i], f["date"][:10]))
            elif i in WATCH_ITEMS and level != "BLOCK":
                level = "WATCH"
                notes.append("8-K item %s (%s) on %s" % (i, WATCH_ITEMS[i], f["date"][:10]))
    if len(headlines) >= 5 and level == "CLEAR":
        level = "WATCH"
        notes.append("%d headlines in the window: heavy news flow" % len(headlines))
    return level, notes


def news_for(sym, hours=48):
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    res = {"symbol": sym.upper(), "filings": [], "headlines": [], "errors": []}
    try:
        cik = cik_for(sym)
        if cik:
            url = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=%s&type=8-K&dateb="
                   "&owner=include&count=10&output=atom" % cik)
            res["filings"] = parse_8k_atom(_get(url), since)
        else:
            res["errors"].append("no CIK (ETF or foreign issuer): filings not checked")
    except Exception as e:
        res["errors"].append("filings: %s" % e)
    try:
        url = "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%s&region=US&lang=en-US" % sym.upper()
        res["headlines"] = parse_headlines(_get(url), since)
    except Exception as e:
        res["errors"].append("headlines: %s" % e)
    res["level"], res["notes"] = classify(res["filings"], res["headlines"])
    if res["errors"] and res["level"] == "CLEAR":
        res["level"] = "UNKNOWN"  # a feed failure is not a clean bill of health
    return res


# ------------------------------------------------------------------ cli
def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def selftest():
    pol = {"equity": 10000, "max_risk_usd": 25, "max_notional_usd": 2000, "no_entry_after_et": "15:00"}
    good = {"id": "T1", "symbol": "ABCD", "name": "ABC Corp", "side": "long", "entry": 20.0, "stop": 19.7,
            "tp1": 20.3, "tp2": 20.6, "qty": 83.0, "bid": 19.99, "ask": 20.01, "time_et": "11:00"}
    bad_short = dict(good, id="T2", symbol="WXYZ", side="short", entry=20, stop=19, tp1=21, shortable=None)
    lev = dict(good, id="T3", symbol="NVDL", name="GraniteShares 2x Long NVDA Daily ETF")
    dup = dict(good, id="T4")
    late = dict(good, id="T5", symbol="LATE", time_et="15:30")
    big = dict(good, id="T6", symbol="BIGG", qty=200)
    res = run_risk([good, bad_short, lev, dup, late, big], pol, [])
    v = {r["id"]: r["verdict"] for r in res}
    assert v == {"T1": "PASS", "T2": "BLOCK", "T3": "BLOCK", "T4": "BLOCK", "T5": "BLOCK", "T6": "BLOCK"}, v
    assert any("geometry" in x for x in res[1]["reasons"]) and any("short" in x for x in res[1]["reasons"])
    assert any("duplicate" in x for x in res[3]["reasons"])
    # total open risk cap
    heavy = [{"symbol": "S%d" % i, "risk_usd": 25} for i in range(4)]
    r = run_risk([dict(good, symbol="NEWW")], pol, heavy)[0]
    assert r["verdict"] == "BLOCK" and any("exposure" in x for x in r["reasons"]), r
    # news parsing
    since = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    atom = (b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>8-K</title>'
            b'<updated>2026-12-09T10:00:00-05:00</updated><link href="http://x"/>'
            b'<summary>Item 3.01: Notice of Delisting Item 2.02: Results</summary></entry></feed>')
    rows = parse_8k_atom(atom, since)
    assert rows and rows[0]["items"] == ["2.02", "3.01"], rows
    lvl, notes = classify(rows, [])
    assert lvl == "BLOCK" and any("delisting" in n for n in notes), (lvl, notes)
    assert classify([], [1, 2, 3, 4, 5])[0] == "WATCH" and classify([], [])[0] == "CLEAR"
    rss = (b"<rss><channel><item><title>Hi</title><pubDate>Wed, 09 Dec 2026 15:00:00 +0000</pubDate>"
           b"<link>u</link></item></channel></rss>")
    assert len(parse_headlines(rss, since)) == 1
    print("selftest OK")


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd, args = argv[0], argv[1:]
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]

    def opt(name, default=None):
        if name in args:
            i = args.index(name)
            v = args[i + 1]
            del args[i:i + 2]
            return v
        return default

    if cmd == "selftest":
        selftest()
        return 0
    if cmd in ("risk", "check"):
        pol_path, open_path, hours = opt("--policy"), opt("--open"), int(opt("--hours", "48"))
        if not args:
            print("need tickets.json")
            return 2
        tickets = _load(args[0])
        policy = _load(pol_path) if pol_path else {}
        open_trades = _load(open_path) if open_path else []
        res = run_risk(tickets, policy, open_trades)
        bad = any(r["verdict"] == "BLOCK" for r in res)
        if cmd == "check":
            for r in res:
                if r["verdict"] == "PASS":
                    n = news_for(r["symbol"], hours)
                    r["news"] = {k: n[k] for k in ("level", "notes", "errors")}
                    if n["level"] == "BLOCK":
                        r["verdict"], bad = "BLOCK", True
                        r["reasons"].append("catalyst: " + "; ".join(n["notes"]))
                    elif n["level"] in ("WATCH", "UNKNOWN"):
                        r["warnings"].append("news %s: %s" % (n["level"], "; ".join(n["notes"] + n["errors"])))
        if as_json:
            print(json.dumps(res, indent=2))
        else:
            for r in res:
                print("%s %s %s" % (r["verdict"], r["symbol"], "; ".join(r["reasons"] + r["warnings"])))
        return 1 if bad else 0
    if cmd == "news":
        hours = int(opt("--hours", "48"))
        out = [news_for(s, hours) for s in args]
        if as_json:
            print(json.dumps(out, indent=2))
        else:
            for n in out:
                print("%s %s %s" % (n["level"], n["symbol"], "; ".join(n["notes"] + n["errors"])))
        return 1 if any(n["level"] == "BLOCK" for n in out) else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
