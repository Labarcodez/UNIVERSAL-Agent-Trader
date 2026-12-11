"""Portfolio metrics from trade book."""
from __future__ import annotations

from jarvis.models import DeskConfig, PortfolioMetrics, TradeRecord
from jarvis.pnl import max_drawdown_pct, sharpe_from_returns


def compute_metrics(trades: list[TradeRecord], config: DeskConfig) -> PortfolioMetrics:
    closed = [t for t in trades if t.status == "closed"]
    open_trades = [t for t in trades if t.status == "open"]
    realized = sum(t.pnl_usd for t in closed)
    unrealized = sum(t.pnl_usd for t in open_trades)
    wins = [t for t in closed if t.pnl_usd > 0]
    losses = [t for t in closed if t.pnl_usd < 0]
    win_rate = len(wins) / len(closed) if closed else 0.0
    gross_win = sum(t.pnl_usd for t in wins)
    gross_loss = abs(sum(t.pnl_usd for t in losses))
    profit_factor = gross_win / gross_loss if gross_loss > 0 else (float("inf") if gross_win > 0 else 0.0)
    if profit_factor == float("inf"):
        profit_factor = 0.0
    equity = config.equity + realized + unrealized
    curve = [config.equity]
    for t in sorted(closed, key=lambda x: (x.seq or 0, x.closed_utc)):
        curve.append(curve[-1] + t.pnl_usd)
    returns = []
    for i in range(1, len(curve)):
        if curve[i - 1] != 0:
            returns.append((curve[i] - curve[i - 1]) / curve[i - 1])
    avg_r = sum(t.r for t in closed) / len(closed) if closed else 0.0
    return PortfolioMetrics(
        realized_pnl=round(realized, 2),
        unrealized_pnl=round(unrealized, 2),
        total_pnl=round(realized + unrealized, 2),
        equity=round(equity, 2),
        win_rate=round(win_rate, 4),
        profit_factor=round(profit_factor, 4),
        max_drawdown_pct=round(max_drawdown_pct(curve), 4),
        sharpe=round(sharpe_from_returns(returns), 4),
        closed_count=len(closed),
        open_count=len(open_trades),
        avg_r=round(avg_r, 4),
    )