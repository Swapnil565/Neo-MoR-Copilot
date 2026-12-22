"""
Layer 7: Gemini tool declarations bound strictly to deterministic Python engine
actions and market-data providers (with strict 8s timeouts).
Mirrors server/tools/registry.ts.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Optional

from app.engine.options_engine import (
    calculate_breakeven_points,
    calculate_historical_volatility,
    calculate_max_loss,
    calculate_max_profit,
    calculate_option_payoff,
    evaluate_strategy,
    suggest_strategies,
    validate_strategy,
)
from app.providers.market_data import (
    get_historical_series,
    get_market_snapshot,
    get_options_chain,
    resolve_instrument,
)

TOOL_TIMEOUT_SECONDS = 8.0

COPILOT_TOOL_DECLARATIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "get_market_data",
        "description": (
            "Fetch current delayed/simulated spot price, OHLC, daily change, volume, "
            "realized volatility, lot size, and source timestamp for an Indian index or equity."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "NIFTY, BANKNIFTY, FINNIFTY, RELIANCE, HDFCBANK, INFY, or TCS.",
                },
                "period": {
                    "type": "string",
                    "enum": ["1mo", "3mo", "6mo", "1y"],
                    "description": "Historical window used for realized volatility context.",
                },
            },
            "required": ["symbol"],
        },
    },
    {
        "type": "function",
        "name": "get_historical_prices",
        "description": "Fetch daily OHLCV historical price bars for an Indian index or equity over the given period.",
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "period": {"type": "string", "enum": ["1mo", "3mo", "6mo", "1y"]},
            },
            "required": ["symbol", "period"],
        },
    },
    {
        "type": "function",
        "name": "get_option_chain",
        "description": (
            "Fetch the clearly labeled simulated options chain (Python Black-Scholes-Merton "
            "theoretical premiums, modeled bid/ask, OI, volume, IV smile, PCR, Max Pain)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "expiry": {"type": "number", "description": "Days to expiry (e.g. 7, 14, 30)."},
            },
            "required": ["symbol"],
        },
    },
    {
        "type": "function",
        "name": "calculate_historical_volatility",
        "description": "Invoke Python to calculate annualized historical volatility (%) from a series of closing prices.",
        "parameters": {
            "type": "object",
            "properties": {
                "prices": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Chronological list of closing prices (minimum 5 values).",
                },
            },
            "required": ["prices"],
        },
    },
    {
        "type": "function",
        "name": "calculate_option_payoff",
        "description": "Invoke Python to calculate expiry and theoretical P&L across a specified underlying_price_range.",
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "dte": {"type": "number"},
                "strategy_legs": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": ["BUY", "SELL"]},
                            "option_type": {"type": "string", "enum": ["CE", "PE"]},
                            "strike": {"type": "number"},
                            "lots": {"type": "integer"},
                        },
                        "required": ["action", "option_type", "strike", "lots"],
                    },
                },
                "underlying_price_range": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "Underlying spot prices at which to evaluate P&L.",
                },
            },
            "required": ["strategy_legs"],
        },
    },
    {
        "type": "function",
        "name": "calculate_max_profit",
        "description": "Invoke Python to compute exact max profit (INR) and unlimited-upside flag for strategy legs.",
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "dte": {"type": "number"},
                "strategy_legs": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": ["BUY", "SELL"]},
                            "option_type": {"type": "string", "enum": ["CE", "PE"]},
                            "strike": {"type": "number"},
                            "lots": {"type": "integer"},
                        },
                        "required": ["action", "option_type", "strike", "lots"],
                    },
                },
            },
            "required": ["strategy_legs"],
        },
    },
    {
        "type": "function",
        "name": "calculate_max_loss",
        "description": "Invoke Python to compute exact max loss (INR), defined-risk flag, and tail-risk slopes.",
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "dte": {"type": "number"},
                "strategy_legs": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": ["BUY", "SELL"]},
                            "option_type": {"type": "string", "enum": ["CE", "PE"]},
                            "strike": {"type": "number"},
                            "lots": {"type": "integer"},
                        },
                        "required": ["action", "option_type", "strike", "lots"],
                    },
                },
            },
            "required": ["strategy_legs"],
        },
    },
    {
        "type": "function",
        "name": "calculate_breakeven_points",
        "description": "Invoke Python to calculate exact expiry breakeven levels and theoretical probability of profit.",
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "dte": {"type": "number"},
                "strategy_legs": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": ["BUY", "SELL"]},
                            "option_type": {"type": "string", "enum": ["CE", "PE"]},
                            "strike": {"type": "number"},
                            "lots": {"type": "integer"},
                        },
                        "required": ["action", "option_type", "strike", "lots"],
                    },
                },
            },
            "required": ["strategy_legs"],
        },
    },
    {
        "type": "function",
        "name": "validate_strategy",
        "description": "Invoke Python to validate a strategy against capital limit and defined-risk constraints.",
        "parameters": {
            "type": "object",
            "properties": {
                "strategy": {"type": "object", "description": "Evaluated strategy object."},
                "constraints": {
                    "type": "object",
                    "properties": {
                        "capital_limit": {"type": "number"},
                        "risk_preference": {
                            "type": "string",
                            "enum": ["defined_risk", "balanced", "income", "undefined_allowed"],
                        },
                    },
                },
            },
            "required": ["strategy", "constraints"],
        },
    },
    {
        "type": "function",
        "name": "suggest_options_strategies",
        "description": "Generate, price, rank, and validate candidate options strategies using Python Black-Scholes-Merton.",
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "outlook": {
                    "type": "string",
                    "enum": [
                        "sideways",
                        "bullish",
                        "mildly_bullish",
                        "bearish",
                        "mildly_bearish",
                        "volatile",
                        "high_volatility",
                        "low_volatility",
                        "uncertain",
                    ],
                },
                "dte": {"type": "number"},
                "max_capital": {"type": "number"},
                "risk_profile": {
                    "type": "string",
                    "enum": ["defined_risk", "balanced", "income", "undefined_allowed"],
                },
            },
            "required": ["symbol", "outlook", "dte", "max_capital", "risk_profile"],
        },
    },
]


@dataclass
class ToolExecutionContext:
    manual_spot: Optional[float] = None
    manual_iv_pct: Optional[float] = None
    market: Optional[dict[str, Any]] = None
    suggestions: Optional[dict[str, Any]] = None
    custom_strategy: Optional[dict[str, Any]] = None
    stress_test: Optional[dict[str, Any]] = None
    comparison: list[dict[str, Any]] = field(default_factory=list)
    last_prices: list[float] = field(default_factory=list)
    tool_call_count: int = 0


def _normalize_period(raw: Any) -> str:
    s = str(raw or "3mo").lower().strip()
    if s in ("1mo", "1m", "7d", "14d"):
        return "1mo"
    if s in ("6mo", "6m"):
        return "6mo"
    if s in ("1y", "1yr", "12m"):
        return "1y"
    return "3mo"


def _map_outlook_for_engine(raw: str) -> str:
    key = (raw or "").lower().strip()
    if key == "high_volatility":
        return "volatile"
    if key in ("low_volatility", "uncertain"):
        return "sideways"
    if key in ("sideways", "bullish", "mildly_bullish", "bearish", "mildly_bearish", "volatile"):
        return key
    return "sideways"


async def _with_timeout(coro: Any, label: str, timeout_s: float = TOOL_TIMEOUT_SECONDS) -> Any:
    try:
        return await asyncio.wait_for(coro, timeout=timeout_s)
    except asyncio.TimeoutError as exc:
        raise TimeoutError(f"Tool '{label}' timed out after {int(timeout_s * 1000)}ms.") from exc


def build_strategy_legs_template(strategy_name: str, spot: float, step: float) -> Optional[list[dict[str, Any]]]:
    key = strategy_name.lower().strip()
    atm = round(spot / step) * step

    if "iron condor" in key:
        return [
            {"action": "BUY", "option_type": "PE", "strike": atm - step * 6, "lots": 1},
            {"action": "SELL", "option_type": "PE", "strike": atm - step * 3, "lots": 1},
            {"action": "SELL", "option_type": "CE", "strike": atm + step * 3, "lots": 1},
            {"action": "BUY", "option_type": "CE", "strike": atm + step * 6, "lots": 1},
        ]
    if "iron butterfly" in key:
        return [
            {"action": "BUY", "option_type": "PE", "strike": atm - step * 4, "lots": 1},
            {"action": "SELL", "option_type": "PE", "strike": atm, "lots": 1},
            {"action": "SELL", "option_type": "CE", "strike": atm, "lots": 1},
            {"action": "BUY", "option_type": "CE", "strike": atm + step * 4, "lots": 1},
        ]
    if "bull call" in key:
        return [
            {"action": "BUY", "option_type": "CE", "strike": atm, "lots": 1},
            {"action": "SELL", "option_type": "CE", "strike": atm + step * 4, "lots": 1},
        ]
    if "bull put" in key:
        return [
            {"action": "SELL", "option_type": "PE", "strike": atm - step, "lots": 1},
            {"action": "BUY", "option_type": "PE", "strike": atm - step * 5, "lots": 1},
        ]
    if "bear put" in key:
        return [
            {"action": "BUY", "option_type": "PE", "strike": atm, "lots": 1},
            {"action": "SELL", "option_type": "PE", "strike": atm - step * 4, "lots": 1},
        ]
    if "bear call" in key:
        return [
            {"action": "SELL", "option_type": "CE", "strike": atm + step, "lots": 1},
            {"action": "BUY", "option_type": "CE", "strike": atm + step * 5, "lots": 1},
        ]
    if "long straddle" in key:
        return [
            {"action": "BUY", "option_type": "CE", "strike": atm, "lots": 1},
            {"action": "BUY", "option_type": "PE", "strike": atm, "lots": 1},
        ]
    if "long strangle" in key:
        return [
            {"action": "BUY", "option_type": "PE", "strike": atm - step * 3, "lots": 1},
            {"action": "BUY", "option_type": "CE", "strike": atm + step * 3, "lots": 1},
        ]
    if "short straddle" in key:
        return [
            {"action": "SELL", "option_type": "CE", "strike": atm, "lots": 1},
            {"action": "SELL", "option_type": "PE", "strike": atm, "lots": 1},
        ]
    return None


async def evaluate_named_strategy(
    name: str,
    symbol: str,
    dte: float,
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    instrument = resolve_instrument(symbol)
    if not ctx.market or ctx.market.get("symbol") != instrument["symbol"]:
        snap, _ = await get_market_snapshot(
            instrument["symbol"],
            manual_spot=ctx.manual_spot,
            manual_iv_pct=ctx.manual_iv_pct,
        )
        ctx.market = snap
    spot = float(ctx.market.get("spot") or instrument["fallback_reference_spot"])
    iv = float(ctx.market.get("default_iv_used_pct") or instrument["default_iv_pct"]) / 100.0
    legs = build_strategy_legs_template(name, spot, float(instrument["strike_step"]))
    if not legs:
        raise ValueError(f"No preset template found for strategy '{name}'.")
    payload = {
        "symbol": instrument["symbol"],
        "spot": spot,
        "lot_size": instrument["lot_size"],
        "dte": max(1.0, min(365.0, float(dte))),
        "iv": iv,
        "strategy_name": name,
        "legs": legs,
    }
    return await _with_timeout(asyncio.to_thread(evaluate_strategy, payload), f"evaluate_strategy:{name}")


async def execute_copilot_tool(
    name: str,
    args: dict[str, Any],
    ctx: ToolExecutionContext,
) -> dict[str, Any]:
    started = time.perf_counter()
    ctx.tool_call_count += 1

    if name in ("get_market_snapshot", "get_market_data"):
        symbol = str(args.get("symbol") or "NIFTY")
        snapshot, cache_hit = await _with_timeout(
            get_market_snapshot(
                symbol,
                manual_spot=ctx.manual_spot,
                manual_iv_pct=ctx.manual_iv_pct,
            ),
            name,
        )
        ctx.market = snapshot
        spot_val = snapshot.get("spot")
        spot_str = f"{spot_val:,.2f}" if isinstance(spot_val, (int, float)) else "—"
        feed = snapshot.get("feed_type") or snapshot.get("provenance")
        return {
            "output": snapshot,
            "duration_ms": int(round((time.perf_counter() - started) * 1000)),
            "summary": f"{snapshot['symbol']} spot ₹{spot_str} ({feed}){' [cache]' if cache_hit else ''}",
            "cache_hit": cache_hit,
        }

    if name == "get_historical_prices":
        symbol = str(args.get("symbol") or (ctx.market or {}).get("symbol") or "NIFTY")
        period = _normalize_period(args.get("period"))
        series, cache_hit = await _with_timeout(
            get_historical_series(symbol, period),
            "get_historical_prices",
        )
        closes = [b["close"] for b in series.get("bars", [])]
        ctx.last_prices = closes
        hv = series.get("historical_volatility_pct")
        return {
            "output": {
                "symbol": series["symbol"],
                "period": series["range"],
                "bar_count": len(series["bars"]),
                "feed_type": series["feed_type"],
                "source": series["source"],
                "timestamp": series["timestamp"],
                "historical_volatility_pct": hv,
                "latest_close": closes[-1] if closes else None,
                "closing_prices": closes[-30:],
            },
            "duration_ms": int(round((time.perf_counter() - started) * 1000)),
            "summary": f"{series['symbol']} {len(series['bars'])} daily bars ({series['range']}, HV {hv if hv is not None else '—'}%, {series['feed_type']}){' [cache]' if cache_hit else ''}",
            "cache_hit": cache_hit,
        }

    if name == "get_option_chain":
        symbol = str(args.get("symbol") or (ctx.market or {}).get("symbol") or "NIFTY")
        expiry = max(1, min(180, int(round(float(args.get("expiry") or 7)))))
        chain, cache_hit = await _with_timeout(
            get_options_chain(symbol, dte=expiry, strikes_each_side=5),
            "get_option_chain",
        )
        return {
            "output": {
                "symbol": chain["symbol"],
                "spot": chain["spot"],
                "expiry_date": chain["expiry_date"],
                "dte": chain["dte"],
                "feed_type": chain["feed_type"],
                "is_live_option_chain": False,
                "pcr_oi": chain["pcr_oi"],
                "max_pain_strike": chain["max_pain_strike"],
                "rows": [
                    {
                        "strike": r["strike"],
                        "call_ltp": r["call"]["premium"],
                        "call_oi": r["call"]["open_interest"],
                        "put_ltp": r["put"]["premium"],
                        "put_oi": r["put"]["open_interest"],
                        "iv_pct": r["call"]["iv_pct"],
                    }
                    for r in chain["rows"]
                ],
            },
            "duration_ms": int(round((time.perf_counter() - started) * 1000)),
            "summary": f"{chain['symbol']} SIMULATED chain ({len(chain['rows'])} strikes, {chain['dte']}d, PCR {chain['pcr_oi']:.2f}, Max Pain {chain['max_pain_strike']})",
            "cache_hit": cache_hit,
        }

    if name == "calculate_historical_volatility":
        raw_prices = args.get("prices")
        prices = raw_prices if (isinstance(raw_prices, list) and len(raw_prices) >= 5) else ctx.last_prices
        res = await _with_timeout(
            asyncio.to_thread(calculate_historical_volatility, {"prices": prices}),
            "calculate_historical_volatility",
        )
        return {
            "output": res,
            "duration_ms": int(round((time.perf_counter() - started) * 1000)),
            "summary": f"Python HV: {res['annualized_volatility_pct']:.2f}% annualized ({res['observations']} obs)",
        }

    if name in (
        "calculate_option_payoff",
        "calculate_max_profit",
        "calculate_max_loss",
        "calculate_breakeven_points",
    ):
        symbol = str(args.get("symbol") or (ctx.market or {}).get("symbol") or "NIFTY").upper()
        instrument = resolve_instrument(symbol)
        if not ctx.market or ctx.market.get("symbol") != instrument["symbol"]:
            snap, _ = await get_market_snapshot(
                instrument["symbol"],
                manual_spot=ctx.manual_spot,
                manual_iv_pct=ctx.manual_iv_pct,
            )
            ctx.market = snap
        payload = {
            "symbol": instrument["symbol"],
            "spot": ctx.market.get("spot") or instrument["fallback_reference_spot"],
            "lot_size": instrument["lot_size"],
            "dte": max(1.0, min(365.0, float(args.get("dte") or 7))),
            "iv": float(ctx.market.get("default_iv_used_pct") or instrument["default_iv_pct"]) / 100.0,
            "strategy_legs": args.get("strategy_legs") or args.get("legs") or [],
        }
        if args.get("underlying_price_range") is not None:
            payload["underlying_price_range"] = args.get("underlying_price_range")
        fn_map = {
            "calculate_option_payoff": calculate_option_payoff,
            "calculate_max_profit": calculate_max_profit,
            "calculate_max_loss": calculate_max_loss,
            "calculate_breakeven_points": calculate_breakeven_points,
        }
        out = await _with_timeout(asyncio.to_thread(fn_map[name], payload), name)
        return {
            "output": out,
            "duration_ms": int(round((time.perf_counter() - started) * 1000)),
            "summary": f"Python {name} executed for {instrument['symbol']}",
        }

    if name == "validate_strategy":
        fallback_strat = ((ctx.suggestions or {}).get("candidates") or [None])[0] or ctx.custom_strategy or {}
        payload = {
            "strategy": args.get("strategy") or fallback_strat,
            "constraints": args.get("constraints") or {},
        }
        out = await _with_timeout(asyncio.to_thread(validate_strategy, payload), "validate_strategy")
        return {
            "output": out,
            "duration_ms": int(round((time.perf_counter() - started) * 1000)),
            "summary": "Python strategy validation: PASS" if out.get("valid") else f"Python strategy validation: {len(out.get('violations', []))} violation(s)",
        }

    if name == "suggest_options_strategies":
        symbol = str(args.get("symbol") or "NIFTY").upper()
        instrument = resolve_instrument(symbol)
        if not ctx.market or ctx.market.get("symbol") != instrument["symbol"]:
            snap, _ = await get_market_snapshot(
                instrument["symbol"],
                manual_spot=ctx.manual_spot,
                manual_iv_pct=ctx.manual_iv_pct,
            )
            ctx.market = snap
        outlook = _map_outlook_for_engine(str(args.get("outlook") or "sideways"))
        dte = max(1.0, min(365.0, float(args.get("dte") or 7)))
        max_capital = max(1000.0, float(args.get("max_capital") or 50000.0))
        risk_profile = str(args.get("risk_profile") or "defined_risk")
        iv = float(ctx.market.get("default_iv_used_pct") or instrument["default_iv_pct"]) / 100.0

        res = await _with_timeout(
            asyncio.to_thread(
                suggest_strategies,
                {
                    "symbol": instrument["symbol"],
                    "spot": ctx.market.get("spot") or instrument["fallback_reference_spot"],
                    "lot_size": instrument["lot_size"],
                    "strike_step": instrument["strike_step"],
                    "dte": dte,
                    "iv": iv,
                    "outlook": outlook,
                    "max_capital": max_capital,
                    "risk_profile": risk_profile,
                },
            ),
            "suggest_options_strategies",
        )
        ctx.suggestions = res
        cands = res.get("candidates", [])
        return {
            "output": {
                "recommended_strategy": res.get("recommended_strategy"),
                "candidate_count": len(cands),
                "candidates": [
                    {
                        "strategy_name": c["strategy_name"],
                        "eligible": c["eligible"],
                        "is_defined_risk": c["is_defined_risk"],
                        "credit_or_debit": c["credit_or_debit"],
                        "net_cashflow_inr": c["net_cashflow_inr"],
                        "max_profit_inr": c["max_profit_inr"],
                        "max_loss_inr": c["max_loss_inr"],
                        "max_loss_unlimited": c["max_loss_unlimited"],
                        "breakevens": c["breakevens"],
                        "probability_of_profit_pct": c["probability_of_profit_pct"],
                        "estimated_margin_inr": c["estimated_margin_inr"],
                        "greeks": c["greeks"],
                        "disqualification_reasons": c["disqualification_reasons"],
                    }
                    for c in cands
                ],
            },
            "duration_ms": int(round((time.perf_counter() - started) * 1000)),
            "summary": f"Python evaluated {len(cands)} candidates; top match: {res.get('recommended_strategy') or 'none'}",
        }

    if name == "evaluate_custom_strategy":
        symbol = str(args.get("symbol") or "NIFTY").upper()
        instrument = resolve_instrument(symbol)
        if not ctx.market or ctx.market.get("symbol") != instrument["symbol"]:
            snap, _ = await get_market_snapshot(
                instrument["symbol"],
                manual_spot=ctx.manual_spot,
                manual_iv_pct=ctx.manual_iv_pct,
            )
            ctx.market = snap
        legs = args.get("legs") if isinstance(args.get("legs"), list) else []
        out = await _with_timeout(
            asyncio.to_thread(
                evaluate_strategy,
                {
                    "symbol": instrument["symbol"],
                    "spot": ctx.market.get("spot") or instrument["fallback_reference_spot"],
                    "lot_size": instrument["lot_size"],
                    "dte": max(1.0, min(365.0, float(args.get("dte") or 7))),
                    "iv": float(ctx.market.get("default_iv_used_pct") or instrument["default_iv_pct"]) / 100.0,
                    "strategy_name": str(args.get("strategy_name") or "Custom Strategy"),
                    "legs": legs,
                },
            ),
            "evaluate_custom_strategy",
        )
        ctx.custom_strategy = out
        return {
            "output": out,
            "duration_ms": int(round((time.perf_counter() - started) * 1000)),
            "summary": f"Python evaluated {out['strategy_name']} ({len(out['legs'])} legs)",
        }

    raise ValueError(f"Unknown copilot tool requested: {name}")
