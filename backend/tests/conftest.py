"""
Shared pytest fixtures isolating SQLite state and in-memory cache per test.
"""

from __future__ import annotations

from pathlib import Path
from typing import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient

import app.api.routes as routes_mod
import app.orchestration.copilot as copilot_mod
from app.main import app
from app.repositories.cache import app_cache
from app.repositories.sqlite_repo import SqliteRunRepository


@pytest.fixture()
def temp_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteRunRepository:
    db_file = tmp_path / "test_mor_copilot.sqlite"
    repo = SqliteRunRepository(db_path=db_file)
    monkeypatch.setattr(routes_mod, "run_repository", repo)
    monkeypatch.setattr(copilot_mod, "run_repository", repo)
    return repo


@pytest.fixture(autouse=True)
def reset_cache() -> None:
    app_cache.clear()
    yield
    app_cache.clear()


@pytest.fixture()
async def client(temp_repo: SqliteRunRepository) -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
