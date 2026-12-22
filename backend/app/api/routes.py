"""
Layer 1: FastAPI REST API routes providing full 27-endpoint parity with server/api/routes.ts.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse

from app.engine.options_engine import (
    bs_price_and_greeks,
    evaluate_strategy,
    solve_implied_volatility,
    stress_test,
    suggest_strategies,
)
from app.evaluation.eval_suite import AI_EVAL_CASES, run_ai_evaluation_suite
from app.guardrails.service import (
    SUPPORTED_INSTRUMENTS,
    build_disclaimer,
    evaluate_guardrails,
    guardrail_service,
)
from app.orchestration.baseline import run_baseline_analysis
from app.orchestration.copilot import CopilotServiceError, run_copilot_analysis
from app.providers.market_data import (
    get_configured_provider_id,
    get_historical_series,
    get_market_snapshot,
    get_options_chain,
    get_providers_status,
    resolve_instrument,
)
from app.repositories.cache import app_cache
from app.repositories.sqlite_repo import run_repository
from app.schemas.models import (
    CopilotAnalyzeRequest,
    EvaluateStrategyRequest,
    ExtractedIntent,
    GuardrailCheckRequest,
    ImpliedVolatilityRequest,
    PriceOptionRequest,
    SaveStrategyRequest,
    StressTestRequest,
    SuggestStrategiesRequest,
)

router = APIRouter()

_ROOT_DIR = Path(__file__).resolve().parents[3]
_VALID_PROVIDERS = {"yahoo", "twelve_data", "mock"}
_VALID_RANGES = {"1mo", "3mo", "6mo", "1y"}


def _gemini_configured() -> bool:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    return bool(key and key != "MY_GEMINI_API_KEY")


def _parse_provider_override(raw: Optional[str]) -> Optional[str]:
    if not raw or not raw.strip():
        return None
    norm = raw.strip().lower()
    return norm if norm in _VALID_PROVIDERS else None


def _parse_refresh_flag(raw: Optional[str]) -> bool:
    if not raw:
        return False
    return raw.strip().lower() in ("1", "true", "yes")


@router.get("/health")
async def health() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "MoR Copilot REST API",
        "runtime": "FastAPI + Python 3.11 + SQLite",
        "gemini_configured": _gemini_configured(),
        "persisted_runs": run_repository.count_runs(),
        "saved_strategies": run_repository.count_saved_strategies(),
        "cache": app_cache.get_stats(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/instruments")
async def instruments() -> dict[str, Any]:
    return {"instruments": list(SUPPORTED_INSTRUMENTS.values())}


@router.get("/providers")
async def providers() -> dict[str, Any]:
    return get_providers_status()


@router.get("/markets")
async def markets(
    refresh: Optional[str] = Query(default=None),
    provider: Optional[str] = Query(default=None),
) -> dict[str, Any]:
    skip_cache = _parse_refresh_flag(refresh)
    provider_override = _parse_provider_override(provider)
    symbols = list(SUPPORTED_INSTRUMENTS.keys())

    async def _load(sym: str) -> dict[str, Any]:
        snap, hit = await get_market_snapshot(
            sym,
            skip_cache=skip_cache,
            provider_override=provider_override,
        )
        return {**snap, "cache_hit": hit}

    snapshots = await asyncio.gather(*(_load(sym) for sym in symbols))
    return {
        "snapshots": snapshots,
        "active_provider": provider_override or get_configured_provider_id(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/cache/clear")
async def clear_cache() -> dict[str, Any]:
    app_cache.clear()
    return {"ok": True, "cache": app_cache.get_stats()}


@router.get("/strategies/saved")
async def list_saved_strategies() -> dict[str, Any]:
    rows = run_repository.list_saved_strategies()
    items = [
        {
            "id": row["id"],
            "created_at": row["created_at"],
            "name": row["name"],
            "symbol": row["symbol"],
            "strategy_name": row["strategy_name"],
            "notes": row["notes"],
            "is_defined_risk": row["is_defined_risk"],
            "max_profit_inr": row["max_profit_inr"],
            "max_loss_inr": row["max_loss_inr"],
            "estimated_margin_inr": row["estimated_margin_inr"],
            "probability_of_profit_pct": row["probability_of_profit_pct"],
            "dte": row["dte"],
            "spot": row["spot"],
            "lot_size": row["lot_size"],
            "iv_pct": row["iv_pct"],
            "strategy": json.loads(row["strategy_json"]),
        }
        for row in rows
    ]
    return {"strategies": items, "total": len(items)}


@router.post("/strategies/saved", status_code=201)
async def save_strategy(req: SaveStrategyRequest) -> dict[str, Any]:
    strat_id = f"strat_{secrets.token_hex(6)}"
    strat_dict = req.strategy.model_dump()
    saved = run_repository.save_strategy(
        id=strat_id,
        name=req.name,
        notes=req.notes,
        strategy=strat_dict,
    )
    return {
        "saved": {
            "id": saved["id"],
            "created_at": saved["created_at"],
            "name": saved["name"],
            "symbol": saved["symbol"],
            "strategy_name": saved["strategy_name"],
            "notes": saved["notes"],
            "is_defined_risk": saved["is_defined_risk"],
            "max_profit_inr": saved["max_profit_inr"],
            "max_loss_inr": saved["max_loss_inr"],
            "estimated_margin_inr": saved["estimated_margin_inr"],
            "probability_of_profit_pct": saved["probability_of_profit_pct"],
            "dte": saved["dte"],
            "spot": saved["spot"],
            "lot_size": saved["lot_size"],
            "iv_pct": saved["iv_pct"],
            "strategy": strat_dict,
        }
    }


@router.delete("/strategies/saved/{strategy_id}")
async def delete_saved_strategy(strategy_id: str) -> dict[str, Any]:
    if not re.match(r"^strat_[a-f0-9]{4,32}$", strategy_id, re.I):
        raise HTTPException(status_code=400, detail="Invalid strategy identifier format.")
    return {"deleted": run_repository.delete_saved_strategy(strategy_id)}


@router.get("/architecture")
async def architecture() -> dict[str, Any]:
    return {
        "runtime_profile": "Live FastAPI (Python 3.11 + Uvicorn + Vite React SPA + SQLite)",
        "parity_blueprint": "Unified Python backend — FastAPI orchestrates Gemini, Guardrails & BSM Engine in-process",
        "cache": app_cache.get_stats(),
        "persisted_runs": run_repository.count_runs(),
        "gemini_configured": _gemini_configured(),
        "layers": [
            {
                "index": 1,
                "name": "API Routes",
                "live_module": "backend/app/api/routes.py",
                "fastapi_module": "backend/app/main.py",
                "responsibility": "Typed FastAPI endpoints for health, market data, pricing, strategy copilot, saved strategies, traces, and tests.",
            },
            {
                "index": 2,
                "name": "AI Orchestration",
                "live_module": "backend/app/orchestration/copilot.py",
                "fastapi_module": "google-genai Interactions API",
                "responsibility": "Gemini Interactions API structured intent extraction and bounded function-calling loop (zero math by LLM).",
            },
            {
                "index": 3,
                "name": "Structured Schemas",
                "live_module": "backend/app/schemas/models.py",
                "fastapi_module": "src/shared/types.ts",
                "responsibility": "Pydantic v2 boundary contracts plus JSON Schema enforcement for Gemini structured outputs.",
            },
            {
                "index": 4,
                "name": "Guardrail Services",
                "live_module": "backend/app/guardrails/service.py",
                "fastapi_module": "GuardrailService (6 layers)",
                "responsibility": "Six-layer centralized GuardrailService: input validation, business/contract checks, risk limits, LLM output grounding, execution safety, and prompt-injection defense.",
            },
            {
                "index": 5,
                "name": "Market-Data Providers",
                "live_module": "backend/app/providers/market_data.py",
                "fastapi_module": "yahoo_finance.py / twelve_data.py / options_chain.py",
                "responsibility": "Yahoo Finance & Twelve Data feeds with rate limiters, retry/backoff, TTL caching, and honest simulated fallback labeling.",
            },
            {
                "index": 6,
                "name": "Financial Calculation Engine",
                "live_module": "python/options_engine.py",
                "fastapi_module": "backend/app/engine/options_engine.py",
                "responsibility": "Pure Python 3.11 Black-Scholes-Merton pricing, IV solver, analytical PoP, tail slopes, Greeks, and stress matrix.",
            },
            {
                "index": 7,
                "name": "Tool Implementations",
                "live_module": "backend/app/tools/registry.py",
                "fastapi_module": "10 Gemini tool declarations",
                "responsibility": "Typed Gemini tool definitions bound exclusively to market providers and in-process Python quantitative actions with 8s timeouts.",
            },
            {
                "index": 8,
                "name": "Observability",
                "live_module": "backend/app/observability/tracer.py",
                "fastapi_module": "TraceCollector & ObservabilityRecord",
                "responsibility": "Step-by-step execution tracer capturing stage, status, latency, token usage, and secret-redacted payloads.",
            },
            {
                "index": 9,
                "name": "Repositories",
                "live_module": "backend/app/repositories/sqlite_repo.py & cache.py",
                "fastapi_module": ".data/mor_copilot.sqlite",
                "responsibility": "Parameterized SQLite run/conversation/strategy persistence plus bounded in-memory TTL cache.",
            },
            {
                "index": 10,
                "name": "Testing & Evaluation",
                "live_module": "backend/tests/ & python/test_options_engine.py",
                "fastapi_module": "backend/app/evaluation/eval_suite.py",
                "responsibility": "Deterministic Python unit tests, pytest/HTTPX integration & mocked-Gemini suites, and 22-case offline AI evaluation harness.",
            },
        ],
        "adrs": [
            {
                "id": "ADR-01",
                "title": "Deterministic Python Math Boundary",
                "decision": "LLM never computes premiums, payoffs, Greeks, PoP, or margins.",
                "rationale": "Eliminates hallucinated pricing and guarantees reproducible Black-Scholes-Merton outputs verified by unit tests.",
            },
            {
                "id": "ADR-02",
                "title": "Direct GenAI SDK Over LangChain / LangGraph",
                "decision": "Use google-genai Interactions API directly for single-agent tool orchestration.",
                "rationale": "Intent extraction + tool calling + synthesis fits cleanly in a 2-phase typed pipeline without extra framework abstraction.",
            },
            {
                "id": "ADR-03",
                "title": "SQLite + In-Memory TTL Cache Over Redis",
                "decision": "Persist runs, conversations, and saved strategies in local SQLite and cache quotes in-memory with 60s TTL.",
                "rationale": "Zero infrastructure overhead for single-instance deployment; Redis only warranted for horizontal multi-worker scaling.",
            },
            {
                "id": "ADR-04",
                "title": "Unified FastAPI + Python Engine Process",
                "decision": "Serve React SPA static bundle and all REST endpoints from FastAPI + Uvicorn on port 3000 with direct in-process BSM calls.",
                "rationale": "Eliminates Node-to-Python subprocess overhead while keeping all guardrails, providers, and pricing in one typed Python stack.",
            },
        ],
        "disclaimer": build_disclaimer(),
    }


@router.get("/market/{symbol}/history")
async def market_history(
    symbol: str,
    range: str = Query(default="3mo"),
    refresh: Optional[str] = Query(default=None),
    provider: Optional[str] = Query(default=None),
) -> dict[str, Any]:
    resolved_sym = resolve_instrument(symbol)["symbol"]
    range_norm = range.strip().lower() if range.strip().lower() in _VALID_RANGES else "3mo"
    series, cache_hit = await get_historical_series(
        resolved_sym,
        range_norm,
        skip_cache=_parse_refresh_flag(refresh),
        provider_override=_parse_provider_override(provider),
    )
    return {"series": series, "cache_hit": cache_hit}


@router.get("/market/{symbol}/options-chain")
async def market_options_chain(
    symbol: str,
    dte: int = Query(default=7),
    strikes: int = Query(default=7),
    refresh: Optional[str] = Query(default=None),
    provider: Optional[str] = Query(default=None),
) -> dict[str, Any]:
    resolved_sym = resolve_instrument(symbol)["symbol"]
    chain, cache_hit = await get_options_chain(
        resolved_sym,
        dte=min(180, max(1, dte)),
        strikes_each_side=min(10, max(3, strikes)),
        skip_cache=_parse_refresh_flag(refresh),
        provider_override=_parse_provider_override(provider),
    )
    return {"chain": chain, "cache_hit": cache_hit}


@router.get("/market/{symbol}")
async def market_snapshot(
    symbol: str,
    refresh: Optional[str] = Query(default=None),
    provider: Optional[str] = Query(default=None),
) -> dict[str, Any]:
    resolved_sym = resolve_instrument(symbol)["symbol"]
    snapshot, cache_hit = await get_market_snapshot(
        resolved_sym,
        skip_cache=_parse_refresh_flag(refresh),
        provider_override=_parse_provider_override(provider),
    )
    return {"snapshot": snapshot, "cache_hit": cache_hit}


@router.post("/options/price")
async def price_option(req: PriceOptionRequest) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        data = await asyncio.to_thread(
            bs_price_and_greeks,
            req.spot,
            req.strike,
            req.dte / 365.0,
            req.risk_free_rate,
            req.iv,
            req.option_type,
            req.dividend_yield,
        )
        return {
            "data": data,
            "duration_ms": int(round((time.perf_counter() - started) * 1000)),
            "engine": "python3 options_engine.py",
        }
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/options/implied-volatility")
async def implied_vol(req: ImpliedVolatilityRequest) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        data = await asyncio.to_thread(
            solve_implied_volatility,
            req.market_price,
            req.spot,
            req.strike,
            req.dte / 365.0,
            req.risk_free_rate,
            req.option_type,
            req.dividend_yield,
        )
        return {
            "data": data,
            "duration_ms": int(round((time.perf_counter() - started) * 1000)),
            "engine": "python3 options_engine.py",
        }
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/strategy/evaluate")
async def eval_strategy(req: EvaluateStrategyRequest) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        evaluated = await asyncio.to_thread(evaluate_strategy, req.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    inst = resolve_instrument(req.symbol)
    guardrails = evaluate_guardrails(
        prompt=f"Evaluate {req.strategy_name}",
        intent=ExtractedIntent(
            symbol=req.symbol.upper(),
            outlook=None,
            horizon_days=req.dte,
            max_capital_inr=req.max_capital_inr,
            risk_profile=req.risk_profile or "defined_risk",
            preferred_strategy=req.strategy_name,
            requests_auto_execution=False,
            missing_fields=[],
            confidence_notes="Direct Strategy Lab evaluation",
        ),
        market={
            "symbol": req.symbol.upper(),
            "yahoo_ticker": inst["yahoo_ticker"],
            "lot_size": req.lot_size,
            "strike_step": inst["strike_step"],
            "spot": req.spot,
            "previous_close": None,
            "change_pct": None,
            "currency": "INR",
            "realized_vol_pct": None,
            "india_vix": None,
            "default_iv_used_pct": round(req.iv * 10000.0) / 100.0,
            "source": "Strategy Lab parameters",
            "provenance": "unavailable_manual_baseline",
            "is_live_option_chain": False,
            "option_pricing_note": "Theoretical Black-Scholes-Merton pricing",
            "as_of": datetime.now(timezone.utc).isoformat(),
            "market_context": "Manual Strategy Lab configuration",
            "citations": [],
            "warnings": [],
        },
        strategy=evaluated,
    )
    return {
        "strategy": {**evaluated, "guardrails": guardrails.model_dump()},
        "duration_ms": int(round((time.perf_counter() - started) * 1000)),
        "engine": "python3 options_engine.py",
    }


@router.post("/strategy/suggest")
async def suggest(req: SuggestStrategiesRequest) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        data = await asyncio.to_thread(suggest_strategies, req.model_dump(exclude_none=True))
        return {
            "data": data,
            "duration_ms": int(round((time.perf_counter() - started) * 1000)),
            "engine": "python3 options_engine.py",
        }
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/strategy/stress-test")
async def run_stress(req: StressTestRequest) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        data = await asyncio.to_thread(stress_test, req.model_dump(exclude_none=True))
        return {
            "data": data,
            "duration_ms": int(round((time.perf_counter() - started) * 1000)),
            "engine": "python3 options_engine.py",
        }
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/guardrails/check")
async def guardrails_check(req: GuardrailCheckRequest) -> dict[str, Any]:
    if (
        req.intent is None
        and req.market is None
        and req.strategy is None
        and req.llm_output is None
        and req.external_content is None
        and req.expiry_date is None
    ):
        pre = guardrail_service.screen_pre_flight(req.prompt)
        return {
            "mode": "pre_flight",
            "blocked": pre.blocked,
            "reason": pre.reason,
            "report": pre.report.model_dump(),
        }

    intent = (
        ExtractedIntent(**req.intent.model_dump())
        if req.intent is not None
        else ExtractedIntent(confidence_notes="API guardrail check")
    )
    report = guardrail_service.evaluate_all(
        prompt=req.prompt,
        intent=intent,
        market=req.market,
        strategy=req.strategy,
        llm_output=req.llm_output,
        tool_call_count=req.tool_call_count,
        external_content=req.external_content,
        expiry_date=req.expiry_date,
    )
    first_block = next((c for c in report.checks if c.status == "BLOCK"), None)
    return {
        "mode": "full",
        "blocked": report.overall_status == "BLOCK",
        "reason": first_block.detail if first_block else None,
        "report": report.model_dump(),
    }


@router.post("/copilot/analyze")
async def copilot_analyze(req: CopilotAnalyzeRequest) -> Any:
    try:
        if req.compare_mode:
            comparison_id = f"cmp_{secrets.token_hex(6)}"
            protected_task = run_copilot_analysis(req)
            baseline_task = run_baseline_analysis(req)

            protected_res, baseline_res = await asyncio.gather(
                protected_task, baseline_task, return_exceptions=True
            )

            if isinstance(protected_res, Exception):
                protected_res = {
                    "mode": "blocked_request",
                    "run_id": f"run_{secrets.token_hex(6)}",
                    "prompt": req.prompt,
                    "model_used": "error",
                    "explanation": f"Protected copilot error: {protected_res}",
                    "guardrails": {"overall_status": "BLOCK", "passed": 0, "warned": 0, "blocked": 1, "checks": []},
                    "trace": [],
                    "disclaimer": build_disclaimer(),
                }

            if isinstance(baseline_res, Exception):
                baseline_res = {
                    "mode": "baseline_ready",
                    "run_id": f"run_{secrets.token_hex(6)}",
                    "prompt": req.prompt,
                    "model_used": "gemini-3.5-flash-lite",
                    "explanation": f"Baseline generation error: {baseline_res}",
                    "assumptions_made": [],
                    "financial_basis": "N/A",
                    "risks_and_limitations": "Error during generation.",
                    "clarification_requested": False,
                    "trace": [],
                    "error": str(baseline_res),
                }

            return {
                **protected_res,
                "compare_mode": True,
                "comparison_id": comparison_id,
                "baseline_response": baseline_res,
                "protected_response": protected_res,
            }
        else:
            return await run_copilot_analysis(req)
    except CopilotServiceError as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": str(exc), "detail": str(exc)},
        )


@router.get("/runs")
async def list_runs(
    limit: int = Query(default=50),
    q: str = Query(default=""),
) -> dict[str, Any]:
    runs = run_repository.list_runs(limit=limit, search=q)
    return {"runs": runs, "total": run_repository.count_runs()}


@router.get("/runs/{run_id}")
async def get_run(run_id: str) -> dict[str, Any]:
    if not re.match(r"^run_[a-f0-9]{4,32}$", run_id, re.I):
        raise HTTPException(status_code=400, detail="Invalid run identifier format.")
    run = run_repository.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found.")
    return run


@router.delete("/runs/{run_id}")
async def delete_run(run_id: str) -> dict[str, Any]:
    if not re.match(r"^run_[a-f0-9]{4,32}$", run_id, re.I):
        raise HTTPException(status_code=400, detail="Invalid run identifier format.")
    return {"deleted": run_repository.delete_run(run_id)}


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: str) -> dict[str, Any]:
    if not re.match(r"^conv_[a-f0-9]{4,32}$", conversation_id, re.I):
        raise HTTPException(status_code=400, detail="Invalid conversation identifier format.")
    record = run_repository.get_conversation(conversation_id)
    if not record:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return record


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str) -> dict[str, Any]:
    if not re.match(r"^conv_[a-f0-9]{4,32}$", conversation_id, re.I):
        raise HTTPException(status_code=400, detail="Invalid conversation identifier format.")
    return {"deleted": run_repository.delete_conversation(conversation_id)}


@router.get("/evals/cases")
async def list_eval_cases() -> dict[str, Any]:
    return {"cases": AI_EVAL_CASES, "total": len(AI_EVAL_CASES)}


@router.post("/evals/run")
async def run_evals() -> dict[str, Any]:
    return await run_ai_evaluation_suite()


def _parse_python_coverage(output: str) -> tuple[str, Optional[dict[str, Any]]]:
    match = re.search(r"COVERAGE_JSON:(\{[\s\S]*\})\s*$", output)
    if not match:
        return output, None
    try:
        parsed = json.loads(match.group(1))
        cleaned = output[: match.start()].strip()
        return cleaned, parsed
    except Exception:
        return output, None


def _parse_pytest_coverage(output: str) -> Optional[dict[str, Any]]:
    file_rows: list[dict[str, Any]] = []
    # Match pytest-cov terminal report rows: app/guardrails/service.py   410   32   92%   ...
    for m in re.finditer(
        r"^(app/[A-Za-z0-9_./\\-]+\.py)\s+(\d+)\s+(\d+)\s+(\d+(?:\.\d+)?)%",
        output,
        re.M,
    ):
        stmts = int(m.group(2))
        miss = int(m.group(3))
        cov_pct = float(m.group(4))
        file_rows.append(
            {
                "file": m.group(1),
                "line_coverage_pct": round(cov_pct * 10.0) / 10.0,
                "covered_lines": max(0, stmts - miss),
                "total_lines": stmts,
            }
        )
    tot_match = re.search(r"^TOTAL\s+(\d+)\s+(\d+)\s+(\d+(?:\.\d+)?)%", output, re.M)
    if not tot_match and not file_rows:
        return None
    if tot_match:
        total_stmts = int(tot_match.group(1))
        total_miss = int(tot_match.group(2))
        pct = round(float(tot_match.group(3)) * 10.0) / 10.0
        covered = max(0, total_stmts - total_miss)
    else:
        total_stmts = sum(f["total_lines"] for f in file_rows)
        covered = sum(f["covered_lines"] for f in file_rows)
        pct = round((covered / total_stmts) * 1000.0) / 10.0 if total_stmts > 0 else 0.0
    return {
        "line_coverage_pct": pct,
        "covered_lines": covered,
        "total_lines": total_stmts,
        "target_pct": 85,
        "meets_target": pct >= 85.0,
        "files": file_rows,
    }


async def _run_command_safe(
    cmd: list[str],
    *,
    cwd: Path,
    env_overrides: Optional[dict[str, str]] = None,
    timeout_s: float = 30.0,
) -> dict[str, Any]:
    started = time.perf_counter()
    env = {**os.environ, **(env_overrides or {})}
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(cwd),
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            stdout_bytes, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return {
                "ok": False,
                "duration_ms": int(round((time.perf_counter() - started) * 1000)),
                "output": f"[Timed out after {int(timeout_s * 1000)}ms]",
            }
        output = stdout_bytes.decode("utf-8", errors="replace").strip()
        return {
            "ok": proc.returncode == 0,
            "duration_ms": int(round((time.perf_counter() - started) * 1000)),
            "output": output[-6000:],
        }
    except Exception as exc:
        return {
            "ok": False,
            "duration_ms": int(round((time.perf_counter() - started) * 1000)),
            "output": str(exc),
        }


@router.post("/tests/run")
async def run_tests_suite() -> dict[str, Any]:
    started = time.perf_counter()
    py_exe = sys.executable

    py_task = _run_command_safe(
        [py_exe, "python/run_with_coverage.py"],
        cwd=_ROOT_DIR,
        env_overrides={"PYTHONPATH": "python", "PYTHONDONTWRITEBYTECODE": "1"},
    )
    pytest_task = _run_command_safe(
        [
            py_exe,
            "-m",
            "pytest",
            "backend/tests",
            "--cov=app",
            "--cov-report=term-missing",
            "-q",
        ],
        cwd=_ROOT_DIR,
        env_overrides={"PYTHONPATH": "backend", "PYTHONDONTWRITEBYTECODE": "1"},
    )
    py_res, pytest_res = await asyncio.gather(py_task, pytest_task)

    py_cleaned, py_cov = _parse_python_coverage(py_res["output"])
    pytest_cov = _parse_pytest_coverage(pytest_res["output"])

    py_count_m = re.search(r"Ran\s+(\d+)\s+tests?", py_cleaned, re.I)
    py_summary = (
        f"{py_count_m.group(1) if py_count_m else 'All'} Python unit & regression tests passed"
        if py_res["ok"]
        else "Python unit tests failed"
    )

    pt_count_m = re.search(r"(\d+)\s+passed", pytest_res["output"], re.I)
    pt_summary = (
        f"{pt_count_m.group(1) if pt_count_m else 'All'} FastAPI pytest integration, guardrail & eval tests passed"
        if pytest_res["ok"]
        else "FastAPI pytest suite failed"
    )

    return {
        "ran_at": datetime.now(timezone.utc).isoformat(),
        "total_duration_ms": int(round((time.perf_counter() - started) * 1000)),
        "python": {
            "passed": py_res["ok"],
            "duration_ms": py_res["duration_ms"],
            "summary": py_summary,
            "output": py_cleaned,
            "coverage": py_cov,
        },
        "typescript": {
            "passed": pytest_res["ok"],
            "duration_ms": pytest_res["duration_ms"],
            "summary": pt_summary,
            "output": pytest_res["output"],
            "coverage": pytest_cov,
        },
    }
