"""Tests for PaaS deployment settings: database URLs, CORS, and middleware."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import Settings, normalize_database_url
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def _render_env_entries() -> dict[str, dict[str, str]]:
    """Parse ``render.yaml`` envVars into ``{key: {value/sync: ...}}``."""
    entries: dict[str, dict[str, str]] = {}
    current_key: str | None = None
    for line in (REPO_ROOT / "render.yaml").read_text(encoding="utf-8").splitlines():
        key_match = re.match(r"^\s*-\s*key:\s*(\S+)\s*$", line)
        if key_match:
            current_key = key_match.group(1)
            entries[current_key] = {}
            continue
        if current_key is None:
            continue
        attribute_match = re.match(r"^\s+(value|sync):\s*(.+?)\s*$", line)
        if attribute_match:
            entries[current_key][attribute_match.group(1)] = attribute_match.group(2).strip('"')
    return entries


def _env_example_values() -> dict[str, str]:
    """Parse uncommented ``KEY=value`` pairs from ``.env.example``."""
    values: dict[str, str] = {}
    for line in (REPO_ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip()
    return values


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


def test_render_blueprint_declares_required_env_vars_and_probe() -> None:
    render_text = (REPO_ROOT / "render.yaml").read_text(encoding="utf-8")
    entries = _render_env_entries()
    required_keys = {
        "APP_ENV",
        "DATABASE_URL",
        "PROVIDER_SECRET_KEY",
        "CORS_ORIGINS",
        "API_TOKEN",
        "SMARTESS_USERNAME",
        "SMARTESS_PASSWORD",
        "SMARTESS_COMPANY_KEY",
        "SMARTESS_BASE_URL",
        "SMARTESS_AUTH_URL",
        "SMARTESS_DEVCODE",
        "SMARTESS_DEVADDR",
        "SMARTESS_PN",
        "SMARTESS_SN",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_CHAT_ID",
        "TELEGRAM_ALERTS_ENABLED",
        "TELEGRAM_BOT_COMMANDS_ENABLED",
        "TELEGRAM_ALERT_LOCALE",
        "DISPLAY_TIMEZONE",
        "POLLING_ENABLED",
    }

    assert required_keys <= entries.keys()
    assert "healthCheckPath: /api/v1/health" in render_text
    assert "rootDir: backend" in render_text
    assert "dockerfilePath: ./Dockerfile" in render_text
    assert entries["APP_ENV"].get("value") == "production"
    assert entries["TELEGRAM_ALERTS_ENABLED"].get("value") == "true"
    assert entries["TELEGRAM_BOT_COMMANDS_ENABLED"].get("value") == "true"
    assert entries["TELEGRAM_ALERT_LOCALE"].get("value") == "uk"
    assert entries["DISPLAY_TIMEZONE"].get("value") == "Europe/Kyiv"
    assert entries["POLLING_ENABLED"].get("value") == "true"
    for key in (
        "DATABASE_URL",
        "PROVIDER_SECRET_KEY",
        "CORS_ORIGINS",
        "API_TOKEN",
        "SMARTESS_USERNAME",
        "SMARTESS_PASSWORD",
        "SMARTESS_COMPANY_KEY",
        "SMARTESS_BASE_URL",
        "SMARTESS_AUTH_URL",
        "SMARTESS_DEVCODE",
        "SMARTESS_DEVADDR",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_CHAT_ID",
    ):
        assert entries[key].get("sync") == "false", f"{key} must be set in the Render dashboard"


def test_poll_interval_defaults_to_30_seconds() -> None:
    assert Settings.model_fields["poll_interval_seconds"].default == 30
    assert _env_example_values()["POLL_INTERVAL_SECONDS"] == "30"
    compose_text = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "POLL_INTERVAL_SECONDS: ${POLL_INTERVAL_SECONDS:-30}" in compose_text


def test_smartess_config_defaults_and_env_example_do_not_drift() -> None:
    fields = Settings.model_fields
    env_example = _env_example_values()

    assert fields["smartess_base_url"].default == env_example["SMARTESS_BASE_URL"]
    assert fields["smartess_base_url"].default == "https://web.dessmonitor.com/public/"
    assert fields["smartess_auth_url"].default == env_example["SMARTESS_AUTH_URL"]
    assert (
        fields["smartess_auth_url"].default
        == "https://api.valueclouds.com/ppr/web/dis/account/pub/authSource"
    )
    assert fields["smartess_company_key"].default == env_example["SMARTESS_COMPANY_KEY"]
    assert fields["smartess_company_key"].default == "bnrl_frRFjEz8Mkn"
    assert set(_render_env_entries()) <= set(env_example)


def test_smart_alert_settings_defaults_docs_and_validation() -> None:
    settings = Settings(_env_file=None)
    fields = Settings.model_fields
    env_example = _env_example_values()
    render_entries = _render_env_entries()

    assert settings.telemetry_stale_seconds == 900
    assert settings.alert_soc_thresholds == "30,20"
    assert settings.alert_soc_threshold_list() == (30.0, 20.0)
    assert settings.alert_soc_hysteresis_pct == 5.0
    assert settings.alert_high_discharge_amps == 0.0
    assert settings.alert_high_discharge_seconds == 180
    assert settings.telegram_event_types() >= {
        "grid_lost",
        "grid_restored",
        "low_battery",
        "telemetry_stale",
        "telemetry_recovered",
        "high_discharge",
    }

    assert fields["telemetry_stale_seconds"].default == 900
    assert env_example["TELEMETRY_STALE_SECONDS"] == "900"
    assert env_example["ALERT_SOC_THRESHOLDS"] == settings.alert_soc_thresholds
    assert env_example["ALERT_SOC_HYSTERESIS_PCT"] == "5.0"
    assert env_example["ALERT_HIGH_DISCHARGE_AMPS"] == "0"
    assert env_example["ALERT_HIGH_DISCHARGE_SECONDS"] == "180"
    assert env_example["TELEGRAM_ENABLED_EVENTS"] == fields["telegram_enabled_events"].default
    assert render_entries["ALERT_SOC_THRESHOLDS"].get("value") == "30,20"
    assert render_entries["ALERT_HIGH_DISCHARGE_AMPS"].get("value") == "0"

    configured = Settings(
        _env_file=None,
        alert_soc_thresholds="20, 30, 20",
        alert_soc_hysteresis_pct=7.5,
        alert_high_discharge_amps=45.0,
        alert_high_discharge_seconds=60,
        telemetry_stale_seconds=300,
    )
    assert configured.alert_soc_threshold_list() == (30.0, 20.0)
    assert configured.alert_high_discharge_amps == 45.0
    assert configured.telemetry_stale_seconds == 300

    with pytest.raises(ValueError, match="Invalid SoC threshold"):
        Settings(_env_file=None, alert_soc_thresholds="30,not-a-number")
    with pytest.raises(ValueError, match="must be between 0 and 100"):
        Settings(_env_file=None, alert_soc_thresholds="120")
    with pytest.raises(ValueError, match="greater than or equal to 0"):
        Settings(_env_file=None, alert_high_discharge_amps=-1.0)


def test_display_timezone_defaults_docs_and_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert Settings(_env_file=None).display_timezone == "Europe/Kyiv"
    assert _env_example_values()["DISPLAY_TIMEZONE"] == "Europe/Kyiv"
    assert _render_env_entries()["DISPLAY_TIMEZONE"].get("value") == "Europe/Kyiv"
    compose_text = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "DISPLAY_TIMEZONE: ${DISPLAY_TIMEZONE:-Europe/Kyiv}" in compose_text

    monkeypatch.setenv("DISPLAY_TIMEZONE", " America/New_York ")
    assert Settings(_env_file=None).display_timezone == "America/New_York"

    for invalid in ("", "   ", "Mars/Phobos"):
        with pytest.raises(ValueError, match=r"Unknown display timezone|non-empty IANA"):
            Settings(_env_file=None, display_timezone=invalid)


def test_telegram_bot_commands_are_off_by_default_and_can_be_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fields = Settings.model_fields
    assert fields["telegram_bot_commands_enabled"].default is False
    assert fields["telegram_bot_poll_interval_seconds"].default == 5.0

    monkeypatch.setenv("TELEGRAM_BOT_COMMANDS_ENABLED", "true")
    monkeypatch.setenv("TELEGRAM_BOT_POLL_INTERVAL_SECONDS", "2.5")
    settings = Settings(_env_file=None)

    assert settings.telegram_bot_commands_enabled is True
    assert settings.telegram_bot_poll_interval_seconds == 2.5
