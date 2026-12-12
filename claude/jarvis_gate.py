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
import math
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
    "min_price_crypto": 0.0001,
    "max_spread_pct": 0.8,         # RL-X sets 0.5
    "min_stop_pct": 0.5,
    "max_stop_pct": 3.0,
    "min_rr_tp1": 0.9,
    "no_entry_after_et": "15:00",  # regular-session batch only; set null for RL-X
    "blocked": [],
    "block_leveraged_etf": True,
    "require_bid_ask": True,
    "fee_bps_per_side": 0.0,
    "slippage_bps_per_side": 5.0,
    "daily_loss_pct": 1.0,
    "max_drawdown_pct": 3.5,
    "portfolio": {},
    "max_open_risk_by_asset_class_pct": {"stock": 1.0, "crypto": 0.5},
    "max_open_risk_by_sector_pct": {},
    "max_correlated_group_risk_pct": 0.35,
    # --- desk gates (ops/trade_engine.py parity; deliberate tightenings of risk_policy.md section 1) ---
    "desk_gates": True,            # False restores the plain risk_policy.md v0.3 section 1 checks only
    "min_net_rr_tp1": 1.5,         # net post-cost R:R to TP1: (reward - cost) / (risk + cost)
    "max_cost_drag_pct": 20.0,     # round-trip cost as % of risk per unit
    "crypto_long_only": True,      # Robinhood spot crypto cannot be shorted
}
SYMBOL_STOCK = re.compile(r"^[A-Z]{1,5}([.\-][A-Z]{1,2})?$")
SYMBOL_CRYPTO = re.compile(r"^[A-Z0-9]{2,15}-(USD|USDT|EUR|GBP)$")
LEVERAGED = re.compile(r"\b(2X|3X|-2X|-3X|ULTRA|INVERSE|BULL|BEAR|LEVERAGE|DAILY TARGET|DAILY ETF)\b", re.I)
TICKET_FIELDS = ("id", "symbol", "name", "side", "entry", "stop", "tp1", "tp2", "qty", "risk_usd",
                 "notional", "bid", "ask", "shortable", "time_et", "asset_class", "sector",
                 "correlation_group")
_SEC_UA_WARNED = False

# 8-K item numbers that should stop a momentum entry (see SEC Form 8-K instructions)
BLOCK_ITEMS = {"1.03": "bankruptcy", "3.01": "delisting notice", "4.02": "financials no longer reliable",
               "1.05": "cyber incident", "2.06": "material impairment"}
WATCH_ITEMS = {"2.02": "earnings results", "5.02": "officer/director change", "1.01": "material agreement",
               "2.01": "acquisition/disposal", "3.02": "unregistered equity sale (dilution)",
               "8.01": "other events", "7.01": "Reg FD disclosure", "4.01": "auditor change",
               "2.05": "restructuring costs", "2.04": "debt acceleration"}


def _f(x):
    """float(x), or None for missing / unparsable / non-finite (NaN and inf must never reach a risk comparison)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def symbol_kind(sym: str) -> str | None:
    if SYMBOL_STOCK.match(sym):
        return "stock"
    if SYMBOL_CRYPTO.match(sym):
        return "crypto"
    return None


def circuit_breaker_reasons(policy):
    """Return BLOCK reasons if daily-loss or max-drawdown tripwires are hit."""
    p = dict(DEFAULT_POLICY, **(policy or {}))
    port = p.get("portfolio") or {}
    equity = _f(port.get("current_equity")) or p["equity"]
    peak = _f(port.get("peak_equity")) or equity
    day_pnl = _f(port.get("day_pnl_usd"))
    why = []
    if day_pnl is not None and p.get("daily_loss_pct") is not None:
        floor = -p["equity"] * float(p["daily_loss_pct"]) / 100.0
        if day_pnl <= floor + 1e-9:
            why.append("circuit: day P&L $%.2f at/below daily loss limit $%.2f (%.2f%% of equity)" %
                       (day_pnl, floor, p["daily_loss_pct"]))
    if peak > 0 and p.get("max_drawdown_pct") is not None:
        dd = (peak - equity) / peak * 100.0
        if dd >= float(p["max_drawdown_pct"]) - 1e-9:
            why.append("circuit: drawdown %.2f%% from peak equity >= limit %.2f%%" %
                       (dd, p["max_drawdown_pct"]))
    return why


def _eff_prices(side, entry, stop, tp1, slip_bps):
    """Slippage-adjusted entry, stop, and tp1 for long/short risk and R:R."""
    slip = slip_bps / 10000.0
    if side == "long":
        return entry * (1 + slip), stop * (1 - slip), tp1 * (1 - slip)
    return entry * (1 - slip), stop * (1 + slip), tp1 * (1 + slip)


def _effective_risk_and_rr(side, entry, stop, tp1, qty, fee_bps, slip_bps):
    e_entry, e_stop, e_tp1 = _eff_prices(side, entry, stop, tp1, slip_bps)
    fee_rate = fee_bps / 10000.0
    per_share = abs(e_entry - e_stop)
    risk = per_share * qty + (e_entry * qty * fee_rate) + (e_stop * qty * fee_rate)
    reward = abs(e_tp1 - e_entry) * qty - (e_entry * qty * fee_rate) - (e_tp1 * qty * fee_rate)
    rr = reward / risk if risk > 1e-9 else 0.0
    return risk, rr, e_entry, e_stop, e_tp1


def _open_risk_sum(open_trades, key, value):
    total = 0.0
    for o in open_trades:
        if str(o.get(key, "") or "").lower() == str(value).lower():
            total += _f(o.get("risk_usd")) or 0.0
    return total


# ------------------------------------------------------------------ risk
def check_ticket(t, policy, open_trades, seen_syms):
    """Return (verdict, reasons, warnings) for one ticket. Pure function, no network."""
    p = dict(DEFAULT_POLICY, **(policy or {}))
    why, warn = [], []
    sym = str(t.get("symbol", "")).upper().strip()
    side = str(t.get("side", "")).lower().strip()
    entry, stop, tp1, tp2 = (_f(t.get(k)) for k in ("entry", "stop", "tp1", "tp2"))
    qty = _f(t.get("qty"))
    kind = symbol_kind(sym)
    if kind is None:
        why.append("format: symbol %r is not a supported stock/ETF or crypto pair" % sym)
    asset_class = str(t.get("asset_class") or kind or "").lower()
    if asset_class and kind and asset_class != kind:
        why.append("format: asset_class %r does not match symbol %s" % (asset_class, sym))
    if side not in ("long", "short"):
        why.append("format: side must be long or short")
    if p.get("crypto_long_only", True) and side == "short" and (kind == "crypto" or asset_class == "crypto"):
        why.append("crypto short HARD VETO: Robinhood spot crypto is long-only")
    if None in (entry, stop, tp1, qty) or any(v is not None and v <= 0 for v in (entry, stop, tp1, qty)):
        why.append("format: entry, stop, tp1 and qty must all be positive numbers")
        return "BLOCK", why, warn
    if sym in {b.upper() for b in p["blocked"]}:
        why.append("blocked: %s is on the blocked list" % sym)
    min_px = p["min_price_crypto"] if kind == "crypto" else p["min_price"]
    if entry < min_px:
        why.append("price: entry %.6f below minimum %.4f" % (entry, min_px))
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
    fee_bps = float(p.get("fee_bps_per_side", 0))
    slip_bps = float(p.get("slippage_bps_per_side", 5))
    risk, rr, _, _, _ = _effective_risk_and_rr(side, entry, stop, tp1, qty, fee_bps, slip_bps)
    if rr < p["min_rr_tp1"]:
        why.append("reward: tp1 R:R %.2f (after fees/slip) below %.2f" % (rr, p["min_rr_tp1"]))
    notional = entry * qty
    if risk > p["max_risk_usd"] * (1 + p["risk_tolerance"]):
        why.append("risk: $%.2f (after fees/slip) exceeds max $%.2f" % (risk, p["max_risk_usd"]))
    claimed = _f(t.get("risk_usd"))
    if claimed is not None and abs(claimed - risk) > max(0.5, 0.05 * risk):
        why.append("risk: ticket says $%.2f but priced risk is $%.2f" % (claimed, risk))
    if notional > p["max_notional_usd"] * (1 + 1e-9):
        why.append("size: notional $%.2f exceeds cap $%.2f" % (notional, p["max_notional_usd"]))
    bid, ask = _f(t.get("bid")), _f(t.get("ask"))
    has_quote = bid is not None and ask is not None and ask >= bid > 0
    if has_quote:
        spread = (ask - bid) / ((ask + bid) / 2) * 100
        if spread > p["max_spread_pct"]:
            why.append("spread: %.2f%% exceeds %.2f%%" % (spread, p["max_spread_pct"]))
    elif p.get("require_bid_ask"):
        why.append("quote: bid and ask required (set require_bid_ask false to allow missing quotes)")
    else:
        warn.append("no valid bid/ask supplied: spread not checked")
    if p.get("desk_gates", True):
        spread_bps = ((ask - bid) / ((ask + bid) / 2) * 1e4) if has_quote else 0.0
        rt_bps = spread_bps + 2 * slip_bps + 2 * fee_bps
        cost = entry * rt_bps / 1e4
        rpu = abs(entry - stop)
        drag = 100 * cost / rpu if rpu > 0 else float("inf")
        net_rr = (abs(tp1 - entry) - cost) / (rpu + cost) if (rpu + cost) > 0 else float("-inf")
        if drag > float(p["max_cost_drag_pct"]):
            why.append("cost: round-trip cost drag %.1f%% of risk exceeds %.0f%% cap (%.1f bps round trip)" %
                       (drag, float(p["max_cost_drag_pct"]), rt_bps))
        if net_rr < float(p["min_net_rr_tp1"]):
            why.append("reward: net post-cost tp1 R:R %.2f below desk minimum %.2f" % (net_rr, float(p["min_net_rr_tp1"])))
    if side == "short" and kind == "stock" and t.get("shortable") is not True:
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
    ac_caps = p.get("max_open_risk_by_asset_class_pct") or {}
    if asset_class and ac_caps.get(asset_class) is not None:
        ac_cap = p["equity"] * float(ac_caps[asset_class]) / 100.0
        ac_open = _open_risk_sum(open_trades, "asset_class", asset_class)
        if ac_open + risk > ac_cap + 1e-9:
            why.append("exposure: %s open risk $%.2f + $%.2f exceeds %.2f%% of equity ($%.2f)" %
                       (asset_class, ac_open, risk, ac_caps[asset_class], ac_cap))
    sector = str(t.get("sector") or "").strip()
    sec_caps = p.get("max_open_risk_by_sector_pct") or {}
    if sector and sec_caps.get(sector) is not None:
        sec_cap = p["equity"] * float(sec_caps[sector]) / 100.0
        sec_open = _open_risk_sum(open_trades, "sector", sector)
        if sec_open + risk > sec_cap + 1e-9:
            why.append("exposure: sector %s open risk $%.2f + $%.2f exceeds %.2f%% of equity ($%.2f)" %
                       (sector, sec_open, risk, sec_caps[sector], sec_cap))
    cgroup = str(t.get("correlation_group") or "").strip()
    if cgroup and p.get("max_correlated_group_risk_pct") is not None:
        cg_cap = p["equity"] * float(p["max_correlated_group_risk_pct"]) / 100.0
        cg_open = _open_risk_sum(open_trades, "correlation_group", cgroup)
        if cg_open + risk > cg_cap + 1e-9:
            why.append("exposure: correlated group %r open risk $%.2f + $%.2f exceeds %.2f%% of equity ($%.2f)" %
                       (cgroup, cg_open, risk, p["max_correlated_group_risk_pct"], cg_cap))
    return ("BLOCK" if why else "PASS"), why, warn


def run_risk(tickets, policy, open_trades):
    out, seen = [], set()
    open_sim = list(open_trades)
    global_breakers = circuit_breaker_reasons(policy)
    for t in tickets:
        v, why, warn = check_ticket(t, policy, open_sim, seen)
        if global_breakers:
            v, why = "BLOCK", list(global_breakers) + why
        r = {"id": t.get("id"), "symbol": str(t.get("symbol", "")).upper(), "verdict": v,
             "reasons": why, "warnings": warn}
        if v == "PASS":
            seen.add(r["symbol"])
            fee_bps = float(dict(DEFAULT_POLICY, **(policy or {})).get("fee_bps_per_side", 0))
            slip_bps = float(dict(DEFAULT_POLICY, **(policy or {})).get("slippage_bps_per_side", 5))
            er, _, _, _, _ = _effective_risk_and_rr(
                str(t.get("side", "")).lower(), _f(t["entry"]), _f(t["stop"]), _f(t["tp1"]), _f(t["qty"]),
                fee_bps, slip_bps)
            open_sim.append({
                "symbol": r["symbol"],
                "risk_usd": er,
                "asset_class": t.get("asset_class"),
                "sector": t.get("sector"),
                "correlation_group": t.get("correlation_group"),
            })
            seen.discard(r["symbol"])  # now tracked in open_sim, avoid double count
        out.append(r)
    return out


# ------------------------------------------------------------------ news
def _ua():
    global _SEC_UA_WARNED
    env = os.environ.get("SEC_USER_AGENT", "").strip()
    if env:
        return env
    if not _SEC_UA_WARNED:
        print("jarvis_gate: SEC_USER_AGENT is not set; using placeholder User-Agent (EDGAR may rate-limit). "
              "Export SEC_USER_AGENT='YourName your@email.com'", file=sys.stderr)
        _SEC_UA_WARNED = True
    return "JarvisPaperResearch jarvis-paper@example.com"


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
    pol = {
        "equity": 10000,
        "max_risk_usd": 25,
        "max_notional_usd": 2000,
        "no_entry_after_et": "15:00",
        "fee_bps_per_side": 0,
        "slippage_bps_per_side": 0,
        "require_bid_ask": True,
    }
    good = {"id": "T1", "symbol": "ABCD", "name": "ABC Corp", "side": "long", "entry": 20.0, "stop": 19.7,
            "tp1": 20.6, "tp2": 20.9, "qty": 83.0, "bid": 19.99, "ask": 20.01, "time_et": "11:00"}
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
    assert symbol_kind("SOL-USD") == "crypto" and symbol_kind("NVDA") == "stock"
    crypto = dict(good, id="C1", symbol="SOL-USD", asset_class="crypto", entry=50, stop=48.5, tp1=53.0,
                  tp2=54.5, qty=10, bid=49.9, ask=50.1)
    assert run_risk([crypto], pol, [])[0]["verdict"] == "PASS"
    br = run_risk([good], {**pol, "portfolio": {"day_pnl_usd": -150, "current_equity": 9850, "peak_equity": 10000}},
                  [])[0]
    assert br["verdict"] == "BLOCK" and any("circuit" in x for x in br["reasons"])
    # desk gates: crypto short veto, sub-1.5 net R:R, >20% cost drag, non-finite inputs
    cshort = dict(crypto, id="CS", side="short", stop=51.5, tp1=47.0)
    r = run_risk([cshort], pol, [])[0]
    assert r["verdict"] == "BLOCK" and any("crypto short" in x for x in r["reasons"]), r
    low_rr = dict(good, id="LR", symbol="LOWR", tp1=20.35, tp2=20.5)   # 1.17R gross, <1.5 net
    r = run_risk([low_rr], pol, [])[0]
    assert r["verdict"] == "BLOCK" and any("net post-cost" in x for x in r["reasons"]), r
    wide = dict(good, id="WD", symbol="WIDE", bid=19.70, ask=20.30)    # 300 bps spread: drag >> 20%
    r = run_risk([wide], {**pol, "max_spread_pct": 5.0}, [])[0]
    assert r["verdict"] == "BLOCK" and any("cost drag" in x for x in r["reasons"]), r
    nan_qty = dict(good, id="NQTY", symbol="NANQ", qty=float("nan"))
    assert run_risk([nan_qty], pol, [])[0]["verdict"] == "BLOCK"
    no_quote = dict(good, id="NQ", bid=None, ask=None)
    assert run_risk([no_quote], {**pol, "require_bid_ask": True}, [])[0]["verdict"] == "BLOCK"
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
