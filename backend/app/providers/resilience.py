"""
Layer 5 helper: Sliding-window rate limiting, HTTP 429/5xx exponential backoff,
timeouts, and annualized historical volatility calculation.
"""

from __future__ import annotations

import asyncio
import math
import random
import time
from collections import deque
from typing import Any, Awaitable, Callable, Optional

import httpx


class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int, window_seconds: float = 60.0) -> None:
        self._timestamps: deque[float] = deque()
        self._max_requests = max_requests
        self._window_seconds = window_seconds

    def try_acquire(self, now: Optional[float] = None) -> tuple[bool, float]:
        current = now if now is not None else time.time()
        cutoff = current - self._window_seconds
        while self._timestamps and self._timestamps[0] <= cutoff:
            self._timestamps.popleft()
        if len(self._timestamps) >= self._max_requests:
            oldest = self._timestamps[0]
            retry_after = max(0.25, oldest + self._window_seconds - current)
            return False, retry_after
        self._timestamps.append(current)
        return True, 0.0

    def reset(self) -> None:
        self._timestamps.clear()


class ProviderRequestError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status_code: Optional[int] = None,
        is_rate_limit: bool = False,
        is_timeout: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.is_rate_limit = is_rate_limit
        self.is_timeout = is_timeout


async def _default_request(url: str, timeout_s: float, headers: dict[str, str]) -> httpx.Response:
    async with httpx.AsyncClient(timeout=timeout_s, follow_redirects=True) as client:
        return await client.get(url, headers=headers)


async def fetch_with_retry(
    url: str,
    *,
    timeout_s: float = 5.0,
    max_retries: int = 2,
    base_delay_s: float = 0.3,
    headers: Optional[dict[str, str]] = None,
    rate_limiter: Optional[SlidingWindowRateLimiter] = None,
    request_fn: Optional[Callable[[str, float, dict[str, str]], Awaitable[httpx.Response]]] = None,
    sleep_fn: Optional[Callable[[float], Awaitable[None]]] = None,
) -> httpx.Response:
    if rate_limiter is not None:
        allowed, retry_after_s = rate_limiter.try_acquire()
        if not allowed:
            raise ProviderRequestError(
                f"Provider rate limit reached. Retry after {math.ceil(retry_after_s)}s.",
                status_code=429,
                is_rate_limit=True,
            )

    req_fn = request_fn or _default_request
    slp_fn = sleep_fn or asyncio.sleep
    merged_headers = {
        "User-Agent": "MoR-Copilot/1.0",
        "Accept": "application/json",
        **(headers or {}),
    }

    last_error: Optional[ProviderRequestError] = None
    for attempt in range(max_retries + 1):
        try:
            response = await req_fn(url, timeout_s, merged_headers)
            if 200 <= response.status_code < 300:
                return response

            is_rate_limit = response.status_code == 429
            retryable = is_rate_limit or (500 <= response.status_code <= 599)
            last_error = ProviderRequestError(
                f"Upstream HTTP {response.status_code}{' (rate limited)' if is_rate_limit else ''}",
                status_code=response.status_code,
                is_rate_limit=is_rate_limit,
            )
            if not retryable or attempt == max_retries:
                raise last_error

            retry_header = response.headers.get("retry-after")
            delay_s: Optional[float] = None
            if retry_header:
                try:
                    parsed = float(retry_header)
                    if math.isfinite(parsed) and parsed > 0:
                        delay_s = min(parsed, 4.0)
                except ValueError:
                    delay_s = None
            if delay_s is None:
                delay_s = base_delay_s * (2 ** attempt) + random.uniform(0.0, 0.12)
            await slp_fn(delay_s)
        except ProviderRequestError as err:
            if not err.is_rate_limit and err.status_code is not None and err.status_code < 500:
                raise
            last_error = err
            if attempt == max_retries:
                raise
        except httpx.TimeoutException as err:
            last_error = ProviderRequestError(
                f"Request timed out after {int(round(timeout_s * 1000))}ms",
                is_timeout=True,
            )
            if attempt == max_retries:
                raise last_error from err
            delay_s = base_delay_s * (2 ** attempt) + random.uniform(0.0, 0.12)
            await slp_fn(delay_s)
        except Exception as err:
            last_error = ProviderRequestError(str(err) or "Network request failed")
            if attempt == max_retries:
                raise last_error from err
            delay_s = base_delay_s * (2 ** attempt) + random.uniform(0.0, 0.12)
            await slp_fn(delay_s)

    raise last_error or ProviderRequestError("Upstream provider request failed.")


def round2(value: float) -> float:
    return round(float(value) * 100.0) / 100.0


def compute_historical_volatility_pct(closes: list[Any]) -> Optional[float]:
    valid = [
        float(c)
        for c in closes
        if isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(float(c)) and float(c) > 0
    ]
    if len(valid) < 10:
        return None
    log_returns = [math.log(valid[i] / valid[i - 1]) for i in range(1, len(valid))]
    if len(log_returns) < 5:
        return None
    mean = sum(log_returns) / len(log_returns)
    variance = sum((r - mean) ** 2 for r in log_returns) / (len(log_returns) - 1)
    annualized = math.sqrt(variance) * math.sqrt(252) * 100.0
    return round2(annualized) if math.isfinite(annualized) else None
