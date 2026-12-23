"""Tests for optional single-token API authentication."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.db import get_db
from app.db.models import TelemetrySample
from app.main import create_app
from tests.fakes import FakeAsyncSession, FakeDatabase

API_TOKEN = "test-api-token-not-real-123"
WRONG_TOKEN = "wrong-api-token-not-real-456"


class _HealthSession:
    """Minimal session stand-in for readiness probes."""

    def __init__(self) -> None:
        self.statements: list[str] = []

    async def execute(self, statement: object) -> None:
        self.statements.append(str(statement))


def _app(api_token: str | None) -> FastAPI:
    return create_app(Settings(_env_file=None, API_TOKEN=api_token))


def test_api_token_setting_reads_environment_and_disables_blank(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("API_TOKEN", f"  {API_TOKEN}  ")
    assert Settings(_env_file=None).api_token == API_TOKEN

    monkeypatch.setenv("API_TOKEN", "   ")
    assert Settings(_env_file=None).api_token is None


def _install_fake_db(app: FastAPI, database: FakeDatabase) -> None:
    async def _override_get_db() -> AsyncIterator[FakeAsyncSession]:
        session = database.new_session()
        try:
            yield session
        finally:
            session.closed = True

    app.dependency_overrides[get_db] = _override_get_db


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver")


async def _create_device(client: AsyncClient, *, headers: dict[str, str]) -> dict[str, object]:
    response = await client.post(
        "/api/v1/devices",
        headers=headers,
        json={
            "provider": "mock",
            "external_device_id": "auth-device",
            "name": "Auth Test Inverter",
            "model": "VP-TEST",
            "serial_number": "SN-AUTH",
        },
    )
    assert response.status_code == 201, response.text
    payload: dict[str, object] = response.json()
    return payload


@pytest.mark.parametrize("api_token", [None, "", "   "])
async def test_api_auth_is_disabled_when_token_is_unset_or_blank(api_token: str | None) -> None:
    app = _app(api_token)
    database = FakeDatabase()
    _install_fake_db(app, database)

    async with _client(app) as client:
        listed = await client.get("/api/v1/devices")
        created = await client.post(
            "/api/v1/devices",
            json={
                "provider": "mock",
                "external_device_id": "public-device",
                "name": "Public Inverter",
            },
        )

    assert listed.status_code == 200
    assert listed.json() == []
    assert created.status_code == 201


async def test_health_endpoints_remain_public_when_api_token_is_set() -> None:
    app = _app(API_TOKEN)
    session = _HealthSession()

    async def _override_get_db() -> AsyncIterator[_HealthSession]:
        yield session

    app.dependency_overrides[get_db] = _override_get_db

    async with _client(app) as client:
        liveness = await client.get("/health")
        liveness_head = await client.head("/health")
        readiness = await client.get("/api/v1/health")
        readiness_head = await client.head("/api/v1/health")

    assert liveness.status_code == 200
    assert liveness_head.status_code == 200
    assert readiness.status_code == 200
    assert readiness_head.status_code == 200
    assert readiness_head.content == b""
    assert session.statements == ["SELECT 1", "SELECT 1"]


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("GET", "/api/v1/devices", None),
        (
            "POST",
            "/api/v1/devices",
            {
                "provider": "mock",
                "external_device_id": "blocked-device",
                "name": "Blocked Inverter",
            },
        ),
        ("POST", "/api/v1/notifications/test", None),
        ("GET", f"/api/v1/devices/{uuid4()}/charts/daily.png", None),
    ],
)
async def test_protected_endpoints_reject_missing_and_wrong_tokens(
    method: str,
    path: str,
    payload: dict[str, object] | None,
) -> None:
    app = _app(API_TOKEN)
    database = FakeDatabase()
    _install_fake_db(app, database)

    async with _client(app) as client:
        for headers in (
            {},
            {"Authorization": f"Bearer {WRONG_TOKEN}"},
            {"Authorization": "Bearer"},
            {"Authorization": "Basic dXNlcjpwYXNz"},
            {"X-API-Key": WRONG_TOKEN},
        ):
            response = await client.request(method, path, json=payload, headers=headers)
            assert response.status_code == 401
            assert response.json() == {"detail": "Unauthorized"}
            assert response.headers.get("www-authenticate") == "Bearer"

    assert database.state.devices == []


async def test_valid_token_works_via_bearer_and_api_key_headers() -> None:
    app = _app(API_TOKEN)
    database = FakeDatabase()
    _install_fake_db(app, database)

    async with _client(app) as client:
        bearer = {"Authorization": f"Bearer {API_TOKEN}"}
        api_key = {"X-API-Key": API_TOKEN}

        listed_bearer = await client.get("/api/v1/devices", headers=bearer)
        listed_api_key = await client.get("/api/v1/devices", headers=api_key)
        created = await _create_device(client, headers=api_key)
        device_id = created["id"]

        chart = await client.get(
            f"/api/v1/devices/{device_id}/charts/daily.png",
            params={"date": "2026-12-20"},
            headers=bearer,
        )
        notification = await client.post("/api/v1/notifications/test", headers=api_key)

    assert listed_bearer.status_code == 200
    assert listed_api_key.status_code == 200
    assert chart.status_code == 200
    assert chart.headers["content-type"] == "image/png"
    assert chart.content[:8] == b"\x89PNG\r\n\x1a\n"
    # Auth passed; the endpoint proceeds to its normal unconfigured-notifier error.
    assert notification.status_code == 400
    assert notification.json()["detail"].startswith("Telegram alerts are disabled")


async def test_api_token_is_never_logged_on_failed_or_successful_requests(
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    caplog.set_level(logging.DEBUG)
    app = _app(API_TOKEN)
    database = FakeDatabase()
    _install_fake_db(app, database)

    async with _client(app) as client:
        await client.get("/api/v1/devices", headers={"Authorization": f"Bearer {WRONG_TOKEN}"})
        await client.get("/api/v1/devices", headers={"X-API-Key": WRONG_TOKEN})
        await client.get("/api/v1/devices", headers={"Authorization": f"Bearer {API_TOKEN}"})

    captured = capsys.readouterr()
    logged = f"{caplog.text}\n{captured.out}\n{captured.err}"
    assert API_TOKEN not in logged
    assert WRONG_TOKEN not in logged


async def test_cors_preflight_is_public_and_401_keeps_cors_headers() -> None:
    settings = Settings(
        _env_file=None,
        cors_origins="https://volt-pulse.vercel.app",
        API_TOKEN=API_TOKEN,
    )
    app = create_app(settings)
    database = FakeDatabase()
    _install_fake_db(app, database)
    origin = "https://volt-pulse.vercel.app"

    async with _client(app) as client:
        preflight = await client.options(
            "/api/v1/devices",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization, x-api-key",
            },
        )
        unauthorized = await client.get("/api/v1/devices", headers={"Origin": origin})

    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == origin
    assert unauthorized.status_code == 401
    assert unauthorized.headers.get("access-control-allow-origin") == origin


async def test_gzip_preserves_cors_headers_for_authenticated_large_response() -> None:
    origin = "https://volt-pulse.vercel.app"
    app = create_app(Settings(_env_file=None, cors_origins=origin, API_TOKEN=API_TOKEN))
    database = FakeDatabase()
    _install_fake_db(app, database)
    auth_headers = {"Authorization": f"Bearer {API_TOKEN}"}

    async with _client(app) as client:
        device = await _create_device(client, headers=auth_headers)
        device_id = UUID(str(device["id"]))
        base = datetime(2025, 3, 1, 12, 0, tzinfo=UTC)
        for index in range(40):
            sample = TelemetrySample(
                id=index + 1,
                device_id=device_id,
                timestamp=base + timedelta(minutes=index),
                is_online=True,
                grid_voltage=None,
                grid_frequency=None,
                load_watts=None,
                load_percent=None,
                pv_voltage=None,
                pv_watts=None,
                battery_voltage=12.0 + index * 0.01,
                battery_current=-5.0,
                battery_power=-60.0,
                raw_soc=50.0,
                temperature=25.0,
                mode="battery",
                calc_soc=50.0,
                soc_method="ocv_init",
                raw_payload={"seed": index},
            )
            database.state.telemetry_samples.append(sample)
        database.state.next_telemetry_id = 41

        response = await client.get(
            f"/api/v1/devices/{device_id}/telemetry",
            params={"limit": 40},
            headers={
                **auth_headers,
                "Origin": origin,
                "Accept-Encoding": "gzip",
            },
        )

    assert response.status_code == 200
    assert response.headers.get("content-encoding") == "gzip"
    assert response.headers.get("access-control-allow-origin") == origin
    assert len(response.json()) == 40
