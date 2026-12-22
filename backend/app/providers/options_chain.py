"""
Simulated options chain generator matching server/providers/optionsChainProvider.ts.
Computes theoretical call/put premiums and Greeks directly using Python Black-Scholes-Merton
from python/options_engine.py (single source of truth).
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

from app.engine.options_engine import bs_price_and_greeks
from app.providers.resilience import round2


def _get_next_expiries() -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc)
    candidates: list[dict[str, Any]] = []
    for i in range(1, 43):
        if len(candidates) >= 3:
            break
        dt = now + timedelta(days=i)
        if dt.weekday() == 3:  # Thursday
            iso = dt.date().isoformat()
            label = f"Weekly ({iso})" if i <= 7 else (f"Next ({iso})" if i <= 21 else f"Monthly ({iso})")
            candidates.append({"label": label, "date": iso, "dte": i})
    if not candidates:
        fallback = (now + timedelta(days=7)).date().isoformat()
        candidates.append({"label": f"Weekly ({fallback})", "date": fallback, "dte": 7})
    return candidates


def _seeded_noise(a: int, b: int) -> float:
    x = math.sin(a * 12.9898 + b * 78.233) * 43758.5453
    return x - math.floor(x)


def _compute_spread(premium: float, moneyness: float) -> tuple[float, float]:
    base_pct = min(0.08, 0.008 + abs(moneyness) * 0.45)
    half_spread = max(0.05, premium * base_pct * 0.5)
    bid = max(0.05, round2(premium - half_spread))
    ask = round2(max(bid + 0.05, premium + half_spread))
    return bid, ask


def _compute_max_pain(rows: list[dict[str, Any]]) -> float:
    if not rows:
        return 0.0
    best_strike = rows[0]["strike"]
    min_payout = math.inf
    for candidate in rows:
        payout = 0.0
        c_strike = candidate["strike"]
        for row in rows:
            r_strike = row["strike"]
            if c_strike > r_strike:
                payout += (c_strike - r_strike) * row["call"]["open_interest"]
            elif c_strike < r_strike:
                payout += (r_strike - c_strike) * row["put"]["open_interest"]
        if payout < min_payout:
            min_payout = payout
            best_strike = c_strike
    return best_strike


class SimulatedOptionsChainProvider:
    id = "simulated_bsm"
    display_name = "Simulated Options Chain (Python 3.11 BSM)"
    is_live_exchange_feed = False

    async def get_option_chain(
        self,
        *,
        instrument: dict[str, Any],
        spot: float,
        spot_source: str,
        spot_feed_type: str,
        base_iv_pct: float,
        dte: int,
        strikes_each_side: int = 7,
    ) -> dict[str, Any]:
        step = float(instrument["strike_step"])
        lot_size = int(instrument["lot_size"])
        atm_strike = round(spot / step) * step
        side_count = min(10, max(3, int(strikes_each_side)))
        expiries = _get_next_expiries()
        matched_expiry = min(expiries, key=lambda item: abs(item["dte"] - dte))
        effective_dte = max(1, int(dte or matched_expiry["dte"]))
        expiry_date = (datetime.now(timezone.utc) + timedelta(days=effective_dte)).date().isoformat()

        risk_free_rate = 0.065
        dividend_yield = 0.012 if "NIFTY" in instrument["symbol"] else 0.01
        t_years = effective_dte / 365.0
        strikes = [atm_strike + i * step for i in range(-side_count, side_count + 1)]
        base_seed = sum(ord(ch) for ch in instrument["symbol"])

        rows: list[dict[str, Any]] = []
        for idx, strike in enumerate(strikes):
            moneyness = (strike - spot) / spot
            skew_pct = (
                abs(moneyness) * 58.0 + (moneyness ** 2) * 120.0
                if moneyness < 0
                else abs(moneyness) * 26.0 + (moneyness ** 2) * 110.0
            )
            strike_iv_pct = round2(min(85.0, max(6.0, base_iv_pct + skew_pct)))
            strike_iv = strike_iv_pct / 100.0

            c = bs_price_and_greeks(spot, strike, t_years, risk_free_rate, strike_iv, "CE", dividend_yield)
            p = bs_price_and_greeks(spot, strike, t_years, risk_free_rate, strike_iv, "PE", dividend_yield)

            call_bid, call_ask = _compute_spread(c["price"], moneyness)
            put_bid, put_ask = _compute_spread(p["price"], moneyness)

            dist_factor = math.exp(-((moneyness / 0.028) ** 2))
            is_round = 1.45 if (strike % (step * 5) == 0) else (1.15 if (strike % (step * 2) == 0) else 1.0)
            base_oi_scale = 1_800_000 if lot_size <= 75 else 420_000

            call_bias = 1.25 if strike >= atm_strike else 0.45
            put_bias = 1.22 if strike <= atm_strike else 0.42

            call_oi = max(
                5_000,
                int(round(base_oi_scale * dist_factor * is_round * call_bias * (0.75 + _seeded_noise(base_seed + 1, idx) * 0.55))),
            )
            put_oi = max(
                5_000,
                int(round(base_oi_scale * dist_factor * is_round * put_bias * (0.75 + _seeded_noise(base_seed + 2, idx) * 0.55))),
            )
            call_vol = int(round(call_oi * (0.18 + _seeded_noise(base_seed + 3, idx) * 0.35)))
            put_vol = int(round(put_oi * (0.18 + _seeded_noise(base_seed + 4, idx) * 0.35)))

            rows.append(
                {
                    "strike": strike,
                    "is_atm": strike == atm_strike,
                    "call": {
                        "premium": round2(c["price"]),
                        "bid": call_bid,
                        "ask": call_ask,
                        "open_interest": call_oi,
                        "volume": call_vol,
                        "iv_pct": strike_iv_pct,
                        "delta": round2(c["delta"]),
                        "gamma": round(c["gamma"] * 100000.0) / 100000.0,
                        "theta_daily_inr": round2(c["theta_daily"] * lot_size),
                        "vega_per_1pct_inr": round2(c["vega_per_1pct"] * lot_size),
                    },
                    "put": {
                        "premium": round2(p["price"]),
                        "bid": put_bid,
                        "ask": put_ask,
                        "open_interest": put_oi,
                        "volume": put_vol,
                        "iv_pct": strike_iv_pct,
                        "delta": round2(p["delta"]),
                        "gamma": round(p["gamma"] * 100000.0) / 100000.0,
                        "theta_daily_inr": round2(p["theta_daily"] * lot_size),
                        "vega_per_1pct_inr": round2(p["vega_per_1pct"] * lot_size),
                    },
                }
            )

        total_call_oi = sum(r["call"]["open_interest"] for r in rows)
        total_put_oi = sum(r["put"]["open_interest"] for r in rows)
        pcr_oi = round2(total_put_oi / total_call_oi) if total_call_oi > 0 else 1.0
        max_pain = _compute_max_pain(rows)

        return {
            "symbol": instrument["symbol"],
            "spot": round2(spot),
            "lot_size": lot_size,
            "strike_step": instrument["strike_step"],
            "currency": "INR",
            "expiry_date": expiry_date,
            "dte": effective_dte,
            "available_expiries": expiries,
            "source": self.display_name,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data_status": "ok",
            "feed_type": "simulated",
            "is_live_option_chain": False,
            "pcr_oi": pcr_oi,
            "max_pain_strike": max_pain,
            "total_call_oi": total_call_oi,
            "total_put_oi": total_put_oi,
            "spot_source": spot_source,
            "spot_feed_type": spot_feed_type,
            "disclaimer": (
                "SIMULATED OPTIONS CHAIN — Live NSE option-chain feeds are restricted to authorized "
                "vendors and SEBI-registered broker APIs (Upstox, DhanHQ, Kite Connect). Option premiums "
                "and Greeks here are theoretical Python 3.11 Black-Scholes-Merton calculations; bid/ask, "
                "OI, and volume are modeled illustrative values."
            ),
            "rows": rows,
        }
