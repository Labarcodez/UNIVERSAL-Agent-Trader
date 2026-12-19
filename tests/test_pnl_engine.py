from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from jarvis.book import load_book, recompute_cum_seq, save_book
from jarvis.engine import PaperTradingEngine
from jarvis.models import DeskConfig, ProposedTrade, TradeRecord
from jarvis.pnl import bar_open_after_entry, realized_pnl


def test_bar_open_after_entry_skips_entry_candle():
    entry = dt.datetime(2026, 12, 11, 15, 50, tzinfo=dt.timezone.utc)
    bar_same = entry.timestamp()
    bar_next = (entry + dt.timedelta(minutes=5)).timestamp()
    assert bar_open_after_entry(bar_same, entry) is False
    assert bar_open_after_entry(bar_next, entry) is True


def test_realized_pnl_long_with_slippage():
    pnl = realized_pnl("long", 100.0, 105.0, 10, entry_slippage_bps=5, exit_slippage_bps=5)
    assert pnl > 0
    pnl_bad = realized_pnl("long", 100.0, 95.0, 10, entry_slippage_bps=5, exit_slippage_bps=5)
    assert pnl_bad < 0


def test_entry_slippage_reduces_pnl_beyond_exit_only():
    exit_only = realized_pnl("long", 100.0, 105.0, 10, entry_slippage_bps=0, exit_slippage_bps=5)
    both = realized_pnl("long", 100.0, 105.0, 10, entry_slippage_bps=5, exit_slippage_bps=5)
    assert both < exit_only


def test_recompute_cum_seq(tmp_path: Path):
    trades = [
        TradeRecord("A", "B", "stock", "X", "long", "closed", "d", "c1", 10, 11, 1, 5, 1, "tp", 5, 0, 0),
        TradeRecord("B", "B", "stock", "Y", "long", "closed", "d", "c2", 10, 9, 1, -2, -1, "stop", -2, 0, 0),
    ]
    out = recompute_cum_seq(trades)
    by_id = {t.id: t for t in out}
    assert by_id["A"].seq == 1.0
    assert by_id["B"].cum_pnl_usd == 3.0


def test_engine_open_close_gate(tmp_path: Path):
    book = tmp_path / "book.csv"
    engine = PaperTradingEngine(
        book,
        config=DeskConfig(),
        snapshot_path=tmp_path / "snapshot.json",  # without this the engine rewrites the tracked state/dashboard_snapshot.json
        policy={
            "require_bid_ask": False,
            "max_risk_usd": 30,
            "fee_bps_per_side": 0,
            "slippage_bps_per_side": 0,
        },
    )
    prop = ProposedTrade(
        symbol="TEST",
        side="long",
        asset_class="stock",
        batch="RL-1",
        entry=10.0,
        stop=9.85,
        tp1=10.15,
        qty=100,
        risk_usd=15,
        opened_utc="2026-12-11T12:00Z",
        bid=9.99,
        ask=10.01,
    )
    engine.open_position(prop)
    engine.close_position(engine.trades[0].id, 10.15, "TP1")
    assert engine.trades[0].status == "closed"
    assert Path(engine.snapshot_path).exists()


def test_dashboard_snapshot_schema(tmp_path: Path):
    book = tmp_path / "book.csv"
    snap_path = tmp_path / "snap.json"
    engine = PaperTradingEngine(book, snapshot_path=snap_path, policy={})
    prop = ProposedTrade(
        symbol="Z",
        side="long",
        asset_class="stock",
        batch="RL-1",
        entry=5.0,
        stop=4.9,
        tp1=5.1,
        qty=50,
        risk_usd=5,
        opened_utc="2026-12-11T12:00Z",
        bid=4.99,
        ask=5.01,
    )
    engine.open_position(prop, skip_gate=True)
    snap = engine.export_dashboard()
    assert snap["mode"] == "paper_only"
    assert "summary" in snap and "risk_gate" in snap