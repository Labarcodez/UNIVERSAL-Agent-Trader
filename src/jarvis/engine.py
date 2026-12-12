"""Paper trading engine: open, mark, close with gate integration."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from jarvis.book import load_book, recompute_cum_seq, save_book
from jarvis.dashboard import build_snapshot, write_snapshot
from jarvis.gate_client import check_proposed, run_risk_batch
from jarvis.metrics import compute_metrics
from jarvis.models import DeskConfig, ProposedTrade, TradeRecord
from jarvis.pnl import realized_pnl, r_multiple


class PaperTradingEngine:
    def __init__(
        self,
        book_path: Path,
        config: Optional[DeskConfig] = None,
        policy: Optional[dict] = None,
        snapshot_path: Optional[Path] = None,
    ) -> None:
        self.book_path = book_path
        self.config = config or DeskConfig()
        from jarvis.gate_client import _gate

        base = dict(_gate.DEFAULT_POLICY)
        base["desk_gates"] = False  # legacy pre-reset engine: plain risk_policy.md checks (desk net-R:R/cost-drag gates are opt-in)
        base.update(policy or {})
        self.policy = base
        self.snapshot_path = snapshot_path or Path("state/dashboard_snapshot.json")
        self.trades = load_book(book_path) if book_path.exists() else []
        self.activity: list[str] = []

    def _open_trades_gate_view(self) -> list[dict]:
        out = []
        for t in self.trades:
            if t.status != "open":
                continue
            if t.batch == "RC-1":
                risk = 0.03 * t.entry * t.qty
            elif t.batch == "RL-X":
                risk = min(10.0, abs(t.entry * 0.02 * t.qty))
            else:
                risk = min(25.0, abs(t.entry * 0.015 * t.qty))
            out.append({
                "symbol": t.symbol,
                "risk_usd": risk,
                "asset_class": t.asset_class,
                "sector": "",
                "correlation_group": "rc1_crypto" if t.batch == "RC-1" else "",
            })
        return out

    def propose_open(self, proposal: ProposedTrade, *, skip_gate: bool = False) -> GateResult:
        from jarvis.models import GateResult

        if skip_gate:
            return GateResult(verdict="PASS", reasons=[], warnings=["gate skipped"])
        return check_proposed(proposal, self._policy_with_portfolio(), self._open_trades_gate_view())

    def _policy_with_portfolio(self) -> dict:
        metrics = compute_metrics(self.trades, self.config)
        closed = [t for t in self.trades if t.status == "closed"]
        peak = self.config.equity
        for t in sorted(closed, key=lambda x: (x.seq or 0,)):
            peak = max(peak, self.config.equity + t.cum_pnl_usd)
        pol = dict(self.policy)
        pol["portfolio"] = {
            "current_equity": metrics.equity,
            "peak_equity": peak,
            "day_pnl_usd": metrics.total_pnl,
        }
        return pol

    def open_position(self, proposal: ProposedTrade, *, skip_gate: bool = False) -> TradeRecord:
        gate = self.propose_open(proposal, skip_gate=skip_gate)
        if gate.verdict != "PASS":
            raise ValueError("Gate BLOCK: " + "; ".join(gate.reasons))
        trade_id = proposal.symbol if proposal.symbol.startswith("PT") else f"PT-{uuid.uuid4().hex[:8].upper()}"
        rec = TradeRecord(
            id=trade_id,
            batch=proposal.batch,
            asset_class=proposal.asset_class,
            symbol=proposal.symbol,
            side=proposal.side,
            status="open",
            opened_utc=proposal.opened_utc,
            closed_utc="",
            entry=proposal.entry,
            mark_or_exit=proposal.entry,
            qty=proposal.qty,
            pnl_usd=0.0,
            r=0.0,
            reason=proposal.reason,
            pnl_pct=0.0,
            cum_pnl_usd=0.0,
            seq=0.0,
        )
        self.trades.append(rec)
        self.activity.append(f"OPEN {rec.id} {rec.symbol} {rec.side}")
        self._persist()
        return rec

    def mark_position(self, trade_id: str, mark: float) -> TradeRecord:
        from jarvis.pnl import unrealized_pnl

        for i, t in enumerate(self.trades):
            if t.id != trade_id:
                continue
            if t.status != "open":
                raise ValueError(f"{trade_id} is not open")
            pnl = unrealized_pnl(
                t.side,
                t.entry,
                mark,
                t.qty,
                entry_slippage_bps=self.config.entry_slippage_bps,
                exit_slippage_bps=self.config.exit_slippage_bps,
                fee_bps=self.config.fee_bps_per_side,
            )
            risk = proposal_risk_usd(t)
            updated = TradeRecord(
                **{
                    **t.__dict__,
                    "mark_or_exit": mark,
                    "pnl_usd": round(pnl, 2),
                    "pnl_pct": round(pnl / (t.entry * t.qty) * 100, 2) if t.entry * t.qty else 0,
                    "r": round(r_multiple(pnl, risk), 3),
                }
            )
            self.trades[i] = updated
            self._persist()
            return updated
        raise KeyError(trade_id)

    def close_position(self, trade_id: str, exit_price: float, reason: str, closed_utc: Optional[str] = None) -> TradeRecord:
        when = closed_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
        for i, t in enumerate(self.trades):
            if t.id != trade_id:
                continue
            if t.status != "open":
                raise ValueError(f"{trade_id} is not open")
            risk = proposal_risk_usd(t)
            pnl = realized_pnl(
                t.side,
                t.entry,
                exit_price,
                t.qty,
                entry_slippage_bps=self.config.entry_slippage_bps,
                exit_slippage_bps=self.config.exit_slippage_bps,
                fee_bps=self.config.fee_bps_per_side,
            )
            updated = TradeRecord(
                **{
                    **t.__dict__,
                    "status": "closed",
                    "closed_utc": when,
                    "mark_or_exit": exit_price,
                    "pnl_usd": round(pnl, 2),
                    "pnl_pct": round(pnl / (t.entry * t.qty) * 100, 2) if t.entry * t.qty else 0,
                    "r": round(r_multiple(pnl, risk), 3),
                    "reason": reason,
                }
            )
            self.trades[i] = updated
            self.trades = recompute_cum_seq(self.trades)
            self.activity.append(f"CLOSE {trade_id} {reason} pnl={updated.pnl_usd}")
            self._persist()
            return updated
        raise KeyError(trade_id)

    def export_dashboard(self) -> dict:
        snap = build_snapshot(self.trades, self.config, policy=self._policy_with_portfolio(), recent_activity=self.activity[-20:])
        write_snapshot(self.snapshot_path, snap)
        return snap

    def _persist(self) -> None:
        save_book(self.book_path, self.trades)
        self.export_dashboard()


def proposal_risk_usd(t: TradeRecord) -> float:
    if t.batch == "RC-1":
        return 0.03 * t.entry * t.qty
    stop_dist = t.entry * 0.015
    return stop_dist * t.qty