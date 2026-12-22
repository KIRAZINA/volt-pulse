"""Tests for the optional Telegram bot poller: offsets, errors, and backoff."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.services.telegram_bot import TelegramBotCommandPoller, TelegramPollError

TOKEN = "123456:TEST-TOKEN-NOT-REAL"
CHAT_ID = "-1001234567890"


class _FakeNotifier:
    """Minimal notifier stand-in used by the poller tests."""

    def __init__(self) -> None:
        self.texts: list[str] = []

    async def send_text(self, text: str) -> bool:
        self.texts.append(text)
        return True

    async def send_photo(self, photo_bytes: bytes, caption: str) -> bool:
        return True


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "telegram_alerts_enabled": True,
        "telegram_bot_token": SecretStr(TOKEN),
        "telegram_chat_id": CHAT_ID,
        "telegram_timeout_seconds": 10.0,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _make_poller(
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    send_daily_chart: Callable[[str | None], Awaitable[bool]] | None = None,
    settings: Settings | None = None,
    **kwargs: object,
) -> TelegramBotCommandPoller:
    async def default_send_daily(locale: str | None = None) -> bool:
        return True

    return TelegramBotCommandPoller(
        notifier=_FakeNotifier(),  # type: ignore[arg-type]
        chat_id=CHAT_ID,
        settings=settings or _settings(),
        send_daily_chart=send_daily_chart or default_send_daily,
        transport=transport,
        **kwargs,  # type: ignore[arg-type]
    )


def _update(update_id: int, chat_id: str, text: str) -> dict[str, object]:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "chat": {"id": chat_id},
            "text": text,
        },
    }


async def test_poll_once_keeps_offset_until_update_handling_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str | None] = []
    fail_once = True

    async def send_daily(locale: str | None = None) -> bool:
        nonlocal fail_once
        calls.append(locale)
        if fail_once:
            fail_once = False
            raise RuntimeError("handler failed")
        return True

    poller = _make_poller(send_daily_chart=send_daily)
    batch = [
        _update(100, CHAT_ID, "/today"),
        _update(101, CHAT_ID, "/charts"),
    ]

    async def fake_fetch() -> list[dict[str, object]]:
        return batch

    monkeypatch.setattr(poller, "_fetch_updates", fake_fetch)

    with pytest.raises(TelegramPollError):
        await poller.poll_once()
    assert poller.offset is None

    await poller.poll_once()

    assert poller.offset == 102
    assert len(calls) == 3


async def test_fetch_updates_sends_offset_and_bounded_long_poll_timeout() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"ok": True, "result": []})

    poller = _make_poller(
        settings=_settings(telegram_timeout_seconds=60.0),
        transport=httpx.MockTransport(handler),
    )
    poller._offset = 55

    updates = await poller._fetch_updates()

    assert updates == []
    assert len(captured) == 1
    request = captured[0]
    assert request.url.params["offset"] == "55"
    assert request.url.params["timeout"] == "25"
    assert TOKEN in str(request.url)


def test_long_poll_timeout_stays_below_http_timeout() -> None:
    assert _make_poller(settings=_settings(telegram_timeout_seconds=4.0))._long_poll_timeout() == 0
    assert _make_poller(settings=_settings(telegram_timeout_seconds=10.0))._long_poll_timeout() == 5
    assert (
        _make_poller(settings=_settings(telegram_timeout_seconds=60.0))._long_poll_timeout() == 25
    )


async def test_fetch_updates_reports_conflict_retry_after_and_logs_409(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            409,
            json={"ok": False, "parameters": {"retry_after": 12}},
        )

    poller = _make_poller(transport=httpx.MockTransport(handler))

    with pytest.raises(TelegramPollError) as exc_info:
        await poller._fetch_updates()

    assert exc_info.value.status_code == 409
    assert exc_info.value.retry_after == 12.0
    events = [getattr(record, "event", None) for record in caplog.records]
    assert "bot.get_updates_conflict" in events


async def test_fetch_updates_raises_on_rejected_and_invalid_responses(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)

    def rejected(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="server error")

    rejected_poller = _make_poller(transport=httpx.MockTransport(rejected))
    with pytest.raises(TelegramPollError) as rejected_exc:
        await rejected_poller._fetch_updates()
    assert rejected_exc.value.status_code == 500
    assert rejected_exc.value.retry_after is None
    events = [getattr(record, "event", None) for record in caplog.records]
    assert "bot.get_updates_rejected" in events

    def invalid_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not-json")

    invalid_poller = _make_poller(transport=httpx.MockTransport(invalid_json))
    with pytest.raises(TelegramPollError):
        await invalid_poller._fetch_updates()

    def network_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline")

    network_poller = _make_poller(transport=httpx.MockTransport(network_error))
    with pytest.raises(TelegramPollError):
        await network_poller._fetch_updates()


async def test_run_backoff_doubles_honors_retry_after_and_resets_on_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    poller = _make_poller(
        interval_seconds=0.25,
        initial_backoff_seconds=1.0,
        max_backoff_seconds=5.0,
    )
    delays: list[float] = []

    async def fake_sleep(delay: float) -> None:
        delays.append(delay)
        if len(delays) >= 5:
            raise asyncio.CancelledError

    outcomes: list[Exception | None] = [
        TelegramPollError("first failure"),
        TelegramPollError("rate limited", retry_after=4.0),
        None,
        TelegramPollError("fourth failure"),
        TelegramPollError("fifth failure"),
    ]
    calls = 0

    async def fake_poll_once() -> None:
        nonlocal calls
        outcome = outcomes[calls]
        calls += 1
        if outcome is not None:
            raise outcome

    monkeypatch.setattr(poller, "poll_once", fake_poll_once)
    monkeypatch.setattr("app.services.telegram_bot.asyncio.sleep", fake_sleep)

    with pytest.raises(asyncio.CancelledError):
        await poller._run()

    assert calls == 5
    assert delays == [1.0, 4.0, 0.25, 1.0, 2.0]
