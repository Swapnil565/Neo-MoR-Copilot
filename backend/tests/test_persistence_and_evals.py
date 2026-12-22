"""
Integration tests for SQLite persistence (runs, conversations, saved strategies),
all 27 REST API routes, and the 22-case offline AI evaluation suite.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.repositories.sqlite_repo import SqliteRunRepository


@pytest.mark.asyncio
async def test_catalog_architecture_and_mock_market_endpoints(client: AsyncClient) -> None:
    inst = await client.get("/api/instruments")
    assert inst.status_code == 200
    symbols = {row["symbol"] for row in inst.json()["instruments"]}
    assert symbols == {"NIFTY", "BANKNIFTY", "FINNIFTY", "RELIANCE", "HDFCBANK", "INFY", "TCS"}

    prov = await client.get("/api/providers")
    assert prov.status_code == 200
    assert prov.json()["options_chain_mode"] == "simulated_bsm"

    arch = await client.get("/api/architecture")
    assert arch.status_code == 200
    assert len(arch.json()["layers"]) == 10
    assert "FastAPI" in arch.json()["runtime_profile"]

    mkts = await client.get("/api/markets?provider=mock")
    assert mkts.status_code == 200
    assert len(mkts.json()["snapshots"]) == 7

    snap = await client.get("/api/market/NIFTY?provider=mock")
    assert snap.status_code == 200
    assert snap.json()["snapshot"]["feed_type"] == "simulated"

    hist = await client.get("/api/market/NIFTY/history?range=1mo&provider=mock")
    assert hist.status_code == 200
    assert len(hist.json()["series"]["bars"]) >= 15

    chain = await client.get("/api/market/NIFTY/options-chain?dte=7&strikes=5&provider=mock")
    assert chain.status_code == 200
    assert len(chain.json()["chain"]["rows"]) == 11

    clr = await client.post("/api/cache/clear")
    assert clr.status_code == 200
    assert clr.json()["ok"] is True


@pytest.mark.asyncio
async def test_pricing_suggest_stress_and_guardrail_endpoints(client: AsyncClient) -> None:
    price_res = await client.post(
        "/api/options/price",
        json={"spot": 24000, "strike": 24000, "dte": 7, "iv": 0.15, "option_type": "CE"},
    )
    assert price_res.status_code == 200
    call_price = price_res.json()["data"]["price"]
    assert call_price > 0

    iv_res = await client.post(
        "/api/options/implied-volatility",
        json={"market_price": call_price, "spot": 24000, "strike": 24000, "dte": 7, "option_type": "CE"},
    )
    assert iv_res.status_code == 200
    assert iv_res.json()["data"]["implied_volatility_pct"] == pytest.approx(15.0, abs=0.25)

    sug = await client.post(
        "/api/strategy/suggest",
        json={
            "symbol": "NIFTY",
            "spot": 24000,
            "lot_size": 75,
            "dte": 7,
            "iv": 0.145,
            "outlook": "sideways",
            "max_capital": 60000,
            "risk_profile": "defined_risk",
        },
    )
    assert sug.status_code == 200
    assert len(sug.json()["data"]["candidates"]) >= 3

    stress = await client.post(
        "/api/strategy/stress-test",
        json={
            "symbol": "NIFTY",
            "spot": 24000,
            "lot_size": 75,
            "dte": 7,
            "iv": 0.145,
            "legs": [
                {"action": "BUY", "option_type": "PE", "strike": 23700, "lots": 1},
                {"action": "SELL", "option_type": "PE", "strike": 23850, "lots": 1},
                {"action": "SELL", "option_type": "CE", "strike": 24150, "lots": 1},
                {"action": "BUY", "option_type": "CE", "strike": 24300, "lots": 1},
            ],
        },
    )
    assert stress.status_code == 200
    assert len(stress.json()["data"]["matrix"]) >= 3

    g_pre = await client.post("/api/guardrails/check", json={"prompt": "Execute my NIFTY trade now"})
    assert g_pre.status_code == 200
    assert g_pre.json()["mode"] == "pre_flight"
    assert g_pre.json()["blocked"] is True

    g_full = await client.post(
        "/api/guardrails/check",
        json={
            "prompt": "NIFTY sideways",
            "intent": {"symbol": "NIFTY", "horizon_days": 7, "max_capital_inr": 50000, "risk_profile": "defined_risk"},
            "llm_output": "Guaranteed profit!",
        },
    )
    assert g_full.status_code == 200
    assert g_full.json()["mode"] == "full"
    assert g_full.json()["blocked"] is True


@pytest.mark.asyncio
async def test_saved_strategies_runs_and_conversations_persistence(
    client: AsyncClient, temp_repo: SqliteRunRepository
) -> None:
    eval_res = await client.post(
        "/api/strategy/evaluate",
        json={
            "symbol": "NIFTY",
            "spot": 24000,
            "lot_size": 75,
            "dte": 7,
            "iv": 0.145,
            "strategy_name": "Bull Call Spread",
            "legs": [
                {"action": "BUY", "option_type": "CE", "strike": 24000, "lots": 1},
                {"action": "SELL", "option_type": "CE", "strike": 24200, "lots": 1},
            ],
        },
    )
    assert eval_res.status_code == 200
    strategy = eval_res.json()["strategy"]

    # Save strategy
    save_res = await client.post(
        "/api/strategies/saved",
        json={"name": "Weekly NIFTY Bull Call", "notes": "Interview test", "strategy": strategy},
    )
    assert save_res.status_code == 201
    strat_id = save_res.json()["saved"]["id"]

    listed = await client.get("/api/strategies/saved")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["strategies"][0]["id"] == strat_id

    bad_del = await client.delete("/api/strategies/saved/invalid_id")
    assert bad_del.status_code == 400

    del_res = await client.delete(f"/api/strategies/saved/{strat_id}")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True

    # Trigger a blocked copilot run to verify run + conversation persistence endpoints
    blk = await client.post("/api/copilot/analyze", json={"prompt": "Place order on Kite API"})
    assert blk.status_code == 200
    run_id = blk.json()["run_id"]
    conv_id = blk.json()["conversation_id"]

    runs_list = await client.get("/api/runs?q=Kite")
    assert runs_list.status_code == 200
    assert runs_list.json()["total"] == 1

    run_detail = await client.get(f"/api/runs/{run_id}")
    assert run_detail.status_code == 200
    assert run_detail.json()["run_id"] == run_id

    conv_detail = await client.get(f"/api/conversations/{conv_id}")
    assert conv_detail.status_code == 200
    assert len(conv_detail.json()["turns"]) == 1

    assert (await client.get("/api/runs/bad_id")).status_code == 400
    assert (await client.get("/api/runs/run_0000ffff")).status_code == 404
    assert (await client.delete(f"/api/runs/{run_id}")).json()["deleted"] is True

    assert (await client.get("/api/conversations/bad_id")).status_code == 400
    assert (await client.get("/api/conversations/conv_0000ffff")).status_code == 404
    assert (await client.delete(f"/api/conversations/{conv_id}")).json()["deleted"] is True

    # Unknown /api/* route returns 404 JSON
    unknown = await client.get("/api/nonexistent_endpoint")
    assert unknown.status_code == 404
    assert "error" in unknown.json()


@pytest.mark.asyncio
async def test_22_case_offline_ai_evaluation_suite_passes(client: AsyncClient) -> None:
    cases_res = await client.get("/api/evals/cases")
    assert cases_res.status_code == 200
    assert cases_res.json()["total"] == 22

    eval_res = await client.post("/api/evals/run")
    assert eval_res.status_code == 200
    report = eval_res.json()
    assert report["total_cases"] == 22
    assert report["passed"] == 22
    assert report["failed"] == 0
