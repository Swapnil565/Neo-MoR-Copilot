"""
Tests for market-data providers, HTTP resilience (429 retry, timeout/error fallback),
sliding-window rate limiter, TTL caching, provenance, and BSM options chains.
"""

from __future__ import annotations

import json
import httpx
import pytest

from app.guardrails.service import SUPPORTED_INSTRUMENTS
from app.providers import market_data
from app.providers.mock_provider import MockMarketDataProvider
from app.providers.options_chain import SimulatedOptionsChainProvider
from app.providers.resilience import (
    ProviderRequestError,
    SlidingWindowRateLimiter,
    compute_historical_volatility_pct,
    fetch_with_retry,
)
from app.providers.twelve_data import TwelveDataProvider
from app.providers.yahoo_finance import YahooFinanceProvider


def _chart_payload(closes: list[float], prev_close: float = 23900.0) -> str:
    base_ts = 1730000000
    timestamps = [base_ts + i * 86400 for i in range(len(closes))]
    return json.dumps(
        {
            "chart": {
                "result": [
                    {
                        "meta": {
                            "regularMarketPrice": closes[-1],
                            "chartPreviousClose": prev_close,
                            "currency": "INR",
                            "regularMarketDayHigh": closes[-1] + 55,
                            "regularMarketDayLow": closes[-1] - 45,
                            "regularMarketVolume": 125000,
                        },
                        "timestamp": timestamps,
                        "indicators": {
                            "quote": [
                                {
                                    "open": [c - 20 for c in closes],
                                    "high": [c + 40 for c in closes],
                                    "low": [c - 40 for c in closes],
                                    "close": closes,
                                    "volume": [100000 + i * 100 for i in range(len(closes))],
                                }
                            ]
                        },
                    }
                ]
            }
        }
    )


@pytest.mark.asyncio
async def test_fetch_with_retry_handles_429_and_succeeds() -> None:
    calls = {"n": 0}
    sleeps: list[float] = []

    async def req_fn(url: str, timeout_s: float, headers: dict[str, str]) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, text="rate limited", headers={"Retry-After": "0.1"})
        return httpx.Response(200, text='{"ok": true}')

    async def sleep_fn(secs: float) -> None:
        sleeps.append(secs)

    out = await fetch_with_retry(
        "https://example.test",
        request_fn=req_fn,
        sleep_fn=sleep_fn,
        max_retries=2,
        base_delay_s=0.05,
    )
    assert out.text == '{"ok": true}'
    assert calls["n"] == 2
    assert len(sleeps) == 1 and sleeps[0] >= 0.1


@pytest.mark.asyncio
async def test_fetch_with_retry_raises_on_persistent_503() -> None:
    async def req_fn(url: str, timeout_s: float, headers: dict[str, str]) -> httpx.Response:
        return httpx.Response(503, text="service unavailable")

    async def sleep_fn(secs: float) -> None:
        return None

    with pytest.raises(ProviderRequestError) as exc_info:
        await fetch_with_retry(
            "https://example.test",
            request_fn=req_fn,
            sleep_fn=sleep_fn,
            max_retries=1,
            base_delay_s=0.01,
        )
    assert exc_info.value.status_code == 503


@pytest.mark.asyncio
async def test_yahoo_provider_parses_quote_vix_and_history() -> None:
    closes = [23800 + i * 25 for i in range(25)]
    nifty_json = _chart_payload(closes, prev_close=24350.0)
    vix_json = _chart_payload([14.2, 14.5], prev_close=14.1)

    async def fake_req(url: str, timeout_s: float, headers: dict[str, str]) -> httpx.Response:
        if "INDIAVIX" in url:
            return httpx.Response(200, text=vix_json)
        return httpx.Response(200, text=nifty_json)

    provider = YahooFinanceProvider(request_fn=fake_req)
    quote = await provider.get_quote(SUPPORTED_INSTRUMENTS["NIFTY"])
    assert quote["data_status"] == "ok"
    assert quote["feed_type"] == "delayed"
    assert quote["price"] == closes[-1]
    assert quote["india_vix"] == 14.5
    assert quote["historical_volatility_pct"] is not None

    hist = await provider.get_historical(SUPPORTED_INSTRUMENTS["NIFTY"], "3mo")
    assert hist["data_status"] == "ok"
    assert len(hist["bars"]) == len(closes)


@pytest.mark.asyncio
async def test_market_quote_and_history_degrade_to_labeled_mock_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    async def failing_quote(inst):
        return {
            "symbol": inst["symbol"],
            "name": inst["name"],
            "provider_id": "yahoo",
            "source": "Yahoo Finance",
            "data_status": "error",
            "feed_type": "unavailable",
            "price": None,
            "previous_close": None,
            "change": None,
            "change_pct": None,
            "open": None,
            "high": None,
            "low": None,
            "volume": None,
            "currency": "INR",
            "timestamp": "2026-01-01T00:00:00Z",
            "historical_volatility_pct": None,
            "india_vix": None,
            "fallback_used": False,
            "error": "Simulated Yahoo 503 outage",
            "warnings": [],
        }

    async def failing_hist(inst, range_str="3mo"):
        return {
            "symbol": inst["symbol"],
            "range": range_str,
            "provider_id": "yahoo",
            "source": "Yahoo Finance",
            "data_status": "error",
            "feed_type": "unavailable",
            "bars": [],
            "historical_volatility_pct": None,
            "timestamp": "2026-01-01T00:00:00Z",
            "fallback_used": False,
            "error": "Simulated Yahoo history outage",
            "warnings": [],
        }

    monkeypatch.setattr(market_data.yahoo_provider, "get_quote", failing_quote)
    monkeypatch.setattr(market_data.yahoo_provider, "get_historical", failing_hist)

    quote, hit1 = await market_data.get_market_quote("NIFTY")
    assert hit1 is False
    assert quote["data_status"] == "degraded"
    assert quote["fallback_used"] is True
    assert quote["feed_type"] == "simulated"
    assert "Simulated fallback" in quote["source"]

    # Second call hits cache cleanly
    quote2, hit2 = await market_data.get_market_quote("NIFTY")
    assert hit2 is True
    assert quote2["fallback_used"] is True

    series, s_hit = await market_data.get_historical_series("NIFTY", "1mo")
    assert s_hit is False
    assert series["data_status"] == "degraded"
    assert series["fallback_used"] is True
    assert len(series["bars"]) > 10

    # Snapshot preserves degraded provenance cleanly & supports manual override
    snap, _ = await market_data.get_market_snapshot("NIFTY")
    assert snap["provenance"] == "unavailable_manual_baseline"
    assert snap["fallback_used"] is True

    manual_snap, m_hit = await market_data.get_market_snapshot("NIFTY", manual_spot=24500.0, manual_iv_pct=18.0)
    assert m_hit is False
    assert manual_snap["spot"] == 24500.0
    assert manual_snap["default_iv_used_pct"] == 18.0
    assert "Manual" in manual_snap["source"]


@pytest.mark.asyncio
async def test_twelve_data_missing_key_and_valid_response(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TWELVE_DATA_API_KEY", raising=False)
    td = TwelveDataProvider()
    assert td.is_configured() is False
    err_q = await td.get_quote(SUPPORTED_INSTRUMENTS["RELIANCE"])
    assert err_q["data_status"] == "error"

    monkeypatch.setenv("TWELVE_DATA_API_KEY", "test_td_key_123456")

    async def fake_td_req(url: str, timeout_s: float, headers: dict[str, str]) -> httpx.Response:
        if "/quote?" in url:
            return httpx.Response(
                200,
                text=json.dumps(
                    {
                        "close": "1295.5",
                        "previous_close": "1280.0",
                        "open": "1282.0",
                        "high": "1300.0",
                        "low": "1279.0",
                        "volume": "500000",
                        "currency": "INR",
                    }
                ),
            )
        return httpx.Response(
            200,
            text=json.dumps(
                {
                    "values": [
                        {"datetime": f"2026-01-{i+1:02d}", "open": "1270", "high": "1290", "low": "1265", "close": str(1275 + i)}
                        for i in range(15)
                    ]
                }
            ),
        )

    td_ok = TwelveDataProvider(request_fn=fake_td_req)
    q_ok = await td_ok.get_quote(SUPPORTED_INSTRUMENTS["RELIANCE"])
    assert q_ok["data_status"] == "ok"
    assert q_ok["price"] == 1295.5
    h_ok = await td_ok.get_historical(SUPPORTED_INSTRUMENTS["RELIANCE"], "1mo")
    assert h_ok["data_status"] == "ok"
    assert h_ok["historical_volatility_pct"] is not None


@pytest.mark.asyncio
async def test_simulated_options_chain_provider_and_helpers() -> None:
    mock = MockMarketDataProvider()
    hist = await mock.get_historical(SUPPORTED_INSTRUMENTS["NIFTY"], "1mo")
    hv = compute_historical_volatility_pct([b["close"] for b in hist["bars"]])
    assert hv is not None and hv > 0

    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=1.0)
    assert limiter.try_acquire(1000.0) == (True, 0.0)
    assert limiter.try_acquire(1000.1) == (True, 0.0)
    allowed, wait_s = limiter.try_acquire(1000.2)
    assert allowed is False and wait_s > 0

    chain_prov = SimulatedOptionsChainProvider()
    chain = await chain_prov.get_option_chain(
        instrument=SUPPORTED_INSTRUMENTS["NIFTY"],
        spot=24010.0,
        spot_source="MockMarketDataProvider",
        spot_feed_type="simulated",
        base_iv_pct=15.0,
        dte=7,
        strikes_each_side=4,
    )
    assert chain["symbol"] == "NIFTY"
    assert chain["is_live_option_chain"] is False
    atm_rows = [r for r in chain["rows"] if r["is_atm"]]
    assert len(atm_rows) == 1 and atm_rows[0]["strike"] == 24000
    assert len(chain["rows"]) == 9
    assert chain["pcr_oi"] > 0
    assert chain["max_pain_strike"] % 50 == 0
    for row in chain["rows"]:
        assert row["call"]["premium"] >= 0
        assert row["put"]["premium"] >= 0
        assert 0.0 <= row["call"]["delta"] <= 1.0
        assert -1.0 <= row["put"]["delta"] <= 0.0
