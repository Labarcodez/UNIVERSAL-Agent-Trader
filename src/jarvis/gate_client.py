"""Thin wrapper around claude/jarvis_gate.py (stdlib, repo-relative import)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from jarvis.models import GateResult, ProposedTrade

_GATE_PATH = Path(__file__).resolve().parents[2] / "claude" / "jarvis_gate.py"
_spec = importlib.util.spec_from_file_location("jarvis_gate", _GATE_PATH)
assert _spec and _spec.loader
_gate = importlib.util.module_from_spec(_spec)
sys.modules["jarvis_gate"] = _gate
_spec.loader.exec_module(_gate)


def ticket_from_proposed(p: ProposedTrade) -> dict:
    return {
        "id": p.symbol,
        "symbol": p.symbol,
        "name": p.name or p.symbol,
        "side": p.side,
        "entry": p.entry,
        "stop": p.stop,
        "tp1": p.tp1,
        "tp2": p.tp2,
        "qty": p.qty,
        "risk_usd": p.risk_usd,
        "bid": p.bid,
        "ask": p.ask,
        "shortable": p.shortable,
        "time_et": p.time_et,
        "asset_class": p.asset_class,
        "sector": p.sector,
        "correlation_group": p.correlation_group,
    }


def check_proposed(
    trade: ProposedTrade,
    policy: dict | None,
    open_trades: list[dict],
) -> GateResult:
    ticket = ticket_from_proposed(trade)
    verdict, reasons, warnings = _gate.check_ticket(ticket, policy, open_trades, set())
    return GateResult(verdict=verdict, reasons=reasons, warnings=warnings)  # type: ignore[arg-type]


def run_risk_batch(tickets: list[dict], policy: dict | None, open_trades: list[dict]) -> list[dict]:
    return _gate.run_risk(tickets, policy, open_trades)


def circuit_breakers(policy: dict | None) -> list[str]:
    return _gate.circuit_breaker_reasons(policy)