#!/usr/bin/env python3
"""
Deterministic quantitative options pricing & strategy analysis engine for MoR Copilot.
Pure Python 3.11 standard library (no third-party numerical dependencies required).

Supports JSON-in / JSON-out actions via stdin/stdout:
  - price_option
  - implied_volatility
  - evaluate_strategy
  - suggest_strategies
  - stress_test
"""

from __future__ import annotations

import json
import math
import sys
from typing import Any, Dict, List, Optional, Tuple

SQRT_2 = math.sqrt(2.0)
SQRT_2PI = math.sqrt(2.0 * math.pi)
MAX_LEGS = 8
MAX_LOTS = 500


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / SQRT_2))


def norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / SQRT_2PI


def clamp(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))


def round_to_step(value: float, step: float) -> float:
    if step <= 0:
        return round(value, 2)
    return round(round(value / step) * step, 2)


def default_strike_step(symbol: str, spot: float) -> float:
    sym = symbol.upper().strip()
    if sym == "BANKNIFTY":
        return 100.0
    if sym in ("NIFTY", "FINNIFTY", "MIDCPNIFTY"):
        return 50.0
    if spot >= 2500:
        return 50.0
    if spot >= 1000:
        return 20.0
    if spot >= 500:
        return 10.0
    return 5.0


def bs_price_and_greeks(
    spot: float,
    strike: float,
    t_years: float,
    rate: float,
    sigma: float,
    option_type: str,
    dividend_yield: float = 0.0,
) -> Dict[str, float]:
    """Black-Scholes-Merton European option valuation and analytical Greeks."""
    if spot <= 0 or strike <= 0:
        raise ValueError("Spot and strike must be strictly positive.")
    opt = option_type.upper().strip()
    if opt not in ("CE", "PE", "CALL", "PUT"):
        raise ValueError(f"Unsupported option_type: {option_type}")
    is_call = opt in ("CE", "CALL")

    intrinsic = max(spot - strike, 0.0) if is_call else max(strike - spot, 0.0)

    if t_years <= 1e-8 or sigma <= 1e-8:
        delta = (1.0 if spot > strike else 0.0) if is_call else (-1.0 if spot < strike else 0.0)
        return {
            "price": round(intrinsic, 4),
            "intrinsic": round(intrinsic, 4),
            "extrinsic": 0.0,
            "delta": round(delta, 6),
            "gamma": 0.0,
            "theta_daily": 0.0,
            "vega_per_1pct": 0.0,
            "rho_per_1pct": 0.0,
            "d1": 0.0,
            "d2": 0.0,
        }

    sqrt_t = math.sqrt(t_years)
    df_q = math.exp(-dividend_yield * t_years)
    df_r = math.exp(-rate * t_years)

    d1 = (math.log(spot / strike) + (rate - dividend_yield + 0.5 * sigma * sigma) * t_years) / (sigma * sqrt_t)
    d2 = d1 - sigma * sqrt_t

    nd1 = norm_cdf(d1)
    nd2 = norm_cdf(d2)
    n_neg_d1 = norm_cdf(-d1)
    n_neg_d2 = norm_cdf(-d2)
    pdf_d1 = norm_pdf(d1)

    if is_call:
        price = spot * df_q * nd1 - strike * df_r * nd2
        delta = df_q * nd1
        theta_annual = (
            -(spot * df_q * pdf_d1 * sigma) / (2.0 * sqrt_t)
            - rate * strike * df_r * nd2
            + dividend_yield * spot * df_q * nd1
        )
        rho_annual = strike * t_years * df_r * nd2
    else:
        price = strike * df_r * n_neg_d2 - spot * df_q * n_neg_d1
        delta = df_q * (nd1 - 1.0)
        theta_annual = (
            -(spot * df_q * pdf_d1 * sigma) / (2.0 * sqrt_t)
            + rate * strike * df_r * n_neg_d2
            - dividend_yield * spot * df_q * n_neg_d1
        )
        rho_annual = -strike * t_years * df_r * n_neg_d2

    gamma = (df_q * pdf_d1) / (spot * sigma * sqrt_t)
    vega_per_1pct = (spot * df_q * pdf_d1 * sqrt_t) / 100.0
    theta_daily = theta_annual / 365.0
    rho_per_1pct = rho_annual / 100.0

    price = max(price, intrinsic)
    return {
        "price": round(price, 4),
        "intrinsic": round(intrinsic, 4),
        "extrinsic": round(max(price - intrinsic, 0.0), 4),
        "delta": round(delta, 6),
        "gamma": round(gamma, 6),
        "theta_daily": round(theta_daily, 4),
        "vega_per_1pct": round(vega_per_1pct, 4),
        "rho_per_1pct": round(rho_per_1pct, 4),
        "d1": round(d1, 6),
        "d2": round(d2, 6),
    }


def solve_implied_volatility(
    market_price: float,
    spot: float,
    strike: float,
    t_years: float,
    rate: float,
    option_type: str,
    dividend_yield: float = 0.0,
) -> Dict[str, Any]:
    """Solve Black-Scholes IV using Newton-Raphson with bisection fallback."""
    if market_price <= 0:
        raise ValueError("Market price must be positive.")
    if t_years <= 0:
        raise ValueError("Time to expiry must be positive.")

    low, high = 0.005, 5.0
    sigma = 0.20

    for i in range(60):
        res = bs_price_and_greeks(spot, strike, t_years, rate, sigma, option_type, dividend_yield)
        diff = res["price"] - market_price
        if abs(diff) < 1e-4:
            return {
                "implied_volatility": round(sigma, 6),
                "implied_volatility_pct": round(sigma * 100.0, 2),
                "iterations": i + 1,
                "converged": True,
                "method": "newton_raphson",
            }
        vega = res["vega_per_1pct"] * 100.0
        if vega > 1e-6:
            candidate = sigma - diff / vega
            if low < candidate < high:
                sigma = candidate
                continue
        break

    # Bisection fallback for deep ITM/OTM options
    a, b = low, high
    for i in range(80):
        mid = 0.5 * (a + b)
        res = bs_price_and_greeks(spot, strike, t_years, rate, mid, option_type, dividend_yield)
        diff = res["price"] - market_price
        if abs(diff) < 1e-4 or (b - a) < 1e-6:
            return {
                "implied_volatility": round(mid, 6),
                "implied_volatility_pct": round(mid * 100.0, 2),
                "iterations": i + 1,
                "converged": abs(diff) < 1e-2,
                "method": "bisection",
            }
        if diff > 0:
            b = mid
        else:
            a = mid

    return {
        "implied_volatility": round(0.5 * (a + b), 6),
        "implied_volatility_pct": round(0.5 * (a + b) * 100.0, 2),
        "iterations": 80,
        "converged": False,
        "method": "bisection_limit",
    }


def leg_expiry_payoff_per_unit(leg: Dict[str, Any], s: float) -> float:
    sign = 1.0 if leg["action"] == "BUY" else -1.0
    strike = leg["strike"]
    premium = leg["premium"]
    if leg["option_type"] == "CE":
        intrinsic = max(s - strike, 0.0)
    else:
        intrinsic = max(strike - s, 0.0)
    return sign * (intrinsic - premium) * leg["lots"]


def normalize_legs(
    raw_legs: List[Dict[str, Any]],
    spot: float,
    t_years: float,
    rate: float,
    default_iv: float,
    dividend_yield: float,
    lot_size: int,
) -> List[Dict[str, Any]]:
    if not isinstance(raw_legs, list) or len(raw_legs) == 0:
        raise ValueError("Strategy must contain at least 1 option leg.")
    if len(raw_legs) > MAX_LEGS:
        raise ValueError(f"Strategy exceeds maximum allowed legs ({MAX_LEGS}).")

    normalized: List[Dict[str, Any]] = []
    for idx, leg in enumerate(raw_legs):
        action = str(leg.get("action", "")).upper().strip()
        if action not in ("BUY", "SELL"):
            raise ValueError(f"Leg {idx + 1}: action must be BUY or SELL.")
        opt_raw = str(leg.get("option_type", "")).upper().strip()
        if opt_raw in ("CE", "CALL"):
            opt = "CE"
        elif opt_raw in ("PE", "PUT"):
            opt = "PE"
        else:
            raise ValueError(f"Leg {idx + 1}: option_type must be CE or PE.")
        strike = float(leg["strike"])
        if strike <= 0:
            raise ValueError(f"Leg {idx + 1}: strike must be positive.")
        lots = int(leg.get("lots", 1))
        if lots < 1 or lots > MAX_LOTS:
            raise ValueError(f"Leg {idx + 1}: lots must be between 1 and {MAX_LOTS}.")
        iv = float(leg.get("iv", default_iv))
        iv = clamp(iv, 0.01, 3.0)

        greeks = bs_price_and_greeks(spot, strike, t_years, rate, iv, opt, dividend_yield)
        supplied_prem = leg.get("premium")
        if supplied_prem is not None and float(supplied_prem) >= 0:
            premium = float(supplied_prem)
            pricing_source = "supplied_override"
        else:
            premium = greeks["price"]
            pricing_source = "black_scholes_theoretical"

        sign = 1.0 if action == "BUY" else -1.0
        qty = lots * lot_size
        cashflow = -sign * premium * qty  # positive = net credit received

        normalized.append(
            {
                "id": leg.get("id", f"leg_{idx + 1}"),
                "action": action,
                "option_type": opt,
                "strike": round(strike, 2),
                "lots": lots,
                "quantity": qty,
                "iv": round(iv, 4),
                "iv_pct": round(iv * 100.0, 2),
                "premium": round(premium, 2),
                "model_price": round(greeks["price"], 2),
                "intrinsic": round(greeks["intrinsic"], 2),
                "extrinsic": round(greeks["extrinsic"], 2),
                "pricing_source": pricing_source,
                "cashflow_inr": round(cashflow, 2),
                "delta": round(sign * greeks["delta"] * lots, 4),
                "delta_total": round(sign * greeks["delta"] * qty, 4),
                "gamma": round(sign * greeks["gamma"] * lots, 6),
                "theta_daily_inr": round(sign * greeks["theta_daily"] * qty, 2),
                "vega_per_1pct_inr": round(sign * greeks["vega_per_1pct"] * qty, 2),
                "rho_per_1pct_inr": round(sign * greeks["rho_per_1pct"] * qty, 2),
            }
        )
    return normalized


def total_expiry_payoff(legs: List[Dict[str, Any]], spot_price: float, lot_size: int) -> float:
    return sum(leg_expiry_payoff_per_unit(leg, spot_price) for leg in legs) * lot_size


def total_theoretical_pnl(
    legs: List[Dict[str, Any]],
    spot_price: float,
    t_years_remaining: float,
    rate: float,
    iv_shift: float,
    dividend_yield: float,
    lot_size: int,
) -> float:
    pnl = 0.0
    for leg in legs:
        sign = 1.0 if leg["action"] == "BUY" else -1.0
        adj_iv = clamp(leg["iv"] + iv_shift, 0.01, 3.0)
        new_val = bs_price_and_greeks(
            max(spot_price, 1e-4),
            leg["strike"],
            max(t_years_remaining, 0.0),
            rate,
            adj_iv,
            leg["option_type"],
            dividend_yield,
        )["price"]
        pnl += sign * (new_val - leg["premium"]) * leg["lots"] * lot_size
    return pnl


def analyze_tail_risk(legs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Exact tail-slope inspection at S -> infinity and S -> 0."""
    upside_slope = 0
    downside_slope = 0
    for leg in legs:
        sign = 1 if leg["action"] == "BUY" else -1
        if leg["option_type"] == "CE":
            upside_slope += sign * leg["lots"]
        else:
            # As S -> 0, put intrinsic rises by +1 per unit decrease in S
            downside_slope += sign * leg["lots"]

    unlimited_upside_loss = upside_slope < 0
    unlimited_upside_gain = upside_slope > 0
    substantial_downside_loss = downside_slope < 0  # bounded only at S=0, effectively catastrophic/naked put

    return {
        "upside_slope": upside_slope,
        "downside_slope": downside_slope,
        "unlimited_upside_loss": unlimited_upside_loss,
        "unlimited_upside_gain": unlimited_upside_gain,
        "naked_put_downside": substantial_downside_loss,
        "is_defined_risk": not (unlimited_upside_loss or substantial_downside_loss),
    }


def find_breakevens(legs: List[Dict[str, Any]], lot_size: int, spot: float) -> List[float]:
    strikes = sorted({leg["strike"] for leg in legs})
    min_k = min(strikes)
    max_k = max(strikes)
    span = max(max_k - min_k, spot * 0.25)
    grid_lo = max(1.0, min_k - span * 2.0)
    grid_hi = max_k + span * 2.0

    # Include exact strikes as breakpoints for piecewise-linear accuracy
    breakpoints = sorted({round(grid_lo, 4), round(grid_hi, 4), *[round(k, 4) for k in strikes]})
    breakevens: List[float] = []

    for i in range(len(breakpoints) - 1):
        s1, s2 = breakpoints[i], breakpoints[i + 1]
        p1 = total_expiry_payoff(legs, s1, lot_size)
        p2 = total_expiry_payoff(legs, s2, lot_size)

        if abs(p1) < 1e-4:
            if not breakevens or abs(breakevens[-1] - s1) > 0.5:
                breakevens.append(round(s1, 2))
        elif (p1 < 0 < p2) or (p1 > 0 > p2):
            frac = -p1 / (p2 - p1)
            be = s1 + frac * (s2 - s1)
            if not breakevens or abs(breakevens[-1] - be) > 0.5:
                breakevens.append(round(be, 2))

    last_s = breakpoints[-1]
    if abs(total_expiry_payoff(legs, last_s, lot_size)) < 1e-4:
        if not breakevens or abs(breakevens[-1] - last_s) > 0.5:
            breakevens.append(round(last_s, 2))

    return sorted(breakevens)


def compute_probability_of_profit(
    legs: List[Dict[str, Any]],
    spot: float,
    t_years: float,
    rate: float,
    avg_iv: float,
    dividend_yield: float,
    lot_size: int,
) -> float:
    """Exact analytical PoP across piecewise-linear profitable terminal intervals under GBM."""
    if t_years <= 1e-8 or avg_iv <= 1e-8:
        return 100.0 if total_expiry_payoff(legs, spot, lot_size) > 0 else 0.0

    breakevens = find_breakevens(legs, lot_size, spot)
    test_points = [max(0.01, spot * 0.01), *breakevens, spot * 10.0]
    cuts = [0.0, *breakevens, float("inf")]

    mu = rate - dividend_yield - 0.5 * avg_iv * avg_iv
    denom = avg_iv * math.sqrt(t_years)

    def cdf_spot(s: float) -> float:
        if s <= 0:
            return 0.0
        if math.isinf(s):
            return 1.0
        z = (math.log(s / spot) - mu * t_years) / denom
        return norm_cdf(z)

    pop = 0.0
    for i in range(len(cuts) - 1):
        lo, hi = cuts[i], cuts[i + 1]
        if math.isinf(hi):
            probe = max(lo * 1.15, spot * 2.0)
        elif lo <= 0:
            probe = max(hi * 0.5, 0.01)
        else:
            probe = 0.5 * (lo + hi)
        if total_expiry_payoff(legs, probe, lot_size) > 0:
            pop += max(0.0, cdf_spot(hi) - cdf_spot(lo))

    return round(clamp(pop * 100.0, 0.0, 100.0), 2)


def estimate_margin_inr(
    legs: List[Dict[str, Any]],
    spot: float,
    lot_size: int,
    tail_info: Dict[str, Any],
    max_loss_finite: Optional[float],
    net_debit_total: float,
) -> Dict[str, Any]:
    """
    Transparent margin estimation proxy (NOT exchange SPAN).
    - Defined-risk debit strategies: net debit paid.
    - Defined-risk credit / spread strategies: max loss + small conservative buffer (5% of max loss, min 1500/lot).
    - Undefined-risk strategies: proxy ~16% of notional per short naked leg minus hedge credit.
    """
    short_legs = [leg for leg in legs if leg["action"] == "SELL"]
    if not short_legs:
        margin = max(0.0, net_debit_total)
        return {
            "estimated_margin_inr": round(margin, 2),
            "methodology": "Net debit paid (long-only defined risk)",
            "is_proxy": False,
        }

    if tail_info["is_defined_risk"] and max_loss_finite is not None:
        max_loss_abs = abs(max_loss_finite)
        # In Indian F&O, hedged spreads still incur minor exposure/execution margin buffers above exact max loss
        total_short_lots = sum(leg["lots"] for leg in short_legs)
        buffer_inr = max(max_loss_abs * 0.06, 1500.0 * min(total_short_lots, 2))
        margin = max(max_loss_abs + buffer_inr, net_debit_total if net_debit_total > 0 else 0.0)
        return {
            "estimated_margin_inr": round(margin, 2),
            "methodology": "Defined-risk spread proxy (max loss + ~6% execution/exposure buffer)",
            "is_proxy": True,
        }

    naked_lots = max(abs(tail_info["upside_slope"]), abs(tail_info["downside_slope"]), 1)
    notional_per_lot = spot * lot_size
    base_margin = notional_per_lot * 0.16 * naked_lots
    if max_loss_finite is not None and abs(max_loss_finite) > base_margin:
        base_margin = abs(max_loss_finite) * 0.35
    return {
        "estimated_margin_inr": round(base_margin, 2),
        "methodology": "Undefined-risk SPAN/Exposure proxy (~16% notional per naked side)",
        "is_proxy": True,
    }


def evaluate_strategy(payload: Dict[str, Any]) -> Dict[str, Any]:
    symbol = str(payload.get("symbol", "NIFTY")).upper().strip()
    spot = float(payload["spot"])
    lot_size = int(payload.get("lot_size", 75 if symbol == "NIFTY" else 30))
    dte = float(payload.get("dte", 7))
    rate = float(payload.get("risk_free_rate", 0.065))
    dividend_yield = float(payload.get("dividend_yield", 0.012))
    default_iv = float(payload.get("iv", 0.145))
    iv_shift = float(payload.get("iv_shift", 0.0))
    days_elapsed = clamp(float(payload.get("days_elapsed", 0.0)), 0.0, max(dte, 0.0))
    strategy_name = str(payload.get("strategy_name", "Custom Strategy")).strip()

    if spot <= 0 or lot_size <= 0 or dte < 0:
        raise ValueError("spot and lot_size must be positive; dte must be non-negative.")

    t_years = max(dte / 365.0, 0.0)
    t_rem = max((dte - days_elapsed) / 365.0, 0.0)

    legs = normalize_legs(payload.get("legs", []), spot, t_years, rate, default_iv, dividend_yield, lot_size)
    tail_info = analyze_tail_risk(legs)

    strikes = [leg["strike"] for leg in legs]
    lo_base = min(min(strikes), spot)
    hi_base = max(max(strikes), spot)
    pad = max((hi_base - lo_base) * 0.65, spot * 0.06)
    chart_min = max(1.0, round_to_step(lo_base - pad, 10.0))
    chart_max = round_to_step(hi_base + pad, 10.0)

    steps = 80
    step_sz = (chart_max - chart_min) / steps
    curve_spots = sorted(
        {
            round(chart_min + i * step_sz, 2)
            for i in range(steps + 1)
        }
        | {round(spot, 2), *[round(k, 2) for k in strikes]}
    )

    payoff_curve = []
    for s in curve_spots:
        exp_pnl = total_expiry_payoff(legs, s, lot_size)
        t0_pnl = total_theoretical_pnl(legs, s, t_rem, rate, iv_shift, dividend_yield, lot_size)
        payoff_curve.append(
            {
                "spot": s,
                "pct_move": round(((s - spot) / spot) * 100.0, 2),
                "expiry_pnl": round(exp_pnl, 2),
                "theoretical_pnl": round(t0_pnl, 2),
            }
        )

    # Exact finite extrema evaluated across all kink points (strikes + 0 + wide upper bound)
    eval_points = sorted({0.0, *[leg["strike"] for leg in legs], max(strikes) * 1.5, spot})
    eval_payoffs = [total_expiry_payoff(legs, s, lot_size) for s in eval_points]

    raw_max_profit = max(eval_payoffs)
    raw_max_loss = min(eval_payoffs)

    max_profit_unlimited = tail_info["unlimited_upside_gain"]
    max_loss_unlimited = tail_info["unlimited_upside_loss"]
    max_loss_is_zero_floor = tail_info["naked_put_downside"] and not max_loss_unlimited

    max_profit_val: Optional[float] = None if max_profit_unlimited else round(raw_max_profit, 2)
    max_loss_val: Optional[float] = None if max_loss_unlimited else round(raw_max_loss, 2)

    net_cashflow_inr = round(sum(leg["cashflow_inr"] for leg in legs), 2)
    net_premium_per_unit = round(net_cashflow_inr / lot_size, 2)
    net_debit_total = -net_cashflow_inr if net_cashflow_inr < 0 else 0.0

    breakevens = find_breakevens(legs, lot_size, spot)
    avg_iv = sum(leg["iv"] * leg["lots"] for leg in legs) / sum(leg["lots"] for leg in legs)
    pop = compute_probability_of_profit(legs, spot, t_years, rate, avg_iv, dividend_yield, lot_size)

    margin_info = estimate_margin_inr(legs, spot, lot_size, tail_info, max_loss_val, net_debit_total)
    margin = margin_info["estimated_margin_inr"]

    risk_reward: Optional[float] = None
    if max_profit_val is not None and max_loss_val is not None and abs(max_loss_val) > 0:
        risk_reward = round(abs(max_profit_val) / abs(max_loss_val), 2)

    roi_on_margin: Optional[float] = None
    if max_profit_val is not None and margin > 0:
        roi_on_margin = round((max_profit_val / margin) * 100.0, 2)

    greeks = {
        "delta": round(sum(leg["delta"] for leg in legs), 4),
        "delta_total": round(sum(leg["delta_total"] for leg in legs), 4),
        "gamma": round(sum(leg["gamma"] for leg in legs), 6),
        "theta_daily_inr": round(sum(leg["theta_daily_inr"] for leg in legs), 2),
        "vega_per_1pct_inr": round(sum(leg["vega_per_1pct_inr"] for leg in legs), 2),
        "rho_per_1pct_inr": round(sum(leg["rho_per_1pct_inr"] for leg in legs), 2),
    }

    return {
        "strategy_name": strategy_name,
        "symbol": symbol,
        "spot": round(spot, 2),
        "lot_size": lot_size,
        "dte": round(dte, 2),
        "days_elapsed": round(days_elapsed, 2),
        "risk_free_rate": rate,
        "dividend_yield": dividend_yield,
        "avg_iv_pct": round(avg_iv * 100.0, 2),
        "iv_shift_pct": round(iv_shift * 100.0, 2),
        "pricing_engine": "Python 3.11 Black-Scholes-Merton (exact analytical)",
        "legs": legs,
        "net_cashflow_inr": net_cashflow_inr,
        "net_premium_per_unit": net_premium_per_unit,
        "credit_or_debit": "CREDIT" if net_cashflow_inr >= 0 else "DEBIT",
        "max_profit_inr": max_profit_val,
        "max_profit_unlimited": max_profit_unlimited,
        "max_loss_inr": max_loss_val,
        "max_loss_unlimited": max_loss_unlimited,
        "max_loss_zero_floor_risk": max_loss_is_zero_floor,
        "is_defined_risk": tail_info["is_defined_risk"],
        "tail_risk": tail_info,
        "breakevens": breakevens,
        "probability_of_profit_pct": pop,
        "risk_reward_ratio": risk_reward,
        "estimated_margin_inr": margin,
        "margin_methodology": margin_info["methodology"],
        "margin_is_proxy": margin_info["is_proxy"],
        "return_on_margin_pct": roi_on_margin,
        "greeks": greeks,
        "payoff_curve": payoff_curve,
    }


def build_candidate_blueprints(
    symbol: str,
    spot: float,
    step: float,
    outlook: str,
) -> List[Dict[str, Any]]:
    atm = round_to_step(spot, step)
    ol = outlook.lower().strip()

    def s(offset_steps: int) -> float:
        return round_to_step(atm + offset_steps * step, step)

    candidates: List[Dict[str, Any]] = []

    if ol in ("sideways", "neutral", "range_bound", "range-bound"):
        candidates = [
            {
                "strategy_name": "Iron Condor",
                "category": "neutral_defined_income",
                "summary": "Sells an OTM call and put spread to collect time decay (theta) while capping tail risk on both sides.",
                "thesis": "Best suited for sideways consolidation within expected range with elevated or normal implied volatility.",
                "legs": [
                    {"action": "BUY", "option_type": "PE", "strike": s(-6), "lots": 1},
                    {"action": "SELL", "option_type": "PE", "strike": s(-3), "lots": 1},
                    {"action": "SELL", "option_type": "CE", "strike": s(3), "lots": 1},
                    {"action": "BUY", "option_type": "CE", "strike": s(6), "lots": 1},
                ],
            },
            {
                "strategy_name": "Tight Iron Condor",
                "category": "neutral_defined_income",
                "summary": "Narrower wing width reduces capital/margin requirement while keeping risk strictly capped.",
                "thesis": "Optimized for lower capital allocations while preserving positive theta decay inside a tight range.",
                "legs": [
                    {"action": "BUY", "option_type": "PE", "strike": s(-4), "lots": 1},
                    {"action": "SELL", "option_type": "PE", "strike": s(-2), "lots": 1},
                    {"action": "SELL", "option_type": "CE", "strike": s(2), "lots": 1},
                    {"action": "BUY", "option_type": "CE", "strike": s(4), "lots": 1},
                ],
            },
            {
                "strategy_name": "Iron Butterfly",
                "category": "neutral_defined_income",
                "summary": "Sells ATM call and put with protective wings for higher peak credit if spot pins near current level.",
                "thesis": "Captures maximum theta when underlying holds tightly near the ATM strike into expiry.",
                "legs": [
                    {"action": "BUY", "option_type": "PE", "strike": s(-4), "lots": 1},
                    {"action": "SELL", "option_type": "PE", "strike": s(0), "lots": 1},
                    {"action": "SELL", "option_type": "CE", "strike": s(0), "lots": 1},
                    {"action": "BUY", "option_type": "CE", "strike": s(4), "lots": 1},
                ],
            },
            {
                "strategy_name": "Short Straddle",
                "category": "neutral_undefined_income",
                "summary": "Uncapped short ATM call and put — included for comparison so risk guardrails highlight unlimited upside exposure.",
                "thesis": "Maximum theta capture but exposed to uncapped loss on sharp directional breakout.",
                "legs": [
                    {"action": "SELL", "option_type": "PE", "strike": s(0), "lots": 1},
                    {"action": "SELL", "option_type": "CE", "strike": s(0), "lots": 1},
                ],
            },
        ]
    elif ol in ("bullish", "mildly_bullish"):
        candidates = [
            {
                "strategy_name": "Bull Call Spread",
                "category": "directional_defined_debit",
                "summary": "Buys ATM call and sells OTM call to cap cost, reduce theta bleed, and profit from moderate upside.",
                "thesis": "Clean defined-risk bullish exposure with lower capital outlay than a naked long call.",
                "legs": [
                    {"action": "BUY", "option_type": "CE", "strike": s(0), "lots": 1},
                    {"action": "SELL", "option_type": "CE", "strike": s(4), "lots": 1},
                ],
            },
            {
                "strategy_name": "Bull Put Spread",
                "category": "directional_defined_credit",
                "summary": "Sells OTM put and buys lower protective put to benefit from upward drift or flat price action.",
                "thesis": "Positive theta credit spread with strictly capped downside loss.",
                "legs": [
                    {"action": "SELL", "option_type": "PE", "strike": s(-1), "lots": 1},
                    {"action": "BUY", "option_type": "PE", "strike": s(-4), "lots": 1},
                ],
            },
            {
                "strategy_name": "Long Call",
                "category": "directional_defined_debit",
                "summary": "Single long ATM call with unlimited upside and loss strictly capped at premium paid.",
                "thesis": "High-convexity directional bet when expecting a sharp rally faster than theta decay.",
                "legs": [
                    {"action": "BUY", "option_type": "CE", "strike": s(0), "lots": 1},
                ],
            },
        ]
    elif ol in ("bearish", "mildly_bearish"):
        candidates = [
            {
                "strategy_name": "Bear Put Spread",
                "category": "directional_defined_debit",
                "summary": "Buys ATM put and sells lower OTM put to reduce cost and target a controlled downside move.",
                "thesis": "Defined-risk bearish trade that lowers breakeven sensitivity vs. an outright put.",
                "legs": [
                    {"action": "BUY", "option_type": "PE", "strike": s(0), "lots": 1},
                    {"action": "SELL", "option_type": "PE", "strike": s(-4), "lots": 1},
                ],
            },
            {
                "strategy_name": "Bear Call Spread",
                "category": "directional_defined_credit",
                "summary": "Sells OTM call and buys higher protective call to profit from sideways-to-downward price action.",
                "thesis": "Captures theta decay while staying protected against sudden upside squeezes.",
                "legs": [
                    {"action": "SELL", "option_type": "CE", "strike": s(1), "lots": 1},
                    {"action": "BUY", "option_type": "CE", "strike": s(4), "lots": 1},
                ],
            },
            {
                "strategy_name": "Long Put",
                "category": "directional_defined_debit",
                "summary": "Outright ATM put option with downside leverage and risk capped at debit paid.",
                "thesis": "Best for sharp selloffs accompanied by implied volatility expansion.",
                "legs": [
                    {"action": "BUY", "option_type": "PE", "strike": s(0), "lots": 1},
                ],
            },
        ]
    else:  # volatile / breakout
        candidates = [
            {
                "strategy_name": "Long Strangle",
                "category": "volatility_defined_debit",
                "summary": "Buys OTM call and OTM put to profit from a large breakout in either direction with capped loss.",
                "thesis": "Lower premium outlay than a straddle while retaining uncapped upside convexity on big swings.",
                "legs": [
                    {"action": "BUY", "option_type": "PE", "strike": s(-2), "lots": 1},
                    {"action": "BUY", "option_type": "CE", "strike": s(2), "lots": 1},
                ],
            },
            {
                "strategy_name": "Long Straddle",
                "category": "volatility_defined_debit",
                "summary": "Buys ATM call and put for immediate delta-neutral exposure to a major directional shock or IV spike.",
                "thesis": "Higher cost and theta decay than a strangle, but smaller move needed to reach breakeven.",
                "legs": [
                    {"action": "BUY", "option_type": "PE", "strike": s(0), "lots": 1},
                    {"action": "BUY", "option_type": "CE", "strike": s(0), "lots": 1},
                ],
            },
            {
                "strategy_name": "Reverse Iron Condor",
                "category": "volatility_defined_debit",
                "summary": "Long inner strangle hedged by short outer wings to lower debit cost for a defined breakout.",
                "thesis": "Budget-friendly volatility play when expecting a sharp move up to a known range.",
                "legs": [
                    {"action": "BUY", "option_type": "PE", "strike": s(-1), "lots": 1},
                    {"action": "SELL", "option_type": "PE", "strike": s(-5), "lots": 1},
                    {"action": "BUY", "option_type": "CE", "strike": s(1), "lots": 1},
                    {"action": "SELL", "option_type": "CE", "strike": s(5), "lots": 1},
                ],
            },
        ]

    # Scale strike width slightly if lot_size makes spreads tighter; handled by candidate ordering
    return candidates


def suggest_strategies(payload: Dict[str, Any]) -> Dict[str, Any]:
    symbol = str(payload.get("symbol", "NIFTY")).upper().strip()
    spot = float(payload["spot"])
    lot_size = int(payload.get("lot_size", 75 if symbol == "NIFTY" else 30))
    dte = float(payload.get("dte", 7))
    iv = float(payload.get("iv", 0.145))
    rate = float(payload.get("risk_free_rate", 0.065))
    dividend_yield = float(payload.get("dividend_yield", 0.012))
    outlook = str(payload.get("outlook", "sideways")).lower().strip()
    max_capital = float(payload.get("max_capital", 50000.0))
    risk_profile = str(payload.get("risk_profile", "defined_risk")).lower().strip()
    strike_step = float(payload.get("strike_step") or default_strike_step(symbol, spot))

    blueprints = build_candidate_blueprints(symbol, spot, strike_step, outlook)
    evaluated: List[Dict[str, Any]] = []

    for bp in blueprints:
        metrics = evaluate_strategy(
            {
                "symbol": symbol,
                "spot": spot,
                "lot_size": lot_size,
                "dte": dte,
                "iv": iv,
                "risk_free_rate": rate,
                "dividend_yield": dividend_yield,
                "strategy_name": bp["strategy_name"],
                "legs": bp["legs"],
            }
        )
        metrics["category"] = bp["category"]
        metrics["summary"] = bp["summary"]
        metrics["thesis"] = bp["thesis"]

        # Fit scoring strictly for ranking eligible candidates (not exposed as fake AI score!)
        risk_ok = True if risk_profile == "undefined_allowed" else metrics["is_defined_risk"]
        capital_ok = metrics["estimated_margin_inr"] <= max_capital
        metrics["eligible"] = risk_ok and capital_ok
        metrics["disqualification_reasons"] = []
        if not risk_ok:
            metrics["disqualification_reasons"].append(
                "Undefined/uncapped tail risk violates defined-risk mandate."
            )
        if not capital_ok:
            metrics["disqualification_reasons"].append(
                f"Estimated margin ₹{metrics['estimated_margin_inr']:,.0f} exceeds ₹{max_capital:,.0f} allocation."
            )

        evaluated.append(metrics)

    # Sort eligible first, then higher PoP & favorable risk-reward
    def sort_key(item: Dict[str, Any]) -> Tuple[int, int, float, float]:
        has_pos_exp = 1 if (item["max_profit_inr"] is None or item["max_profit_inr"] > 0) else 0
        return (
            1 if item["eligible"] else 0,
            has_pos_exp,
            item["probability_of_profit_pct"],
            item["return_on_margin_pct"] or 0.0,
        )

    evaluated.sort(key=sort_key, reverse=True)

    return {
        "symbol": symbol,
        "spot": round(spot, 2),
        "lot_size": lot_size,
        "strike_step": strike_step,
        "dte": dte,
        "iv_pct": round(iv * 100.0, 2),
        "outlook": outlook,
        "max_capital_inr": max_capital,
        "risk_profile": risk_profile,
        "candidates": evaluated,
        "recommended_strategy": evaluated[0]["strategy_name"] if evaluated else None,
    }


def stress_test(payload: Dict[str, Any]) -> Dict[str, Any]:
    symbol = str(payload.get("symbol", "NIFTY")).upper().strip()
    spot = float(payload["spot"])
    lot_size = int(payload.get("lot_size", 75 if symbol == "NIFTY" else 30))
    dte = float(payload.get("dte", 7))
    rate = float(payload.get("risk_free_rate", 0.065))
    dividend_yield = float(payload.get("dividend_yield", 0.012))
    default_iv = float(payload.get("iv", 0.145))

    t_years = max(dte / 365.0, 0.0)
    legs = normalize_legs(payload.get("legs", []), spot, t_years, rate, default_iv, dividend_yield, lot_size)

    spot_shocks = payload.get("spot_shocks_pct", [-5, -3, -1.5, 0, 1.5, 3, 5])
    iv_shocks = payload.get("iv_shocks_pct", [-4, -2, 0, 2, 4])

    matrix = []
    for iv_s in iv_shocks:
        row = {"iv_shift_pct": iv_s, "cells": []}
        for sp_s in spot_shocks:
            shocked_spot = spot * (1.0 + sp_s / 100.0)
            pnl = total_theoretical_pnl(
                legs,
                shocked_spot,
                t_years,
                rate,
                iv_s / 100.0,
                dividend_yield,
                lot_size,
            )
            row["cells"].append(
                {
                    "spot_shock_pct": sp_s,
                    "shocked_spot": round(shocked_spot, 2),
                    "pnl_inr": round(pnl, 2),
                }
            )
        matrix.append(row)

    return {
        "spot_shocks_pct": spot_shocks,
        "iv_shocks_pct": iv_shocks,
        "matrix": matrix,
    }


SUPPORTED_SYMBOLS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "RELIANCE", "HDFCBANK", "INFY", "TCS"}
SUPPORTED_OUTLOOKS = {
    "sideways",
    "bullish",
    "mildly_bullish",
    "bearish",
    "mildly_bearish",
    "volatile",
    "high_volatility",
    "low_volatility",
    "uncertain",
}
SUPPORTED_RISK_PROFILES = {"defined_risk", "balanced", "income", "undefined_allowed"}


def validate_intent(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Independently validates structured intent extracted by the LLM."""
    errors: List[str] = []
    warnings: List[str] = []

    raw_symbol = payload.get("underlying") or payload.get("symbol")
    symbol = str(raw_symbol).upper().strip() if raw_symbol is not None else None
    if symbol is not None and symbol not in SUPPORTED_SYMBOLS:
        errors.append(f"Unsupported underlying '{symbol}'. Supported: {sorted(SUPPORTED_SYMBOLS)}.")
        symbol = None

    raw_outlook = payload.get("market_outlook") or payload.get("outlook")
    outlook = str(raw_outlook).lower().strip() if raw_outlook is not None else None
    if outlook is not None and outlook not in SUPPORTED_OUTLOOKS:
        errors.append(f"Unsupported market_outlook '{outlook}'. Supported: {sorted(SUPPORTED_OUTLOOKS)}.")
        outlook = None

    raw_days = payload.get("time_horizon_days")
    if raw_days is None:
        raw_days = payload.get("horizon_days")
    days: Optional[float] = None
    if raw_days is not None:
        try:
            days = float(raw_days)
            if not math.isfinite(days) or days <= 0 or days > 365:
                errors.append(f"time_horizon_days must be between 1 and 365 (got {raw_days}).")
                days = None
        except (TypeError, ValueError):
            errors.append(f"Malformed time_horizon_days: {raw_days}")

    raw_cap = payload.get("capital_limit")
    if raw_cap is None:
        raw_cap = payload.get("max_capital_inr")
    capital: Optional[float] = None
    if raw_cap is not None:
        try:
            capital = float(raw_cap)
            if not math.isfinite(capital) or capital < 1000 or capital > 100_000_000:
                errors.append(f"capital_limit must be between INR 1,000 and 10,00,00,000 (got {raw_cap}).")
                capital = None
        except (TypeError, ValueError):
            errors.append(f"Malformed capital_limit: {raw_cap}")

    raw_risk = payload.get("risk_preference") or payload.get("risk_profile")
    risk = str(raw_risk).lower().strip() if raw_risk is not None else None
    if risk is not None and risk not in SUPPORTED_RISK_PROFILES:
        errors.append(f"Unsupported risk_preference '{risk}'.")
        risk = None

    shock: Optional[float] = None
    raw_shock = payload.get("scenario_shock_pct")
    if raw_shock is not None:
        try:
            shock = float(raw_shock)
            if not math.isfinite(shock) or shock < -40 or shock > 40:
                warnings.append(f"scenario_shock_pct clamped from {raw_shock} to [-40, 40].")
                shock = clamp(shock, -40.0, 40.0)
        except (TypeError, ValueError):
            errors.append(f"Malformed scenario_shock_pct: {raw_shock}")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "normalized": {
            "underlying": symbol,
            "market_outlook": outlook,
            "time_horizon_days": int(round(days)) if days is not None else None,
            "capital_limit": round(capital, 2) if capital is not None else None,
            "risk_preference": risk,
            "scenario_shock_pct": round(shock, 2) if shock is not None else None,
        },
    }


def calculate_historical_volatility(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Computes annualized historical volatility (%) from a sequence of closing prices."""
    raw_prices = payload.get("prices", [])
    if not isinstance(raw_prices, list):
        raise ValueError("prices must be a list of positive numbers.")
    prices = [float(p) for p in raw_prices if isinstance(p, (int, float)) and math.isfinite(float(p)) and float(p) > 0]
    if len(prices) < 5:
        raise ValueError("At least 5 positive prices are required to compute historical volatility.")

    log_returns = [math.log(prices[i] / prices[i - 1]) for i in range(1, len(prices))]
    mean = sum(log_returns) / len(log_returns)
    variance = sum((r - mean) ** 2 for r in log_returns) / max(1, len(log_returns) - 1)
    daily_vol = math.sqrt(variance)
    annualized_pct = daily_vol * math.sqrt(252.0) * 100.0
    return {
        "observations": len(prices),
        "return_count": len(log_returns),
        "daily_volatility_pct": round(daily_vol * 100.0, 4),
        "annualized_volatility_pct": round(annualized_pct, 2),
        "mean_daily_return_pct": round(mean * 100.0, 4),
    }


def _evaluate_leg_bundle(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Shared helper to price a strategy_legs bundle deterministically."""
    eval_payload = {
        "symbol": payload.get("symbol", "NIFTY"),
        "spot": payload.get("spot", 24000),
        "lot_size": payload.get("lot_size", 75),
        "dte": payload.get("dte", 7),
        "iv": payload.get("iv", 0.145),
        "risk_free_rate": payload.get("risk_free_rate", 0.065),
        "dividend_yield": payload.get("dividend_yield", 0.012),
        "strategy_name": payload.get("strategy_name", "Strategy Analysis"),
        "legs": payload.get("strategy_legs") or payload.get("legs") or [],
    }
    if not eval_payload["legs"]:
        raise ValueError("strategy_legs must contain at least one option leg.")
    return evaluate_strategy(eval_payload)


def calculate_option_payoff(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Computes expiry and theoretical P&L across a specified underlying_price_range."""
    evaluated = _evaluate_leg_bundle(payload)
    price_range = payload.get("underlying_price_range")
    if isinstance(price_range, list) and len(price_range) > 0:
        spot = float(evaluated["spot"])
        lot_size = int(evaluated["lot_size"])
        dte = float(evaluated["dte"])
        t_years = max(dte / 365.0, 0.0)
        rate = float(evaluated["risk_free_rate"])
        div = float(evaluated["dividend_yield"])
        default_iv = float(evaluated["avg_iv_pct"]) / 100.0
        norm_legs = normalize_legs(
            payload.get("strategy_legs") or payload.get("legs") or [],
            spot,
            t_years,
            rate,
            default_iv,
            div,
            lot_size,
        )
        points = []
        for raw_px in price_range[:100]:
            px = float(raw_px)
            if not math.isfinite(px) or px <= 0:
                continue
            expiry_pnl = total_expiry_payoff(norm_legs, px, lot_size)
            theo_pnl = total_theoretical_pnl(norm_legs, px, t_years, rate, 0.0, div, lot_size)
            points.append(
                {
                    "spot": round(px, 2),
                    "pct_move": round(((px - spot) / spot) * 100.0, 2),
                    "expiry_pnl": round(expiry_pnl, 2),
                    "theoretical_pnl": round(theo_pnl, 2),
                }
            )
    else:
        points = evaluated["payoff_curve"]

    return {
        "symbol": evaluated["symbol"],
        "spot": evaluated["spot"],
        "lot_size": evaluated["lot_size"],
        "points": points,
    }


def calculate_max_profit(payload: Dict[str, Any]) -> Dict[str, Any]:
    evaluated = _evaluate_leg_bundle(payload)
    return {
        "symbol": evaluated["symbol"],
        "max_profit_inr": evaluated["max_profit_inr"],
        "max_profit_unlimited": evaluated["max_profit_unlimited"],
        "credit_or_debit": evaluated["credit_or_debit"],
        "net_cashflow_inr": evaluated["net_cashflow_inr"],
    }


def calculate_max_loss(payload: Dict[str, Any]) -> Dict[str, Any]:
    evaluated = _evaluate_leg_bundle(payload)
    return {
        "symbol": evaluated["symbol"],
        "max_loss_inr": evaluated["max_loss_inr"],
        "max_loss_unlimited": evaluated["max_loss_unlimited"],
        "max_loss_zero_floor_risk": evaluated["max_loss_zero_floor_risk"],
        "is_defined_risk": evaluated["is_defined_risk"],
        "tail_risk": evaluated["tail_risk"],
    }


def calculate_breakeven_points(payload: Dict[str, Any]) -> Dict[str, Any]:
    evaluated = _evaluate_leg_bundle(payload)
    return {
        "symbol": evaluated["symbol"],
        "spot": evaluated["spot"],
        "breakevens": evaluated["breakevens"],
        "probability_of_profit_pct": evaluated["probability_of_profit_pct"],
    }


def validate_strategy(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministically validates a strategy against risk and capital constraints."""
    strategy = payload.get("strategy")
    constraints = payload.get("constraints") or {}
    if not isinstance(strategy, dict):
        raise ValueError("strategy dict is required.")

    violations: List[str] = []
    warnings: List[str] = []

    max_capital = constraints.get("capital_limit") or constraints.get("max_capital_inr")
    risk_pref = str(constraints.get("risk_preference") or constraints.get("risk_profile") or "defined_risk")

    est_margin = float(strategy.get("estimated_margin_inr") or 0.0)
    is_defined = bool(strategy.get("is_defined_risk", False))
    unlimited_loss = bool(strategy.get("max_loss_unlimited", False))
    legs = strategy.get("legs") or []

    if len(legs) == 0 or len(legs) > MAX_LEGS:
        violations.append(f"Leg count {len(legs)} must be between 1 and {MAX_LEGS}.")

    if risk_pref in ("defined_risk", "balanced") and (not is_defined or unlimited_loss):
        violations.append("Strategy has uncapped/undefined tail risk, violating defined_risk constraint.")

    if max_capital is not None and float(max_capital) > 0 and est_margin > float(max_capital):
        violations.append(
            f"Estimated margin ₹{round(est_margin):,} exceeds capital limit ₹{round(float(max_capital)):,}."
        )

    if bool(strategy.get("margin_is_proxy", True)):
        warnings.append("Margin figure is a deterministic proxy estimate; verify SPAN+Exposure with broker.")

    return {
        "valid": len(violations) == 0,
        "violations": violations,
        "warnings": warnings,
        "estimated_margin_inr": round(est_margin, 2),
        "is_defined_risk": is_defined,
    }


def main() -> None:
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            raise ValueError("Empty stdin payload.")
        request = json.loads(raw)
        action = request.get("action")
        payload = request.get("payload", {})

        if action == "price_option":
            spot = float(payload["spot"])
            strike = float(payload["strike"])
            t_years = float(payload["dte"]) / 365.0
            rate = float(payload.get("risk_free_rate", 0.065))
            sigma = float(payload["iv"])
            opt = str(payload["option_type"])
            div = float(payload.get("dividend_yield", 0.012))
            result = bs_price_and_greeks(spot, strike, t_years, rate, sigma, opt, div)
        elif action == "implied_volatility":
            result = solve_implied_volatility(
                float(payload["market_price"]),
                float(payload["spot"]),
                float(payload["strike"]),
                float(payload["dte"]) / 365.0,
                float(payload.get("risk_free_rate", 0.065)),
                str(payload["option_type"]),
                float(payload.get("dividend_yield", 0.012)),
            )
        elif action == "evaluate_strategy":
            result = evaluate_strategy(payload)
        elif action == "suggest_strategies":
            result = suggest_strategies(payload)
        elif action == "stress_test":
            result = stress_test(payload)
        elif action == "validate_intent":
            result = validate_intent(payload)
        elif action == "calculate_historical_volatility":
            result = calculate_historical_volatility(payload)
        elif action == "calculate_option_payoff":
            result = calculate_option_payoff(payload)
        elif action == "calculate_max_profit":
            result = calculate_max_profit(payload)
        elif action == "calculate_max_loss":
            result = calculate_max_loss(payload)
        elif action == "calculate_breakeven_points":
            result = calculate_breakeven_points(payload)
        elif action == "validate_strategy":
            result = validate_strategy(payload)
        else:
            raise ValueError(f"Unknown action: {action}")

        sys.stdout.write(json.dumps({"ok": True, "action": action, "data": result}))
    except Exception as exc:
        sys.stdout.write(json.dumps({"ok": False, "error": str(exc)}))
        sys.exit(1)


if __name__ == "__main__":
    main()
