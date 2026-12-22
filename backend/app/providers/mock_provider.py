"""
Deterministic simulated market-data provider matching server/providers/mockMarketDataProvider.ts.
Used ONLY when explicitly selected via provider override or as a clearly labeled fallback.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

from app.providers.resilience import compute_historical_volatility_pct, round2


def _deterministic_noise(seed: int, step: int) -> float:
    x = math.sin(seed * 12.9898 + step * 78.233) * 43758.5453
    return x - math.floor(x)


def _symbol_seed(symbol: str) -> int:
    acc = 0
    for ch in symbol:
        acc = (acc * 31 + ord(ch)) % 10000
    return acc


def _range_to_days(range_str: str) -> int:
    return {"1mo": 22, "3mo": 65, "6mo": 130, "1y": 252}.get(range_str, 65)


def generate_synthetic_bars(instrument: dict[str, Any], days: int) -> list[dict[str, Any]]:
    seed = _symbol_seed(instrument["symbol"])
    daily_vol = (float(instrument["default_iv_pct"]) / 100.0) / math.sqrt(252.0)
    spot_base = float(instrument["fallback_reference_spot"])
    price = spot_base
    prices: list[float] = []

    for i in range(days):
        u1 = _deterministic_noise(seed, i)
        z = (u1 - 0.5) * 2.2
        price = max(spot_base * 0.7, price * math.exp(z * daily_vol))
        prices.append(price)

    scale = spot_base / prices[-1]
    cursor = datetime.now(timezone.utc) - timedelta(days=math.ceil(days * 1.45))
    bars: list[dict[str, Any]] = []

    for i in range(days):
        cursor += timedelta(days=1)
        while cursor.weekday() in (5, 6):  # skip Saturday (5) & Sunday (6)
            cursor += timedelta(days=1)
        close = round2(prices[i] * scale)
        prev_close = round2(prices[i - 1] * scale) if i > 0 else round2(close * 0.996)
        spread = max(0.004, daily_vol * 0.75)
        open_p = round2(prev_close * (1.0 + (_deterministic_noise(seed + 1, i) - 0.5) * spread))
        high = round2(max(open_p, close) * (1.0 + _deterministic_noise(seed + 2, i) * spread))
        low = round2(min(open_p, close) * (1.0 - _deterministic_noise(seed + 3, i) * spread))
        base_vol = 1_800_000 if int(instrument["lot_size"]) >= 100 else 120_000
        volume = int(round(base_vol * (0.65 + _deterministic_noise(seed + 4, i) * 0.9)))
        bars.append(
            {
                "date": cursor.date().isoformat(),
                "open": open_p,
                "high": high,
                "low": low,
                "close": close,
                "volume": volume,
            }
        )

    return bars


class MockMarketDataProvider:
    id = "mock"
    display_name = "Mock / Simulated Reference Provider"
    requires_api_key = False
    rate_limit_per_min = 10_000

    def is_configured(self) -> bool:
        return True

    async def get_quote(self, instrument: dict[str, Any]) -> dict[str, Any]:
        bars = generate_synthetic_bars(instrument, 22)
        latest = bars[-1]
        prev = bars[-2]
        change = round2(latest["close"] - prev["close"])
        change_pct = round2(((latest["close"] - prev["close"]) / prev["close"]) * 100.0)
        hv = compute_historical_volatility_pct([b["close"] for b in bars])
        return {
            "symbol": instrument["symbol"],
            "name": instrument["name"],
            "provider_id": self.id,
            "provider_symbol": f"MOCK:{instrument['symbol']}",
            "price": latest["close"],
            "currency": "INR",
            "source": f"Simulated MockMarketDataProvider ({instrument['symbol']})",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data_status": "ok",
            "feed_type": "simulated",
            "open": latest["open"],
            "high": latest["high"],
            "low": latest["low"],
            "previous_close": prev["close"],
            "change": change,
            "change_pct": change_pct,
            "volume": latest["volume"],
            "historical_volatility_pct": hv,
            "india_vix": 14.5,
            "fallback_used": False,
            "error": None,
            "warnings": [
                "SIMULATED DATA — Generated from reference baselines, NOT real NSE exchange quotes.",
            ],
        }

    async def get_historical(self, instrument: dict[str, Any], range_str: str = "3mo") -> dict[str, Any]:
        bars = generate_synthetic_bars(instrument, _range_to_days(range_str))
        hv = compute_historical_volatility_pct([b["close"] for b in bars])
        return {
            "symbol": instrument["symbol"],
            "provider_id": self.id,
            "provider_symbol": f"MOCK:{instrument['symbol']}",
            "currency": "INR",
            "source": f"Simulated MockMarketDataProvider ({instrument['symbol']})",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data_status": "ok",
            "feed_type": "simulated",
            "interval": "1d",
            "range": range_str,
            "bars": bars,
            "historical_volatility_pct": hv,
            "fallback_used": False,
            "error": None,
            "warnings": [
                "SIMULATED HISTORICAL SERIES — Deterministic synthetic OHLC bars, NOT exchange history.",
            ],
        }
