"""
Yahoo Finance delayed unofficial chart feed provider matching server/providers/yahooFinanceProvider.ts.
"""

from __future__ import annotations

import asyncio
import math
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import quote

import httpx

from app.providers.resilience import (
    SlidingWindowRateLimiter,
    compute_historical_volatility_pct,
    fetch_with_retry,
    round2,
)

YAHOO_HOST = "https://query1.finance.yahoo.com/v8/finance/chart/"


def _is_pos_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val)) and float(val) > 0


def _is_nonneg_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val)) and float(val) >= 0


def _parse_bars(result: dict[str, Any]) -> list[dict[str, Any]]:
    timestamps = result.get("timestamp") or []
    quote_list = (result.get("indicators") or {}).get("quote") or []
    q = quote_list[0] if quote_list else None
    if not q or not timestamps:
        return []

    closes = q.get("close") or []
    opens = q.get("open") or []
    highs = q.get("high") or []
    lows = q.get("low") or []
    volumes = q.get("volume") or []

    bars: list[dict[str, Any]] = []
    for i, ts in enumerate(timestamps):
        close = closes[i] if i < len(closes) else None
        if not _is_pos_num(close):
            continue
        close_f = float(close)
        open_v = opens[i] if i < len(opens) else None
        high_v = highs[i] if i < len(highs) else None
        low_v = lows[i] if i < len(lows) else None
        vol_v = volumes[i] if i < len(volumes) else None
        iso_date = datetime.fromtimestamp(float(ts), tz=timezone.utc).date().isoformat()
        bars.append(
            {
                "date": iso_date,
                "open": round2(float(open_v) if isinstance(open_v, (int, float)) and math.isfinite(float(open_v)) else close_f),
                "high": round2(float(high_v) if isinstance(high_v, (int, float)) and math.isfinite(float(high_v)) else close_f),
                "low": round2(float(low_v) if isinstance(low_v, (int, float)) and math.isfinite(float(low_v)) else close_f),
                "close": round2(close_f),
                "volume": int(round(float(vol_v))) if _is_nonneg_num(vol_v) else 0,
            }
        )
    return bars


class YahooFinanceProvider:
    id = "yahoo"
    display_name = "Yahoo Finance (delayed unofficial feed)"
    requires_api_key = False
    rate_limit_per_min = 60

    def __init__(
        self,
        *,
        request_fn: Optional[Callable[[str, float, dict[str, str]], Awaitable[httpx.Response]]] = None,
        sleep_fn: Optional[Callable[[float], Awaitable[None]]] = None,
    ) -> None:
        self._rate_limiter = SlidingWindowRateLimiter(60, 60.0)
        self._request_fn = request_fn
        self._sleep_fn = sleep_fn

    def is_configured(self) -> bool:
        return True

    async def _fetch_chart(self, ticker: str, range_str: str) -> dict[str, Any]:
        url = f"{YAHOO_HOST}{quote(ticker, safe='')}?range={quote(range_str, safe='')}&interval=1d"
        res = await fetch_with_retry(
            url,
            timeout_s=5.0,
            max_retries=2,
            base_delay_s=0.25,
            rate_limiter=self._rate_limiter,
            request_fn=self._request_fn,
            sleep_fn=self._sleep_fn,
        )
        return res.json()

    async def get_india_vix(self) -> Optional[float]:
        try:
            payload = await self._fetch_chart("^INDIAVIX", "1mo")
            result = ((payload.get("chart") or {}).get("result") or [None])[0] or {}
            price = (result.get("meta") or {}).get("regularMarketPrice")
            return round2(float(price)) if _is_pos_num(price) else None
        except Exception:
            return None

    async def get_quote(self, instrument: dict[str, Any]) -> dict[str, Any]:
        try:
            payload, india_vix = await asyncio.gather(
                self._fetch_chart(instrument["yahoo_ticker"], "1mo"),
                self.get_india_vix(),
            )
            chart = payload.get("chart") or {}
            result = (chart.get("result") or [None])[0]
            meta = (result or {}).get("meta") or {}
            price = meta.get("regularMarketPrice")

            if not _is_pos_num(price):
                api_err = (chart.get("error") or {}).get("description") or "Missing regularMarketPrice in Yahoo Finance response."
                raise ValueError(api_err)

            bars = _parse_bars(result) if result else []
            latest_bar = bars[-1] if bars else None
            prev_bar_close = bars[-2]["close"] if len(bars) > 1 else None

            if _is_pos_num(meta.get("previousClose")):
                prev_raw: Optional[float] = float(meta["previousClose"])
            elif prev_bar_close is not None and prev_bar_close > 0:
                prev_raw = float(prev_bar_close)
            elif _is_pos_num(meta.get("chartPreviousClose")):
                prev_raw = float(meta["chartPreviousClose"])
            else:
                prev_raw = None

            rounded_price = round2(float(price))
            prev_close = round2(prev_raw) if prev_raw is not None else None
            change = round2(rounded_price - prev_close) if prev_close is not None else None
            change_pct = (
                round2(((rounded_price - prev_close) / prev_close) * 100.0)
                if prev_close is not None and prev_close > 0
                else None
            )
            hv = compute_historical_volatility_pct([b["close"] for b in bars])
            market_time = meta.get("regularMarketTime")
            timestamp = (
                datetime.fromtimestamp(float(market_time), tz=timezone.utc).isoformat()
                if isinstance(market_time, (int, float))
                else datetime.now(timezone.utc).isoformat()
            )

            return {
                "symbol": instrument["symbol"],
                "name": instrument["name"],
                "provider_id": self.id,
                "provider_symbol": instrument["yahoo_ticker"],
                "price": rounded_price,
                "currency": meta.get("currency") or "INR",
                "source": f"Yahoo Finance ({instrument['yahoo_ticker']})",
                "timestamp": timestamp,
                "data_status": "ok",
                "feed_type": "delayed",
                "open": round2(float(meta["regularMarketOpen"])) if _is_pos_num(meta.get("regularMarketOpen")) else (latest_bar["open"] if latest_bar else None),
                "high": round2(float(meta["regularMarketDayHigh"])) if _is_pos_num(meta.get("regularMarketDayHigh")) else (latest_bar["high"] if latest_bar else None),
                "low": round2(float(meta["regularMarketDayLow"])) if _is_pos_num(meta.get("regularMarketDayLow")) else (latest_bar["low"] if latest_bar else None),
                "previous_close": prev_close,
                "change": change,
                "change_pct": change_pct,
                "volume": int(round(float(meta["regularMarketVolume"]))) if _is_nonneg_num(meta.get("regularMarketVolume")) else (latest_bar["volume"] if latest_bar else None),
                "historical_volatility_pct": hv,
                "india_vix": india_vix,
                "fallback_used": False,
                "error": None,
                "warnings": [
                    "Delayed unofficial research quote from Yahoo Finance. Not guaranteed real-time exchange data.",
                ],
            }
        except Exception as exc:
            msg = str(exc) or "Yahoo Finance request failed."
            return {
                "symbol": instrument["symbol"],
                "name": instrument["name"],
                "provider_id": self.id,
                "provider_symbol": instrument["yahoo_ticker"],
                "price": None,
                "currency": "INR",
                "source": f"Yahoo Finance ({instrument['yahoo_ticker']})",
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
        try:
            payload = await self._fetch_chart(instrument["yahoo_ticker"], range_str)
            chart = payload.get("chart") or {}
            result = (chart.get("result") or [None])[0]
            if not result:
                api_err = (chart.get("error") or {}).get("description") or "Empty historical result from Yahoo Finance."
                raise ValueError(api_err)
            bars = _parse_bars(result)
            if not bars:
                raise ValueError(f"No historical OHLC bars returned for {instrument['yahoo_ticker']}.")
            hv = compute_historical_volatility_pct([b["close"] for b in bars])
            meta = result.get("meta") or {}
            market_time = meta.get("regularMarketTime")
            ts = (
                datetime.fromtimestamp(float(market_time), tz=timezone.utc).isoformat()
                if isinstance(market_time, (int, float))
                else datetime.now(timezone.utc).isoformat()
            )
            return {
                "symbol": instrument["symbol"],
                "provider_id": self.id,
                "provider_symbol": instrument["yahoo_ticker"],
                "currency": meta.get("currency") or "INR",
                "source": f"Yahoo Finance ({instrument['yahoo_ticker']})",
                "timestamp": ts,
                "data_status": "ok",
                "feed_type": "historical",
                "interval": "1d",
                "range": range_str,
                "bars": bars,
                "historical_volatility_pct": hv,
                "fallback_used": False,
                "error": None,
                "warnings": [
                    "Daily historical OHLC bars from Yahoo Finance (unofficial research feed).",
                ],
            }
        except Exception as exc:
            msg = str(exc) or "Yahoo Finance historical fetch failed."
            return {
                "symbol": instrument["symbol"],
                "provider_id": self.id,
                "provider_symbol": instrument["yahoo_ticker"],
                "currency": "INR",
                "source": f"Yahoo Finance ({instrument['yahoo_ticker']})",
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
