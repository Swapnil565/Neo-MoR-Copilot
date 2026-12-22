"""
Layer 6 adapter: re-exports the single-source-of-truth pure Python 3.11 options engine
from python/options_engine.py so FastAPI uses identical deterministic math.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT_PYTHON = Path(__file__).resolve().parents[3] / "python"
if str(_ROOT_PYTHON) not in sys.path:
    sys.path.insert(0, str(_ROOT_PYTHON))

from options_engine import (  # noqa: E402, F401
    bs_price_and_greeks,
    calculate_breakeven_points,
    calculate_historical_volatility,
    calculate_max_loss,
    calculate_max_profit,
    calculate_option_payoff,
    evaluate_strategy,
    solve_implied_volatility,
    stress_test,
    suggest_strategies,
    validate_intent,
    validate_strategy,
)

__all__ = [
    "bs_price_and_greeks",
    "calculate_breakeven_points",
    "calculate_historical_volatility",
    "calculate_max_loss",
    "calculate_max_profit",
    "calculate_option_payoff",
    "evaluate_strategy",
    "solve_implied_volatility",
    "stress_test",
    "suggest_strategies",
    "validate_intent",
    "validate_strategy",
]
