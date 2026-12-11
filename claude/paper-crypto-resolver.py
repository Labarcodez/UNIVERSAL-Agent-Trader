#!/usr/bin/env python3
"""Resolve open RC-1 crypto paper shorts from Coinbase 5-min candles. Paper only.

Usage: python3 paper-crypto-resolver.py claude/paper-trade-book.csv

Fixes vs earlier version:
- Recomputes cum_pnl_usd and seq on every close (via jarvis.book.recompute_cum_seq).
- Refreshes live marks for still-open RC-1 rows when no exit triggers.
- Skips the entry candle: bars must start strictly AFTER opened_utc (no entry-bar lookahead).
"""
from __future__ import annotations

import csv
import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from jarvis.book import load_book, recompute_cum_seq, save_book  # noqa: E402
from jarvis.models import TradeRecord  # noqa: E402
from jarvis.pnl import apply_slippage, bar_open_after_entry, realized_pnl, unrealized_pnl  # noqa: E402

SLIP_BPS = 5.0  # matches paper-trading-ledger.md entry + exit slip


def fetch_candles(sym: str, start: datetime, end: datetime) -> list:
    url = (
        "https://api.exchange.coinbase.com/products/{sym}/candles?"
        "granularity=300&start={s}&end={e}".format(
            sym=sym,
            s=start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            e=end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
    )
    raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "jarvis-paper"})).read()
    return sorted(json.loads(raw))


def parse_opened(s: str) -> datetime:
    if "T" in s:
        return datetime.strptime(s, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
    return datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=timezone.utc)


def latest_close(sym: str) -> float:
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=2)
    bars = fetch_candles(sym, start, end)
    if not bars:
        return 0.0
    return float(bars[-1][4])


def resolve_rc1_row(t: TradeRecord, now: datetime) -> TradeRecord:
    if t.batch != "RC-1" or t.status != "open":
        return t
    opened = parse_opened(t.opened_utc)
    if now - opened < timedelta(minutes=10):
        return t
    entry = float(t.entry)
    stop = entry * 1.03
    tp = entry * 0.97
    ts = opened + timedelta(hours=24)
    qty = float(t.qty)
    risk = 0.03 * entry * qty
    end = min(now, ts)
    for bar in fetch_candles(t.symbol, opened, end):
        t_open, low, high, _open, close, _vol = bar
        if not bar_open_after_entry(t_open, opened):
            continue
        bt = datetime.fromtimestamp(t_open, timezone.utc)
        ex = None
        why = ""
        if high >= stop:
            ex, why = stop, "stop"
        elif low <= tp:
            ex, why = tp, "TP1"
        elif bt + timedelta(minutes=5) >= ts:
            ex, why = close, "time stop"
        if ex is not None:
            pnl = realized_pnl(
                "short",
                entry,
                ex,
                qty,
                entry_slippage_bps=SLIP_BPS,
                exit_slippage_bps=SLIP_BPS,
            )
            eff_exit = apply_slippage(ex, "short", False, SLIP_BPS)
            return TradeRecord(
                **{
                    **t.__dict__,
                    "status": "closed",
                    "closed_utc": bt.strftime("%Y-%m-%dT%H:%MZ"),
                    "mark_or_exit": round(eff_exit, 6),
                    "pnl_usd": round(pnl, 2),
                    "pnl_pct": round(pnl / (entry * qty) * 100, 2),
                    "r": round(pnl / risk, 3) if risk else 0.0,
                    "reason": why,
                }
            )
    mark = latest_close(t.symbol) or float(t.mark_or_exit)
    pnl = unrealized_pnl(
        "short", entry, mark, qty, exit_slippage_bps=SLIP_BPS, entry_slippage_bps=SLIP_BPS
    )
    return TradeRecord(
        **{
            **t.__dict__,
            "mark_or_exit": mark,
            "pnl_usd": round(pnl, 2),
            "pnl_pct": round(pnl / (entry * qty) * 100, 2),
            "r": round(pnl / risk, 3) if risk else 0.0,
        }
    )


def main(argv: list[str]) -> int:
    path = Path(argv[1] if len(argv) > 1 else "claude/paper-trade-book.csv")
    trades = load_book(path)
    now = datetime.now(timezone.utc)
    out = [resolve_rc1_row(t, now) for t in trades]
    out = recompute_cum_seq(out)
    save_book(path, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))