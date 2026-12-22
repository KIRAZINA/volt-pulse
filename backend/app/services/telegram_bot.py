"""Optional Telegram bot command polling for on-demand daily charts.

The bot only answers messages that arrive from the configured ``chat_id``;
every other chat is ignored. It is off by default and runs as a single
background task started from the application lifespan.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from app.core.config import Settings
from app.core.locale import normalize_locale
from app.core.logging import get_logger
from app.services.notifications import TelegramNotifier

logger = get_logger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"

_HELP: dict[str, str] = {
    "en": (
        "volt-pulse commands:\n"
        "/today — today's chart and summary\n"
        "/charts — same as /today\n"
        "/status — same as /today\n"
        "/help — this message"
    ),
    "uk": (
        "Команди volt-pulse:\n"
        "/today — графік і зведення за сьогодні\n"  # noqa: RUF001
        "/charts — те саме, що /today\n"
        "/status — те саме, що /today\n"
        "/help — ця довідка"
    ),
}

_CHART_COMMANDS: frozenset[str] = frozenset({"/today", "/charts", "/status"})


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


def parse_command(text: str | None) -> str | None:
    """Return the leading bot command (lowercased, without ``@bot`` suffix)."""
    if not text:
        return None
    stripped = text.strip()
    if not stripped.startswith("/"):
        return None
    token = stripped.split()[0]
    return token.split("@")[0].lower()


class TelegramBotCommandPoller:
    """Long-poll Telegram updates and answer the daily-chart commands."""

    def __init__(
        self,
        *,
        notifier: TelegramNotifier,
        chat_id: str,
        settings: Settings,
        send_daily_chart: Callable[[str | None], Awaitable[bool]],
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
        self._interval = interval_seconds
        self._initial_backoff = initial_backoff_seconds
        self._max_backoff = max_backoff_seconds
        self._transport = transport
        self._task: asyncio.Task[None] | None = None
        self._offset: int | None = None

    @property
    def is_running(self) -> bool:
        """Return whether the polling task is currently active."""
        return self._task is not None and not self._task.done()

    @property
    def offset(self) -> int | None:
        """Return the next update offset (exposed for diagnostics/tests)."""
        return self._offset

    def start(self) -> None:
        """Start the polling task if it is not already running."""
        if self.is_running:
            return
        self._task = asyncio.create_task(self._run(), name="volt-pulse-telegram-bot")
        logger.info("Telegram bot command poller started", extra={"event": "bot.started"})

    async def stop(self) -> None:
        """Cancel and await the polling task."""
        task = self._task
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        finally:
            self._task = None
        logger.info("Telegram bot command poller stopped", extra={"event": "bot.stopped"})

    async def _run(self) -> None:
        backoff = self._initial_backoff
        try:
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
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(request_timeout),
                transport=self._transport,
            ) as client:
                response = await client.get(url, params=params)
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

    async def _handle_update(self, update: dict[str, Any]) -> None:
        message = update.get("message")
        if not isinstance(message, dict):
            return
        chat = message.get("chat")
        chat_id = (
            str(chat.get("id")) if isinstance(chat, dict) and chat.get("id") is not None else None
        )
        if chat_id != self._chat_id:
            # Ignore every chat except the configured one.
            return
        raw_text = message.get("text")
        command = parse_command(raw_text if isinstance(raw_text, str) else None)
        if command is None:
            return
        locale = normalize_locale(self._settings.alert_locale)
        if command == "/help":
            await self._notifier.send_text(_HELP[locale])
            return
        if command in _CHART_COMMANDS:
            await self._send_daily_chart(locale)
