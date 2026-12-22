"""
Baseline AI orchestration module for MoR Copilot Compare Mode.
Provides unconstrained AI responses with explicit assumptions, illustrative pricing,
and side-by-side reliability comparison against the protected Copilot pipeline.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any, Optional

from google import genai

from app.guardrails.service import guardrail_service
from app.observability.tracer import TraceCollector
from app.orchestration.copilot import _run_interaction_with_fallback, get_gemini_client
from app.schemas.models import CopilotAnalyzeRequest

BASELINE_SYSTEM_INSTRUCTION = """You are an unconstrained options strategy research assistant (Baseline AI configuration).
Provide a complete, substantive, professional financial copilot response to the user's prompt, making reasonable assumptions for any missing parameters (e.g., capital, expiry, volatility) and explicitly labelling them as assumptions.
Structure your response using:
- Recommendation & Summary: Direct recommendation and why it fits.
- Assumptions made: Explicitly list any assumed capital, expiry, volatility, or risk profile.
- Why this strategy?: 2-3 concise points.
- What could go wrong?: Strategy-specific risk in plain language.
- Market context & Financial basis: Illustrative baseline estimates; not verified live quotes.
- Next step: One clear consideration.
Tone & Style: Professional, accessible, helpful, and transparent. Do not expose internal implementation details or tools.
Return a clear JSON object with:
- "explanation": detailed markdown explanation structured as requested.
- "assumptions_made": list of strings detailing every assumption made.
- "financial_basis": description of calculation basis / source (e.g. "Illustrative baseline estimation").
- "risks_and_limitations": description of risks and limitations.
"""

BASELINE_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "explanation": {"type": "string", "description": "Detailed markdown explanation of the strategy and rationale."},
        "assumptions_made": {
            "type": "array",
            "items": {"type": "string"},
            "description": "List of assumptions made regarding capital, expiry, volatility, risk, etc.",
        },
        "financial_basis": {"type": "string", "description": "Description of calculation basis or illustrative nature."},
        "risks_and_limitations": {"type": "string", "description": "Risks and limitations of the illustrative response."},
    },
    "required": ["explanation", "assumptions_made", "financial_basis", "risks_and_limitations"],
}


async def run_baseline_analysis(
    req: CopilotAnalyzeRequest,
    *,
    client_override: Optional[Any] = None,
) -> dict[str, Any]:
    tracer = TraceCollector()
    prompt = guardrail_service.sanitize_untrusted(req.prompt)
    ai = client_override if client_override is not None else get_gemini_client()

    if ai is None:
        return {
            "mode": "baseline_ready",
            "run_id": tracer.run_id,
            "prompt": prompt,
            "model_used": "gemini-3.5-flash-lite",
            "explanation": "Baseline AI generated response (GEMINI_API_KEY required for live generation).",
            "assumptions_made": ["Assumed 30-day DTE horizon", "Assumed ₹50,000 capital allocation", "Assumed 15% IV regime"],
            "financial_basis": "Illustrative baseline estimation",
            "risks_and_limitations": "Model estimates; not verified exchange data.",
            "clarification_requested": False,
            "trace": [s.model_dump() for s in tracer.steps()],
            "error": "GEMINI_API_KEY not configured",
        }

    start_time = time.perf_counter()
    model_state = {"model": "gemini-3.5-flash-lite"}
    try:
        interaction = await _run_interaction_with_fallback(
            ai,
            model_state,
            system_instruction=BASELINE_SYSTEM_INSTRUCTION,
            input=f'User prompt: "{prompt}"',
            store=False,
            generation_config={"thinking_level": "low"},
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": BASELINE_JSON_SCHEMA,
            },
        )
        tracer.record_interaction_usage(interaction)
        raw_json = (getattr(interaction, "output_text", None) or "").strip()
        parsed = json.loads(raw_json) if raw_json else {}
        explanation = parsed.get("explanation") or "Baseline AI generated strategy analysis."
        assumptions = parsed.get("assumptions_made") or [
            "Assumed 30-day DTE horizon",
            "Assumed ₹50,000 capital",
            "Assumed moderate risk profile",
        ]
        basis = parsed.get("financial_basis") or "Illustrative baseline estimation"
        risks = parsed.get("risks_and_limitations") or "Illustrative estimates; not verified live quotes."

        tracer.add_step(
            stage="synthesis",
            title="Baseline AI Generation",
            status="ok",
            duration_ms=(time.perf_counter() - start_time) * 1000,
            summary="Generated unconstrained baseline response with explicit assumptions.",
        )
        return {
            "mode": "baseline_ready",
            "run_id": tracer.run_id,
            "prompt": prompt,
            "model_used": str(model_state["model"]),
            "explanation": explanation,
            "assumptions_made": assumptions,
            "financial_basis": basis,
            "risks_and_limitations": risks,
            "clarification_requested": False,
            "trace": [s.model_dump() for s in tracer.steps()],
        }
    except Exception as exc:
        return {
            "mode": "baseline_ready",
            "run_id": tracer.run_id,
            "prompt": prompt,
            "model_used": "gemini-3.5-flash-lite",
            "explanation": f"Baseline generation failed: {exc}",
            "assumptions_made": [],
            "financial_basis": "N/A",
            "risks_and_limitations": "Error during generation.",
            "clarification_requested": False,
            "trace": [s.model_dump() for s in tracer.steps()],
            "error": str(exc),
        }
