"""Build state/dashboard_snapshot.json for external dashboards."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jarvis.gate_client import circuit_breakers
from jarvis.metrics import compute_metrics
from jarvis.models import DeskConfig, TradeRecord

SCHEMA_VERSION = "1.0.0"


def build_snapshot(
    trades: list[TradeRecord],
    config: DeskConfig,
    *,
    policy: dict | None = None,
    strategy_research: dict[str, Any] | None = None,
    recent_activity: list[str] | None = None,
) -> dict[str, Any]:
    metrics = compute_metrics(trades, config)
    closed = [t for t in trades if t.status == "closed"]
    open_trades = [t for t in trades if t.status == "open"]
    peak = config.equity
    for t in sorted(closed, key=lambda x: (x.seq or 0,)):
        peak = max(peak, config.equity + t.cum_pnl_usd)
    pol = dict(policy or {})
    pol.setdefault("portfolio", {
        "current_equity": metrics.equity,
        "peak_equity": peak,
        "day_pnl_usd": metrics.total_pnl,
    })
    breakers = circuit_breakers(pol)
    equity_curve = [{"seq": t.seq, "closed_utc": t.closed_utc, "equity": round(config.equity + t.cum_pnl_usd, 2)}
                    for t in sorted(closed, key=lambda x: (x.seq or 0,))]
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "mode": "paper_only",
        "summary": metrics.to_dict(),
        "equity_curve": equity_curve,
        "open_positions": [t.__dict__ for t in open_trades],
        "closed_trades": [t.__dict__ for t in closed],
        "strategy_research": strategy_research or {
            "validated_edges": 0,
            "min_trades_for_validation": 30,
            "note": "No strategy has met OOS validation + Red Team + Risk approval for live trading.",
        },
        "risk_gate": {
            "status": "HALT" if breakers else "ARMED",
            "circuit_breakers": breakers,
            "policy_highlights": {
                "daily_loss_pct": pol.get("daily_loss_pct"),
                "max_drawdown_pct": pol.get("max_drawdown_pct"),
                "require_bid_ask": pol.get("require_bid_ask", True),
            },
        },
        "recent_bot_activity": recent_activity or [],
    }


def write_snapshot(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")