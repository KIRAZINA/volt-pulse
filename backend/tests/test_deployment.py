"""Tests for PaaS deployment settings: database URLs, CORS, and middleware."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import Settings, normalize_database_url
from app.main import create_app


@pytest.mark.parametrize(
    "raw_url",
    [
        "postgres://user:pass@host:5432/db",
        "postgresql://user:pass@host:5432/db",
        "postgresql+asyncpg://user:pass@host:5432/db",
    ],
)
def test_database_url_scheme_is_normalized_for_asyncpg(raw_url: str) -> None:
    settings = Settings(_env_file=None, database_url=raw_url)

    assert str(settings.database_url) == "postgresql+asyncpg://user:pass@host:5432/db"
    assert settings.database_connect_args() == {}


def test_database_url_moves_sslmode_to_connect_args_and_drops_channel_binding() -> None:
    settings = Settings(
        _env_file=None,
        database_url=(
            "postgresql://user:pass@host:5432/db?sslmode=require&channel_binding=require"
        ),
    )

    url = str(settings.database_url)
    assert url == "postgresql+asyncpg://user:pass@host:5432/db"
    assert "sslmode" not in url
    assert "channel_binding" not in url
    assert settings.database_connect_args() == {"ssl": "require"}


def test_database_url_normalizer_preserves_other_query_parameters() -> None:
    normalized, ssl_mode = normalize_database_url(
        "postgres://user:pass@host/db?application_name=volt&sslmode=verify-full"
    )

    assert normalized == ("postgresql+asyncpg://user:pass@host/db?application_name=volt")
    assert ssl_mode == "verify-full"


def test_local_database_url_remains_unchanged() -> None:
    raw_url = "postgresql+asyncpg://volt_pulse:volt_pulse_dev_password@localhost:5432/volt_pulse"
    settings = Settings(_env_file=None, database_url=raw_url)

    assert str(settings.database_url) == raw_url
    assert settings.database_connect_args() == {}


def test_database_url_rejects_unknown_sslmode() -> None:
    with pytest.raises(ValueError, match="Unsupported sslmode"):
        Settings(
            _env_file=None,
            database_url="postgresql://user:pass@host/db?sslmode=definitely-not-valid",
        )


async def test_async_engine_connect_args_exclude_asyncpg_unsupported_query_keys() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql://user:pass@host/db?sslmode=require&channel_binding=require",
    )
    url = str(settings.database_url)
    engine = create_async_engine(url, connect_args=settings.database_connect_args())
    try:
        _, connect_kwargs = engine.dialect.create_connect_args(make_url(url))
    finally:
        await engine.dispose()

    assert "sslmode" not in connect_kwargs
    assert "channel_binding" not in connect_kwargs
    assert connect_kwargs["host"] == "host"
    assert settings.database_connect_args() == {"ssl": "require"}


def test_cors_origins_defaults_to_local_vite_origin() -> None:
    settings = Settings(_env_file=None)

    assert settings.cors_origins == ["http://localhost:5173"]


def test_cors_origins_accepts_comma_separated_value() -> None:
    settings = Settings(
        _env_file=None,
        cors_origins="https://volt-pulse.vercel.app/, http://localhost:5173,https://preview.vercel.app",
    )

    assert settings.cors_origins == [
        "https://volt-pulse.vercel.app",
        "http://localhost:5173",
        "https://preview.vercel.app",
    ]


def test_cors_origins_accepts_json_array_value() -> None:
    settings = Settings(
        _env_file=None,
        cors_origins='["https://volt-pulse.vercel.app", "http://localhost:5173"]',
    )

    assert settings.cors_origins == [
        "https://volt-pulse.vercel.app",
        "http://localhost:5173",
    ]


def test_cors_origins_reads_comma_and_json_values_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "https://volt-pulse.vercel.app, http://localhost:5173")
    comma_settings = Settings(_env_file=None)
    assert comma_settings.cors_origins == [
        "https://volt-pulse.vercel.app",
        "http://localhost:5173",
    ]

    monkeypatch.setenv(
        "CORS_ORIGINS", '["https://volt-pulse.vercel.app", "https://preview.vercel.app"]'
    )
    json_settings = Settings(_env_file=None)
    assert json_settings.cors_origins == [
        "https://volt-pulse.vercel.app",
        "https://preview.vercel.app",
    ]


async def test_cors_middleware_allows_configured_vercel_origin() -> None:
    settings = Settings(
        _env_file=None,
        cors_origins="https://volt-pulse.vercel.app,http://localhost:5173",
    )
    app = create_app(settings)
    origin = "https://volt-pulse.vercel.app"

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        preflight = await client.options(
            "/api/v1/devices",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "accept",
            },
        )
        response = await client.get("/health", headers={"Origin": origin})

    assert preflight.headers.get("access-control-allow-origin") == origin
    assert response.headers.get("access-control-allow-origin") == origin
