"""Tests for claude/jarvis_gate.py (imported as module)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

GATE_PATH = Path(__file__).resolve().parents[1] / "claude" / "jarvis_gate.py"
spec = importlib.util.spec_from_file_location("jarvis_gate", GATE_PATH)
assert spec and spec.loader
gate = importlib.util.module_from_spec(spec)
sys.modules["jarvis_gate_test"] = gate
spec.loader.exec_module(gate)


def _good_ticket(**overrides):
    base = {
        "id": "T1",
        "symbol": "ABCD",
        "name": "ABC Corp",
        "side": "long",
        "entry": 20.0,
        "stop": 19.7,
        "tp1": 20.3,
        "qty": 83.0,
        "bid": 19.99,
        "ask": 20.01,
        "time_et": "11:00",
        "asset_class": "stock",
    }
    base.update(overrides)
    return base


def test_crypto_symbol_validates():
    assert gate.symbol_kind("BTC-USD") == "crypto"
    t = _good_ticket(symbol="SOL-USD", asset_class="crypto", entry=50, stop=48.5, tp1=51.5, qty=10)
    v, why, _ = gate.check_ticket(t, {}, [], set())
    assert v == "PASS", why


def test_require_bid_ask_blocks():
    t = _good_ticket(bid=None, ask=None)
    v, why, _ = gate.check_ticket(t, {"require_bid_ask": True}, [], set())
    assert v == "BLOCK"
    assert any("quote" in r for r in why)


def test_circuit_breaker_daily_loss():
    pol = {"equity": 10000, "daily_loss_pct": 1.0, "portfolio": {"day_pnl_usd": -120}}
    assert gate.circuit_breaker_reasons(pol)


def test_correlated_group_cap():
    pol = {"equity": 10000, "max_correlated_group_risk_pct": 0.35, "require_bid_ask": False}
    open_trades = [{"symbol": "A", "risk_usd": 30, "correlation_group": "g1"}]
    t = _good_ticket(risk_usd=10, correlation_group="g1")
    v, why, _ = gate.check_ticket(t, pol, open_trades, set())
    assert v == "BLOCK"
    assert any("correlated" in r for r in why)


def test_selftest_runs():
    gate.selftest()