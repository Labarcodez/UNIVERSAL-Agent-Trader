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
        "tp1": 20.6,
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
    t = _good_ticket(symbol="SOL-USD", asset_class="crypto", entry=50, stop=48.5, tp1=53.0, qty=10)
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


def test_crypto_short_hard_veto():
    t = _good_ticket(symbol="SOL-USD", asset_class="crypto", side="short", entry=50, stop=51.5, tp1=47.0, qty=10)
    v, why, _ = gate.check_ticket(t, {}, [], set())
    assert v == "BLOCK" and any("crypto short" in r for r in why)


def test_net_rr_below_desk_minimum_blocks():
    t = _good_ticket(tp1=20.35, qty=80)  # ~1.17R gross -> below 1.5 net
    v, why, _ = gate.check_ticket(t, {}, [], set())
    assert v == "BLOCK" and any("net post-cost" in r for r in why)
    v2, _, _ = gate.check_ticket(t, {"desk_gates": False}, [], set())
    assert v2 == "PASS"  # plain risk_policy.md v0.3 minimum is 0.90


def test_cost_drag_over_20pct_blocks():
    t = _good_ticket(bid=19.70, ask=20.30)  # 300 bps spread vs 1.5% stop
    v, why, _ = gate.check_ticket(t, {"max_spread_pct": 5.0}, [], set())
    assert v == "BLOCK" and any("cost drag" in r for r in why)


def test_non_finite_inputs_block():
    for bad in (float("nan"), float("inf")):
        t = _good_ticket(qty=bad)
        v, why, _ = gate.check_ticket(t, {}, [], set())
        assert v == "BLOCK" and any("format" in r for r in why)
