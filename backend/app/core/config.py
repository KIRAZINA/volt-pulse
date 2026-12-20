"""Application settings loaded from the environment and .env files."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import AliasChoices, Field, PostgresDsn, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.locale import normalize_locale

_REPO_ROOT = Path(__file__).resolve().parents[3]
_BACKEND_ROOT = Path(__file__).resolve().parents[2]

_DEFAULT_DATABASE_URL = (
    "postgresql+asyncpg://volt_pulse:volt_pulse_dev_password@localhost:5432/volt_pulse"
)
_DEFAULT_PROVIDER_SECRET_KEY = "replace-with-a-long-random-secret"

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
    provider_secret_key: SecretStr = Field(default=_DEFAULT_PROVIDER_SECRET_KEY)
    db_echo: bool = False
    polling_enabled: bool = False
    poll_interval_seconds: int = Field(default=60, ge=5)
    low_battery_soc_threshold: float = Field(default=20.0, ge=0.0, le=100.0)
    max_soc_gap_seconds: int = 1800

    # SmartESS / DessMonitor (Eybond) provider. Credentials are optional; when
    # omitted, SmartESS authentication fails cleanly without affecting mock devices.
    smartess_base_url: str = Field(default="https://api.valueclouds.com/public/", min_length=1)
    # Optional modern web-portal authentication endpoint. When set, login uses a
    # signed JSON POST here while device/telemetry calls stay on ``base_url``.
    # Leave unset to keep the legacy ``GET /public/?action=authSource`` flow.
    smartess_auth_url: str | None = None
    smartess_username: str | None = None
    smartess_password: SecretStr | None = None
    smartess_company_key: str = Field(default="bnrl_frRFjjf8M", min_length=1)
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
    telegram_enabled_events: str = "grid_lost,grid_restored,low_battery,soc_calibrated"
    telegram_timeout_seconds: float = Field(default=10.0, gt=0.0)
    telegram_bot_commands_enabled: bool = False
    telegram_bot_poll_interval_seconds: float = Field(default=5.0, gt=0.0)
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

    @field_validator("smartess_base_url", "smartess_company_key", mode="before")
    @classmethod
    def _strip_required_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("alert_locale", mode="before")
    @classmethod
    def _normalize_alert_locale(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_locale(value)
        return value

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
