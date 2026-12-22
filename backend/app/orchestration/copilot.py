"""
Layer 2: FastAPI Gemini orchestration using the official google-genai SDK
Interactions API (store=False, thinking_level='low', bounded tool calling).
Complete parity with server/orchestration/copilot.ts.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import time
from datetime import datetime, timezone
from typing import Any, Optional

from google import genai

from app.engine.options_engine import stress_test, validate_intent, validate_strategy
from app.guardrails.service import (
    build_clarification_questions,
    build_disclaimer,
    detect_auto_execution_request,
    evaluate_guardrails,
    guardrail_service,
)
from app.observability.tracer import TraceCollector
from app.providers.market_data import get_market_snapshot, resolve_instrument
from app.repositories.sqlite_repo import SqliteRunRepository, run_repository
from app.schemas.models import (
    EXTRACTED_INTENT_JSON_SCHEMA,
    CopilotAnalyzeRequest,
    ExtractedIntent,
)
from app.tools.registry import (
    COPILOT_TOOL_DECLARATIONS,
    ToolExecutionContext,
    evaluate_named_strategy,
    execute_copilot_tool,
)

GEMINI_MODEL = "gemini-helium"
GEMINI_FALLBACK_MODEL = "gemini-3.5-flash-lite"
GEMINI_TIMEOUT_SECONDS = 25.0
MAX_AGENT_TURNS = 4
MAX_TOOL_CALLS = 6

_cached_client: Optional[genai.Client] = None
_cached_api_key: Optional[str] = None


class CopilotServiceError(Exception):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def get_gemini_client() -> Optional[genai.Client]:
    global _cached_client, _cached_api_key
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "MY_GEMINI_API_KEY":
        return None
    if _cached_client is None or _cached_api_key != api_key:
        _cached_client = genai.Client(
            api_key=api_key,
            http_options={
                "headers": {"User-Agent": "aistudio-build"},
                "retry_options": {"attempts": 1},
                "timeout": int(GEMINI_TIMEOUT_SECONDS * 1000),
            },
        )
        _cached_api_key = api_key
    return _cached_client


INTENT_SYSTEM_INSTRUCTION = """You are the structured intent-extraction stage of MoR Copilot, an independent options strategy research assistant for Indian equities and indices (NIFTY, BANKNIFTY, FINNIFTY, RELIANCE, HDFCBANK, INFY, TCS).
Extract ONLY explicitly stated parameters from the latest user message (do not guess missing fields).
Rules:
- Classify intent_type accurately:
  * "strategy_comparison": when comparing two or more strategies (e.g. "Compare a bull call spread and a bull put spread"). Populate strategy_preferences with ALL mentioned names.
  * "explain_concept": when asking to explain a strategy concept (e.g. "Explain an iron condor").
  * "scenario_analysis": when asking "what happens if the underlying falls 3%?" or similar price shock questions. Extract signed scenario_shock_pct (e.g. -3 or +5).
  * "parameter_update": when the user supplies a constraint like "My maximum capital allocation is ₹50,000." or "7 days".
  * "auto_execution_blocked": when asking to place/execute/fire/auto-trade a live order.
  * "strategy_recommendation": default for requesting strategy ideas.
- Convert INR shorthand cleanly ("50k" -> 50000, "1L"/"1 lakh" -> 100000).
- Map "weekly" to 7, "bi-weekly" to 14, "monthly" to 30 days.
- Supported outlooks: sideways, bullish, mildly_bullish, bearish, mildly_bearish, volatile, high_volatility, low_volatility, uncertain.
- Map "limited-risk"/"defined risk"/"capped loss" to "defined_risk".
- Do NOT compute premiums, payoffs, Greeks, or margins."""

SYNTHESIS_SYSTEM_INSTRUCTION = """You are MoR Copilot, an independent educational options strategy research assistant for Indian F&O markets.
Your job is to synthesize calculation results into a polished, scannable, professional financial copilot response.
Strict rules:
1. NEVER invent option premiums, payoffs, Greeks, PoP, or margins. Cite ONLY exact numbers returned by tool calls or provided context.
2. Structure your response clearly using:
   - Recommendation & Summary: Direct recommendation and why it fits.
   - Why this strategy?: 2-3 concise bullet points.
   - What could go wrong?: Strategy-specific risk in plain language.
   - Market context: Note spot, freshness, horizon, and that pricing is theoretical model-based.
   - Next step: One clear consideration or action.
3. Tone & Style: Use simple, direct language. Avoid technical jargon or implementation details (do NOT mention Python, Black-Scholes-Merton, deterministic engines, tool calls, or validation internals).
4. Never claim guaranteed profits or order execution."""


def _compute_missing_fields(intent: ExtractedIntent) -> list[str]:
    missing: list[str] = []
    if not intent.symbol:
        missing.append("symbol")
    if not intent.outlook:
        missing.append("outlook")
    if intent.horizon_days is None or intent.horizon_days <= 0:
        missing.append("horizon_days")
    if intent.max_capital_inr is None or intent.max_capital_inr <= 0:
        missing.append("max_capital_inr")
    if not intent.risk_profile:
        missing.append("risk_profile")
    return missing


def _empty_state(conversation_id: str) -> dict[str, Any]:
    return {
        "conversation_id": conversation_id,
        "symbol": None,
        "market_outlook": None,
        "time_horizon_days": None,
        "risk_preference": None,
        "capital_limit": None,
        "strategy_preferences": [],
        "additional_constraints": [],
        "active_strategy": None,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


_SHOCK_RX = re.compile(
    r"\b(falls?|drops?|down|declines?|crashes?|rises?|jumps?|up|gains?|moves?)\s+(?:by\s+)?([+-]?\d+(?:\.\d+)?)\s*%",
    re.I,
)


def _parse_shock_from_text(text: str) -> Optional[float]:
    m = _SHOCK_RX.search(text)
    if not m:
        return None
    direction = m.group(1).lower()
    mag = abs(float(m.group(2)))
    if mag == 0:
        return None
    if re.search(r"fall|drop|down|decline|crash", direction):
        return -mag
    return mag


def _interpolate_payoff(curve: list[dict[str, Any]], target_spot: float, key: str) -> float:
    if not curve:
        return 0.0
    if target_spot <= curve[0]["spot"]:
        return float(curve[0][key])
    if target_spot >= curve[-1]["spot"]:
        return float(curve[-1][key])
    for i in range(1, len(curve)):
        a = curve[i - 1]
        b = curve[i]
        if a["spot"] <= target_spot <= b["spot"]:
            span = b["spot"] - a["spot"]
            if span <= 0:
                return float(a[key])
            t = (target_spot - a["spot"]) / span
            return round((a[key] + t * (b[key] - a[key])) * 100.0) / 100.0
    return 0.0


def _step_to_dict(step: Any) -> dict[str, Any]:
    if isinstance(step, dict):
        return step
    if hasattr(step, "model_dump"):
        return step.model_dump(exclude_none=True)
    out: dict[str, Any] = {}
    for k in ("type", "id", "name", "arguments", "content", "call_id", "result"):
        if hasattr(step, k):
            val = getattr(step, k)
            if val is not None:
                out[k] = val
    return out


async def _run_interaction(ai: Any, **kwargs: Any) -> Any:
    return await asyncio.wait_for(
        asyncio.to_thread(ai.interactions.create, **kwargs),
        timeout=GEMINI_TIMEOUT_SECONDS + 5.0,
    )


def _is_fallback_eligible_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in (
            "429",
            "too_many_requests",
            "rate limit",
            "resource_exhausted",
            "503",
            "service_unavailable",
        )
    )


async def _run_interaction_with_fallback(
    ai: Any,
    model_state: dict[str, Any],
    **kwargs: Any,
) -> Any:
    model = str(model_state.get("model") or GEMINI_MODEL)
    try:
        return await _run_interaction(ai, model=model, **kwargs)
    except Exception as exc:
        if model == GEMINI_MODEL and GEMINI_FALLBACK_MODEL != model and _is_fallback_eligible_error(exc):
            model_state["model"] = GEMINI_FALLBACK_MODEL
            model_state["fallback_reason"] = str(exc)[:240]
            return await _run_interaction(ai, model=GEMINI_FALLBACK_MODEL, **kwargs)
        raise


async def run_copilot_analysis(
    req: CopilotAnalyzeRequest,
    *,
    repo: Optional[SqliteRunRepository] = None,
    client_override: Optional[Any] = None,
) -> dict[str, Any]:
    repo = repo or run_repository
    tracer = TraceCollector()
    raw_prompt = req.prompt if isinstance(req.prompt, str) else ""
    prompt = guardrail_service.sanitize_untrusted(raw_prompt)

    conversation_id = (
        req.conversation_id
        if (req.conversation_id and re.match(r"^conv_[a-f0-9]{4,32}$", req.conversation_id, re.I))
        else f"conv_{secrets.token_hex(6)}"
    )
    existing_conv = repo.get_conversation(conversation_id)
    state: dict[str, Any] = (existing_conv or {}).get("state") or _empty_state(conversation_id)
    prior_turns: list[dict[str, Any]] = (existing_conv or {}).get("turns") or []

    explicit_symbol = req.overrides.symbol if req.overrides else None

    tracer.add_step(
        stage="request",
        title="REQUEST RECEIVED",
        status="ok",
        duration_ms=0,
        summary=f"Conversation {conversation_id} · Request {tracer.request_id}",
        payload={
            "prompt": guardrail_service.redact_secrets(prompt),
            "has_overrides": req.overrides is not None,
            "manual_spot": req.manual_spot,
        },
    )

    # Stage 1: Centralized 6-layer pre-flight screen BEFORE calling Gemini
    pre_start = time.perf_counter()
    pre_flight = guardrail_service.screen_pre_flight(raw_prompt, explicit_symbol)
    auto_exec_flagged = detect_auto_execution_request(prompt)
    tracer.add_step(
        stage="guardrail",
        title="PRE-FLIGHT GUARDRAIL CHECK",
        status="blocked" if pre_flight.blocked else ("warn" if pre_flight.report.warned > 0 else "ok"),
        duration_ms=(time.perf_counter() - pre_start) * 1000,
        summary=(
            f"Blocked before LLM invocation: {pre_flight.reason or 'policy violation'}"
            if pre_flight.blocked
            else "Passed pre-flight input, execution-safety, profit-guarantee, and prompt-injection checks."
        ),
        output={
            "overall_status": pre_flight.report.overall_status,
            "passed": pre_flight.report.passed,
            "warned": pre_flight.report.warned,
            "blocked": pre_flight.report.blocked,
        },
    )

    if pre_flight.blocked:
        blocked_intent = ExtractedIntent(
            intent_type="auto_execution_blocked" if auto_exec_flagged else "strategy_recommendation",
            symbol=explicit_symbol.upper().strip() if explicit_symbol else None,
            requests_auto_execution=auto_exec_flagged,
            confidence_notes="Short-circuited by pre-flight GuardrailService before LLM call.",
        )
        explanation_text = (
            f"Request blocked by MoR Copilot GuardrailService: "
            f"{pre_flight.reason or 'One or more safety or validation rules triggered.'} "
            "MoR Copilot is a read-only analytical prototype using supported NSE instruments only."
        )
        redacted_prompt = guardrail_service.redact_secrets(prompt)
        response: dict[str, Any] = {
            "mode": "blocked_request",
            "run_id": tracer.run_id,
            "conversation_id": conversation_id,
            "intent_type": blocked_intent.intent_type,
            "prompt": redacted_prompt,
            "model_used": GEMINI_MODEL,
            "intent": blocked_intent.model_dump(),
            "clarifications": [],
            "market": None,
            "recommended_strategy": None,
            "candidates": [],
            "conversation_state": state,
            "explanation": explanation_text,
            "guardrails": pre_flight.report.model_dump(),
            "trace": [s.model_dump() for s in tracer.steps()],
            "observability": tracer.build_observability_record(
                conversation_id=conversation_id,
                model_used=GEMINI_MODEL,
                extracted_intent=blocked_intent.model_dump(),
                structured_output=blocked_intent.model_dump(),
                validation_status=pre_flight.report.overall_status,
                final_response=explanation_text,
            ),
            "disclaimer": build_disclaimer(),
        }
        repo.save_run(response, tracer.total_duration_ms())
        repo.save_conversation(
            {
                "conversation_id": conversation_id,
                "state": state,
                "turns": [
                    *prior_turns,
                    {
                        "id": tracer.run_id,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "user_prompt": redacted_prompt,
                        "response": response,
                    },
                ],
            }
        )
        return response

    ai = client_override if client_override is not None else get_gemini_client()
    if ai is None:
        raise CopilotServiceError(
            "GEMINI_API_KEY is not configured on the server. Set GEMINI_API_KEY in Settings > Secrets "
            "to enable AI intent extraction and tool orchestration (Strategy Lab Python pricing works without it).",
            503,
        )

    model_state: dict[str, Any] = {"model": GEMINI_MODEL, "fallback_reason": None}

    # Stage 2: Gemini Structured Intent Extraction (context-aware with store=False)
    intent_start = time.perf_counter()
    active_strat = (state.get("active_strategy") or {}).get("strategy_name")
    prior_context_line = (
        f"Active conversation context: underlying={state.get('symbol') or 'none'}, "
        f"outlook={state.get('market_outlook') or 'none'}, "
        f"horizon_days={state.get('time_horizon_days') or 'none'}, "
        f"capital_limit={state.get('capital_limit') or 'none'}, "
        f"risk_preference={state.get('risk_preference') or 'none'}, "
        f"active_strategy={active_strat or 'none'}."
        if existing_conv
        else "New conversation (no prior context)."
    )

    try:
        intent_interaction = await _run_interaction_with_fallback(
            ai,
            model_state,
            system_instruction=INTENT_SYSTEM_INSTRUCTION,
            input=f'{prior_context_line}\nLatest user message: "{prompt}"',
            store=False,
            generation_config={"thinking_level": "low"},
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": EXTRACTED_INTENT_JSON_SCHEMA,
            },
        )
        tracer.record_interaction_usage(intent_interaction)
        raw_json = (getattr(intent_interaction, "output_text", None) or "").strip()
        if not raw_json:
            raise CopilotServiceError("Gemini returned an empty structured intent response.", 502)
        parsed_dict = json.loads(raw_json)
        if not isinstance(parsed_dict, dict):
            raise CopilotServiceError("Structured intent JSON must be an object.", 502)
        extracted = ExtractedIntent.model_validate({"_strict_llm": True, **parsed_dict})
    except CopilotServiceError:
        raise
    except Exception as exc:
        status = 429 if _is_fallback_eligible_error(exc) and "429" in str(exc) else 502
        raise CopilotServiceError(f"Gemini API error during intent extraction: {exc}", status) from exc

    # Merge explicit clarification overrides
    if req.overrides:
        if req.overrides.symbol:
            extracted.symbol = req.overrides.symbol.upper().strip()
        if req.overrides.outlook:
            extracted.outlook = req.overrides.outlook
        if req.overrides.horizon_days is not None:
            extracted.horizon_days = req.overrides.horizon_days
        if req.overrides.max_capital_inr is not None:
            extracted.max_capital_inr = req.overrides.max_capital_inr
        if req.overrides.risk_profile:
            extracted.risk_profile = req.overrides.risk_profile

    intent_type = (
        "auto_execution_blocked"
        if auto_exec_flagged
        else (extracted.intent_type or "strategy_recommendation")
    )

    # Carry over known parameters from conversation state when latest message omits them
    if not extracted.symbol and state.get("symbol"):
        extracted.symbol = state["symbol"]
    if not extracted.outlook and state.get("market_outlook") and intent_type != "explain_concept":
        extracted.outlook = state["market_outlook"]
    if extracted.horizon_days is None and state.get("time_horizon_days") is not None:
        extracted.horizon_days = state["time_horizon_days"]
    if extracted.max_capital_inr is None and state.get("capital_limit") is not None:
        extracted.max_capital_inr = state["capital_limit"]
    if not extracted.risk_profile and state.get("risk_preference"):
        extracted.risk_profile = state["risk_preference"]
    if intent_type == "scenario_analysis" and extracted.scenario_shock_pct is None:
        extracted.scenario_shock_pct = _parse_shock_from_text(prompt)

    extracted.intent_type = intent_type  # type: ignore[assignment]
    extracted.requests_auto_execution = extracted.requests_auto_execution or auto_exec_flagged

    tracer.add_step(
        stage="intent",
        title="2. Gemini Structured Intent Extraction",
        status="blocked" if extracted.requests_auto_execution else "ok",
        duration_ms=(time.perf_counter() - intent_start) * 1000,
        summary=f"[{intent_type}] {extracted.confidence_notes or 'Extracted structured intent.'}",
        payload={"prompt": prompt, "prior_context": prior_context_line},
        output=extracted.model_dump(),
    )

    # Stage 3: Independent Python Validation of Extracted Intent
    py_val_start = time.perf_counter()
    try:
        py_val = await asyncio.to_thread(
            validate_intent,
            {
                "underlying": extracted.symbol,
                "market_outlook": extracted.outlook,
                "time_horizon_days": extracted.horizon_days,
                "capital_limit": extracted.max_capital_inr,
                "risk_preference": extracted.risk_profile,
                "scenario_shock_pct": extracted.scenario_shock_pct,
            },
        )
        norm = py_val["normalized"]
        extracted.symbol = norm["underlying"]
        extracted.outlook = norm["market_outlook"]
        extracted.horizon_days = norm["time_horizon_days"]
        extracted.max_capital_inr = norm["capital_limit"]
        extracted.risk_profile = norm["risk_preference"]
        extracted.scenario_shock_pct = norm["scenario_shock_pct"]
    except Exception as exc:
        py_val = {"valid": False, "errors": [str(exc) or "Python intent validation failed"], "warnings": []}

    tracer.add_step(
        stage="validation",
        title="INTENT VALIDATION",
        status="ok" if (py_val["valid"] and not py_val.get("warnings")) else "warn",
        duration_ms=(time.perf_counter() - py_val_start) * 1000,
        summary=(
            "Pydantic v2 + Python independently validated all extracted parameters."
            if py_val["valid"]
            else f"Rejected invalid fields: {'; '.join(py_val['errors'])}"
        ),
        output=py_val,
    )

    # Update persisted conversation state with verified parameters
    if extracted.symbol:
        state["symbol"] = extracted.symbol
    if extracted.outlook:
        state["market_outlook"] = extracted.outlook
    if extracted.horizon_days is not None:
        state["time_horizon_days"] = extracted.horizon_days
    if extracted.max_capital_inr is not None:
        state["capital_limit"] = extracted.max_capital_inr
    if extracted.risk_profile:
        state["risk_preference"] = extracted.risk_profile
    if extracted.strategy_preferences:
        state["strategy_preferences"] = extracted.strategy_preferences
    if extracted.additional_constraints:
        state["additional_constraints"] = extracted.additional_constraints
    state["updated_at"] = datetime.now(timezone.utc).isoformat()

    # Short-circuit blocked requests (from intent classifier)
    if extracted.requests_auto_execution:
        guardrails = evaluate_guardrails(prompt=prompt, intent=extracted, market=None, strategy=None)
        blocked_explain = (
            "MoR Copilot is strictly a read-only options exploration assistant and cannot place, submit, "
            "or execute live orders on any broker. Remove the order-execution instruction if you would like "
            "to evaluate hypothetical payoffs instead."
        )
        response = {
            "mode": "blocked_request",
            "run_id": tracer.run_id,
            "conversation_id": conversation_id,
            "intent_type": "auto_execution_blocked",
            "prompt": prompt,
            "model_used": str(model_state["model"]),
            "intent": extracted.model_dump(),
            "clarifications": [],
            "market": None,
            "recommended_strategy": None,
            "candidates": [],
            "conversation_state": state,
            "explanation": blocked_explain,
            "guardrails": guardrails.model_dump(),
            "trace": [s.model_dump() for s in tracer.steps()],
            "observability": tracer.build_observability_record(
                conversation_id=conversation_id,
                model_used=str(model_state["model"]),
                extracted_intent=extracted.model_dump(),
                structured_output=extracted.model_dump(),
                validation_status=guardrails.overall_status,
                final_response=blocked_explain,
            ),
            "disclaimer": build_disclaimer(),
        }
        repo.save_run(response, tracer.total_duration_ms())
        repo.save_conversation(
            {
                "conversation_id": conversation_id,
                "state": state,
                "turns": [
                    *prior_turns,
                    {
                        "id": tracer.run_id,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "user_prompt": prompt,
                        "response": response,
                    },
                ],
            }
        )
        return response

    tool_ctx = ToolExecutionContext(manual_spot=req.manual_spot, manual_iv_pct=req.manual_iv_pct)

    # --- SPECIALIZED INTENT PATH A: Strategy Comparison ---
    if intent_type == "strategy_comparison":
        symbol = extracted.symbol or state.get("symbol") or "NIFTY"
        dte = float(extracted.horizon_days or state.get("time_horizon_days") or 7)
        requested = (
            extracted.strategy_preferences[:3]
            if len(extracted.strategy_preferences) >= 2
            else ["Bull Call Spread", "Bull Put Spread"]
        )

        comp_start = time.perf_counter()
        snapshot, _ = await get_market_snapshot(
            symbol,
            manual_spot=req.manual_spot,
            manual_iv_pct=req.manual_iv_pct,
        )
        tool_ctx.market = snapshot
        spot_display = f"{snapshot['spot']:,.2f}" if isinstance(snapshot.get("spot"), (int, float)) else "—"
        tracer.add_step(
            stage="market_data",
            title="5. Tool: get_market_data",
            status="ok" if snapshot.get("feed_type") == "delayed" else "warn",
            duration_ms=(time.perf_counter() - comp_start) * 1000,
            summary=f"{snapshot['symbol']} spot ₹{spot_display} ({snapshot.get('feed_type') or snapshot.get('provenance')})",
            payload={"symbol": symbol},
        )

        compared: list[dict[str, Any]] = []
        for strat_name in requested:
            s_start = time.perf_counter()
            try:
                evaluated = await evaluate_named_strategy(strat_name, symbol, dte, tool_ctx)
                validation = await asyncio.to_thread(
                    validate_strategy,
                    {
                        "strategy": evaluated,
                        "constraints": {
                            "capital_limit": extracted.max_capital_inr or 50000,
                            "risk_preference": extracted.risk_profile or "defined_risk",
                        },
                    },
                )
                tracer.add_step(
                    stage="python_calc",
                    title=f"6. Python Tool: evaluate & validate ({evaluated['strategy_name']})",
                    status="ok" if validation.get("valid") else "warn",
                    duration_ms=(time.perf_counter() - s_start) * 1000,
                    summary=(
                        f"Max Profit {evaluated['max_profit_inr'] if evaluated['max_profit_inr'] is not None else 'uncapped'} · "
                        f"Max Loss {evaluated['max_loss_inr'] if evaluated['max_loss_inr'] is not None else 'uncapped'} · "
                        f"PoP {evaluated['probability_of_profit_pct']:.1f}%"
                    ),
                    payload={"strategy_name": strat_name, "symbol": symbol, "dte": dte},
                )
                strat_guardrails = evaluate_guardrails(
                    prompt=prompt,
                    intent=extracted.model_copy(update={"symbol": symbol}),
                    market=snapshot,
                    strategy=evaluated,
                )
                compared.append({**evaluated, "guardrails": strat_guardrails.model_dump()})
            except Exception as exc:
                tracer.add_step(
                    stage="python_calc",
                    title=f"Tool Error: {strat_name}",
                    status="error",
                    duration_ms=(time.perf_counter() - s_start) * 1000,
                    summary=str(exc),
                )

        synth_start = time.perf_counter()
        summary_data = [
            {
                "name": c["strategy_name"],
                "credit_or_debit": c["credit_or_debit"],
                "net_cashflow_inr": c["net_cashflow_inr"],
                "max_profit_inr": c["max_profit_inr"],
                "max_loss_inr": c["max_loss_inr"],
                "breakevens": c["breakevens"],
                "pop_pct": c["probability_of_profit_pct"],
                "est_margin_inr": c["estimated_margin_inr"],
                "theta_daily_inr": c["greeks"]["theta_daily_inr"],
            }
            for c in compared
        ]
        synth_interaction = await _run_interaction_with_fallback(
            ai,
            model_state,
            system_instruction=SYNTHESIS_SYSTEM_INSTRUCTION,
            input=(
                f"Compare these deterministically priced Python strategies for {symbol} "
                f"({dte:g} DTE, spot ₹{snapshot['spot']}, feed_type={snapshot.get('feed_type')}):\n"
                f"{json.dumps(summary_data, indent=2)}\n"
                "Explain trade-offs in debit vs credit, theta decay, breakevens, and max loss concisely (4-5 sentences)."
            ),
            generation_config={"thinking_level": "low"},
            store=False,
        )
        tracer.record_interaction_usage(synth_interaction)
        raw_explanation = (getattr(synth_interaction, "output_text", None) or "").strip() or (
            f"Compared {' vs '.join(c['strategy_name'] for c in compared)} using deterministic "
            f"Python Black-Scholes-Merton pricing for {symbol} ({dte:g} DTE)."
        )
        comp_out_check = guardrail_service.sanitize_output(raw_explanation)
        explanation = comp_out_check.sanitized
        tracer.add_step(
            stage="synthesis",
            title="FINAL RESPONSE",
            status="blocked" if (comp_out_check.had_execution_hallucination or comp_out_check.had_profit_guarantee) else "ok",
            duration_ms=(time.perf_counter() - synth_start) * 1000,
            summary=f"Explained {len(compared)} Python-priced structures side by side.",
        )

        primary = compared[0] if compared else None
        if primary:
            state["active_strategy"] = primary
        merged_intent = extracted.model_copy(update={"symbol": symbol, "horizon_days": dte})
        guardrails = evaluate_guardrails(
            prompt=prompt,
            intent=merged_intent,
            market=snapshot,
            strategy=primary,
            llm_output=raw_explanation,
            tool_call_count=tool_ctx.tool_call_count,
        )
        response = {
            "mode": "strategy_ready",
            "run_id": tracer.run_id,
            "conversation_id": conversation_id,
            "intent_type": "strategy_comparison",
            "prompt": prompt,
            "model_used": str(model_state["model"]),
            "intent": merged_intent.model_dump(),
            "clarifications": [],
            "market": snapshot,
            "recommended_strategy": primary,
            "candidates": compared,
            "comparison": compared,
            "conversation_state": state,
            "explanation": explanation,
            "guardrails": guardrails.model_dump(),
            "trace": [s.model_dump() for s in tracer.steps()],
            "observability": tracer.build_observability_record(
                conversation_id=conversation_id,
                model_used=str(model_state["model"]),
                extracted_intent=merged_intent.model_dump(),
                structured_output=summary_data,
                validation_status=guardrails.overall_status,
                final_response=explanation,
            ),
            "disclaimer": build_disclaimer(),
        }
        repo.save_run(response, tracer.total_duration_ms())
        repo.save_conversation(
            {
                "conversation_id": conversation_id,
                "state": state,
                "turns": [
                    *prior_turns,
                    {
                        "id": tracer.run_id,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "user_prompt": prompt,
                        "response": response,
                    },
                ],
            }
        )
        return response

    # --- SPECIALIZED INTENT PATH B: Concept Explanation ---
    if intent_type == "explain_concept":
        symbol = extracted.symbol or state.get("symbol") or "NIFTY"
        dte = float(extracted.horizon_days or state.get("time_horizon_days") or 7)
        concept_name = (
            extracted.preferred_strategy
            or (extracted.strategy_preferences[0] if extracted.strategy_preferences else None)
            or "Iron Condor"
        )
        snapshot, _ = await get_market_snapshot(
            symbol,
            manual_spot=req.manual_spot,
            manual_iv_pct=req.manual_iv_pct,
        )
        tool_ctx.market = snapshot

        example_strategy: Optional[dict[str, Any]] = None
        ex_start = time.perf_counter()
        try:
            example_strategy = await evaluate_named_strategy(concept_name, symbol, dte, tool_ctx)
            tracer.add_step(
                stage="python_calc",
                title=f"6. Python Tool: evaluate_strategy ({example_strategy['strategy_name']})",
                status="ok",
                duration_ms=(time.perf_counter() - ex_start) * 1000,
                summary=f"Generated live theoretical example for {symbol} ({dte:g} DTE).",
            )
            state["active_strategy"] = example_strategy
        except Exception:
            example_strategy = None

        synth_start = time.perf_counter()
        if example_strategy:
            legs_mini = [
                {
                    "action": l["action"],
                    "type": l["option_type"],
                    "strike": l["strike"],
                    "premium": l["premium"],
                }
                for l in example_strategy["legs"]
            ]
            prompt_text = (
                f'User asked: "{prompt}". Explain how {example_strategy["strategy_name"]} works using ONLY '
                f'this live Python theoretical example on {symbol} (spot ₹{snapshot["spot"]}, feed_type={snapshot.get("feed_type")}): '
                f"legs={json.dumps(legs_mini)}, max_profit_inr={example_strategy['max_profit_inr']}, "
                f"max_loss_inr={example_strategy['max_loss_inr']}, breakevens={json.dumps(example_strategy['breakevens'])}, "
                f"pop_pct={example_strategy['probability_of_profit_pct']}. Clearly note premiums are theoretical BSM estimates."
            )
        else:
            prompt_text = (
                f'User asked: "{prompt}". Provide a concise, clear educational explanation of the options '
                "strategy concept, noting MoR Copilot is read-only."
            )

        synth_interaction = await _run_interaction_with_fallback(
            ai,
            model_state,
            system_instruction=SYNTHESIS_SYSTEM_INSTRUCTION,
            input=prompt_text,
            generation_config={"thinking_level": "low"},
            store=False,
        )
        tracer.record_interaction_usage(synth_interaction)
        raw_explanation = (getattr(synth_interaction, "output_text", None) or "").strip()
        concept_out_check = guardrail_service.sanitize_output(raw_explanation)
        explanation = concept_out_check.sanitized
        tracer.add_step(
            stage="synthesis",
            title="FINAL RESPONSE",
            status="blocked" if (concept_out_check.had_execution_hallucination or concept_out_check.had_profit_guarantee) else "ok",
            duration_ms=(time.perf_counter() - synth_start) * 1000,
            summary="Explained concept grounded in Python example metrics.",
        )

        merged_intent = extracted.model_copy(update={"symbol": symbol, "horizon_days": dte})
        guardrails = evaluate_guardrails(
            prompt=prompt,
            intent=merged_intent,
            market=snapshot,
            strategy=example_strategy,
            llm_output=raw_explanation,
            tool_call_count=tool_ctx.tool_call_count,
        )
        response = {
            "mode": "strategy_ready",
            "run_id": tracer.run_id,
            "conversation_id": conversation_id,
            "intent_type": "explain_concept",
            "prompt": prompt,
            "model_used": str(model_state["model"]),
            "intent": merged_intent.model_dump(),
            "clarifications": [],
            "market": snapshot,
            "recommended_strategy": example_strategy,
            "candidates": [example_strategy] if example_strategy else [],
            "conversation_state": state,
            "explanation": explanation,
            "guardrails": guardrails.model_dump(),
            "trace": [s.model_dump() for s in tracer.steps()],
            "observability": tracer.build_observability_record(
                conversation_id=conversation_id,
                model_used=str(model_state["model"]),
                extracted_intent=merged_intent.model_dump(),
                structured_output=(
                    {
                        "strategy_name": example_strategy["strategy_name"],
                        "max_profit_inr": example_strategy["max_profit_inr"],
                        "max_loss_inr": example_strategy["max_loss_inr"],
                    }
                    if example_strategy
                    else None
                ),
                validation_status=guardrails.overall_status,
                final_response=explanation,
            ),
            "disclaimer": build_disclaimer(),
        }
        repo.save_run(response, tracer.total_duration_ms())
        repo.save_conversation(
            {
                "conversation_id": conversation_id,
                "state": state,
                "turns": [
                    *prior_turns,
                    {
                        "id": tracer.run_id,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "user_prompt": prompt,
                        "response": response,
                    },
                ],
            }
        )
        return response

    # --- SPECIALIZED INTENT PATH C: Scenario Analysis ---
    if intent_type == "scenario_analysis":
        shock_pct = extracted.scenario_shock_pct if extracted.scenario_shock_pct is not None else (_parse_shock_from_text(prompt) or -3.0)
        base_strategy = state.get("active_strategy") or await evaluate_named_strategy(
            "Iron Condor",
            extracted.symbol or state.get("symbol") or "NIFTY",
            float(extracted.horizon_days or 7),
            tool_ctx,
        )
        shocked_spot = round(base_strategy["spot"] * (1.0 + shock_pct / 100.0) * 100.0) / 100.0
        stress_start = time.perf_counter()
        shocks_list = sorted({-5.0, float(shock_pct), 0.0, 3.0, 5.0})
        stress_res = await asyncio.to_thread(
            stress_test,
            {
                "symbol": base_strategy["symbol"],
                "spot": base_strategy["spot"],
                "lot_size": base_strategy["lot_size"],
                "dte": base_strategy["dte"],
                "iv": base_strategy["avg_iv_pct"] / 100.0,
                "risk_free_rate": base_strategy["risk_free_rate"],
                "dividend_yield": base_strategy["dividend_yield"],
                "legs": [
                    {
                        "action": l["action"],
                        "option_type": l["option_type"],
                        "strike": l["strike"],
                        "lots": l["lots"],
                        "iv": l["iv"],
                    }
                    for l in base_strategy["legs"]
                ],
                "spot_shocks_pct": shocks_list,
                "iv_shocks_pct": [-2.0, 0.0, 2.0],
            },
        )
        matrix = stress_res.get("matrix", [])
        base_iv_row = next((m for m in matrix if m.get("iv_shift_pct") == 0), matrix[0] if matrix else {})
        shock_cell = next(
            (c for c in base_iv_row.get("cells", []) if abs(float(c["spot_shock_pct"]) - float(shock_pct)) < 0.01),
            None,
        )
        pnl_t0 = shock_cell["pnl_inr"] if shock_cell else _interpolate_payoff(base_strategy.get("payoff_curve", []), shocked_spot, "theoretical_pnl")
        pnl_expiry = _interpolate_payoff(base_strategy.get("payoff_curve", []), shocked_spot, "expiry_pnl")

        theta_daily = float(base_strategy["greeks"]["theta_daily_inr"])
        scenario_impact = {
            "symbol": base_strategy["symbol"],
            "strategy_name": base_strategy["strategy_name"],
            "base_spot": base_strategy["spot"],
            "shock_pct": shock_pct,
            "shocked_spot": shocked_spot,
            "pnl_at_shock_t0_inr": int(round(pnl_t0)),
            "pnl_at_shock_expiry_inr": int(round(pnl_expiry)),
            "max_profit_inr": base_strategy.get("max_profit_inr"),
            "max_loss_inr": base_strategy.get("max_loss_inr"),
            "breakevens": base_strategy.get("breakevens", []),
            "delta_impact_note": (
                f"Portfolio net delta is {base_strategy['greeks']['delta_total']:.1f} "
                f"({'+' if theta_daily >= 0 else ''}₹{int(round(theta_daily))} daily theta)."
            ),
        }
        tracer.add_step(
            stage="python_calc",
            title="6. Python Tool: stress_test & calculate_option_payoff",
            status="ok",
            duration_ms=(time.perf_counter() - stress_start) * 1000,
            summary=(
                f"{base_strategy['symbol']} {'+' if shock_pct >= 0 else ''}{shock_pct}% shock (₹{shocked_spot}) "
                f"-> T+0 P&L ₹{scenario_impact['pnl_at_shock_t0_inr']}, Expiry P&L ₹{scenario_impact['pnl_at_shock_expiry_inr']}"
            ),
            output=scenario_impact,
        )

        synth_interaction = await _run_interaction_with_fallback(
            ai,
            model_state,
            system_instruction=SYNTHESIS_SYSTEM_INSTRUCTION,
            input=(
                f"Explain the Python stress-test impact if {base_strategy['symbol']} moves {shock_pct}% "
                f"(from ₹{base_strategy['spot']} to ₹{shocked_spot}) on the active {base_strategy['strategy_name']}: "
                f"T+0 theoretical P&L = ₹{scenario_impact['pnl_at_shock_t0_inr']}, "
                f"Expiry P&L = ₹{scenario_impact['pnl_at_shock_expiry_inr']}, "
                f"breakevens = {json.dumps(base_strategy.get('breakevens', []))}, "
                f"max loss = {base_strategy.get('max_loss_inr') if base_strategy.get('max_loss_inr') is not None else 'uncapped'}. "
                "Keep concise (3-4 sentences)."
            ),
            generation_config={"thinking_level": "low"},
            store=False,
        )
        tracer.record_interaction_usage(synth_interaction)
        raw_explanation = (getattr(synth_interaction, "output_text", None) or "").strip()
        scenario_out_check = guardrail_service.sanitize_output(raw_explanation)
        explanation = scenario_out_check.sanitized

        merged_intent = extracted.model_copy(update={"symbol": base_strategy["symbol"]})
        guardrails = evaluate_guardrails(
            prompt=prompt,
            intent=merged_intent,
            market=tool_ctx.market,
            strategy=base_strategy,
            llm_output=raw_explanation,
            tool_call_count=tool_ctx.tool_call_count,
        )
        state["active_strategy"] = base_strategy
        response = {
            "mode": "strategy_ready",
            "run_id": tracer.run_id,
            "conversation_id": conversation_id,
            "intent_type": "scenario_analysis",
            "prompt": prompt,
            "model_used": str(model_state["model"]),
            "intent": merged_intent.model_dump(),
            "clarifications": [],
            "market": tool_ctx.market,
            "recommended_strategy": base_strategy,
            "candidates": [base_strategy],
            "scenario_impact": scenario_impact,
            "conversation_state": state,
            "explanation": explanation,
            "guardrails": guardrails.model_dump(),
            "trace": [s.model_dump() for s in tracer.steps()],
            "observability": tracer.build_observability_record(
                conversation_id=conversation_id,
                model_used=str(model_state["model"]),
                extracted_intent=merged_intent.model_dump(),
                structured_output=scenario_impact,
                validation_status=guardrails.overall_status,
                final_response=explanation,
            ),
            "disclaimer": build_disclaimer(),
        }
        repo.save_run(response, tracer.total_duration_ms())
        repo.save_conversation(
            {
                "conversation_id": conversation_id,
                "state": state,
                "turns": [
                    *prior_turns,
                    {
                        "id": tracer.run_id,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "user_prompt": prompt,
                        "response": response,
                    },
                ],
            }
        )
        return response

    # Stage 4: Missing Information Check (never silently guess defaults!)
    extracted.missing_fields = _compute_missing_fields(extracted)
    if extracted.missing_fields:
        clar_start = time.perf_counter()
        clarifications = build_clarification_questions(extracted)
        guardrails = evaluate_guardrails(prompt=prompt, intent=extracted, market=None, strategy=None)
        tracer.add_step(
            stage="clarification",
            title="4. Missing Information Check",
            status="warn",
            duration_ms=(time.perf_counter() - clar_start) * 1000,
            summary=f"Requesting clarification for: {', '.join(extracted.missing_fields)}.",
            output=[{"field": c.field, "question": c.question} for c in clarifications],
        )
        field_labels = {
            "symbol": "underlying symbol",
            "outlook": "market outlook",
            "horizon_days": "time horizon",
            "max_capital_inr": "maximum capital allocation",
            "risk_profile": "risk preference",
        }
        readable_missing = ", ".join(field_labels.get(f, f.replace("_", " ")) for f in extracted.missing_fields)
        clar_explain = (
            f"Saved what you shared{f' ({extracted.symbol})' if extracted.symbol else ''}. "
            f"To avoid guessing risk parameters, please confirm your {readable_missing}."
        )
        clar_dicts = [c.model_dump() for c in clarifications]
        response = {
            "mode": "clarification_needed",
            "run_id": tracer.run_id,
            "conversation_id": conversation_id,
            "intent_type": intent_type,
            "prompt": prompt,
            "model_used": str(model_state["model"]),
            "intent": extracted.model_dump(),
            "clarifications": clar_dicts,
            "market": None,
            "recommended_strategy": None,
            "candidates": [],
            "conversation_state": state,
            "explanation": clar_explain,
            "guardrails": guardrails.model_dump(),
            "trace": [s.model_dump() for s in tracer.steps()],
            "observability": tracer.build_observability_record(
                conversation_id=conversation_id,
                model_used=str(model_state["model"]),
                extracted_intent=extracted.model_dump(),
                structured_output={"missing_fields": extracted.missing_fields, "clarifications": clar_dicts},
                validation_status=guardrails.overall_status,
                final_response=clar_explain,
            ),
            "disclaimer": build_disclaimer(),
        }
        repo.save_run(response, tracer.total_duration_ms())
        repo.save_conversation(
            {
                "conversation_id": conversation_id,
                "state": state,
                "turns": [
                    *prior_turns,
                    {
                        "id": tracer.run_id,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "user_prompt": prompt,
                        "response": response,
                    },
                ],
            }
        )
        return response

    # Stage 5 & 6: Bounded Gemini Tool Calling Loop
    pref_part = f", preferred_strategy={extracted.preferred_strategy}" if extracted.preferred_strategy else ""
    orchestration_prompt = "\n".join(
        [
            f'User request: "{prompt}"',
            (
                f"Verified parameters: symbol={extracted.symbol}, outlook={extracted.outlook}, "
                f"dte={extracted.horizon_days}, max_capital_inr={extracted.max_capital_inr}, "
                f"risk_profile={extracted.risk_profile}{pref_part}."
            ),
            "Call get_market_data and suggest_options_strategies now. You may also call get_historical_prices or calculate_historical_volatility if useful. Then explain the top Python result and risks concisely.",
        ]
    )
    conversation_input: list[dict[str, Any]] = [
        {"type": "user_input", "content": [{"type": "text", "text": orchestration_prompt}]}
    ]

    final_text = ""
    for turn in range(MAX_AGENT_TURNS):
        if tool_ctx.tool_call_count >= MAX_TOOL_CALLS:
            tracer.add_step(
                stage="guardrail",
                title="Tool-Call Limit Enforced",
                status="warn",
                duration_ms=0,
                summary=f"Stopped agent loop after reaching max limit of {MAX_TOOL_CALLS} tool calls.",
            )
            break

        turn_start = time.perf_counter()
        try:
            interaction = await _run_interaction_with_fallback(
                ai,
                model_state,
                system_instruction=SYNTHESIS_SYSTEM_INSTRUCTION,
                input=orchestration_prompt if turn == 0 else conversation_input,
                tools=COPILOT_TOOL_DECLARATIONS,
                generation_config={"thinking_level": "low"},
                store=False,
            )
        except Exception as exc:
            status = 429 if _is_fallback_eligible_error(exc) and "429" in str(exc) else 502
            raise CopilotServiceError(f"Gemini tool orchestration failed: {exc}", status) from exc

        tracer.record_interaction_usage(interaction)
        raw_steps = getattr(interaction, "steps", None) or []
        step_dicts = [_step_to_dict(s) for s in raw_steps]
        function_calls = [s for s in step_dicts if s.get("type") == "function_call"]

        if not function_calls:
            final_text = (getattr(interaction, "output_text", None) or "").strip()
            tracer.add_step(
                stage="synthesis",
                title="8. Gemini Grounded Explanation Synthesis",
                status="ok",
                duration_ms=(time.perf_counter() - turn_start) * 1000,
                summary="Generated grounded explanation strictly from Python tool outputs.",
                output={"text_length": len(final_text)},
            )
            break

        tracer.add_step(
            stage="llm_tool_call",
            title=f"5. Tool Selection ({len(function_calls)} call{'s' if len(function_calls) > 1 else ''})",
            status="ok",
            duration_ms=(time.perf_counter() - turn_start) * 1000,
            summary=", ".join(str(fc.get("name", "")) for fc in function_calls),
            output=[{"name": fc.get("name"), "arguments": fc.get("arguments")} for fc in function_calls],
        )

        result_steps: list[dict[str, Any]] = []
        for call in function_calls:
            call_name = str(call.get("name") or "")
            call_id = call.get("id")
            call_args = call.get("arguments") or {}
            if not isinstance(call_args, dict):
                call_args = {}

            if tool_ctx.tool_call_count >= MAX_TOOL_CALLS:
                result_steps.append(
                    {
                        "type": "function_result",
                        "call_id": call_id,
                        "name": call_name,
                        "result": json.dumps({"error": f"Max tool-call limit ({MAX_TOOL_CALLS}) reached."}),
                    }
                )
                continue

            try:
                exec_res = await execute_copilot_tool(call_name, call_args, tool_ctx)
                is_market_warn = call_name in ("get_market_data", "get_market_snapshot") and (
                    (tool_ctx.market or {}).get("provenance") == "unavailable_manual_baseline"
                )
                tool_status = "warn" if is_market_warn else "ok"
                tracer.record_tool_call(
                    id=str(call_id) if call_id else None,
                    name=call_name,
                    arguments=call_args,
                    result_summary=exec_res["summary"],
                    result=exec_res["output"],
                    status=tool_status,
                    duration_ms=exec_res["duration_ms"],
                )
                stage = (
                    "market_data"
                    if call_name in ("get_market_data", "get_market_snapshot", "get_historical_prices", "get_option_chain")
                    else "python_calc"
                )
                tracer.add_step(
                    stage=stage,
                    title=f"6. Tool: {call_name}",
                    status=tool_status,
                    duration_ms=exec_res["duration_ms"],
                    summary=exec_res["summary"],
                    payload=call_args,
                    output=exec_res["output"],
                )
                result_steps.append(
                    {
                        "type": "function_result",
                        "call_id": call_id,
                        "name": call_name,
                        "result": json.dumps(exec_res["output"]),
                    }
                )
            except Exception as exc:
                msg = str(exc) or "Tool execution failed"
                tracer.record_tool_call(
                    id=str(call_id) if call_id else None,
                    name=call_name,
                    arguments=call_args,
                    result_summary=msg,
                    status="error",
                    duration_ms=0,
                    error=msg,
                )
                tracer.add_step(
                    stage="python_calc",
                    title=f"6. Tool Error: {call_name}",
                    status="error",
                    duration_ms=0,
                    summary=msg,
                    payload=call_args,
                )
                result_steps.append(
                    {
                        "type": "function_result",
                        "call_id": call_id,
                        "name": call_name,
                        "result": json.dumps({"error": msg}),
                    }
                )

        conversation_input.extend(step_dicts)
        conversation_input.extend(result_steps)

    # Ensure deterministic market + pricing tools always ran
    if not tool_ctx.market:
        snap = await execute_copilot_tool("get_market_data", {"symbol": extracted.symbol}, tool_ctx)
        tracer.add_step(
            stage="market_data",
            title="6. Tool: get_market_data (guaranteed fallback)",
            status="warn" if (tool_ctx.market or {}).get("provenance") == "unavailable_manual_baseline" else "ok",
            duration_ms=snap["duration_ms"],
            summary=snap["summary"],
        )

    if not tool_ctx.suggestions:
        py_exec = await execute_copilot_tool(
            "suggest_options_strategies",
            {
                "symbol": extracted.symbol,
                "outlook": extracted.outlook,
                "dte": extracted.horizon_days,
                "max_capital": extracted.max_capital_inr,
                "risk_profile": extracted.risk_profile,
            },
            tool_ctx,
        )
        tracer.add_step(
            stage="python_calc",
            title="6. Tool: suggest_options_strategies (guaranteed fallback)",
            status="ok",
            duration_ms=py_exec["duration_ms"],
            summary=py_exec["summary"],
        )

    raw_candidates = (tool_ctx.suggestions or {}).get("candidates", [])
    candidates: list[dict[str, Any]] = []
    for cand in raw_candidates:
        cand_guardrails = evaluate_guardrails(
            prompt=prompt,
            intent=extracted,
            market=tool_ctx.market,
            strategy=cand,
        )
        candidates.append({**cand, "guardrails": cand_guardrails.model_dump()})

    preferred_match = None
    if extracted.preferred_strategy:
        pref_lower = extracted.preferred_strategy.lower()
        preferred_match = next((c for c in candidates if pref_lower in c["strategy_name"].lower()), None)
    recommended = preferred_match or (candidates[0] if candidates else None)

    # Stage 7: Result Validation via deterministic Python validate_strategy
    res_val_start = time.perf_counter()
    result_valid = bool(recommended)
    if recommended:
        try:
            py_strat_val = await asyncio.to_thread(
                validate_strategy,
                {
                    "strategy": recommended,
                    "constraints": {
                        "capital_limit": extracted.max_capital_inr,
                        "risk_preference": extracted.risk_profile,
                    },
                },
            )
            result_valid = bool(py_strat_val.get("valid"))
            tracer.add_step(
                stage="guardrail",
                title="7. Result Validation (Python validate_strategy)",
                status="ok" if result_valid else "warn",
                duration_ms=(time.perf_counter() - res_val_start) * 1000,
                summary=(
                    f"{recommended['strategy_name']} satisfies risk & capital constraints."
                    if result_valid
                    else "; ".join(py_strat_val.get("violations", []))
                ),
            )
        except Exception:
            pass

    # Stage 9: Output Validation & Multi-Layer Guardrails
    guardrail_start = time.perf_counter()
    if not final_text and recommended:
        inst = resolve_instrument(recommended["symbol"])
        final_text = (
            f"{recommended['strategy_name']} was evaluated deterministically by the Python 3.11 "
            f"Black-Scholes-Merton engine for {inst['name']} ({recommended['dte']} DTE, "
            f"theoretical PoP {recommended['probability_of_profit_pct']:.1f}%). All option premiums and "
            "margin proxies are model estimates and must be checked against live exchange quotes."
        )

    raw_final_text = final_text
    output_check = guardrail_service.sanitize_output(raw_final_text)
    final_text = output_check.sanitized

    guardrails = evaluate_guardrails(
        prompt=prompt,
        intent=extracted,
        market=tool_ctx.market,
        strategy=recommended,
        llm_output=raw_final_text,
        tool_call_count=tool_ctx.tool_call_count,
    )

    step_status = (
        "blocked"
        if (
            guardrails.overall_status == "BLOCK"
            or output_check.had_execution_hallucination
            or output_check.had_profit_guarantee
        )
        else ("warn" if (guardrails.overall_status == "WARN" or not result_valid) else "ok")
    )
    tracer.add_step(
        stage="guardrail",
        title="9. Output Validation & 6-Layer Guardrails",
        status=step_status,
        duration_ms=(time.perf_counter() - guardrail_start) * 1000,
        summary=(
            f"{guardrails.passed} passed, {guardrails.warned} warnings, {guardrails.blocked} blocked. "
            f"Tool calls executed: {tool_ctx.tool_call_count}/{MAX_TOOL_CALLS}."
        ),
        output={
            "overall_status": guardrails.overall_status,
            "tool_calls": tool_ctx.tool_call_count,
            "sanitized_violations": output_check.violations,
        },
    )

    if recommended:
        state["active_strategy"] = recommended

    response = {
        "mode": "strategy_ready",
        "run_id": tracer.run_id,
        "conversation_id": conversation_id,
        "intent_type": intent_type,
        "prompt": prompt,
        "model_used": str(model_state["model"]),
        "intent": extracted.model_dump(),
        "clarifications": [],
        "market": tool_ctx.market,
        "recommended_strategy": recommended,
        "candidates": candidates,
        "conversation_state": state,
        "explanation": final_text,
        "guardrails": guardrails.model_dump(),
        "trace": [s.model_dump() for s in tracer.steps()],
        "observability": tracer.build_observability_record(
            conversation_id=conversation_id,
            model_used=str(model_state["model"]),
            extracted_intent=extracted.model_dump(),
            structured_output=(
                {
                    "strategy_name": recommended["strategy_name"],
                    "symbol": recommended["symbol"],
                    "max_profit_inr": recommended["max_profit_inr"],
                    "max_loss_inr": recommended["max_loss_inr"],
                    "breakevens": recommended["breakevens"],
                    "probability_of_profit_pct": recommended["probability_of_profit_pct"],
                }
                if recommended
                else None
            ),
            validation_status=guardrails.overall_status,
            final_response=final_text,
        ),
        "disclaimer": build_disclaimer(),
    }

    repo.save_run(response, tracer.total_duration_ms())
    repo.save_conversation(
        {
            "conversation_id": conversation_id,
            "state": state,
            "turns": [
                *prior_turns,
                {
                    "id": tracer.run_id,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "user_prompt": prompt,
                    "response": response,
                },
            ],
        }
    )
    return response
