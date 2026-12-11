"""Data models for the paper desk."""
from __future__ import annotations

import dataclasses
from typing import Any, Literal, Optional

AssetClass = Literal["stock", "crypto"]
Side = Literal["long", "short"]
TradeStatus = Literal["open", "closed"]


@dataclasses.dataclass
class DeskConfig:
    """Paper account and cost assumptions."""

    equity: float = 10_000.0
    default_risk_usd: float = 25.0
    entry_slippage_bps: float = 5.0
    exit_slippage_bps: float = 5.0
    fee_bps_per_side: float = 0.0
    max_drawdown_pct: float = 5.0
    drawdown_halt_pct: float = 3.5


@dataclasses.dataclass
class OpenPosition:
    id: str
    batch: str
    asset_class: AssetClass
    symbol: str
    side: Side
    opened_utc: str
    entry: float
    qty: float
    risk_usd: float
    stop: float
    tp1: float
    tp2: Optional[float] = None
    mark: Optional[float] = None
    reason: str = ""
    strategy: str = ""

    @property
    def notional(self) -> float:
        return self.entry * self.qty


@dataclasses.dataclass
class TradeRecord:
    """One row compatible with claude/paper-trade-book.csv."""

    id: str
    batch: str
    asset_class: AssetClass
    symbol: str
    side: Side
    status: TradeStatus
    opened_utc: str
    closed_utc: str
    entry: float
    mark_or_exit: float
    qty: float
    pnl_usd: float
    r: float
    reason: str
    pnl_pct: float
    cum_pnl_usd: float
    seq: float

    def to_csv_row(self) -> dict[str, str]:
        def fmt_num(v: float | None, places: int = 4) -> str:
            if v is None or v == "":
                return ""
            return f"{float(v):.{places}f}".rstrip("0").rstrip(".") if places else str(v)

        return {
            "id": self.id,
            "batch": self.batch,
            "asset_class": self.asset_class,
            "symbol": self.symbol,
            "side": self.side,
            "status": self.status,
            "opened_utc": self.opened_utc,
            "closed_utc": self.closed_utc,
            "entry": str(self.entry),
            "mark_or_exit": str(self.mark_or_exit),
            "qty": str(self.qty),
            "pnl_usd": str(self.pnl_usd),
            "r": str(self.r),
            "reason": self.reason,
            "pnl_pct": str(self.pnl_pct),
            "cum_pnl_usd": "" if self.status == "open" else str(self.cum_pnl_usd),
            "seq": "" if self.status == "open" else str(self.seq),
        }

    @classmethod
    def from_csv_row(cls, row: dict[str, str]) -> TradeRecord:
        def f(key: str, default: float = 0.0) -> float:
            v = row.get(key, "")
            if v == "":
                return default
            return float(v)

        return cls(
            id=row["id"],
            batch=row["batch"],
            asset_class=row["asset_class"],  # type: ignore[arg-type]
            symbol=row["symbol"],
            side=row["side"],  # type: ignore[arg-type]
            status=row["status"],  # type: ignore[arg-type]
            opened_utc=row["opened_utc"],
            closed_utc=row.get("closed_utc", ""),
            entry=f("entry"),
            mark_or_exit=f("mark_or_exit", f("entry")),
            qty=f("qty"),
            pnl_usd=f("pnl_usd"),
            r=f("r"),
            reason=row.get("reason", ""),
            pnl_pct=f("pnl_pct"),
            cum_pnl_usd=f("cum_pnl_usd"),
            seq=f("seq"),
        )


@dataclasses.dataclass
class ProposedTrade:
    """Input to open a new paper position (after gate)."""

    symbol: str
    side: Side
    asset_class: AssetClass
    batch: str
    entry: float
    stop: float
    tp1: float
    qty: float
    risk_usd: float
    opened_utc: str
    tp2: Optional[float] = None
    name: str = ""
    bid: Optional[float] = None
    ask: Optional[float] = None
    shortable: Optional[bool] = None
    time_et: str = ""
    strategy: str = ""
    reason: str = ""
    correlation_group: str = ""
    sector: str = ""


@dataclasses.dataclass
class GateResult:
    verdict: Literal["PASS", "BLOCK"]
    reasons: list[str]
    warnings: list[str]
    news_level: Optional[str] = None


@dataclasses.dataclass
class PortfolioMetrics:
    realized_pnl: float
    unrealized_pnl: float
    total_pnl: float
    equity: float
    win_rate: float
    profit_factor: float
    max_drawdown_pct: float
    sharpe: float
    closed_count: int
    open_count: int
    avg_r: float

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)