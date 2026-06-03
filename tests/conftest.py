"""
Shared test fixtures.

Strategy
--------
* Each test function gets its own in-memory SQLite engine so tests are fully
  isolated (no shared state, no ordering dependencies).
* The APScheduler is patched out so the lifespan doesn't try to start it.
* `get_db` is overridden with the per-test session so routes hit the test DB.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401 — must import before create_all so all tables are registered
from app.database import Base, get_db
from app.main import app


@pytest_asyncio.fixture
async def engine():
    _engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield _engine
    await _engine.dispose()


@pytest_asyncio.fixture
async def db_session(engine) -> AsyncSession:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncClient:
    """HTTP client wired to the real FastAPI app with an in-memory DB and no scheduler."""

    async def _override_get_db():
        yield db_session

    with (
        patch("app.services.reminder_service.start_scheduler"),
        patch("app.services.reminder_service.stop_scheduler"),
    ):
        app.dependency_overrides[get_db] = _override_get_db
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            yield ac

    app.dependency_overrides.clear()
