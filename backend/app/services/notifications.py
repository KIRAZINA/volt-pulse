"""Event notification dispatch for volt-pulse.

The module is deliberately small and transport-agnostic: ``EventNotifier`` is a
protocol, ``TelegramNotifier`` is the only concrete implementation, and the
notifier is always optional so a missing or failing integration can never break
telemetry ingestion or polling.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC
from typing import Protocol, runtime_checkable

import httpx

from app.core.config import Settings
from app.core.locale import DEFAULT_LOCALE, normalize_locale
from app.core.logging import get_logger
from app.db.models import Device, DeviceEvent

logger = get_logger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"
DEFAULT_ENABLED_EVENTS: frozenset[str] = frozenset(
    {"grid_lost", "grid_restored", "low_battery", "soc_calibrated"}
)

_SEVERITY_LABELS: dict[str, dict[str, str]] = {
    "en": {"info": "INFO", "warning": "WARNING", "critical": "CRITICAL"},
    "uk": {"info": "ІНФО", "warning": "ПОПЕРЕДЖЕННЯ", "critical": "КРИТИЧНО"},
}

_EVENT_TYPE_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "grid_lost": "Grid Lost",
        "grid_restored": "Grid Restored",
        "low_battery": "Low Battery",
        "soc_calibrated": "SoC Calibrated",
    },
    "uk": {
        "grid_lost": "Зникло світло (перехід на батарею)",
        "grid_restored": "Електропостачання відновлено",
        "low_battery": "Низький заряд батареї",
        "soc_calibrated": "SoC відкалібровано",
    },
}

_FIELD_LABELS: dict[str, dict[str, str]] = {
    "en": {"device": "Device", "time": "Time"},
    "uk": {"device": "Пристрій", "time": "Час"},
}

_TEST_MESSAGES: dict[str, str] = {
    "en": "volt-pulse test notification: Telegram alerts are configured correctly.",
    "uk": ("Тестове сповіщення Volt Pulse\nTelegram-сповіщення налаштовано правильно."),
}


@runtime_checkable
class EventNotifier(Protocol):
    """Minimal interface for delivering device events to an external channel."""

    async def notify_event(self, device: Device, event: DeviceEvent) -> bool:
        """Deliver one event; return ``True`` when it was accepted."""

    async def send_test_message(self, locale: str | None = None) -> bool:
        """Send a connectivity check; return ``True`` when it was accepted."""


def format_test_message(locale: str | None = None) -> str:
    """Render the localized Telegram test alert."""
    return _TEST_MESSAGES[normalize_locale(locale)]


def _event_body(event: DeviceEvent, locale: str) -> str:
    event_type = event.event_type.strip().lower()
    metadata = event.metadata_json if isinstance(event.metadata_json, Mapping) else {}

    if event_type == "grid_lost":
        if locale == "uk":
            return "Інвертор перейшов на живлення від батареї."
        return event.message
    if event_type == "grid_restored":
        if locale == "uk":
            return "Інвертор повернувся до режиму мережі."
        return event.message
    if event_type == "low_battery":
        soc = metadata.get("calc_soc")
        threshold = metadata.get("threshold")
        if isinstance(soc, int | float) and isinstance(threshold, int | float):
            if locale == "uk":
                return f"Заряд {soc:.1f}% на або нижче порогу {threshold:.1f}%."  # noqa: RUF001
            return (
                f"Battery state of charge {soc:.1f}% is at or below the {threshold:.1f}% threshold."
            )
        return event.message
    if event_type == "soc_calibrated":
        soc = metadata.get("soc_percent")
        method = metadata.get("method")
        note = metadata.get("note")
        if method == "manual_calibration" and isinstance(soc, int | float):
            if locale == "uk":
                body = f"Заряд батареї відкалібровано вручну до {soc:.1f}%."
                if isinstance(note, str) and note.strip():
                    body = f"{body} Примітка: {note.strip()}"
                return body
            body = f"Battery state of charge manually calibrated to {soc:.1f}%."
            if isinstance(note, str) and note.strip():
                body = f"{body} Note: {note.strip()}"
            return body
        if isinstance(soc, int | float):
            if locale == "uk":
                return f"Заряд батареї відкалібровано до {soc:.1f}% під час повного заряду."
            return f"Battery state of charge calibrated to {soc:.1f}% at full charge."
        return event.message
    return event.message


def format_event_message(device: Device, event: DeviceEvent, locale: str | None = None) -> str:
    """Render a concise plain-text alert for a device event."""
    resolved_locale = normalize_locale(locale)
    event_type = event.event_type.strip().lower()
    severity_key = str(event.severity).lower()
    severity = _SEVERITY_LABELS[resolved_locale].get(severity_key, str(event.severity).upper())
    event_label = _EVENT_TYPE_LABELS[resolved_locale].get(
        event_type, event.event_type.replace("_", " ").title()
    )
    timestamp = event.timestamp
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    timestamp_text = timestamp.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    labels = _FIELD_LABELS[resolved_locale]
    return (
        f"[{severity}] {event_label}\n"
        f"{labels['device']}: {device.name}\n"
        f"{labels['time']}: {timestamp_text}\n"
        f"{_event_body(event, resolved_locale)}"
    )


class TelegramNotifier:
    """Send device events to a Telegram chat through the Bot API."""

    def __init__(
        self,
        *,
        bot_token: str,
        chat_id: str,
        enabled_events: frozenset[str] = DEFAULT_ENABLED_EVENTS,
        timeout_seconds: float = 10.0,
        default_locale: str = DEFAULT_LOCALE,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not bot_token:
            raise ValueError("bot_token must not be empty.")
        if not chat_id:
            raise ValueError("chat_id must not be empty.")
        if timeout_seconds <= 0.0:
            raise ValueError("timeout_seconds must be positive.")
        self._bot_token = bot_token
        self._chat_id = chat_id
        self._enabled_events = frozenset(
            item.strip().lower() for item in enabled_events if item.strip()
        )
        self._default_locale = normalize_locale(default_locale)
        self._timeout = httpx.Timeout(timeout_seconds)
        self._transport = transport

    async def notify_event(self, device: Device, event: DeviceEvent) -> bool:
        """Send ``event`` to Telegram when its type is enabled."""
        if event.event_type.strip().lower() not in self._enabled_events:
            return False
        locale = normalize_locale(getattr(device, "preferred_locale", None) or self._default_locale)
        return await self._send_message(format_event_message(device, event, locale))

    async def send_test_message(self, locale: str | None = None) -> bool:
        """Send a localized connectivity check message."""
        return await self._send_message(format_test_message(locale or self._default_locale))

    async def _send_message(self, text: str) -> bool:
        url = f"{TELEGRAM_API_BASE}/bot{self._bot_token}/sendMessage"
        payload = {
            "chat_id": self._chat_id,
            "text": text,
            "disable_web_page_preview": True,
        }
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                transport=self._transport,
            ) as client:
                response = await client.post(url, json=payload)
        except httpx.HTTPError as exc:
            # Never include the request URL: it embeds the bot token.
            logger.warning(
                "Telegram notification failed",
                extra={
                    "event": "notifications.telegram_failed",
                    "error_type": type(exc).__name__,
                },
            )
            return False

        if not response.is_success:
            logger.warning(
                "Telegram notification rejected",
                extra={
                    "event": "notifications.telegram_rejected",
                    "status_code": response.status_code,
                },
            )
            return False

        try:
            body = response.json()
        except ValueError:
            logger.warning(
                "Telegram notification returned invalid JSON",
                extra={"event": "notifications.telegram_invalid_response"},
            )
            return False

        if not isinstance(body, dict) or body.get("ok") is not True:
            logger.warning(
                "Telegram notification was not accepted",
                extra={
                    "event": "notifications.telegram_not_ok",
                    "status_code": response.status_code,
                },
            )
            return False

        return True


def build_telegram_notifier(settings: Settings) -> TelegramNotifier | None:
    """Return a configured notifier, or ``None`` when disabled or incomplete."""
    if not settings.telegram_configured():
        return None
    token = settings.telegram_bot_token
    chat_id = settings.telegram_chat_id
    if token is None or chat_id is None:
        return None
    return TelegramNotifier(
        bot_token=token.get_secret_value(),
        chat_id=chat_id,
        enabled_events=settings.telegram_event_types(),
        timeout_seconds=settings.telegram_timeout_seconds,
        default_locale=settings.alert_locale,
    )
