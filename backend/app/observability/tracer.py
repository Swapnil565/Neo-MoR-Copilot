"""
Layer 8: Structured execution tracer & observability collector for FastAPI backend.
Matches server/observability/tracer.ts including secret redaction and token accounting.
"""

from __future__ import annotations

import math
import secrets
import time
from datetime import datetime, timezone
from typing import Any, Optional

from app.guardrails.service import redact_secrets
from app.schemas.models import TraceStep

_REDACTED = {
    "apikey",
    "api_key",
    "gemini_api_key",
    "twelve_data_api_key",
    "alpha_vantage_api_key",
    "authorization",
    "token",
    "access_token",
    "secret",
    "secret_key",
    "password",
    "private_key",
}


def sanitize_for_trace(value: Any, depth: int = 0) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if depth > 4:
        return "[truncated]"
    if isinstance(value, str):
        scrubbed = redact_secrets(value)
        return scrubbed[:800] + "…" if len(scrubbed) > 800 else scrubbed
    if isinstance(value, list):
        out = [sanitize_for_trace(v, depth + 1) for v in value[:12]]
        if len(value) > 12:
            out.append(f"[+{len(value) - 12} more items]")
        return out
    if isinstance(value, dict):
        return {
            k: ("[REDACTED]" if str(k).lower() in _REDACTED else sanitize_for_trace(v, depth + 1))
            for k, v in value.items()
        }
    if hasattr(value, "model_dump"):
        return sanitize_for_trace(value.model_dump(), depth)
    return redact_secrets(str(value))


def _pick_finite_int(val: Any) -> Optional[int]:
    if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val)) and val >= 0:
        return int(round(val))
    return None


def _read_attr_or_key(obj: Any, *names: str) -> Any:
    for name in names:
        if isinstance(obj, dict) and name in obj and obj[name] is not None:
            return obj[name]
        if hasattr(obj, name):
            val = getattr(obj, name)
            if val is not None:
                return val
    return None


def extract_token_usage(interaction: Any) -> dict[str, Any]:
    if interaction is None:
        return {"input_tokens": None, "output_tokens": None, "total_tokens": None, "available": False}
    usage = _read_attr_or_key(interaction, "usage", "usage_metadata", "usageMetadata")
    if usage is None:
        return {"input_tokens": None, "output_tokens": None, "total_tokens": None, "available": False}

    inp = _pick_finite_int(
        _read_attr_or_key(usage, "input_tokens", "prompt_token_count", "promptTokenCount", "total_input_tokens")
    )
    out = _pick_finite_int(
        _read_attr_or_key(usage, "output_tokens", "candidates_token_count", "candidatesTokenCount", "total_output_tokens")
    )
    total = _pick_finite_int(
        _read_attr_or_key(usage, "total_tokens", "total_token_count", "totalTokenCount")
    )
    computed_total = total if total is not None else ((inp + out) if (inp is not None and out is not None) else None)
    available = inp is not None or out is not None or computed_total is not None
    return {
        "input_tokens": inp,
        "output_tokens": out,
        "total_tokens": computed_total,
        "available": available,
    }


def merge_token_usage(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    if not a.get("available") and not b.get("available"):
        return {"input_tokens": None, "output_tokens": None, "total_tokens": None, "available": False}
    inp = (
        (a.get("input_tokens") or 0) + (b.get("input_tokens") or 0)
        if (a.get("input_tokens") is not None or b.get("input_tokens") is not None)
        else None
    )
    out = (
        (a.get("output_tokens") or 0) + (b.get("output_tokens") or 0)
        if (a.get("output_tokens") is not None or b.get("output_tokens") is not None)
        else None
    )
    total = (
        (a.get("total_tokens") or 0) + (b.get("total_tokens") or 0)
        if (a.get("total_tokens") is not None or b.get("total_tokens") is not None)
        else ((inp + out) if (inp is not None and out is not None) else None)
    )
    return {
        "input_tokens": inp,
        "output_tokens": out,
        "total_tokens": total,
        "available": True,
    }


class TraceCollector:
    def __init__(self, run_id: Optional[str] = None, request_id: Optional[str] = None) -> None:
        self.run_id = run_id or f"run_{secrets.token_hex(6)}"
        self.request_id = request_id or f"req_{secrets.token_hex(6)}"
        self.timestamp = datetime.now(timezone.utc).isoformat()
        self._steps: list[TraceStep] = []
        self._tool_calls: list[dict[str, Any]] = []
        self._errors: list[str] = []
        self._token_usage: dict[str, Any] = {
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "available": False,
        }
        self._started = time.perf_counter()

    def add_step(
        self,
        *,
        stage: str,
        title: str,
        status: str,
        duration_ms: float,
        summary: str,
        payload: Any = None,
        output: Any = None,
    ) -> TraceStep:
        clean_summary = redact_secrets(summary)
        step = TraceStep(
            id=f"step_{len(self._steps) + 1}",
            stage=stage,  # type: ignore[arg-type]
            title=title,
            status=status,  # type: ignore[arg-type]
            duration_ms=max(0, int(round(duration_ms))),
            summary=clean_summary,
            payload=sanitize_for_trace(payload),
            output=sanitize_for_trace(output),
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
        self._steps.append(step)
        if status == "error":
            self._errors.append(f"{title}: {clean_summary}")
        return step

    def record_tool_call(
        self,
        *,
        id: Optional[str] = None,
        name: str,
        arguments: dict[str, Any],
        result_summary: str,
        result: Any = None,
        status: str = "ok",
        duration_ms: float = 0.0,
        error: Optional[str] = None,
    ) -> dict[str, Any]:
        clean_error = redact_secrets(error) if error else None
        record = {
            "id": id or f"tool_{len(self._tool_calls) + 1}",
            "name": name,
            "arguments": sanitize_for_trace(arguments) or {},
            "result_summary": redact_secrets(result_summary),
            "result": sanitize_for_trace(result),
            "status": status,
            "duration_ms": max(0, int(round(duration_ms))),
            "error": clean_error,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self._tool_calls.append(record)
        if clean_error:
            self._errors.append(f"Tool {name}: {clean_error}")
        return record

    def add_error(self, message: str) -> None:
        self._errors.append(redact_secrets(message))

    def record_interaction_usage(self, interaction: Any) -> None:
        extracted = extract_token_usage(interaction)
        self._token_usage = merge_token_usage(self._token_usage, extracted)

    def steps(self) -> list[TraceStep]:
        return list(self._steps)

    def tool_calls(self) -> list[dict[str, Any]]:
        return list(self._tool_calls)

    def errors(self) -> list[str]:
        return list(self._errors)

    def token_usage(self) -> dict[str, Any]:
        return dict(self._token_usage)

    def total_duration_ms(self) -> int:
        return max(0, int(round((time.perf_counter() - self._started) * 1000)))

    def build_observability_record(
        self,
        *,
        conversation_id: str,
        model_used: str,
        extracted_intent: Any = None,
        structured_output: Any = None,
        validation_status: str = "PASS",
        final_response: str = "",
    ) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "conversation_id": conversation_id,
            "timestamp": self.timestamp,
            "model_used": model_used,
            "extracted_intent": sanitize_for_trace(extracted_intent),
            "structured_output": sanitize_for_trace(structured_output),
            "tool_calls": self.tool_calls(),
            "validation_status": validation_status,
            "errors": self.errors(),
            "total_latency_ms": self.total_duration_ms(),
            "token_usage": self.token_usage(),
            "final_response": redact_secrets(final_response),
        }
