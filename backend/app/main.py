"""
FastAPI backend entry point for live MoR Copilot runtime.
Serves the React SPA bundle from /dist and the full 27-endpoint /api router.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

_ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(_ROOT_DIR / ".env", override=False)

from app.api.routes import router as api_router  # noqa: E402


def create_app() -> FastAPI:
    app = FastAPI(
        title="MoR Copilot API",
        version="1.0.0",
        description=(
            "Independent options strategy exploration backend separating Gemini "
            "orchestration from deterministic Python Black-Scholes-Merton pricing "
            "and six-layer risk guardrails."
        ),
    )

    allowed_origins = [
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        msg = exc.detail if isinstance(exc.detail, str) else "Request failed"
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": msg, "detail": exc.detail},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        parts = []
        for err in exc.errors():
            loc = ".".join(str(p) for p in err.get("loc", []) if p != "body") or "body"
            parts.append(f"{loc}: {err.get('msg', 'invalid value')}")
        summary = "; ".join(parts) or "Validation error"
        return JSONResponse(
            status_code=422,
            content={"error": summary, "detail": exc.errors()},
        )

    app.include_router(api_router, prefix="/api")

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
    async def api_not_found(rest: str) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"error": f"API route /api/{rest} not found.", "detail": "Not found"},
        )

    dist_dir = _ROOT_DIR / "dist"
    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str) -> Any:
        if dist_dir.is_dir():
            if full_path:
                candidate = (dist_dir / full_path).resolve()
                try:
                    candidate.relative_to(dist_dir.resolve())
                    if candidate.is_file():
                        return FileResponse(str(candidate))
                except ValueError:
                    pass
            index_html = dist_dir / "index.html"
            if index_html.is_file():
                return FileResponse(str(index_html))
        return JSONResponse(
            status_code=200,
            content={
                "service": "MoR Copilot FastAPI",
                "note": "Frontend build not found at /dist. Run `npm run build` to build the SPA.",
            },
        )

    return app


app = create_app()
