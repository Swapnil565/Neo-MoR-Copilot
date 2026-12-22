"""
Twelve Data REST API provider matching server/providers/twelveDataProvider.ts.
Plan-gated NSE feed (Basic free tier: 8 credits/min, 800 credits/day).
"""

from __future__ import annotations

import math
import os
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urlencode

import httpx

from app.providers.resilience import (
    SlidingWindowRateLimiter,
    compute_historical_volatility_pct,
    fetch_with_retry,
    round2,
)

TWELVE_DATA_BASE = "https://api.twelvedata.com"


def _parse_finite(raw: Any) -> Optional[float]:
    if raw is None or raw == "":
        return None
    try:
        num = float(raw)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _range_to_outputsize(range_str: str) -> int:
    return {"1mo": 22, "3mo": 65, "6mo": 130, "1y": 252}.get(range_str, 65)


class TwelveDataProvider:
    id = "twelve_data"
    display_name = "Twelve Data (NSE API, plan-gated)"
    requires_api_key = True
    rate_limit_per_min = 8

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        request_fn: Optional[Callable[[str, float, dict[str, str]], Awaitable[httpx.Response]]] = None,
        sleep_fn: Optional[Callable[[float], Awaitable[None]]] = None,
    ) -> None:
        self._api_key_override = api_key
        self._rate_limiter = SlidingWindowRateLimiter(8, 60.0)
        self._request_fn = request_fn
        self._sleep_fn = sleep_fn

    def _get_api_key(self) -> str:
        raw = self._api_key_override if self._api_key_override is not None else os.getenv("TWELVE_DATA_API_KEY", "")
        return raw.strip()

    def is_configured(self) -> bool:
        key = self._get_api_key()
        return bool(key and key != "MY_TWELVE_DATA_API_KEY")

    def _resolve_symbol(self, instrument: dict[str, Any]) -> tuple[str, str]:
        return (
            str(instrument.get("twelve_data_symbol") or instrument["symbol"]),
            str(instrument.get("twelve_data_exchange") or "NSE"),
        )

    async def get_quote(self, instrument: dict[str, Any]) -> dict[str, Any]:
        symbol, exchange = self._resolve_symbol(instrument)
        provider_symbol = f"{symbol}:{exchange}"

        if not self.is_configured():
            return {
                "symbol": instrument["symbol"],
                "name": instrument["name"],
                "provider_id": self.id,
                "provider_symbol": provider_symbol,
                "price": None,
                "currency": "INR",
                "source": f"Twelve Data ({provider_symbol})",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data_status": "error",
                "feed_type": "delayed",
                "open": None,
                "high": None,
                "low": None,
                "previous_close": None,
                "change": None,
                "change_pct": None,
                "volume": None,
                "historical_volatility_pct": None,
                "india_vix": None,
                "fallback_used": False,
                "error": (
                    "TWELVE_DATA_API_KEY is not configured on the server. Free Basic plans allow "
                    "8 credits/min, 800/day, and typically restrict NSE to EOD/trial symbols."
                ),
                "warnings": ["Twelve Data API key missing. Configure TWELVE_DATA_API_KEY in server environment."],
            }

        try:
            qs = urlencode({"symbol": symbol, "exchange": exchange, "apikey": self._get_api_key()})
            url = f"{TWELVE_DATA_BASE}/quote?{qs}"
            res = await fetch_with_retry(
                url,
                timeout_s=5.0,
                max_retries=2,
                base_delay_s=0.4,
                rate_limiter=self._rate_limiter,
                request_fn=self._request_fn,
                sleep_fn=self._sleep_fn,
            )
            data = res.json()
            if data.get("status") == "error" or data.get("code"):
                raise ValueError(data.get("message") or f"Twelve Data API error ({data.get('code', 'unknown')})")

            close = _parse_finite(data.get("close"))
            if close is None or close <= 0:
                raise ValueError(f"Twelve Data returned no valid price for {provider_symbol}.")

            open_v = _parse_finite(data.get("open"))
            high_v = _parse_finite(data.get("high"))
            low_v = _parse_finite(data.get("low"))
            prev_v = _parse_finite(data.get("previous_close"))
            chg_v = _parse_finite(data.get("change"))
            chg_pct_v = _parse_finite(data.get("percent_change"))
            vol_v = _parse_finite(data.get("volume"))

            ts_raw = data.get("timestamp")
            if isinstance(ts_raw, (int, float)) and ts_raw > 0:
                ts = datetime.fromtimestamp(float(ts_raw), tz=timezone.utc).isoformat()
            elif data.get("datetime"):
                try:
                    dt = datetime.fromisoformat(str(data["datetime"]).replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    ts = dt.isoformat()
                except ValueError:
                    ts = datetime.now(timezone.utc).isoformat()
            else:
                ts = datetime.now(timezone.utc).isoformat()

            return {
                "symbol": instrument["symbol"],
                "name": data.get("name") or instrument["name"],
                "provider_id": self.id,
                "provider_symbol": provider_symbol,
                "price": round2(close),
                "currency": data.get("currency") or "INR",
                "source": f"Twelve Data ({provider_symbol})",
                "timestamp": ts,
                "data_status": "ok",
                "feed_type": "delayed",
                "open": round2(open_v) if open_v is not None else None,
                "high": round2(high_v) if high_v is not None else None,
                "low": round2(low_v) if low_v is not None else None,
                "previous_close": round2(prev_v) if prev_v is not None else None,
                "change": round2(chg_v) if chg_v is not None else None,
                "change_pct": round2(chg_pct_v) if chg_pct_v is not None else None,
                "volume": int(round(vol_v)) if vol_v is not None and vol_v >= 0 else None,
                "historical_volatility_pct": None,
                "india_vix": None,
                "fallback_used": False,
                "error": None,
                "warnings": [
                    "Twelve Data NSE feed may be EOD or delayed depending on subscription plan (Basic free tier does not include live NSE streaming).",
                ],
            }
        except Exception as exc:
            msg = str(exc) or "Twelve Data quote request failed."
            return {
                "symbol": instrument["symbol"],
                "name": instrument["name"],
                "provider_id": self.id,
                "provider_symbol": provider_symbol,
                "price": None,
                "currency": "INR",
                "source": f"Twelve Data ({provider_symbol})",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data_status": "error",
                "feed_type": "delayed",
                "open": None,
                "high": None,
                "low": None,
                "previous_close": None,
                "change": None,
                "change_pct": None,
                "volume": None,
                "historical_volatility_pct": None,
                "india_vix": None,
                "fallback_used": False,
                "error": msg,
                "warnings": [msg],
            }

    async def get_historical(self, instrument: dict[str, Any], range_str: str = "3mo") -> dict[str, Any]:
        symbol, exchange = self._resolve_symbol(instrument)
        provider_symbol = f"{symbol}:{exchange}"

        if not self.is_configured():
            return {
                "symbol": instrument["symbol"],
                "provider_id": self.id,
                "provider_symbol": provider_symbol,
                "currency": "INR",
                "source": f"Twelve Data ({provider_symbol})",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data_status": "error",
                "feed_type": "historical",
                "interval": "1d",
                "range": range_str,
                "bars": [],
                "historical_volatility_pct": None,
                "fallback_used": False,
                "error": "TWELVE_DATA_API_KEY is not configured on the server.",
                "warnings": ["Configure TWELVE_DATA_API_KEY to fetch Twelve Data historical bars."],
            }

        try:
            qs = urlencode(
                {
                    "symbol": symbol,
                    "exchange": exchange,
                    "interval": "1day",
                    "outputsize": str(_range_to_outputsize(range_str)),
                    "apikey": self._get_api_key(),
                }
            )
            url = f"{TWELVE_DATA_BASE}/time_series?{qs}"
            res = await fetch_with_retry(
                url,
                timeout_s=5.0,
                max_retries=2,
                base_delay_s=0.4,
                rate_limiter=self._rate_limiter,
                request_fn=self._request_fn,
                sleep_fn=self._sleep_fn,
            )
            data = res.json()
            values = data.get("values")
            if data.get("status") == "error" or data.get("code") or not isinstance(values, list):
                raise ValueError(data.get("message") or "Twelve Data returned no historical time series values.")

            bars: list[dict[str, Any]] = []
            for v in reversed(values):
                close = _parse_finite(v.get("close"))
                if close is None or close <= 0:
                    continue
                open_v = _parse_finite(v.get("open")) or close
                high_v = _parse_finite(v.get("high")) or close
                low_v = _parse_finite(v.get("low")) or close
                vol_v = _parse_finite(v.get("volume")) or 0.0
                bars.append(
                    {
                        "date": str(v.get("datetime", ""))[:10],
                        "open": round2(open_v),
                        "high": round2(high_v),
                        "low": round2(low_v),
                        "close": round2(close),
                        "volume": max(0, int(round(vol_v))),
                    }
                )
            hv = compute_historical_volatility_pct([b["close"] for b in bars])
            return {
                "symbol": instrument["symbol"],
                "provider_id": self.id,
                "provider_symbol": provider_symbol,
                "currency": (data.get("meta") or {}).get("currency") or "INR",
                "source": f"Twelve Data ({provider_symbol})",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data_status": "ok",
                "feed_type": "historical",
                "interval": "1d",
                "range": range_str,
                "bars": bars,
                "historical_volatility_pct": hv,
                "fallback_used": False,
                "error": None,
                "warnings": ["Twelve Data daily EOD historical bars (subject to API plan tier)."],
            }
        except Exception as exc:
            msg = str(exc) or "Twelve Data historical request failed."
            return {
                "symbol": instrument["symbol"],
                "provider_id": self.id,
                "provider_symbol": provider_symbol,
                "currency": "INR",
                "source": f"Twelve Data ({provider_symbol})",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data_status": "error",
                "feed_type": "historical",
                "interval": "1d",
                "range": range_str,
                "bars": [],
                "historical_volatility_pct": None,
                "fallback_used": False,
                "error": msg,
                "warnings": [msg],
            }
