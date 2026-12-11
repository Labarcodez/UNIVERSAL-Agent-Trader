#!/usr/bin/env python3
"""CLI for the J.A.R.V.I.S. paper desk (research only — no live broker orders)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from jarvis.book import load_book, missing_from_log, recompute_cum_seq, save_book  # noqa: E402
from jarvis.engine import PaperTradingEngine  # noqa: E402
from jarvis.gate_client import run_risk_batch  # noqa: E402
from jarvis.models import DeskConfig, ProposedTrade  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Paper trading engine CLI")
    parser.add_argument("--book", default="claude/paper-trade-book.csv")
    parser.add_argument("--snapshot", default="state/dashboard_snapshot.json")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("snapshot", help="Write dashboard_snapshot.json from the book")

    p_mark = sub.add_parser("mark", help="Mark an open position to a price")
    p_mark.add_argument("trade_id")
    p_mark.add_argument("price", type=float)

    p_close = sub.add_parser("close", help="Close an open position")
    p_close.add_argument("trade_id")
    p_close.add_argument("price", type=float)
    p_close.add_argument("--reason", default="manual close")

    p_gate = sub.add_parser("gate", help="Run jarvis_gate risk on tickets JSON")
    p_gate.add_argument("tickets_json")
    p_gate.add_argument("--open-json", default="")

    p_rec = sub.add_parser("reconcile", help="Check book vs known audit expectations")

    args = parser.parse_args()
    book = Path(args.book)
    engine = PaperTradingEngine(book, snapshot_path=Path(args.snapshot))

    if args.cmd == "snapshot":
        snap = engine.export_dashboard()
        print(json.dumps({"written": str(engine.snapshot_path), "summary": snap["summary"]}, indent=2))
        return 0
    if args.cmd == "mark":
        engine.mark_position(args.trade_id, args.price)
        return 0
    if args.cmd == "close":
        engine.close_position(args.trade_id, args.price, args.reason)
        return 0
    if args.cmd == "gate":
        tickets = json.loads(Path(args.tickets_json).read_text())
        open_trades = json.loads(Path(args.open_json).read_text()) if args.open_json else []
        res = run_risk_batch(tickets, engine._policy_with_portfolio(), open_trades)
        print(json.dumps(res, indent=2))
        return 1 if any(r["verdict"] == "BLOCK" for r in res) else 0
    if args.cmd == "reconcile":
        expected = [
            {"id": "PT-014", "symbol": "LOVE"},
            {"id": "PT-015", "symbol": "SFIX"},
        ]
        notes = missing_from_log(engine.trades, expected)
        if notes:
            print("DISCREPANCIES:", *notes, sep="\n- ")
            return 1
        print("reconcile OK: PT-014 LOVE and PT-015 SFIX present")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())