"""Event notification dispatch for volt-pulse.

The module is deliberately small and transport-agnostic: ``EventNotifier`` is a
protocol, ``TelegramNotifier`` is the only concrete implementation, and the
notifier is always optional so a missing or failing integration can never break
telemetry ingestion or polling.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Protocol, runtime_checkable

import httpx

from app.core.config import Settings
from app.core.locale import DEFAULT_LOCALE, normalize_locale
from app.core.logging import get_logger
from app.core.time_display import (
    DEFAULT_DISPLAY_TIMEZONE,
    format_display_datetime,
    parse_display_timezone,
)
from app.db.models import Device, DeviceEvent
from app.domain.daily import DailyReport
from app.services.alerts import MuteState

logger = get_logger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"
TELEGRAM_PHOTO_CAPTION_MAX = 1024
TELEGRAM_MESSAGE_MAX = 4096
DEFAULT_ENABLED_EVENTS: frozenset[str] = frozenset(
    {
        "grid_lost",
        "grid_restored",
        "low_battery",
        "soc_calibrated",
        "telemetry_stale",
        "telemetry_recovered",
        "high_discharge",
    }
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
        "telemetry_stale": "Telemetry Stale",
        "telemetry_recovered": "Telemetry Resumed",
        "high_discharge": "High Discharge",
    },
    "uk": {
        "grid_lost": "Зникло світло (перехід на батарею)",
        "grid_restored": "Електропостачання відновлено",
        "low_battery": "Низький заряд батареї",
        "soc_calibrated": "SoC відкалібровано",
        "telemetry_stale": "Немає телеметрії",
        "telemetry_recovered": "Телеметрія відновлена",
        "high_discharge": "Високий струм розряду",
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

    async def send_text(
        self,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        """Send a plain-text message; return ``True`` when it was accepted."""

    async def send_photo(
        self,
        photo_bytes: bytes,
        caption: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        """Send a photo with a caption; return ``True`` when it was accepted."""


def truncate_telegram_text(text: str, limit: int) -> str:
    """Clamp text to Telegram's character limit with a localized-safe ellipsis."""
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    clipped = text[: limit - 1].rstrip()
    return f"{clipped}…"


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
        base = "Інвертор повернувся до режиму мережі." if locale == "uk" else event.message
        outage = metadata.get("outage_seconds")
        soc = metadata.get("calc_soc")
        if isinstance(outage, int | float) and isinstance(soc, int | float):
            duration = format_duration_compact(float(outage), locale)
            if locale == "uk":
                return (
                    f"{base}\nТривалість відключення: {duration}. "  # noqa: RUF001
                    f"Заряд батареї: {soc:.1f}%."
                )
            return f"{base}\nOutage duration: {duration}. Battery SoC: {soc:.1f}%."
        return base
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
    if event_type == "telemetry_stale":
        age = metadata.get("age_seconds")
        minutes = round(float(age) / 60.0) if isinstance(age, int | float) else None
        if locale == "uk":
            if minutes is None:
                return "Телеметрія від пристрою не надходить."
            return f"Телеметрія від пристрою не надходила {minutes} хв."
        if minutes is None:
            return "No telemetry received from the device."
        return f"No telemetry received from the device for {minutes} min."
    if event_type == "telemetry_recovered":
        if locale == "uk":
            return "Телеметрія відновилася."
        return "Telemetry has resumed."
    if event_type == "high_discharge":
        current = metadata.get("battery_current")
        duration_seconds = metadata.get("duration_seconds")
        if isinstance(current, int | float) and isinstance(duration_seconds, int | float):
            duration = format_duration_compact(float(duration_seconds), locale)
            if locale == "uk":
                return f"Високий струм розряду: {abs(current):.1f} А протягом {duration}."  # noqa: RUF001
            return f"High battery discharge: {abs(current):.1f} A for {duration}."
        return event.message
    return event.message


def format_event_message(
    device: Device,
    event: DeviceEvent,
    locale: str | None = None,
    *,
    display_timezone: str = DEFAULT_DISPLAY_TIMEZONE,
) -> str:
    """Render a concise plain-text alert with local-time timestamps."""
    resolved_locale = normalize_locale(locale)
    event_type = event.event_type.strip().lower()
    severity_key = str(event.severity).lower()
    severity = _SEVERITY_LABELS[resolved_locale].get(severity_key, str(event.severity).upper())
    event_label = _EVENT_TYPE_LABELS[resolved_locale].get(
        event_type, event.event_type.replace("_", " ").title()
    )
    timestamp_text = format_display_datetime(event.timestamp, resolved_locale, display_timezone)
    labels = _FIELD_LABELS[resolved_locale]
    return (
        f"[{severity}] {event_label}\n"
        f"{labels['device']}: {device.name}\n"
        f"{labels['time']}: {timestamp_text}\n"
        f"{_event_body(event, resolved_locale)}"
    )


_DAILY_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "header": "Daily report",
        "outage": "Grid off: {duration} ({count} outage(s))",
        "grid": "Grid: {low:.0f}-{high:.0f} V (avg {avg:.0f} V)",
        "grid_none": "Grid: no voltage data",
        "peak": "Consumption: peak {peak:.0f} W, avg {avg:.0f} W",
        "peak_estimated": "Consumption: peak ~{peak:.0f} W, avg ~{avg:.0f} W (estimated)",
        "peak_mixed": (
            "Consumption: peak {peak:.0f} W, avg {avg:.0f} W (mixed measured + estimated)"
        ),
        "percent": "Load: peak {peak:.0f}%, avg {avg:.0f}%",
        "no_data": "No telemetry recorded for this day.",
        "hours": "{h} h {m} min",
        "minutes": "{m} min",
    },
    # Ukrainian strings intentionally contain Cyrillic lookalikes and en dashes.
    "uk": {
        "header": "Денний звіт",
        "outage": "Без світла: {duration} ({count} відключення)",
        "grid": "Мережа: {low:.0f}–{high:.0f} В (сер. {avg:.0f} В)",  # noqa: RUF001
        "grid_none": "Мережа: немає даних про напругу",
        "peak": "Споживання: пік {peak:.0f} Вт, сер. {avg:.0f} Вт",  # noqa: RUF001
        "peak_estimated": "Споживання: пік ~{peak:.0f} Вт, сер. ~{avg:.0f} Вт (оцінка)",  # noqa: RUF001
        "peak_mixed": (
            "Споживання: пік {peak:.0f} Вт, сер. {avg:.0f} Вт "  # noqa: RUF001
            "(виміряно + оцінка)"
        ),
        "percent": "Навантаження: пік {peak:.0f}%, сер. {avg:.0f}%",  # noqa: RUF001
        "no_data": "За цей день телеметрії немає.",  # noqa: RUF001
        "hours": "{h} год {m} хв",
        "minutes": "{m} хв",
    },
}


_COMPACT_DURATION_STRINGS: dict[str, dict[str, str]] = {
    "en": {"hours": "{h}h {m}m", "minutes": "{m}m"},
    "uk": {"hours": "{h} год {m} хв", "minutes": "{m} хв"},
}


def format_duration_compact(seconds: float, locale: str | None = None) -> str:
    """Format a duration compactly, e.g. ``3h 42m`` / ``3 год 42 хв``."""
    strings = _COMPACT_DURATION_STRINGS[normalize_locale(locale)]
    total_minutes = max(round(float(seconds) / 60.0), 0)
    hours, mins = divmod(total_minutes, 60)
    if hours > 0:
        return strings["hours"].format(h=hours, m=mins)
    return strings["minutes"].format(m=mins)


def _format_duration(minutes: float, strings: dict[str, str]) -> str:
    total = max(round(minutes), 0)
    hours, mins = divmod(total, 60)
    if hours > 0:
        return strings["hours"].format(h=hours, m=mins)
    return strings["minutes"].format(m=mins)


def format_daily_caption(report: DailyReport, locale: str | None = None) -> str:
    """Compose a concise localized Telegram caption from a daily report."""
    strings = _DAILY_STRINGS[normalize_locale(locale)]
    summary = report.summary
    lines = [f"{strings['header']} · {report.day}"]

    if report.sample_count == 0:
        lines.append(strings["no_data"])
        return "\n".join(lines)

    lines.append(
        strings["outage"].format(
            duration=_format_duration(summary.outage_minutes, strings),
            count=summary.outage_count,
        )
    )
    if (
        summary.grid_voltage_min is not None
        and summary.grid_voltage_max is not None
        and summary.grid_voltage_avg is not None
    ):
        lines.append(
            strings["grid"].format(
                low=summary.grid_voltage_min,
                high=summary.grid_voltage_max,
                avg=summary.grid_voltage_avg,
            )
        )
    else:
        lines.append(strings["grid_none"])

    has_watts = (
        summary.peak_consumption_watts is not None and summary.avg_consumption_watts is not None
    )
    if has_watts:
        if summary.measured_sample_count > 0 and summary.estimated_sample_count > 0:
            key = "peak_mixed"
        elif summary.estimated_sample_count > 0:
            key = "peak_estimated"
        else:
            key = "peak"
        lines.append(
            strings[key].format(
                peak=summary.peak_consumption_watts,
                avg=summary.avg_consumption_watts,
            )
        )
    if (
        summary.peak_load_percent is not None
        and summary.avg_load_percent is not None
        and (not has_watts or summary.load_percent_sample_count > 0)
    ):
        lines.append(
            strings["percent"].format(
                peak=summary.peak_load_percent,
                avg=summary.avg_load_percent,
            )
        )
    return "\n".join(lines)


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
        display_timezone: str = DEFAULT_DISPLAY_TIMEZONE,
        transport: httpx.AsyncBaseTransport | None = None,
        mute_state: MuteState | None = None,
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
        self._display_timezone = str(parse_display_timezone(display_timezone))
        self._timeout = httpx.Timeout(timeout_seconds)
        self._transport = transport
        self._mute_state = mute_state
        # One persistent client per notifier: reuses TCP/TLS connections instead
        # of a fresh handshake on every sendMessage/sendPhoto call.
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        """Return the shared client, creating it on first use."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=self._timeout,
                transport=self._transport,
            )
        return self._client

    async def aclose(self) -> None:
        """Close the shared HTTP client, if one was opened."""
        client = self._client
        self._client = None
        if client is not None and not client.is_closed:
            await client.aclose()

    async def notify_event(self, device: Device, event: DeviceEvent) -> bool:
        """Send ``event`` to Telegram when its type is enabled and not muted."""
        if event.event_type.strip().lower() not in self._enabled_events:
            return False
        if (
            self._mute_state is not None
            and self._mute_state.is_muted()
            and str(event.severity).strip().lower() != "critical"
        ):
            logger.info(
                "Telegram alert suppressed while muted",
                extra={
                    "event": "notifications.muted_suppressed",
                    "event_type": event.event_type,
                },
            )
            return False
        locale = normalize_locale(getattr(device, "preferred_locale", None) or self._default_locale)
        return await self._send_message(
            format_event_message(
                device,
                event,
                locale,
                display_timezone=self._display_timezone,
            )
        )

    async def send_test_message(self, locale: str | None = None) -> bool:
        """Send a localized connectivity check message."""
        return await self._send_message(format_test_message(locale or self._default_locale))

    async def send_text(
        self,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        """Send a plain text message (used for the daily text fallback)."""
        return await self._send_message(text, reply_markup=reply_markup)

    async def send_photo(
        self,
        photo_bytes: bytes,
        caption: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        """Upload a PNG image so Telegram shows it inline, not as a document."""
        url = f"{TELEGRAM_API_BASE}/bot{self._bot_token}/sendPhoto"
        data = {
            "chat_id": self._chat_id,
            "caption": truncate_telegram_text(caption, TELEGRAM_PHOTO_CAPTION_MAX),
        }
        if reply_markup is not None:
            data["reply_markup"] = json.dumps(reply_markup)
        files = {"photo": ("daily-chart.png", photo_bytes, "image/png")}
        try:
            response = await self._get_client().post(url, data=data, files=files)
        except httpx.HTTPError as exc:
            logger.warning(
                "Telegram photo upload failed",
                extra={
                    "event": "notifications.telegram_photo_failed",
                    "error_type": type(exc).__name__,
                },
            )
            return False
        return self._accepted(response, "photo")

    async def _send_message(
        self,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        url = f"{TELEGRAM_API_BASE}/bot{self._bot_token}/sendMessage"
        payload: dict[str, Any] = {
            "chat_id": self._chat_id,
            "text": truncate_telegram_text(text, TELEGRAM_MESSAGE_MAX),
            "disable_web_page_preview": True,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        try:
            response = await self._get_client().post(url, json=payload)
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

        return self._accepted(response, "message")

    def _accepted(self, response: httpx.Response, kind: str) -> bool:
        """Return whether a Telegram Bot API response reported success."""
        if not response.is_success:
            logger.warning(
                "Telegram notification rejected",
                extra={
                    "event": "notifications.telegram_rejected",
                    "kind": kind,
                    "status_code": response.status_code,
                },
            )
            return False

        try:
            body = response.json()
        except ValueError:
            logger.warning(
                "Telegram notification returned invalid JSON",
                extra={"event": "notifications.telegram_invalid_response", "kind": kind},
            )
            return False

        if not isinstance(body, dict) or body.get("ok") is not True:
            logger.warning(
                "Telegram notification was not accepted",
                extra={
                    "event": "notifications.telegram_not_ok",
                    "kind": kind,
                    "status_code": response.status_code,
                },
            )
            return False

        return True


def build_telegram_notifier(
    settings: Settings,
    *,
    mute_state: MuteState | None = None,
) -> TelegramNotifier | None:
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
        display_timezone=settings.display_timezone,
        mute_state=mute_state,
    )
