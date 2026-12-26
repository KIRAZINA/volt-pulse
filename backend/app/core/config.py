"""Application settings loaded from the environment and .env files."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import AliasChoices, Field, PostgresDsn, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url

from app.core.locale import normalize_locale
from app.core.time_display import DEFAULT_DISPLAY_TIMEZONE, parse_display_timezone

_REPO_ROOT = Path(__file__).resolve().parents[3]
_BACKEND_ROOT = Path(__file__).resolve().parents[2]

_DEFAULT_DATABASE_URL = (
    "postgresql+asyncpg://volt_pulse:volt_pulse_dev_password@localhost:5432/volt_pulse"
)
_DEFAULT_PROVIDER_SECRET_KEY = "replace-with-a-long-random-secret"
_DEFAULT_CORS_ORIGINS = ("http://localhost:5173",)
_ASYNC_PG_SCHEME = "postgresql+asyncpg://"
_VALID_SSL_MODES = frozenset({"disable", "allow", "prefer", "require", "verify-ca", "verify-full"})
DEFAULT_SOC_THRESHOLDS: tuple[float, ...] = (30.0, 20.0)
DEFAULT_TELEGRAM_EVENTS = (
    "grid_lost,grid_restored,low_battery,soc_calibrated,"
    "telemetry_stale,telemetry_recovered,high_discharge"
)


def parse_soc_thresholds(raw: str) -> tuple[float, ...]:
    """Parse ``ALERT_SOC_THRESHOLDS`` into descending unique percentages."""
    values: list[float] = []
    for part in raw.split(","):
        item = part.strip()
        if not item:
            continue
        try:
            threshold = float(item)
        except ValueError as exc:
            raise ValueError(f"Invalid SoC threshold {item!r}.") from exc
        if not 0.0 <= threshold <= 100.0:
            raise ValueError(f"SoC threshold {threshold!r} must be between 0 and 100.")
        if threshold not in values:
            values.append(threshold)
    return tuple(sorted(values, reverse=True))


def normalize_database_url(raw: str) -> tuple[str, str | None]:
    """Normalize a PostgreSQL URL for SQLAlchemy + asyncpg.

    Hosted providers commonly hand out ``postgres://`` or ``postgresql://``
    URLs, sometimes with libpq-only query parameters such as ``sslmode`` and
    ``channel_binding``. asyncpg does not accept those parameters as keyword
    arguments, so they are removed from the URL and the SSL mode is returned
    separately for ``connect_args``. Local URLs without those parameters are
    left unchanged apart from ensuring the asyncpg driver scheme.
    """
    cleaned = raw.strip()
    lowered = cleaned.lower()
    if lowered.startswith("postgres://"):
        cleaned = f"{_ASYNC_PG_SCHEME}{cleaned[len('postgres://') :]}"
    elif lowered.startswith("postgresql://"):
        cleaned = f"{_ASYNC_PG_SCHEME}{cleaned[len('postgresql://') :]}"

    url = make_url(cleaned)
    query = dict(url.query)
    ssl_mode: str | None = None
    changed = False
    for key in list(query):
        lowered_key = key.lower()
        if lowered_key == "sslmode":
            value = query.pop(key)
            changed = True
            if isinstance(value, str) and value.strip():
                ssl_mode = value.strip().lower()
        elif lowered_key == "channel_binding":
            query.pop(key)
            changed = True

    if ssl_mode is not None and ssl_mode not in _VALID_SSL_MODES:
        modes = ", ".join(sorted(_VALID_SSL_MODES))
        raise ValueError(f"Unsupported sslmode {ssl_mode!r}; expected one of: {modes}.")

    if changed:
        url = url.set(query=query)
    return url.render_as_string(hide_password=False), ssl_mode


def _parse_cors_origins(value: object) -> list[str]:
    """Accept a JSON array, a comma-separated string, or a Python sequence."""
    if value is None:
        return []
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            parsed = json.loads(stripped)
            if not isinstance(parsed, list):
                raise ValueError("CORS_ORIGINS JSON value must be an array of origins.")
            items: list[object] = parsed
        else:
            items = list(stripped.split(","))
    elif isinstance(value, list | tuple | set | frozenset):
        items = list(value)
    else:
        raise ValueError("CORS_ORIGINS must be a comma-separated string or a JSON array.")

    origins: list[str] = []
    for item in items:
        if not isinstance(item, str):
            raise ValueError("CORS_ORIGINS entries must be strings.")
        origin = item.strip().rstrip("/")
        if origin and origin not in origins:
            origins.append(origin)
    return origins


AppEnvironment = Literal["development", "test", "staging", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    """Runtime configuration for the API and its integrations.

    Values are read from process environment variables first, then from an
    optional ``backend/.env``, then from the repository-root ``.env``.
    """

    model_config = SettingsConfigDict(
        env_file=(_REPO_ROOT / ".env", _BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        validate_default=True,
    )

    app_name: str = Field(default="volt-pulse", min_length=1)
    app_version: str = Field(default="0.1.0", min_length=1)
    app_env: AppEnvironment = "development"
    log_level: LogLevel = "INFO"
    database_url: PostgresDsn = Field(default=_DEFAULT_DATABASE_URL)
    # Populated from the original URL's ``sslmode`` query parameter and passed
    # to asyncpg via ``connect_args``. Hidden from serialization/logs.
    database_ssl_mode: str | None = Field(default=None, exclude=True)
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: list(_DEFAULT_CORS_ORIGINS)
    )
    provider_secret_key: SecretStr = Field(default=_DEFAULT_PROVIDER_SECRET_KEY)
    # Optional shared API token. When unset or blank, API authentication is
    # disabled. Never logged or exposed to the frontend at build time.
    api_token: str | None = Field(default=None, alias="API_TOKEN")
    db_echo: bool = False
    polling_enabled: bool = False
    poll_interval_seconds: int = Field(default=30, ge=5)
    low_battery_soc_threshold: float = Field(default=20.0, ge=0.0, le=100.0)
    max_soc_gap_seconds: int = 1800
    telemetry_stale_seconds: int = Field(default=900, ge=0)
    alert_soc_thresholds: str = "30,20"
    alert_soc_hysteresis_pct: float = Field(default=5.0, ge=0.0, le=100.0)
    alert_high_discharge_amps: float = Field(default=0.0, ge=0.0)
    alert_high_discharge_seconds: int = Field(default=180, ge=0)

    # SmartESS / DessMonitor (Eybond) provider. Credentials are optional; when
    # omitted, SmartESS authentication fails cleanly without affecting mock devices.
    smartess_base_url: str = Field(default="https://web.dessmonitor.com/public/", min_length=1)
    # Modern web-portal authentication endpoint. Login uses a signed JSON POST
    # here while device/telemetry calls stay on ``base_url``.
    smartess_auth_url: str | None = "https://api.valueclouds.com/ppr/web/dis/account/pub/authSource"
    # Microservice origin used by the modern web portal for energy-flow reads.
    smartess_api_base_url: str = Field(default="https://api.valueclouds.com", min_length=1)
    smartess_username: str | None = None
    smartess_password: SecretStr | None = None
    smartess_company_key: str = Field(default="bnrl_frRFjEz8Mkn", min_length=1)
    smartess_devcode: str | None = None
    smartess_devaddr: int = Field(default=1, ge=0)
    smartess_pn: str | None = None
    smartess_sn: str | None = None
    smartess_timeout_seconds: float = Field(default=15.0, gt=0.0)

    # Telegram alerting. Disabled by default; when enabled, both the bot token
    # and chat id must be present or no notifications are sent.
    telegram_alerts_enabled: bool = False
    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: str | None = None
    telegram_enabled_events: str = DEFAULT_TELEGRAM_EVENTS
    telegram_timeout_seconds: float = Field(default=10.0, gt=0.0)
    telegram_bot_commands_enabled: bool = False
    telegram_bot_poll_interval_seconds: float = Field(default=5.0, gt=0.0)
    display_timezone: str = Field(default=DEFAULT_DISPLAY_TIMEZONE, min_length=1)
    alert_locale: str = Field(
        default="en",
        validation_alias=AliasChoices("TELEGRAM_ALERT_LOCALE", "ALERT_LOCALE", "alert_locale"),
        min_length=1,
    )

    @field_validator(
        "smartess_auth_url",
        "smartess_username",
        "smartess_password",
        "smartess_devcode",
        "smartess_pn",
        "smartess_sn",
        "api_token",
        "telegram_bot_token",
        "telegram_chat_id",
        mode="before",
    )
    @classmethod
    def _blank_optional_to_none(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator(
        "smartess_base_url", "smartess_api_base_url", "smartess_company_key", mode="before"
    )
    @classmethod
    def _strip_required_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("alert_locale", mode="before")
    @classmethod
    def _normalize_alert_locale(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_locale(value)
        return value

    @field_validator("display_timezone", mode="before")
    @classmethod
    def _validate_display_timezone(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            parse_display_timezone(cleaned)
            return cleaned
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _normalize_cors_origins(cls, value: object) -> object:
        return _parse_cors_origins(value)

    @field_validator("alert_soc_thresholds", mode="before")
    @classmethod
    def _normalize_alert_soc_thresholds(cls, value: object) -> object:
        if value is None:
            return ""
        if isinstance(value, str):
            parse_soc_thresholds(value)
            return value.strip()
        return value

    @model_validator(mode="before")
    @classmethod
    def _prepare_database_url(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        values = dict(data)
        raw_url = values.get("database_url")
        if isinstance(raw_url, str):
            normalized, ssl_mode = normalize_database_url(raw_url)
            values["database_url"] = normalized
            if ssl_mode is not None:
                values["database_ssl_mode"] = ssl_mode
        return values

    def database_connect_args(self) -> dict[str, object]:
        """Return asyncpg connection arguments derived from the database URL."""
        if self.database_ssl_mode is None:
            return {}
        return {"ssl": self.database_ssl_mode}

    def smartess_credentials(self) -> dict[str, object]:
        """Build provider credentials for SmartESS without exposing them in logs."""
        credentials: dict[str, object] = {
            "username": self.smartess_username,
            "company_key": self.smartess_company_key,
            "devcode": self.smartess_devcode,
            "devaddr": self.smartess_devaddr,
            "pn": self.smartess_pn,
            "sn": self.smartess_sn,
        }
        if self.smartess_password is not None:
            credentials["password"] = self.smartess_password.get_secret_value()
        return credentials

    def alert_soc_threshold_list(self) -> tuple[float, ...]:
        """Return the configured SoC alert thresholds (descending)."""
        return parse_soc_thresholds(self.alert_soc_thresholds)

    def telegram_event_types(self) -> frozenset[str]:
        """Return the normalized set of event types that trigger alerts."""
        return frozenset(
            part.strip().lower() for part in self.telegram_enabled_events.split(",") if part.strip()
        )

    def telegram_configured(self) -> bool:
        """Return whether Telegram alerting is enabled and fully configured."""
        return (
            self.telegram_alerts_enabled
            and self.telegram_bot_token is not None
            and self.telegram_chat_id is not None
        )

    @field_validator("app_env", mode="before")
    @classmethod
    def _normalize_app_env(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _reject_placeholder_secret_in_production(self) -> Self:
        if self.app_env != "production":
            return self
        secret = self.provider_secret_key.get_secret_value()
        if not secret or secret == _DEFAULT_PROVIDER_SECRET_KEY:
            raise ValueError(
                "PROVIDER_SECRET_KEY must be set to a non-placeholder value in production."
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings instance."""
    return Settings()
