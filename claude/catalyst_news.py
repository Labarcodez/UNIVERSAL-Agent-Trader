#!/usr/bin/env python3
"""catalyst_news.py: read-only news lookup for the paper desk. Standard library only. INFORMATION, not a gate.

Looks up recent SEC 8-K filings and Yahoo Finance headlines for tickers and reports what it found, so a bot can read it and
decide for itself. Nothing here approves, blocks or sizes a trade, and nothing is written. Levels are labels only:
CLEAR (nothing found), NOTE (items worth reading), ALERT (an 8-K item type that often precedes violent moves:
bankruptcy, delisting notice, restatement, cyber incident, impairment), UNKNOWN (a feed failed, so nothing can be said).

Usage
  python3 catalyst_news.py news AAPL MSFT ... [--hours 48] [--json]
  python3 catalyst_news.py selftest

The SEC wants a real contact in the User-Agent: set SEC_USER_AGENT="Name email" (a placeholder is used otherwise).
Exit code is 0 unless the command is misused (2).
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

_SEC_UA_WARNED = False

# 8-K item numbers that often precede violent moves (see SEC Form 8-K instructions); labels only
ALERT_ITEMS = {"1.03": "bankruptcy", "3.01": "delisting notice", "4.02": "financials no longer reliable",
               "1.05": "cyber incident", "2.06": "material impairment"}
NOTE_ITEMS = {"2.02": "earnings results", "5.02": "officer/director change", "1.01": "material agreement",
               "2.01": "acquisition/disposal", "3.02": "unregistered equity sale (dilution)",
               "8.01": "other events", "7.01": "Reg FD disclosure", "4.01": "auditor change",
               "2.05": "restructuring costs", "2.04": "debt acceleration"}



# ------------------------------------------------------------------ news
def _ua():
    global _SEC_UA_WARNED
    env = os.environ.get("SEC_USER_AGENT", "").strip()
    if env:
        return env
    if not _SEC_UA_WARNED:
        print("catalyst_news: SEC_USER_AGENT is not set; using placeholder User-Agent (EDGAR may rate-limit). "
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
    """Pure function. Returns (level, notes): level ALERT / NOTE / CLEAR."""
    level, notes = "CLEAR", []
    for f in filings:
        for i in f["items"]:
            if i in ALERT_ITEMS:
                level = "ALERT"
                notes.append("8-K item %s (%s) on %s" % (i, ALERT_ITEMS[i], f["date"][:10]))
            elif i in NOTE_ITEMS and level != "ALERT":
                level = "NOTE"
                notes.append("8-K item %s (%s) on %s" % (i, NOTE_ITEMS[i], f["date"][:10]))
    if len(headlines) >= 5 and level == "CLEAR":
        level = "NOTE"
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
def selftest():
    since = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    atom = (b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>8-K</title>'
            b'<updated>2026-12-09T10:00:00-05:00</updated><link href="http://x"/>'
            b'<summary>Item 3.01: Notice of Delisting Item 2.02: Results</summary></entry></feed>')
    rows = parse_8k_atom(atom, since)
    assert rows and rows[0]["items"] == ["2.02", "3.01"], rows
    lvl, notes = classify(rows, [])
    assert lvl == "ALERT" and any("delisting" in n for n in notes), (lvl, notes)
    assert classify([], [1, 2, 3, 4, 5])[0] == "NOTE" and classify([], [])[0] == "CLEAR"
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
    hours = 48
    if "--hours" in args:
        i = args.index("--hours")
        hours = int(args[i + 1])
        del args[i:i + 2]
    if cmd == "selftest":
        selftest()
        return 0
    if cmd == "news" and args:
        out = [news_for(s, hours) for s in args]
        if as_json:
            print(json.dumps(out, indent=2))
        else:
            for n in out:
                print("%s %s %s" % (n["level"], n["symbol"], "; ".join(n["notes"] + n["errors"])))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
