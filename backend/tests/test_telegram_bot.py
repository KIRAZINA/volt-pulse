"""Tests for the optional Telegram bot poller: offsets, errors, and backoff."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.services.telegram_bot import (
    StatusSnapshot,
    TelegramBotCommandPoller,
    TelegramPollError,
    build_bot_commands,
    format_status_message,
    parse_iso_date,
    parse_mute_duration,
)

TOKEN = "123456:TEST-TOKEN-NOT-REAL"
CHAT_ID = "-1001234567890"


class _FakeNotifier:
    """Minimal notifier stand-in used by the poller tests."""

    def __init__(self) -> None:
        self.texts: list[str] = []
        self.reply_markups: list[dict[str, Any] | None] = []

    async def send_text(
        self,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        self.texts.append(text)
        self.reply_markups.append(reply_markup)
        return True

    async def send_photo(
        self,
        photo_bytes: bytes,
        caption: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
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
    send_daily_chart: Callable[..., Awaitable[bool]] | None = None,
    notifier: _FakeNotifier | None = None,
    settings: Settings | None = None,
    **kwargs: object,
) -> TelegramBotCommandPoller:
    async def default_send_daily(locale: str | None = None) -> bool:
        return True

    return TelegramBotCommandPoller(
        notifier=notifier or _FakeNotifier(),  # type: ignore[arg-type]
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


def _callback_update(update_id: int, chat_id: str, data: str) -> dict[str, object]:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"cb-{update_id}",
            "from": {"id": 1},
            "message": {"message_id": update_id, "chat": {"id": chat_id}},
            "data": data,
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


async def test_failed_reply_keeps_offset_and_does_not_change_mute_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FlakyNotifier(_FakeNotifier):
        async def send_text(self, text: str, *, reply_markup: dict[str, Any] | None = None) -> bool:
            await super().send_text(text, reply_markup=reply_markup)
            return len(self.texts) > 1

    notifier = FlakyNotifier()
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    poller = _make_poller(notifier=notifier, clock=lambda: now)

    async def fetch() -> list[dict[str, object]]:
        return [_update(100, CHAT_ID, "/mute 2h")]

    monkeypatch.setattr(poller, "_fetch_updates", fetch)
    with pytest.raises(TelegramPollError):
        await poller.poll_once()
    assert poller.offset is None
    assert not poller.mute_state.is_muted(now=now)

    await poller.poll_once()
    assert poller.offset == 101
    assert poller.mute_state.mute_until == now + timedelta(hours=2)


async def test_failed_chart_delivery_keeps_offset(monkeypatch: pytest.MonkeyPatch) -> None:
    async def send_chart(locale: str | None = None) -> bool:
        return False

    async def fetch() -> list[dict[str, object]]:
        return [_update(100, CHAT_ID, "/today"), _update(101, CHAT_ID, "/help")]

    poller = _make_poller(send_daily_chart=send_chart)
    monkeypatch.setattr(poller, "_fetch_updates", fetch)
    with pytest.raises(TelegramPollError):
        await poller.poll_once()
    assert poller.offset is None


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


async def test_bot_poller_reuses_and_closes_http_client() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path.endswith("/getUpdates"):
            return httpx.Response(200, json={"ok": True, "result": []})
        return httpx.Response(200, json={"ok": True, "result": True})

    poller = _make_poller(transport=httpx.MockTransport(handler))

    await poller._fetch_updates()
    client = poller._client
    assert client is not None
    assert await poller.register_commands() is True
    assert poller._client is client

    await poller.aclose()
    assert client.is_closed
    assert poller._client is None
    assert len(calls) == 2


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

    registration_calls: list[str] = []

    async def fake_register_commands() -> bool:
        registration_calls.append("register")
        return True

    monkeypatch.setattr(poller, "register_commands", fake_register_commands)
    monkeypatch.setattr(poller, "poll_once", fake_poll_once)
    monkeypatch.setattr("app.services.telegram_bot.asyncio.sleep", fake_sleep)

    with pytest.raises(asyncio.CancelledError):
        await poller._run()

    assert registration_calls == ["register"]
    assert calls == 5
    assert delays == [1.0, 4.0, 0.25, 1.0, 2.0]


async def test_register_commands_posts_localized_command_list() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"ok": True, "result": True})

    poller = _make_poller(
        settings=_settings(alert_locale="uk"),
        transport=httpx.MockTransport(handler),
    )

    assert await poller.register_commands() is True
    assert len(captured) == 1
    request = captured[0]
    assert str(request.url).endswith(f"/bot{TOKEN}/setMyCommands")
    body = json.loads(request.content.decode("utf-8"))
    names = [entry["command"] for entry in body["commands"]]
    assert names == ["status", "today", "yesterday", "charts", "mute", "help"]
    assert "тихі" in body["commands"][4]["description"].lower()


async def test_register_commands_failure_is_logged_and_non_fatal(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)

    def failing(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline")

    poller = _make_poller(transport=httpx.MockTransport(failing))

    assert await poller.register_commands() is False
    events = [getattr(record, "event", None) for record in caplog.records]
    assert "bot.set_my_commands_failed" in events
    assert TOKEN not in caplog.text


async def test_run_continues_polling_when_command_registration_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    poller = _make_poller()
    registration_calls: list[str] = []
    poll_calls: list[str] = []

    async def failing_registration() -> bool:
        registration_calls.append("register")
        raise RuntimeError("telegram unavailable")

    async def fake_poll_once() -> None:
        poll_calls.append("poll")
        raise asyncio.CancelledError

    monkeypatch.setattr(poller, "register_commands", failing_registration)
    monkeypatch.setattr(poller, "poll_once", fake_poll_once)

    with pytest.raises(asyncio.CancelledError):
        await poller._run()

    assert registration_calls == ["register"]
    assert poll_calls == ["poll"]


def test_build_bot_commands_is_localized_and_includes_new_commands() -> None:
    english = build_bot_commands("en")
    ukrainian = build_bot_commands("uk")
    assert [entry["command"] for entry in english] == [
        "status",
        "today",
        "yesterday",
        "charts",
        "mute",
        "help",
    ]
    assert english[0]["description"] != ukrainian[0]["description"]
    assert "yesterday" in {entry["command"] for entry in ukrainian}


async def test_yesterday_command_requests_previous_kyiv_day_text_summary() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    summary_calls: list[tuple[str | None, date | None]] = []
    chart_calls: list[tuple[str | None, date | None]] = []

    async def send_summary(
        locale: str | None = None,
        *,
        day: date | None = None,
    ) -> bool:
        summary_calls.append((locale, day))
        return True

    async def send_chart(
        locale: str | None = None,
        *,
        day: date | None = None,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        chart_calls.append((locale, day))
        return True

    poller = _make_poller(
        settings=_settings(alert_locale="en"),
        send_daily_chart=send_chart,
        send_daily_summary=send_summary,
        clock=lambda: now,
    )

    await poller._handle_update(_update(1, CHAT_ID, "/yesterday"))

    assert summary_calls == [("en", date(2026, 12, 21))]
    assert chart_calls == []


async def test_charts_command_parses_date_and_rejects_invalid_or_future_dates() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    notifier = _FakeNotifier()
    chart_calls: list[tuple[date | None, dict[str, Any] | None]] = []

    async def send_chart(
        locale: str | None = None,
        *,
        day: date | None = None,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        chart_calls.append((day, reply_markup))
        return True

    poller = _make_poller(
        notifier=notifier,
        settings=_settings(alert_locale="en"),
        send_daily_chart=send_chart,
        clock=lambda: now,
    )

    await poller._handle_update(_update(1, CHAT_ID, "/charts 2026-12-20"))

    assert len(chart_calls) == 1
    day, markup = chart_calls[0]
    assert day == date(2026, 12, 20)
    assert markup is not None
    callbacks = [button["callback_data"] for row in markup["inline_keyboard"] for button in row]
    assert callbacks == [
        "charts:2026-12-19",
        "charts:2026-12-20",
        "charts:2026-12-21",
    ]

    await poller._handle_update(_update(2, CHAT_ID, "/charts 2026-13-40"))
    assert "Invalid date" in notifier.texts[-1]

    await poller._handle_update(_update(3, CHAT_ID, "/charts not-a-date"))
    assert "Invalid date" in notifier.texts[-1]

    await poller._handle_update(_update(4, CHAT_ID, "/charts 2026-12-23"))
    assert "Future dates are not available" in notifier.texts[-1]
    assert len(chart_calls) == 1


async def test_callback_query_routes_and_answers_authorized_chat() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    captured: list[httpx.Request] = []
    notifier = _FakeNotifier()
    chart_calls: list[tuple[date | None, dict[str, Any] | None]] = []
    snapshot = StatusSnapshot(
        device_name="Test Inverter",
        grid_state="offline",
        grid_state_since=now - timedelta(hours=1, minutes=24),
        battery_voltage=12.5,
        battery_current=-10.0,
        battery_power=-125.0,
        soc_percent=55.0,
        runtime_hours=3.0,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"ok": True, "result": True})

    async def send_chart(
        locale: str | None = None,
        *,
        day: date | None = None,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        chart_calls.append((day, reply_markup))
        return True

    async def get_status() -> StatusSnapshot | None:
        return snapshot

    poller = _make_poller(
        notifier=notifier,
        settings=_settings(alert_locale="en"),
        send_daily_chart=send_chart,
        get_status=get_status,
        transport=httpx.MockTransport(handler),
        clock=lambda: now,
    )

    await poller._handle_update(_callback_update(1, CHAT_ID, "charts:2026-12-20"))
    assert chart_calls[0][0] == date(2026, 12, 20)
    assert chart_calls[0][1] is not None
    assert str(captured[-1].url).endswith(f"/bot{TOKEN}/answerCallbackQuery")
    assert json.loads(captured[-1].content.decode("utf-8"))["callback_query_id"] == "cb-1"

    await poller._handle_update(_callback_update(2, CHAT_ID, "status:refresh"))
    assert "Grid: OFFLINE" in notifier.texts[-1]
    assert "grid lost 1h 24m ago" in notifier.texts[-1]
    status_markup = notifier.reply_markups[-1]
    assert status_markup is not None
    status_callbacks = [
        button["callback_data"] for row in status_markup["inline_keyboard"] for button in row
    ]
    assert status_callbacks == ["status:refresh", "charts:2026-12-22"]

    await poller._handle_update(_callback_update(3, CHAT_ID, "charts:2026-12-23"))
    assert len(chart_calls) == 1
    assert json.loads(captured[-1].content.decode("utf-8"))["text"] == (
        "Future dates are not available."
    )


async def test_callback_query_ignores_unauthorized_chat_silently() -> None:
    captured: list[httpx.Request] = []
    notifier = _FakeNotifier()
    chart_calls: list[date | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"ok": True, "result": True})

    async def send_chart(
        locale: str | None = None,
        *,
        day: date | None = None,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        chart_calls.append(day)
        return True

    poller = _make_poller(
        notifier=notifier,
        send_daily_chart=send_chart,
        transport=httpx.MockTransport(handler),
    )

    await poller._handle_update(_callback_update(1, "999999", "charts:2026-12-20"))
    await poller._handle_update(_callback_update(2, "999999", "status:refresh"))

    assert captured == []
    assert chart_calls == []
    assert notifier.texts == []


def test_format_status_message_en_and_uk_include_state_duration_and_runtime() -> None:
    now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    snapshot = StatusSnapshot(
        device_name="Test Inverter",
        grid_state="offline",
        grid_state_since=now - timedelta(hours=1, minutes=24),
        battery_voltage=12.5,
        battery_current=-10.0,
        battery_power=-125.0,
        soc_percent=42.0,
        runtime_hours=4.2,
    )

    english = format_status_message(snapshot, "en", now=now)
    assert "Device: Test Inverter" in english
    assert "Grid: OFFLINE — grid lost 1h 24m ago" in english
    assert "Battery: 12.5 V / -10.0 A / -125.0 W / SoC 42.0%" in english
    assert "Estimated runtime: ~4h 12m" in english

    ukrainian = format_status_message(snapshot, "uk", now=now)
    assert "Пристрій: Test Inverter" in ukrainian
    assert "Мережа: OFFLINE — світла немає вже 1 год 24 хв" in ukrainian
    assert "Батарея: 12.5 В / -10.0 А / -125.0 Вт / SoC 42.0%" in ukrainian  # noqa: RUF001
    assert "Орієнтовний час роботи: ~4 год 12 хв" in ukrainian


def test_format_status_message_online_charging_and_unknown_states() -> None:
    now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    online = StatusSnapshot(
        device_name="Test Inverter",
        grid_state="online",
        grid_state_since=now - timedelta(minutes=15),
        battery_voltage=13.0,
        battery_current=8.0,
        battery_power=104.0,
        soc_percent=70.0,
    )
    english = format_status_message(online, "en", now=now)
    assert "Grid: ONLINE — online for 15m" in english
    assert "Battery status: Charging" in english

    ukrainian = format_status_message(online, "uk", now=now)
    assert "Стан батареї: заряджається" in ukrainian

    unknown = format_status_message(StatusSnapshot(device_name="Test Inverter"), "en", now=now)
    assert "Grid: UNKNOWN" in unknown
    assert format_status_message(None, "en") == "No telemetry data is available yet."


def test_status_localizes_charge_eta_and_omits_it_when_full() -> None:
    charging = StatusSnapshot(
        device_name="Test Inverter",
        battery_voltage=13.0,
        battery_current=29.0,
        soc_percent=50.0,
        estimated_charge_minutes=174.0,
    )
    assert "~2h 54m to full" in format_status_message(charging, "en")
    assert "~2 год 54 хв до 100%" in format_status_message(charging, "uk")

    full = StatusSnapshot(
        device_name="Test Inverter",
        battery_voltage=13.0,
        battery_current=2.0,
        soc_percent=99.5,
        estimated_charge_minutes=174.0,
    )
    assert "Fully charged" in format_status_message(full, "en")
    assert "повністю заряджена" in format_status_message(full, "uk")
    assert "174" not in format_status_message(full, "en")
    assert "to full" not in format_status_message(full, "en")


async def test_mute_command_sets_shows_and_clears_quiet_mode() -> None:
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    notifier = _FakeNotifier()
    poller = _make_poller(
        notifier=notifier,
        settings=_settings(alert_locale="en"),
        clock=lambda: now,
    )

    await poller._handle_update(_update(1, CHAT_ID, "/mute"))
    assert "not muted" in notifier.texts[-1].lower()

    await poller._handle_update(_update(2, CHAT_ID, "/mute 2h"))
    assert "muted for 2h" in notifier.texts[-1].lower()
    assert "16:00 EET" in notifier.texts[-1]
    assert poller.mute_state.is_muted(now=now) is True
    assert poller.mute_state.mute_until == now + timedelta(hours=2)

    await poller._handle_update(_update(3, CHAT_ID, "/mute"))
    assert "muted until" in notifier.texts[-1].lower()
    assert "2h 0m" in notifier.texts[-1]

    # Commands still respond while the quiet window is active.
    await poller._handle_update(_update(4, CHAT_ID, "/help"))
    assert "volt-pulse commands:" in notifier.texts[-1]

    await poller._handle_update(_update(6, CHAT_ID, f"/mute {'9' * 40}h"))
    assert "Usage: /mute" in notifier.texts[-1]
    assert poller.mute_state.mute_until == now + timedelta(hours=2)

    await poller._handle_update(_update(5, CHAT_ID, "/mute off"))
    assert "unmuted" in notifier.texts[-1].lower()
    assert poller.mute_state.is_muted(now=now) is False


async def test_status_command_renders_snapshot_and_keyboard() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    notifier = _FakeNotifier()
    snapshot = StatusSnapshot(
        device_name="Test Inverter",
        grid_state="offline",
        grid_state_since=now - timedelta(hours=1),
        battery_voltage=12.4,
        battery_current=-20.0,
        battery_power=-248.0,
        soc_percent=35.0,
        runtime_hours=2.5,
    )

    async def get_status() -> StatusSnapshot | None:
        return snapshot

    poller = _make_poller(
        notifier=notifier,
        get_status=get_status,
        clock=lambda: now,
    )

    await poller._handle_update(_update(1, CHAT_ID, "/status"))

    assert "Grid: OFFLINE" in notifier.texts[-1]
    assert "Estimated runtime: ~2h 30m" in notifier.texts[-1]
    assert notifier.reply_markups[-1] is not None


def test_parse_helpers_validate_dates_and_mute_durations() -> None:
    assert parse_iso_date("2026-12-20") == date(2026, 12, 20)
    for invalid in ("2026-13-40", "2026-2-3", "not-a-date", "2026-02-30"):
        with pytest.raises(ValueError, match="YYYY-MM-DD"):
            parse_iso_date(invalid)
    assert parse_mute_duration("2h") == 7200
    assert parse_mute_duration("30m") == 1800
    assert parse_mute_duration("1d") == 86400
    assert parse_mute_duration("0h") is None
    assert parse_mute_duration("forever") is None
