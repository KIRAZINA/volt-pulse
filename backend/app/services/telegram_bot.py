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
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._notifier = notifier
        self._chat_id = str(chat_id)
        self._settings = settings
        self._send_daily_chart = send_daily_chart
        self._interval = interval_seconds
        self._transport = transport
        self._task: asyncio.Task[None] | None = None
        self._offset: int | None = None

    @property
    def is_running(self) -> bool:
        """Return whether the polling task is currently active."""
        return self._task is not None and not self._task.done()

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
        try:
            while True:
                try:
                    await self.poll_once()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning(
                        "Telegram bot poll cycle failed",
                        extra={"event": "bot.cycle_failed", "error_type": type(exc).__name__},
                    )
                await asyncio.sleep(self._interval)
        except asyncio.CancelledError:
            logger.info("Telegram bot poller cancelled", extra={"event": "bot.cancelled"})
            raise

    async def poll_once(self) -> None:
        """Fetch pending updates once and answer authorized commands."""
        updates = await self._fetch_updates()
        for update in updates:
            await self._handle_update(update)

    async def _fetch_updates(self) -> list[dict[str, Any]]:
        token = self._settings.telegram_bot_token
        if token is None:
            return []
        url = f"{TELEGRAM_API_BASE}/bot{token.get_secret_value()}/getUpdates"
        params: dict[str, Any] = {"timeout": 0}
        if self._offset is not None:
            params["offset"] = self._offset
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self._settings.telegram_timeout_seconds),
                transport=self._transport,
            ) as client:
                response = await client.get(url, params=params)
        except httpx.HTTPError as exc:
            logger.warning(
                "Telegram getUpdates failed",
                extra={"event": "bot.get_updates_failed", "error_type": type(exc).__name__},
            )
            return []
        if not response.is_success:
            logger.warning(
                "Telegram getUpdates rejected",
                extra={"event": "bot.get_updates_rejected", "status_code": response.status_code},
            )
            return []
        try:
            body = response.json()
        except ValueError:
            return []
        if not isinstance(body, dict) or body.get("ok") is not True:
            return []
        result = body.get("result")
        if not isinstance(result, list):
            return []
        updates: list[dict[str, Any]] = [item for item in result if isinstance(item, dict)]
        for update in updates:
            update_id = update.get("update_id")
            if isinstance(update_id, int):
                self._offset = update_id + 1
        return updates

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
