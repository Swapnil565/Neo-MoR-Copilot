"""
Layer 5: Provider registry, TTL caching, explicit fallback provenance, and snapshot adapter.
Matches server/providers/registry.ts & server/providers/marketData.ts.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import quote

from app.guardrails.service import SUPPORTED_INSTRUMENTS
from app.providers.mock_provider import MockMarketDataProvider
from app.providers.options_chain import SimulatedOptionsChainProvider
from app.providers.resilience import round2
from app.providers.twelve_data import TwelveDataProvider
from app.providers.yahoo_finance import YahooFinanceProvider
from app.repositories.cache import app_cache

QUOTE_CACHE_TTL_S = 60.0
HISTORY_CACHE_TTL_S = 300.0
CHAIN_CACHE_TTL_S = 60.0
ERROR_CACHE_TTL_S = 15.0

yahoo_provider = YahooFinanceProvider()
twelve_data_provider = TwelveDataProvider()
mock_provider = MockMarketDataProvider()
options_chain_provider = SimulatedOptionsChainProvider()

PROVIDERS = {
    "yahoo": yahoo_provider,
    "twelve_data": twelve_data_provider,
    "mock": mock_provider,
}


def resolve_instrument(symbol: str) -> dict[str, Any]:
    key = (symbol or "").upper().strip()
    return SUPPORTED_INSTRUMENTS.get(key, SUPPORTED_INSTRUMENTS["NIFTY"])


def get_configured_provider_id() -> str:
    return "yahoo"


def is_fallback_enabled() -> bool:
    return True


def resolve_provider(override_id: Optional[str] = None) -> Any:
    if override_id in ("yahoo", "twelve_data", "mock"):
        return PROVIDERS[override_id]
    return PROVIDERS[get_configured_provider_id()]


def get_providers_status() -> dict[str, Any]:
    active_id = get_configured_provider_id()
    fallback_enabled = is_fallback_enabled()
    av_key = os.getenv("ALPHA_VANTAGE_API_KEY", "").strip()

    catalog = [
        {
            "id": "yahoo",
            "name": "Yahoo Finance (Chart API / yfinance)",
            "category": "underlying",
            "nse_equity_format": "RELIANCE.NS, INFY.NS, TCS.NS",
            "nse_index_format": "^NSEI, ^NSEBANK, NIFTY_FIN_SERVICE.NS",
            "nse_supported": "Yes (unofficial delayed)",
            "options_chain_support": "No — .NS options chains are absent on Yahoo Finance.",
            "rate_limits": "Unofficial; subject to IP throttling (local limiter: 60/min).",
            "subscription_notes": "Free for research/personal exploration; unofficial terms.",
            "configured": yahoo_provider.is_configured(),
            "active": active_id == "yahoo",
        },
        {
            "id": "twelve_data",
            "name": "Twelve Data REST API",
            "category": "underlying",
            "nse_equity_format": "symbol=RELIANCE&exchange=NSE",
            "nse_index_format": "Index symbology via /symbol_search (plan-gated)",
            "nse_supported": "Limited / plan-dependent",
            "options_chain_support": "Not supported for NSE F&O option chains.",
            "rate_limits": "Basic free tier: 8 credits/min, 800 credits/day.",
            "subscription_notes": "Requires TWELVE_DATA_API_KEY; free tier is EOD/delayed for NSE.",
            "configured": twelve_data_provider.is_configured(),
            "active": active_id == "twelve_data",
        },
        {
            "id": "alpha_vantage",
            "name": "Alpha Vantage",
            "category": "underlying",
            "nse_equity_format": "RELIANCE.BSE / NSE unstable",
            "nse_index_format": "NIFTY 50 index not natively supported",
            "nse_supported": "Unstable / partial",
            "options_chain_support": "US equities only (no NSE F&O options).",
            "rate_limits": "Free tier: 25 requests/day (strict cap).",
            "subscription_notes": "Evaluated & excluded as primary NSE feed due to index gaps & quota.",
            "configured": bool(av_key),
            "active": False,
        },
        {
            "id": "mock",
            "name": "MockMarketDataProvider (Simulated)",
            "category": "underlying",
            "nse_equity_format": "MOCK:RELIANCE",
            "nse_index_format": "MOCK:NIFTY, MOCK:BANKNIFTY",
            "nse_supported": "Simulated only",
            "options_chain_support": "Paired with SimulatedOptionsChainProvider (BSM).",
            "rate_limits": "Unlimited (local deterministic generator).",
            "subscription_notes": "Used only when explicitly chosen or as a labeled fallback.",
            "configured": True,
            "active": active_id == "mock",
        },
        {
            "id": "nse_direct",
            "name": "NSE India Direct Website Endpoint",
            "category": "options_chain",
            "nse_equity_format": "Internal web API (unauthenticated)",
            "nse_index_format": "/api/option-chain-indices?symbol=NIFTY",
            "nse_supported": "Blocked by ToS",
            "options_chain_support": "ToS prohibits automated scraping; WAF/Cloudflare blocks bots.",
            "rate_limits": "Aggressive blocking without official vendor agreement.",
            "subscription_notes": "Legal live access requires NSE Data & Analytics (DotEx) license.",
            "configured": False,
            "active": False,
        },
        {
            "id": "broker_apis",
            "name": "SEBI-Registered Broker APIs (Upstox / DhanHQ / Kite)",
            "category": "options_chain",
            "nse_equity_format": "Exchange instrument tokens",
            "nse_index_format": "Dedicated option-chain REST/WebSocket APIs",
            "nse_supported": "Authorized brokers only",
            "options_chain_support": "Full live chain: expiry, strikes, LTP, bid/ask, OI, volume, Greeks.",
            "rate_limits": "Per-broker (e.g., DhanHQ 1 req/3s per chain config).",
            "subscription_notes": "Requires valid client UCC, API subscription & daily OAuth token refresh.",
            "configured": False,
            "active": False,
        },
    ]

    return {
        "active_provider": active_id,
        "fallback_enabled": fallback_enabled,
        "fallback_provider": "mock",
        "cache_ttl_seconds": int(QUOTE_CACHE_TTL_S),
        "provider_configs": [
            {
                "id": "yahoo",
                "name": yahoo_provider.display_name,
                "configured": yahoo_provider.is_configured(),
                "rate_limit_per_min": yahoo_provider.rate_limit_per_min,
                "requires_api_key": yahoo_provider.requires_api_key,
            },
            {
                "id": "twelve_data",
                "name": twelve_data_provider.display_name,
                "configured": twelve_data_provider.is_configured(),
                "rate_limit_per_min": twelve_data_provider.rate_limit_per_min,
                "requires_api_key": twelve_data_provider.requires_api_key,
            },
            {
                "id": "mock",
                "name": mock_provider.display_name,
                "configured": mock_provider.is_configured(),
                "rate_limit_per_min": mock_provider.rate_limit_per_min,
                "requires_api_key": mock_provider.requires_api_key,
            },
        ],
        "catalog": catalog,
        "options_chain_mode": "simulated_bsm",
        "options_chain_note": (
            "Live NSE option chains are not fetched by scraping. SimulatedOptionsChainProvider "
            "generates theoretical prices and Greeks via Python 3.11 Black-Scholes-Merton."
        ),
    }


async def get_market_quote(
    raw_symbol: str,
    *,
    provider_override: Optional[str] = None,
    skip_cache: bool = False,
    allow_fallback: Optional[bool] = None,
) -> tuple[dict[str, Any], bool]:
    instrument = resolve_instrument(raw_symbol)
    provider = resolve_provider(provider_override)
    fallback_allowed = is_fallback_enabled() if allow_fallback is None else allow_fallback
    cache_key = f"quote:{provider.id}:{instrument['symbol']}"

    if not skip_cache:
        cached = app_cache.get(cache_key)
        if cached is not None:
            return cached, True

    quote_data = await provider.get_quote(instrument)

    if quote_data["data_status"] == "error" and fallback_allowed and provider.id != "mock":
        primary_err = quote_data.get("error") or f"{provider.display_name} failed."
        sim = await mock_provider.get_quote(instrument)
        quote_data = {
            **sim,
            "source": f"Simulated fallback (primary {provider.id} failed)",
            "data_status": "degraded",
            "feed_type": "simulated",
            "fallback_used": True,
            "error": primary_err,
            "warnings": [
                f"Primary provider error ({provider.display_name}): {primary_err}",
                "SIMULATED FALLBACK ACTIVE — Prices below are synthetic reference baselines, NOT real exchange data.",
            ],
        }

    ttl = QUOTE_CACHE_TTL_S if quote_data["data_status"] == "ok" else ERROR_CACHE_TTL_S
    app_cache.set(cache_key, quote_data, ttl)
    return quote_data, False


async def get_historical_series(
    raw_symbol: str,
    range_str: str = "3mo",
    *,
    provider_override: Optional[str] = None,
    skip_cache: bool = False,
    allow_fallback: Optional[bool] = None,
) -> tuple[dict[str, Any], bool]:
    instrument = resolve_instrument(raw_symbol)
    provider = resolve_provider(provider_override)
    fallback_allowed = is_fallback_enabled() if allow_fallback is None else allow_fallback
    cache_key = f"history:{provider.id}:{instrument['symbol']}:{range_str}"

    if not skip_cache:
        cached = app_cache.get(cache_key)
        if cached is not None:
            return cached, True

    series = await provider.get_historical(instrument, range_str)

    if series["data_status"] == "error" and fallback_allowed and provider.id != "mock":
        primary_err = series.get("error") or f"{provider.display_name} historical fetch failed."
        sim = await mock_provider.get_historical(instrument, range_str)
        series = {
            **sim,
            "source": f"Simulated fallback (primary {provider.id} failed)",
            "data_status": "degraded",
            "feed_type": "simulated",
            "fallback_used": True,
            "error": primary_err,
            "warnings": [
                f"Primary provider error ({provider.display_name}): {primary_err}",
                "SIMULATED FALLBACK HISTORY — Synthetic OHLC bars shown because the upstream API failed.",
            ],
        }

    ttl = HISTORY_CACHE_TTL_S if series["data_status"] == "ok" else ERROR_CACHE_TTL_S
    app_cache.set(cache_key, series, ttl)
    return series, False


async def get_options_chain(
    raw_symbol: str,
    *,
    dte: int = 7,
    strikes_each_side: int = 7,
    provider_override: Optional[str] = None,
    skip_cache: bool = False,
) -> tuple[dict[str, Any], bool]:
    instrument = resolve_instrument(raw_symbol)
    bounded_dte = min(180, max(1, int(round(dte))))
    bounded_strikes = min(10, max(3, int(round(strikes_each_side))))
    provider_id = resolve_provider(provider_override).id
    cache_key = f"chain:{provider_id}:{instrument['symbol']}:{bounded_dte}:{bounded_strikes}"

    if not skip_cache:
        cached = app_cache.get(cache_key)
        if cached is not None:
            return cached, True

    quote_data, _ = await get_market_quote(
        instrument["symbol"],
        provider_override=provider_override,
        allow_fallback=True,
    )
    spot = quote_data["price"] if (quote_data.get("price") and quote_data["price"] > 0) else instrument["fallback_reference_spot"]
    hv = quote_data.get("historical_volatility_pct")
    vix = quote_data.get("india_vix")

    if isinstance(hv, (int, float)) and 8 <= hv <= 80:
        base_iv_pct = round2((hv + (vix if isinstance(vix, (int, float)) else instrument["default_iv_pct"])) / 2.0)
    elif isinstance(vix, (int, float)) and 8 <= vix <= 60 and "NIFTY" in instrument["symbol"]:
        base_iv_pct = round2(vix)
    else:
        base_iv_pct = float(instrument["default_iv_pct"])

    chain = await options_chain_provider.get_option_chain(
        instrument=instrument,
        spot=float(spot),
        spot_source=quote_data["source"],
        spot_feed_type=quote_data["feed_type"],
        base_iv_pct=base_iv_pct,
        dte=bounded_dte,
        strikes_each_side=bounded_strikes,
    )
    app_cache.set(cache_key, chain, CHAIN_CACHE_TTL_S)
    return chain, False


async def get_market_snapshot(
    raw_symbol: str,
    *,
    manual_spot: Optional[float] = None,
    manual_iv_pct: Optional[float] = None,
    skip_cache: bool = False,
    provider_override: Optional[str] = None,
) -> tuple[dict[str, Any], bool]:
    instrument = resolve_instrument(raw_symbol)
    has_manual_override = (manual_spot is not None and manual_spot > 0) or (
        manual_iv_pct is not None and manual_iv_pct > 0
    )

    if manual_spot is not None and manual_spot > 0:
        spot = round2(manual_spot)
        default_iv_pct = round2(manual_iv_pct) if (manual_iv_pct is not None and manual_iv_pct > 0) else instrument["default_iv_pct"]
        return {
            "symbol": instrument["symbol"],
            "yahoo_ticker": instrument["yahoo_ticker"],
            "lot_size": instrument["lot_size"],
            "strike_step": instrument["strike_step"],
            "spot": spot,
            "previous_close": None,
            "change_pct": None,
            "currency": "INR",
            "realized_vol_pct": None,
            "india_vix": None,
            "default_iv_used_pct": default_iv_pct,
            "source": "Manual user override",
            "provenance": "unavailable_manual_baseline",
            "is_live_option_chain": False,
            "option_pricing_note": (
                "Option premiums and Greeks are calculated deterministically using Python 3.11 "
                "Black-Scholes-Merton theoretical model (not live exchange bid/ask quotes)."
            ),
            "as_of": datetime.now(timezone.utc).isoformat(),
            "market_context": f"Manual spot override {spot:,.2f} for {instrument['name']}.",
            "citations": [],
            "warnings": ["Spot price was explicitly overridden by the user."],
            "provider_id": "mock",
            "data_status": "ok",
            "feed_type": "simulated",
            "open": None,
            "high": None,
            "low": None,
            "change": None,
            "volume": None,
            "fallback_used": False,
            "error": None,
        }, False

    quote_data, cache_hit = await get_market_quote(
        instrument["symbol"],
        provider_override=provider_override,
        skip_cache=skip_cache or has_manual_override,
        allow_fallback=True,
    )

    is_delayed_feed = (
        quote_data["data_status"] == "ok"
        and quote_data["feed_type"] == "delayed"
        and not quote_data["fallback_used"]
    )
    spot = quote_data["price"] if quote_data.get("price") is not None else instrument["fallback_reference_spot"]

    hv = quote_data.get("historical_volatility_pct")
    vix = quote_data.get("india_vix")
    if manual_iv_pct is not None and manual_iv_pct > 0:
        default_iv_pct = round2(manual_iv_pct)
    elif isinstance(hv, (int, float)) and 8 <= hv <= 80:
        default_iv_pct = round2((hv + (vix if isinstance(vix, (int, float)) else instrument["default_iv_pct"])) / 2.0)
    elif isinstance(vix, (int, float)) and 8 <= vix <= 60 and "NIFTY" in instrument["symbol"]:
        default_iv_pct = round2(vix)
    else:
        default_iv_pct = float(instrument["default_iv_pct"])

    if is_delayed_feed:
        chg_pct = quote_data.get("change_pct")
        chg_str = f" ({'+' if chg_pct >= 0 else ''}{chg_pct:.2f}% vs prev close)" if chg_pct is not None else ""
        hv_str = f"30D realized vol: {hv:.1f}%." if isinstance(hv, (int, float)) else ""
        vix_str = f"India VIX: {vix:.2f}." if isinstance(vix, (int, float)) else ""
        market_context = f"{instrument['name']} delayed spot {spot:,.2f}{chg_str}. {hv_str} {vix_str}".strip()
    else:
        market_context = (
            f"{quote_data['source']} spot {spot:,.2f} for {instrument['name']} "
            f"({str(quote_data['feed_type']).upper()} — NOT live exchange data)."
        )

    citations = (
        [
            {
                "title": f"Yahoo Finance Chart API ({instrument['yahoo_ticker']})",
                "url": f"https://finance.yahoo.com/quote/{quote(instrument['yahoo_ticker'], safe='')}",
            }
        ]
        if (is_delayed_feed and quote_data["provider_id"] == "yahoo")
        else []
    )

    snapshot = {
        "symbol": instrument["symbol"],
        "yahoo_ticker": instrument["yahoo_ticker"],
        "lot_size": instrument["lot_size"],
        "strike_step": instrument["strike_step"],
        "spot": spot,
        "previous_close": quote_data.get("previous_close"),
        "change_pct": quote_data.get("change_pct"),
        "currency": quote_data["currency"],
        "realized_vol_pct": hv,
        "india_vix": vix,
        "default_iv_used_pct": default_iv_pct,
        "source": quote_data["source"],
        "provenance": "live_delayed_feed" if is_delayed_feed else "unavailable_manual_baseline",
        "is_live_option_chain": False,
        "option_pricing_note": (
            "Option premiums and Greeks are calculated deterministically using Python 3.11 "
            "Black-Scholes-Merton theoretical model (not live exchange bid/ask quotes)."
        ),
        "as_of": quote_data["timestamp"],
        "market_context": market_context,
        "citations": citations,
        "warnings": quote_data.get("warnings", []),
        "provider_id": quote_data["provider_id"],
        "data_status": quote_data["data_status"],
        "feed_type": quote_data["feed_type"],
        "open": quote_data.get("open"),
        "high": quote_data.get("high"),
        "low": quote_data.get("low"),
        "change": quote_data.get("change"),
        "volume": quote_data.get("volume"),
        "fallback_used": quote_data["fallback_used"],
        "error": quote_data.get("error"),
    }
    return snapshot, cache_hit
