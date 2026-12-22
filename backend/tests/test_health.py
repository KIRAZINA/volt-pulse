"""Tests for the liveness and readiness health endpoints.

These tests never require a running PostgreSQL server: ``get_db`` is replaced
with an in-memory fake session. To verify the real readiness path against the
Docker database, see "Live health check with Docker Postgres" in the root
README.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterator

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.db import get_db


class _FakeSession:
    """Minimal session stand-in that records executed SQL statements."""

    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.statements: list[str] = []

    async def execute(self, statement: object) -> None:
        self.statements.append(str(statement))
        if self.error is not None:
            raise self.error


@pytest.fixture
def install_fake_db(app: FastAPI) -> Iterator[Callable[[_FakeSession], None]]:
    """Return a helper that overrides the ``get_db`` dependency."""

    def _install(session: _FakeSession) -> None:
        async def _override_get_db() -> AsyncIterator[_FakeSession]:
            yield session

        app.dependency_overrides[get_db] = _override_get_db

    yield _install
    app.dependency_overrides.clear()


async def test_liveness_health_does_not_require_database(client: AsyncClient) -> None:
    settings = get_settings()

    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
    }


async def test_liveness_head_returns_200_with_empty_body(client: AsyncClient) -> None:
    response = await client.head("/health")

    assert response.status_code == 200
    assert response.content == b""


async def test_readiness_health_reports_ok_when_database_responds(
    client: AsyncClient,
    install_fake_db: Callable[[_FakeSession], None],
) -> None:
    settings = get_settings()
    session = _FakeSession()
    install_fake_db(session)

    response = await client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "database": "ok",
    }
    assert session.statements == ["SELECT 1"]


async def test_readiness_health_returns_503_when_database_is_unavailable(
    client: AsyncClient,
    install_fake_db: Callable[[_FakeSession], None],
) -> None:
    settings = get_settings()
    install_fake_db(_FakeSession(error=SQLAlchemyError("connection refused")))

    response = await client.get("/api/v1/health")

    assert response.status_code == 503
    assert response.json() == {
        "status": "degraded",
        "service": settings.app_name,
        "version": settings.app_version,
        "database": "unavailable",
    }


async def test_readiness_head_reports_status_without_body(
    client: AsyncClient,
    install_fake_db: Callable[[_FakeSession], None],
) -> None:
    session = _FakeSession()
    install_fake_db(session)

    response = await client.head("/api/v1/health")

    assert response.status_code == 200
    assert response.content == b""
    assert session.statements == ["SELECT 1"]


async def test_readiness_head_returns_503_when_database_is_unavailable(
    client: AsyncClient,
    install_fake_db: Callable[[_FakeSession], None],
) -> None:
    install_fake_db(_FakeSession(error=SQLAlchemyError("connection refused")))

    response = await client.head("/api/v1/health")

    assert response.status_code == 503
    assert response.content == b""
