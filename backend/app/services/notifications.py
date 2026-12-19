"""Event notification dispatch for volt-pulse.

The module is deliberately small and transport-agnostic: ``EventNotifier`` is a
protocol, ``TelegramNotifier`` is the only concrete implementation, and the
notifier is always optional so a missing or failing integration can never break
telemetry ingestion or polling.
"""

from __future__ import annotations

from datetime import UTC
from typing import Protocol, runtime_checkable

import httpx

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models import Device, DeviceEvent

logger = get_logger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"
DEFAULT_ENABLED_EVENTS: frozenset[str] = frozenset(
    {"grid_lost", "grid_restored", "low_battery", "soc_calibrated"}
)

_SEVERITY_LABELS: dict[str, str] = {
    "info": "INFO",
    "warning": "WARNING",
    "critical": "CRITICAL",
}

_EVENT_TYPE_LABELS: dict[str, str] = {
    "grid_lost": "Grid Lost",
    "grid_restored": "Grid Restored",
    "low_battery": "Low Battery",
    "soc_calibrated": "SoC Calibrated",
}


@runtime_checkable
class EventNotifier(Protocol):
    """Minimal interface for delivering device events to an external channel."""

    async def notify_event(self, device: Device, event: DeviceEvent) -> bool:
        """Deliver one event; return ``True`` when it was accepted."""

    async def send_test_message(self) -> bool:
        """Send a connectivity check; return ``True`` when it was accepted."""


def format_event_message(device: Device, event: DeviceEvent) -> str:
    """Render a concise plain-text alert for a device event."""
    severity = _SEVERITY_LABELS.get(str(event.severity).lower(), str(event.severity).upper())
    event_label = _EVENT_TYPE_LABELS.get(
        event.event_type, event.event_type.replace("_", " ").title()
    )
    timestamp = event.timestamp
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    timestamp_text = timestamp.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    return (
        f"[{severity}] {event_label}\n"
        f"Device: {device.name}\n"
        f"Time: {timestamp_text}\n"
        f"{event.message}"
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
        self._timeout = httpx.Timeout(timeout_seconds)
        self._transport = transport

    async def notify_event(self, device: Device, event: DeviceEvent) -> bool:
        """Send ``event`` to Telegram when its type is enabled."""
        if event.event_type.strip().lower() not in self._enabled_events:
            return False
        return await self._send_message(format_event_message(device, event))

    async def send_test_message(self) -> bool:
        """Send a fixed connectivity check message."""
        return await self._send_message(
            "volt-pulse test notification: Telegram alerts are configured correctly."
        )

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
    )
