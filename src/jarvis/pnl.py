"""P&L, marks, and bar-exit helpers (shared by engine and claude resolvers)."""
from __future__ import annotations

import math
from typing import Literal, Optional

Side = Literal["long", "short"]


def apply_slippage(price: float, side: Side, is_entry: bool, slippage_bps: float) -> float:
    slip = slippage_bps / 10_000.0
    if side == "long":
        return price * (1 + slip) if is_entry else price * (1 - slip)
    return price * (1 - slip) if is_entry else price * (1 + slip)


def fee_usd(notional: float, fee_bps: float) -> float:
    return notional * fee_bps / 10_000.0


def realized_pnl(
    side: Side,
    entry: float,
    exit_price: float,
    qty: float,
    *,
    entry_slippage_bps: float = 5.0,
    exit_slippage_bps: float = 5.0,
    fee_bps: float = 0.0,
) -> float:
    """Net realized P&L in USD after slippage and per-side fees."""
    eff_entry = apply_slippage(entry, side, True, entry_slippage_bps)
    eff_exit = apply_slippage(exit_price, side, False, exit_slippage_bps)
    gross = (eff_exit - eff_entry) * qty if side == "long" else (eff_entry - eff_exit) * qty
    fees = fee_usd(eff_entry * qty, fee_bps) + fee_usd(eff_exit * qty, fee_bps)
    return gross - fees


def unrealized_pnl(
    side: Side,
    entry: float,
    mark: float,
    qty: float,
    *,
    entry_slippage_bps: float = 5.0,
    exit_slippage_bps: float = 5.0,
    fee_bps: float = 0.0,
) -> float:
    """Mark-to-market including entry slip and modeled exit slip + fees."""
    eff_entry = apply_slippage(entry, side, True, entry_slippage_bps)
    eff_mark = apply_slippage(mark, side, False, exit_slippage_bps)
    gross = (eff_mark - eff_entry) * qty if side == "long" else (eff_entry - eff_mark) * qty
    fees = fee_usd(eff_entry * qty, fee_bps) + fee_usd(eff_mark * qty, fee_bps)
    return gross - fees


def r_multiple(pnl_usd: float, risk_usd: float) -> float:
    if risk_usd <= 0:
        return 0.0
    return pnl_usd / risk_usd


def bar_open_after_entry(bar_start_ts: float, entry_utc) -> bool:
    """True when the candle bucket starts strictly after entry (no entry-bar lookahead)."""
    import datetime as dt

    if entry_utc.tzinfo is None:
        entry_utc = entry_utc.replace(tzinfo=dt.timezone.utc)
    bt = dt.datetime.fromtimestamp(bar_start_ts, dt.timezone.utc)
    return bt > entry_utc


def sharpe_from_returns(returns: list[float], periods_per_year: float = 252.0) -> float:
    if len(returns) < 2:
        return 0.0
    mean = sum(returns) / len(returns)
    var = sum((x - mean) ** 2 for x in returns) / (len(returns) - 1)
    std = math.sqrt(var) if var > 0 else 0.0
    if std == 0:
        return 0.0
    return mean / std * math.sqrt(periods_per_year)


def max_drawdown_pct(equity_curve: list[float]) -> float:
    if not equity_curve:
        return 0.0
    peak = equity_curve[0]
    max_dd = 0.0
    for eq in equity_curve:
        peak = max(peak, eq)
        if peak > 0:
            max_dd = max(max_dd, (peak - eq) / peak * 100.0)
    return max_dd