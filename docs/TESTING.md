# MoR Copilot — Testing, Evaluation & Observability Commands

All ordinary unit, integration, regression, and AI evaluation tests run **offline** with mocked Gemini/HTTP boundaries and deterministic Python pricing—zero live API keys are required.

## Quick Commands

| Purpose | Command |
| :--- | :--- |
| Full FastAPI pytest suite (guardrails, providers, persistence, evals, mocked Gemini) | `npm test` |
| Guardrails & provider unit/resilience tests | `npm run test:unit` |
| Mocked Gemini orchestration & API persistence tests | `npm run test:integration` |
| 22-case AI evaluation suite + API/engine checks | `npm run test:eval` |
| Full FastAPI pytest suite with line coverage report | `npm run test:coverage` |
| Pure Python options engine unit tests (`unittest`) | `npm run test:python` |
| Pure Python options engine tests with line coverage (target >= 85%) | `npm run test:python:coverage` |
| Run Python engine + FastAPI pytest suites together | `npm run test:all` |

## Direct Python / Pytest Execution

```bash
# Python deterministic engine with coverage
python3 python/run_with_coverage.py

# FastAPI backend, guardrails, providers, persistence & mocked Gemini suite
PYTHONPATH=backend .venv/bin/python -m pytest backend/tests -v --cov=app --cov-report=term-missing
```

## End-to-End Tests (Playwright)

With the FastAPI server running on `http://localhost:3000`:

```bash
npx playwright test e2e/mor-copilot.spec.ts
```

## In-App Evaluation & Observability

- **Execution Traces**: Inspect every run's Request ID, Conversation ID, timestamp, LLM model, extracted intent, structured output, tool calls (arguments, results, errors), validation status, measured latency, token usage, and the proportional **Execution Trace Timeline**.
- **Evaluation & Testing**: Run both the Python options engine & FastAPI pytest verification suites (with live measured coverage bars) and the 22-case AI Evaluation Matrix directly from the UI.
