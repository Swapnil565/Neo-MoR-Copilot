# MoR Copilot — Architecture & Decision Records

## Overview

MoR Copilot is an independent, read-only options strategy exploration platform that strictly separates **natural-language orchestration (Gemini)** from **deterministic quantitative finance calculations (Python 3.11 Black-Scholes-Merton)** and **6-layer risk guardrails**.

> **Live Runtime:** The application serves the compiled **Vite + React 19 SPA** and all **27 `/api/*` REST endpoints** from a single **FastAPI + Uvicorn (Python 3.11)** process on port `3000` (`backend/app/main.py`), executing `python/options_engine.py` in-process and persisting state to SQLite (`.data/mor_copilot.sqlite`).

---

## 10-Layer Modular Architecture

| # | Layer | Live FastAPI Module | Primary Interface / Contract | Responsibility |
|---|---|---|---|---|
| 1 | **API Routes** | `backend/app/api/routes.py` | `backend/app/main.py` | 27 typed REST endpoints (`/api/health`, `/api/market/*`, `/api/options/*`, `/api/strategy/*`, `/api/copilot/analyze`, `/api/runs`, `/api/evals/run`, `/api/tests/run`). |
| 2 | **AI Orchestration** | `backend/app/orchestration/copilot.py` | `google-genai` Interactions API | Structured intent extraction (`store=False`, `thinking_level='low'`) and bounded tool-calling loop (`MAX_AGENT_TURNS=4`, `MAX_TOOL_CALLS=6`). |
| 3 | **Structured Schemas** | `backend/app/schemas/models.py` | `src/shared/types.ts` | Pydantic v2 validation + `EXTRACTED_INTENT_JSON_SCHEMA` enforcement with strict missing-key checks. |
| 4 | **Guardrail Services** | `backend/app/guardrails/service.py` | `GuardrailService` (6 layers) | Input, business/catalog, risk-limit, LLM output grounding/sanitization, execution safety, and prompt-injection protection. |
| 5 | **Market-Data Providers** | `backend/app/providers/market_data.py` | `yahoo_finance.py`, `twelve_data.py`, `options_chain.py` | Rate-limited upstream feeds (`60/min` Yahoo, `8/min` Twelve Data) with HTTP 429 retry/backoff, 60s TTL cache, and labeled simulated fallback. |
| 6 | **Financial Calculation Engine** | `python/options_engine.py` | `backend/app/engine/options_engine.py` | Pure Python 3.11 Black-Scholes-Merton pricing, Newton-Raphson/bisection IV solver, breakevens, analytical PoP, tail slopes, Greeks, and stress matrix. |
| 7 | **Tool Implementations** | `backend/app/tools/registry.py` | 10 Gemini tool declarations | Typed tool declarations bound exclusively to market providers and in-process Python quantitative actions with strict `8s` timeouts. |
| 8 | **Observability** | `backend/app/observability/tracer.py` | `TraceCollector` & `ObservabilityRecord` | Step-by-step execution trace with per-stage timing, Gemini token usage aggregation, and secret redaction. |
| 9 | **Repositories** | `backend/app/repositories/sqlite_repo.py` & `cache.py` | `.data/mor_copilot.sqlite` | Parameterized SQLite persistence (`copilot_runs`, `saved_strategies`, `conversations`) and bounded LRU/TTL quote cache. |
| 10 | **Testing & Evaluation** | `backend/tests/` & `python/test_options_engine.py` | `backend/app/evaluation/eval_suite.py` | Python unit/regression tests (`>=85%` coverage), pytest + HTTPX + mocked-Gemini integration suites, and 22-case offline AI evaluation harness. |

---

## Core Safety Boundary: Zero Math by LLM

1. The LLM **never** invents option premiums, strikes, payoffs, Greeks, PoP, or margins.
2. When critical parameters (`symbol`, `outlook`, `horizon_days`, `max_capital_inr`, `risk_profile`) are missing, the system halts and returns structured clarification questions instead of guessing defaults.
3. Pre-flight screening (`GuardrailService.screen_pre_flight`) blocks live order execution, prompt injection, secret probing, profit-guarantee prompts, and unsupported tickers **before** calling Gemini.
4. Option premiums are labeled as **theoretical Black-Scholes-Merton estimates** (never live exchange quotes).
5. When delayed quotes fail upstream, simulated fallback snapshots are explicitly marked `data_status="degraded"`, `fallback_used=True`, and `provenance="unavailable_manual_baseline"`.

---

## Architectural Decision Records (ADRs)

### ADR-01: Deterministic Python Engine Separated From LLM
- **Decision:** Keep all pricing, payoff curves, breakevens, tail-slope checks, Greeks, PoP, and margin proxies in pure Python (`python/options_engine.py`).
- **Rationale:** Guarantees numerical reproducibility, put-call parity, and unit-test verification without relying on probabilistic LLM arithmetic.

### ADR-02: Direct Google GenAI SDK (Defer LangChain & LangGraph)
- **Decision:** Use `google-genai` `client.interactions.create(..., store=False)` directly with structured JSON outputs and native function calling.
- **Rationale:** The workflow is a bounded, deterministic pipeline (`pre-flight -> intent extraction -> clarification or bounded tool loop -> Python calc -> 6-layer guardrails -> synthesis`) without framework indirection.

### ADR-03: SQLite + In-Memory TTL Cache (Defer Redis)
- **Decision:** Persist runs, conversations, and saved strategies in SQLite (`sqlite3` parameterized queries) and cache delayed quotes in-memory with a 60s TTL (`15s` on degraded responses).
- **Rationale:** Zero external infrastructure required for single-instance deployment. Introduce PostgreSQL + Redis only when horizontally scaling across multiple API workers.

### ADR-04: Unified FastAPI + In-Process Python Engine
- **Decision:** Serve the compiled Vite React SPA static bundle (`dist/`) and all 27 `/api/*` endpoints from a single **FastAPI + Uvicorn** server on port `3000`, calling `python/options_engine.py` directly in-process.
- **Rationale:** Eliminates Node-to-Python subprocess spawn overhead while keeping schemas, guardrails, providers, AI orchestration, and quantitative math in one typed Python backend.

### ADR-05: TanStack React Query + Recharts + Tailwind v4
- **Decision:** Use React Query for REST state caching/mutations, Recharts for responsive payoff/OHLC diagrams, and Tailwind CSS v4 semantic terminal tokens.
- **Rationale:** Strict REST decoupling (`src/lib/api.ts`) allowed migrating the live backend from Express to FastAPI with zero breaking frontend changes.
