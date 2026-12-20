# Learning report (advisory, paper only)

Generated 2026-12-20T15:52:40Z. Verdicts need >= 30 closed journaled trades; below that the report says so instead of guessing.

## Risks and awards

| Bot | Points | Bankroll | Trades | Expectancy R | Verdict |
|---|---:|---:|---:|---:|---|
| A.P.O.L.L.O | 2.50 | $2056.36 | 1 | 2.255 | insufficient data (1 of 30 trades): no edge claim either way |

Points formula: {"points_per_R": 1.0, "calibration_weight": 2.0, "reflection_bonus": 0.25, "unreflected_penalty": 0.5, "drawdown_penalty_per_10pct": 1.0, "leverage_penalty": 0.5}

## Desk

- Closed journaled trades: 1
- Scorecard: insufficient data (1 of 30 trades): no edge claim either way
- Calibration: too few trades (1) to judge calibration
- Model: insufficient data (1 of 30 closed journaled trades; no model is fitted)

## A.P.O.L.L.O

- Scorecard: {"trades": 1, "win_rate": 1.0, "expectancy_r": 2.255, "expectancy_r_ci90": null, "profit_factor": null, "total_pnl_usd": 56.36, "max_drawdown_usd": 0.0, "max_drawdown_pct_of_sleeve": 0.0, "avg_risk_usd": 25.0, "avg_notional_pct_of_sleeve": 37.6, "verdict": "insufficient data (1 of 30 trades): no edge claim either way"}
- Calibration: too few trades (1) to judge calibration
- Rewards: {"points": 2.5, "breakdown": {"results": 2.25, "calibration": 0.0, "reflections": 0.25, "unreflected": -0.0, "drawdown": -0.0, "leverage": -0.0}, "bankroll_usd": 2056.36, "bankroll_change_pct": 2.82, "status": "ok"}
- Sizing advice (not a limit): No measured edge yet, so there is nothing to scale. You may risk what you like; a size that makes each trade readable (about 0.1 to 0.5 percent of the $2000 sleeve, $2 to $10) keeps fees from dominating and one loss from ending the experiment.
- Model: insufficient data. 1 of 30 closed journaled trades; no model is fitted
- Lesson from AP-001 (+2.25R, thesis right, mixed): A relative-strength leader pressing its 24h high can reach TP1 quickly on a weekend. One winner is not an edge; keep journaling and do not size up from a single +2.3R result. Stale marks delay exit scoring.
