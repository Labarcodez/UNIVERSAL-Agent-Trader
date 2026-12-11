"""Load/save paper-trade-book.csv and reconciliation helpers."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable, Optional

from jarvis.models import TradeRecord
from jarvis.pnl import unrealized_pnl


BOOK_FIELDS = list(TradeRecord.from_csv_row({
    "id": "", "batch": "", "asset_class": "stock", "symbol": "", "side": "long",
    "status": "open", "opened_utc": "", "closed_utc": "", "entry": "0", "mark_or_exit": "0",
    "qty": "0", "pnl_usd": "0", "r": "0", "reason": "", "pnl_pct": "0",
    "cum_pnl_usd": "0", "seq": "0",
}).to_csv_row().keys())


def load_book(path: Path) -> list[TradeRecord]:
    with path.open(encoding="utf-8") as fh:
        return [TradeRecord.from_csv_row(row) for row in csv.DictReader(fh)]


def save_book(path: Path, trades: Iterable[TradeRecord]) -> None:
    rows = [t.to_csv_row() for t in trades]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=BOOK_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def recompute_cum_seq(trades: list[TradeRecord]) -> list[TradeRecord]:
    """Re-number closed trades by seq and running cum_pnl_usd."""
    closed = sorted(
        [t for t in trades if t.status == "closed"],
        key=lambda x: (x.seq if x.seq else 1e9, x.closed_utc or x.id),
    )
    cum = 0.0
    seq_i = 0
    by_id = {}
    for t in closed:
        seq_i += 1
        cum += t.pnl_usd
        by_id[t.id] = TradeRecord(
            **{**t.__dict__, "cum_pnl_usd": round(cum, 2), "seq": float(seq_i)},
        )
    out = []
    for t in trades:
        out.append(by_id.get(t.id, t))
    return out


def refresh_open_marks(
    trades: list[TradeRecord],
    marks: dict[str, float],
    *,
    entry_slippage_bps: float = 5.0,
    exit_slippage_bps: float = 5.0,
    fee_bps: float = 0.0,
) -> list[TradeRecord]:
    out: list[TradeRecord] = []
    for t in trades:
        if t.status != "open":
            out.append(t)
            continue
        mark = marks.get(t.symbol, t.mark_or_exit)
        pnl = unrealized_pnl(
            t.side, t.entry, mark, t.qty,
            entry_slippage_bps=entry_slippage_bps,
            exit_slippage_bps=exit_slippage_bps,
            fee_bps=fee_bps,
        )
        risk = abs(t.entry - (t.entry * 0.985 if t.side == "long" else t.entry * 1.015)) * t.qty
        if t.batch == "RC-1":
            risk = 0.03 * t.entry * t.qty
        pct = pnl / (t.entry * t.qty) * 100 if t.entry * t.qty else 0.0
        out.append(TradeRecord(
            **{
                **t.__dict__,
                "mark_or_exit": mark,
                "pnl_usd": round(pnl, 2),
                "r": round(pnl / risk, 3) if risk else 0.0,
                "pnl_pct": round(pct, 2),
            }
        ))
    return out


def missing_from_log(
    trades: list[TradeRecord],
    expected_open: list[dict],
) -> list[str]:
    """Return human-readable discrepancies vs signal log expectations."""
    open_syms = {t.symbol.upper() for t in trades if t.status == "open"}
    notes = []
    for exp in expected_open:
        sym = exp["symbol"].upper()
        if sym not in open_syms:
            notes.append(f"missing open position {sym} ({exp.get('id', '?')})")
    return notes