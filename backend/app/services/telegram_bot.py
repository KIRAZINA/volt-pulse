"""Optional Telegram bot command polling for on-demand charts and status.

The bot only answers updates that arrive from the configured ``chat_id``;
every other chat is ignored. It is off by default and runs as a single
background task started from the application lifespan.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.core.config import Settings
from app.core.locale import normalize_locale
from app.core.logging import get_logger
from app.core.time_display import format_display_datetime
from app.domain.soc_engine import FULL_CHARGE_SOC_THRESHOLD
from app.services.alerts import MuteState
from app.services.notifications import TelegramNotifier, format_duration_compact

logger = get_logger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"
KYIV_TZ = ZoneInfo("Europe/Kyiv")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MUTE_DURATION_RE = re.compile(r"^(\d+)([mhd])$", re.IGNORECASE)
_MUTE_UNITS_SECONDS = {"m": 60, "h": 3600, "d": 86400}

_HELP: dict[str, str] = {
    "en": (
        "volt-pulse commands:\n"
        "/status — grid state, battery readings and runtime\n"
        "/today — today's chart and summary\n"
        "/yesterday — yesterday's text summary\n"
        "/charts [YYYY-MM-DD] — chart for a day (default today)\n"
        "/mute [2h|30m|off] — quiet non-critical alerts or show status\n"
        "/help — this message"
    ),
    "uk": (
        "Команди volt-pulse:\n"
        "/status — стан мережі, батареї та час роботи\n"
        "/today — графік і зведення за сьогодні\n"  # noqa: RUF001
        "/yesterday — текстове зведення за вчора\n"
        "/charts [YYYY-MM-DD] — графік за день (типово сьогодні)\n"
        "/mute [2h|30m|off] — тихі сповіщення або статус\n"  # noqa: RUF001
        "/help — ця довідка"
    ),
}

_COMMAND_DESCRIPTIONS: dict[str, tuple[tuple[str, str], ...]] = {
    "en": (
        ("status", "Grid state, battery readings and runtime"),
        ("today", "Today's chart and summary"),
        ("yesterday", "Yesterday's text summary"),
        ("charts", "Chart for a date: /charts YYYY-MM-DD"),
        ("mute", "Quiet alerts: /mute 2h or /mute off"),
        ("help", "Show available commands"),
    ),
    "uk": (
        ("status", "Стан мережі, батареї та час роботи"),
        ("today", "Графік і зведення за сьогодні"),  # noqa: RUF001
        ("yesterday", "Текстове зведення за вчора"),
        ("charts", "Графік за дату: /charts YYYY-MM-DD"),
        ("mute", "Тихі сповіщення: /mute 2h або /mute off"),  # noqa: RUF001
        ("help", "Показати доступні команди"),
    ),
}

_MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "invalid_date": "Invalid date. Use /charts YYYY-MM-DD.",
        "future_date": "Future dates are not available.",
        "status_unavailable": "No telemetry data is available yet.",
        "status_header": "Device: {device}",
        "grid_online": "Grid: ONLINE — online for {duration}",
        "grid_online_no_duration": "Grid: ONLINE",
        "grid_offline": "Grid: OFFLINE — grid lost {duration} ago",
        "grid_offline_no_duration": "Grid: OFFLINE",
        "grid_unknown": "Grid: UNKNOWN",
        "battery_line": (
            "Battery: {voltage:.1f} V / {current:.1f} A / {power:.1f} W / SoC {soc:.1f}%"
        ),
        "battery_no_soc": "Battery: {voltage:.1f} V / {current:.1f} A / {power:.1f} W / SoC n/a",
        "runtime": "Estimated runtime: ~{duration}",
        "charge_eta": "~{duration} to full",
        "full": "Battery status: Fully charged",
        "charging": "Battery status: Charging",
        "discharging": "Battery status: Discharging",
        "idle": "Battery status: Idle",
        "muted_set": "Notifications muted for {duration} (until {until}).",
        "muted_off": "Notifications unmuted.",
        "mute_status_off": "Notifications are not muted.",
        "mute_status_on": "Notifications muted until {until} (remaining {remaining}).",
        "mute_usage": "Usage: /mute <duration> (e.g. 2h, 30m), /mute off, or /mute for status.",
    },
    "uk": {
        "invalid_date": "Некоректна дата. Використайте /charts YYYY-MM-DD.",
        "future_date": "Майбутні дати недоступні.",
        "status_unavailable": "Даних телеметрії ще немає.",
        "status_header": "Пристрій: {device}",
        "grid_online": "Мережа: ONLINE — в мережі {duration}",
        "grid_online_no_duration": "Мережа: ONLINE",
        "grid_offline": "Мережа: OFFLINE — світла немає вже {duration}",
        "grid_offline_no_duration": "Мережа: OFFLINE",
        "grid_unknown": "Мережа: UNKNOWN",
        "battery_line": (
            "Батарея: {voltage:.1f} В / {current:.1f} А / {power:.1f} Вт / SoC {soc:.1f}%"  # noqa: RUF001
        ),
        "battery_no_soc": "Батарея: {voltage:.1f} В / {current:.1f} А / {power:.1f} Вт / SoC n/a",  # noqa: RUF001
        "runtime": "Орієнтовний час роботи: ~{duration}",
        "charge_eta": "~{duration} до 100%",
        "full": "Стан батареї: повністю заряджена",
        "charging": "Стан батареї: заряджається",
        "discharging": "Стан батареї: розряджається",
        "idle": "Стан батареї: без навантаження",
        "muted_set": "Сповіщення вимкнено на {duration} (до {until}).",
        "muted_off": "Сповіщення знову увімкнено.",
        "mute_status_off": "Сповіщення не вимкнено.",
        "mute_status_on": "Сповіщення вимкнено до {until} (залишилось {remaining}).",
        "mute_usage": "Використання: /mute <тривалість> (напр. 2h, 30m), /mute off або /mute.",  # noqa: RUF001
    },
}

_BUTTONS: dict[str, dict[str, str]] = {
    "en": {
        "prev": "← Prev day",
        "refresh": "Refresh",
        "next": "Next day →",
        "today_chart": "Today's Chart",
    },
    "uk": {
        "prev": "← Попередній день",
        "refresh": "Оновити",
        "next": "Наступний день →",
        "today_chart": "Графік за сьогодні",
    },
}


def build_bot_commands(locale: str | None = None) -> list[dict[str, str]]:
    """Return Telegram ``setMyCommands`` entries localized for ``locale``."""
    resolved = normalize_locale(locale)
    return [
        {"command": command, "description": description}
        for command, description in _COMMAND_DESCRIPTIONS[resolved]
    ]


def _accepts_keyword(callback: Callable[..., object], keyword: str) -> bool:
    try:
        parameters = inspect.signature(callback).parameters
    except (TypeError, ValueError):
        return False
    parameter = parameters.get(keyword)
    if parameter is not None:
        return parameter.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        )
    return any(item.kind == inspect.Parameter.VAR_KEYWORD for item in parameters.values())


@dataclass(frozen=True, slots=True)
class StatusSnapshot:
    """Latest device telemetry summary rendered by ``/status``."""

    device_name: str
    grid_state: str = "unknown"
    grid_state_since: datetime | None = None
    mode: str = "unknown"
    battery_voltage: float | None = None
    battery_current: float | None = None
    battery_power: float | None = None
    soc_percent: float | None = None
    runtime_hours: float | None = None
    sample_timestamp: datetime | None = None
    estimated_charge_minutes: float | None = None


def _normalize_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def format_status_message(
    snapshot: StatusSnapshot | None,
    locale: str | None = None,
    *,
    now: datetime | None = None,
) -> str:
    """Render the localized ``/status`` reply from a telemetry snapshot."""
    resolved = normalize_locale(locale)
    strings = _MESSAGES[resolved]
    if snapshot is None:
        return strings["status_unavailable"]
    lines = [strings["status_header"].format(device=snapshot.device_name)]

    grid_state = (snapshot.grid_state or "unknown").strip().lower()
    if grid_state in {"online", "offline"} and snapshot.grid_state_since is not None:
        current = _normalize_utc(now) if now is not None else datetime.now(UTC)
        elapsed = max(
            (current - _normalize_utc(snapshot.grid_state_since)).total_seconds(),
            0.0,
        )
        duration = format_duration_compact(elapsed, resolved)
        key = "grid_online" if grid_state == "online" else "grid_offline"
        lines.append(strings[key].format(duration=duration))
    elif grid_state == "online":
        lines.append(strings["grid_online_no_duration"])
    elif grid_state == "offline":
        lines.append(strings["grid_offline_no_duration"])
    else:
        lines.append(strings["grid_unknown"])

    if snapshot.battery_voltage is not None and snapshot.battery_current is not None:
        current_amps = snapshot.battery_current
        power = snapshot.battery_power
        if power is None:
            power = snapshot.battery_voltage * current_amps
        if snapshot.soc_percent is not None:
            lines.append(
                strings["battery_line"].format(
                    voltage=snapshot.battery_voltage,
                    current=current_amps,
                    power=power,
                    soc=snapshot.soc_percent,
                )
            )
        else:
            lines.append(
                strings["battery_no_soc"].format(
                    voltage=snapshot.battery_voltage,
                    current=current_amps,
                    power=power,
                )
            )
        if current_amps < 0.0 and snapshot.runtime_hours is not None:
            lines.append(
                strings["runtime"].format(
                    duration=format_duration_compact(snapshot.runtime_hours * 3600.0, resolved)
                )
            )
        elif current_amps >= 0.0 and (
            snapshot.soc_percent is not None and snapshot.soc_percent >= FULL_CHARGE_SOC_THRESHOLD
        ):
            lines.append(strings["full"])
        elif current_amps > 0.0:
            lines.append(strings["charging"])
            if snapshot.estimated_charge_minutes is not None:
                lines.append(
                    strings["charge_eta"].format(
                        duration=format_duration_compact(
                            snapshot.estimated_charge_minutes * 60.0, resolved
                        )
                    )
                )
        elif current_amps < 0.0:
            lines.append(strings["discharging"])
        else:
            lines.append(strings["idle"])

    return "\n".join(lines)


def parse_command(text: str | None) -> str | None:
    """Return the leading bot command (lowercased, without ``@bot`` suffix)."""
    parsed = parse_command_parts(text)
    return parsed[0] if parsed is not None else None


def parse_command_parts(text: str | None) -> tuple[str, list[str]] | None:
    """Return the leading command and whitespace-separated arguments."""
    if not text:
        return None
    stripped = text.strip()
    if not stripped.startswith("/"):
        return None
    parts = stripped.split()
    if not parts:
        return None
    command = parts[0].split("@")[0].lower()
    return command, parts[1:]


def parse_iso_date(raw: str) -> date:
    """Parse a strict ``YYYY-MM-DD`` date, raising ``ValueError`` if invalid."""
    if not _ISO_DATE_RE.match(raw):
        raise ValueError("Date must use YYYY-MM-DD.")
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError("Date must use YYYY-MM-DD.") from exc


def parse_mute_duration(raw: str) -> int | None:
    """Parse a mute duration such as ``2h``, ``30m``, or ``8h`` into seconds."""
    match = _MUTE_DURATION_RE.match(raw.strip())
    if match is None:
        return None
    try:
        amount = int(match.group(1))
    except ValueError:
        return None
    if amount <= 0:
        return None
    return amount * _MUTE_UNITS_SECONDS[match.group(2).lower()]


def _charts_keyboard(day: date, *, today: date, locale: str) -> dict[str, Any]:
    labels = _BUTTONS[locale]
    previous_day = day - timedelta(days=1)
    next_day = day + timedelta(days=1)
    return {
        "inline_keyboard": [
            [
                {
                    "text": labels["prev"],
                    "callback_data": f"charts:{previous_day.isoformat()}",
                },
                {
                    "text": labels["refresh"],
                    "callback_data": f"charts:{day.isoformat()}",
                },
                {
                    "text": labels["next"],
                    "callback_data": f"charts:{next_day.isoformat()}",
                },
            ]
        ]
    }


def _status_keyboard(*, today: date, locale: str) -> dict[str, Any]:
    labels = _BUTTONS[locale]
    return {
        "inline_keyboard": [
            [
                {"text": labels["refresh"], "callback_data": "status:refresh"},
                {
                    "text": labels["today_chart"],
                    "callback_data": f"charts:{today.isoformat()}",
                },
            ]
        ]
    }


class TelegramPollError(RuntimeError):
    """A recoverable Telegram polling failure carrying optional backoff hints."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class TelegramBotCommandPoller:
    """Long-poll Telegram updates and answer authorized bot commands."""

    def __init__(
        self,
        *,
        notifier: TelegramNotifier,
        chat_id: str,
        settings: Settings,
        send_daily_chart: Callable[..., Awaitable[bool]],
        send_daily_summary: Callable[..., Awaitable[bool]] | None = None,
        get_status: Callable[[], Awaitable[StatusSnapshot | None]] | None = None,
        mute_state: MuteState | None = None,
        clock: Callable[[], datetime] | None = None,
        interval_seconds: float = 5.0,
        initial_backoff_seconds: float = 1.0,
        max_backoff_seconds: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if interval_seconds <= 0.0:
            raise ValueError("interval_seconds must be positive.")
        if initial_backoff_seconds <= 0.0:
            raise ValueError("initial_backoff_seconds must be positive.")
        if max_backoff_seconds < initial_backoff_seconds:
            raise ValueError("max_backoff_seconds must be >= initial_backoff_seconds.")
        self._notifier = notifier
        self._chat_id = str(chat_id)
        self._settings = settings
        self._send_daily_chart = send_daily_chart
        self._send_daily_summary = send_daily_summary
        self._get_status = get_status
        self._clock = clock or (lambda: datetime.now(UTC))
        self._mute_state = mute_state if mute_state is not None else MuteState(clock=self._clock)
        self._interval = interval_seconds
        self._initial_backoff = initial_backoff_seconds
        self._max_backoff = max_backoff_seconds
        self._transport = transport
        self._task: asyncio.Task[None] | None = None
        self._offset: int | None = None
        # One persistent client for every Bot API call (getUpdates,
        # setMyCommands, answerCallbackQuery) so connections are reused.
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        """Return the shared client, creating it on first use."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(float(self._settings.telegram_timeout_seconds)),
                transport=self._transport,
            )
        return self._client

    async def aclose(self) -> None:
        """Close the shared HTTP client, if one was opened."""
        client = self._client
        self._client = None
        if client is not None and not client.is_closed:
            await client.aclose()

    @property
    def is_running(self) -> bool:
        """Return whether the polling task is currently active."""
        return self._task is not None and not self._task.done()

    @property
    def offset(self) -> int | None:
        """Return the next update offset (exposed for diagnostics/tests)."""
        return self._offset

    @property
    def mute_state(self) -> MuteState:
        """Return the shared quiet-mode state used by this bot."""
        return self._mute_state

    def start(self) -> None:
        """Start the polling task if it is not already running."""
        if self.is_running:
            return
        self._task = asyncio.create_task(self._run(), name="volt-pulse-telegram-bot")
        logger.info("Telegram bot command poller started", extra={"event": "bot.started"})

    async def stop(self) -> None:
        """Cancel and await the polling task, then close the HTTP client."""
        task = self._task
        self._task = None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await self.aclose()
        logger.info("Telegram bot command poller stopped", extra={"event": "bot.stopped"})

    def _locale(self) -> str:
        return normalize_locale(self._settings.alert_locale)

    def _now_utc(self) -> datetime:
        return _normalize_utc(self._clock())

    def _today_kyiv(self) -> date:
        return self._now_utc().astimezone(KYIV_TZ).date()

    async def register_commands(self) -> bool:
        """Register bot commands via Telegram ``setMyCommands`` once on startup."""
        token = self._settings.telegram_bot_token
        if token is None:
            return False
        url = f"{TELEGRAM_API_BASE}/bot{token.get_secret_value()}/setMyCommands"
        commands = build_bot_commands(self._locale())
        payload = {"commands": commands}
        try:
            client = self._get_client()
            response = await client.post(url, json=payload)
        except httpx.HTTPError as exc:
            logger.warning(
                "Telegram setMyCommands request failed",
                extra={
                    "event": "bot.set_my_commands_failed",
                    "error_type": type(exc).__name__,
                },
            )
            return False
        if not response.is_success:
            logger.warning(
                "Telegram setMyCommands rejected",
                extra={
                    "event": "bot.set_my_commands_rejected",
                    "status_code": response.status_code,
                },
            )
            return False
        try:
            body = response.json()
        except ValueError:
            logger.warning(
                "Telegram setMyCommands returned invalid JSON",
                extra={"event": "bot.set_my_commands_invalid_response"},
            )
            return False
        if not isinstance(body, dict) or body.get("ok") is not True:
            logger.warning(
                "Telegram setMyCommands response was not ok",
                extra={"event": "bot.set_my_commands_not_ok"},
            )
            return False
        logger.info(
            "Telegram bot commands registered",
            extra={"event": "bot.commands_registered", "commands": len(commands)},
        )
        return True

    async def _run(self) -> None:
        backoff = self._initial_backoff
        try:
            try:
                await self.register_commands()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "Telegram setMyCommands setup failed; continuing without it",
                    extra={
                        "event": "bot.set_my_commands_failed",
                        "error_type": type(exc).__name__,
                    },
                )
            while True:
                try:
                    await self.poll_once()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    retry_after = getattr(exc, "retry_after", None)
                    delay = backoff
                    if isinstance(retry_after, int | float) and retry_after > 0:
                        delay = max(delay, float(retry_after))
                    delay = min(delay, self._max_backoff)
                    logger.warning(
                        "Telegram bot poll cycle failed; backing off",
                        extra={
                            "event": "bot.cycle_failed",
                            "error_type": type(exc).__name__,
                            "status_code": getattr(exc, "status_code", None),
                            "backoff_seconds": delay,
                        },
                    )
                    await asyncio.sleep(delay)
                    backoff = min(backoff * 2.0, self._max_backoff)
                    continue
                backoff = self._initial_backoff
                await asyncio.sleep(self._interval)
        except asyncio.CancelledError:
            logger.info("Telegram bot poller cancelled", extra={"event": "bot.cancelled"})
            raise

    async def poll_once(self) -> None:
        """Fetch pending updates once and answer authorized commands.

        The offset advances one update at a time, only after that update has
        been handled. If handling raises, the offset stays at the failed update
        so the next poll re-fetches it and every later update instead of losing
        the rest of the batch.
        """
        updates = await self._fetch_updates()
        for update in updates:
            try:
                await self._handle_update(update)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                update_id = update.get("update_id")
                logger.warning(
                    "Telegram bot update handling failed",
                    extra={
                        "event": "bot.update_failed",
                        "update_id": update_id if isinstance(update_id, int) else None,
                        "error_type": type(exc).__name__,
                    },
                )
                raise TelegramPollError("Telegram update handling failed.") from exc
            update_id = update.get("update_id")
            if isinstance(update_id, int):
                self._offset = update_id + 1

    def _long_poll_timeout(self) -> int:
        """Return the Telegram long-poll timeout that fits within the HTTP timeout."""
        configured = float(self._settings.telegram_timeout_seconds)
        if configured <= 5.0:
            return 0
        return max(0, min(25, int(configured - 5.0)))

    @staticmethod
    def _retry_after(response: httpx.Response) -> float | None:
        try:
            body = response.json()
        except ValueError:
            return None
        if not isinstance(body, dict):
            return None
        parameters = body.get("parameters")
        if not isinstance(parameters, dict):
            return None
        value = parameters.get("retry_after")
        if isinstance(value, int | float) and value > 0:
            return float(value)
        return None

    async def _fetch_updates(self) -> list[dict[str, Any]]:
        token = self._settings.telegram_bot_token
        if token is None:
            return []
        url = f"{TELEGRAM_API_BASE}/bot{token.get_secret_value()}/getUpdates"
        poll_timeout = self._long_poll_timeout()
        params: dict[str, Any] = {"timeout": poll_timeout}
        if self._offset is not None:
            params["offset"] = self._offset
        request_timeout = max(
            float(self._settings.telegram_timeout_seconds),
            float(poll_timeout) + 5.0,
        )
        try:
            client = self._get_client()
            response = await client.get(url, params=params, timeout=httpx.Timeout(request_timeout))
        except httpx.HTTPError as exc:
            logger.warning(
                "Telegram getUpdates failed",
                extra={"event": "bot.get_updates_failed", "error_type": type(exc).__name__},
            )
            raise TelegramPollError("Telegram getUpdates request failed.") from exc
        if not response.is_success:
            retry_after = self._retry_after(response)
            status_code = response.status_code
            if status_code == 409:
                logger.warning(
                    "Telegram getUpdates conflict (409): another poller or webhook is active",
                    extra={"event": "bot.get_updates_conflict", "status_code": status_code},
                )
            else:
                logger.warning(
                    "Telegram getUpdates rejected",
                    extra={
                        "event": "bot.get_updates_rejected",
                        "status_code": status_code,
                    },
                )
            raise TelegramPollError(
                f"Telegram getUpdates returned HTTP {status_code}.",
                status_code=status_code,
                retry_after=retry_after,
            )
        try:
            body = response.json()
        except ValueError as exc:
            raise TelegramPollError("Telegram getUpdates returned invalid JSON.") from exc
        if not isinstance(body, dict) or body.get("ok") is not True:
            raise TelegramPollError("Telegram getUpdates response was not ok.")
        result = body.get("result")
        if not isinstance(result, list):
            raise TelegramPollError("Telegram getUpdates result was not a list.")
        return [item for item in result if isinstance(item, dict)]

    async def _answer_callback_query(
        self,
        callback_query_id: str,
        *,
        text: str | None = None,
    ) -> bool:
        token = self._settings.telegram_bot_token
        if token is None:
            return False
        url = f"{TELEGRAM_API_BASE}/bot{token.get_secret_value()}/answerCallbackQuery"
        payload: dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text[:200]
        try:
            client = self._get_client()
            response = await client.post(url, json=payload)
        except httpx.HTTPError as exc:
            logger.warning(
                "Telegram answerCallbackQuery request failed",
                extra={
                    "event": "bot.answer_callback_failed",
                    "error_type": type(exc).__name__,
                },
            )
            return False
        if not response.is_success:
            logger.warning(
                "Telegram answerCallbackQuery rejected",
                extra={
                    "event": "bot.answer_callback_rejected",
                    "status_code": response.status_code,
                },
            )
            return False
        return True

    @staticmethod
    def _chat_id_from_message(message: object) -> str | None:
        if not isinstance(message, dict):
            return None
        chat = message.get("chat")
        if isinstance(chat, dict) and chat.get("id") is not None:
            return str(chat.get("id"))
        return None

    async def _handle_update(self, update: dict[str, Any]) -> None:
        callback_query = update.get("callback_query")
        if isinstance(callback_query, dict):
            await self._handle_callback_query(callback_query)
            return
        message = update.get("message")
        if not isinstance(message, dict):
            return
        chat_id = self._chat_id_from_message(message)
        if chat_id != self._chat_id:
            # Ignore every chat except the configured one.
            return
        raw_text = message.get("text")
        parsed = parse_command_parts(raw_text if isinstance(raw_text, str) else None)
        if parsed is None:
            return
        command, args = parsed
        locale = self._locale()
        if command == "/help":
            await self._send_text(_HELP[locale])
            return
        if command == "/status":
            await self._send_status(locale)
            return
        if command == "/today":
            today = self._today_kyiv()
            await self._send_chart(today, locale, today=today)
            return
        if command == "/charts":
            today = self._today_kyiv()
            if not args:
                await self._send_chart(today, locale, today=today)
                return
            if len(args) != 1:
                await self._send_text(_MESSAGES[locale]["invalid_date"])
                return
            try:
                target_day = parse_iso_date(args[0])
            except ValueError:
                await self._send_text(_MESSAGES[locale]["invalid_date"])
                return
            if target_day > today:
                await self._send_text(_MESSAGES[locale]["future_date"])
                return
            await self._send_chart(target_day, locale, today=today)
            return
        if command == "/yesterday":
            today = self._today_kyiv()
            yesterday = today - timedelta(days=1)
            await self._send_summary(yesterday, locale, today=today)
            return
        if command == "/mute":
            await self._handle_mute(args, locale)
            return

    async def _handle_callback_query(self, callback_query: dict[str, Any]) -> None:
        message = callback_query.get("message")
        chat_id = self._chat_id_from_message(message)
        if chat_id != self._chat_id:
            # Silently ignore callbacks from any other chat.
            return
        raw_id = callback_query.get("id")
        callback_id = str(raw_id) if raw_id is not None else None
        raw_data = callback_query.get("data")
        locale = self._locale()
        if not isinstance(raw_data, str):
            if callback_id is not None:
                await self._answer_callback_query(callback_id)
            return
        if raw_data == "status:refresh":
            if callback_id is not None:
                await self._answer_callback_query(callback_id)
            await self._send_status(locale)
            return
        if raw_data.startswith("charts:"):
            raw_date = raw_data.split(":", 1)[1]
            try:
                target_day = parse_iso_date(raw_date)
            except ValueError:
                if callback_id is not None:
                    await self._answer_callback_query(
                        callback_id,
                        text=_MESSAGES[locale]["invalid_date"],
                    )
                return
            today = self._today_kyiv()
            if target_day > today:
                if callback_id is not None:
                    await self._answer_callback_query(
                        callback_id,
                        text=_MESSAGES[locale]["future_date"],
                    )
                return
            if callback_id is not None:
                await self._answer_callback_query(callback_id)
            await self._send_chart(target_day, locale, today=today)
            return
        if callback_id is not None:
            await self._answer_callback_query(callback_id)

    async def _send_text(
        self,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        if reply_markup is not None and _accepts_keyword(
            self._notifier.send_text,
            "reply_markup",
        ):
            sent = await self._notifier.send_text(text, reply_markup=reply_markup)
        else:
            sent = await self._notifier.send_text(text)
        if not sent:
            raise TelegramPollError("Telegram message delivery failed.")
        return sent

    async def _invoke_sender(
        self,
        sender: Callable[..., Awaitable[bool]],
        locale: str,
        *,
        day: date | None = None,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        kwargs: dict[str, Any] = {}
        if day is not None and _accepts_keyword(sender, "day"):
            kwargs["day"] = day
        if reply_markup is not None and _accepts_keyword(sender, "reply_markup"):
            kwargs["reply_markup"] = reply_markup
        sent = await sender(locale, **kwargs)
        if not sent:
            raise TelegramPollError("Telegram report delivery failed.")
        return sent

    async def _send_chart(self, day: date, locale: str, *, today: date) -> bool:
        markup = _charts_keyboard(day, today=today, locale=locale)
        return await self._invoke_sender(
            self._send_daily_chart,
            locale,
            day=day,
            reply_markup=markup,
        )

    async def _send_summary(self, day: date, locale: str, *, today: date) -> bool:
        if self._send_daily_summary is not None:
            return await self._invoke_sender(
                self._send_daily_summary,
                locale,
                day=day,
            )
        # Compatibility for callers wired only with the chart sender.
        return await self._send_chart(day, locale, today=today)

    async def _send_status(self, locale: str) -> bool:
        snapshot = await self._get_status() if self._get_status is not None else None
        text = format_status_message(snapshot, locale, now=self._now_utc())
        markup = _status_keyboard(today=self._today_kyiv(), locale=locale)
        return await self._send_text(text, reply_markup=markup)

    async def _handle_mute(self, args: list[str], locale: str) -> bool:
        strings = _MESSAGES[locale]
        now = self._now_utc()
        if not args:
            if self._mute_state.is_muted(now=now):
                until = self._mute_state.mute_until
                remaining = self._mute_state.remaining(now=now)
                if until is None:
                    return await self._send_text(strings["mute_status_off"])
                return await self._send_text(
                    strings["mute_status_on"].format(
                        until=format_display_datetime(
                            until, locale, self._settings.display_timezone
                        ),
                        remaining=format_duration_compact(remaining.total_seconds(), locale),
                    )
                )
            return await self._send_text(strings["mute_status_off"])
        if len(args) != 1:
            return await self._send_text(strings["mute_usage"])
        raw_arg = args[0].strip()
        if raw_arg.lower() == "off":
            sent = await self._send_text(strings["muted_off"])
            self._mute_state.unmute()
            return sent
        seconds = parse_mute_duration(raw_arg)
        if seconds is None:
            return await self._send_text(strings["mute_usage"])
        try:
            until = now + timedelta(seconds=seconds)
        except OverflowError:
            return await self._send_text(strings["mute_usage"])
        sent = await self._send_text(
            strings["muted_set"].format(
                duration=format_duration_compact(float(seconds), locale),
                until=format_display_datetime(until, locale, self._settings.display_timezone),
            )
        )
        self._mute_state.mute_until_instant(until)
        return sent
