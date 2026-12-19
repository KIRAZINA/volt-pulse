"""Tests for the Telegram notification service and its wiring."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr

from app.core.config import Settings
from app.db.models import Device, DeviceEvent
from app.services.notifications import (
    TelegramNotifier,
    build_telegram_notifier,
    format_event_message,
)

BASE_TIME = datetime(2025, 4, 1, 8, 30, tzinfo=UTC)
TOKEN = "123456:TEST-TOKEN-NOT-REAL"
CHAT_ID = "-1001234567890"


def _device() -> Device:
    device = Device(
        external_device_id="mock-inverter-001",
        provider="mock",
        name="Test Inverter",
        model="VP-TEST",
        serial_number="SN-001",
        is_active=True,
    )
    device.id = None
    return device


def _event(
    event_type: str = "grid_lost",
    severity: str = "warning",
    message: str = "Grid power lost; inverter switched to battery mode.",
) -> DeviceEvent:
    return DeviceEvent(
        device_id=None,
        event_type=event_type,
        severity=severity,
        message=message,
        timestamp=BASE_TIME,
    )


def _transport(
    *,
    status_code: int = 200,
    payload: dict[str, object] | None = None,
    captured: list[httpx.Request] | None = None,
    raise_error: Exception | None = None,
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        if raise_error is not None:
            raise raise_error
        return httpx.Response(status_code, json=payload or {"ok": True, "result": {}})

    return httpx.MockTransport(handler)


def _notifier(
    transport: httpx.MockTransport,
    *,
    enabled_events: frozenset[str] | None = None,
) -> TelegramNotifier:
    return TelegramNotifier(
        bot_token=TOKEN,
        chat_id=CHAT_ID,
        enabled_events=(
            enabled_events
            if enabled_events is not None
            else frozenset({"grid_lost", "grid_restored", "low_battery", "soc_calibrated"})
        ),
        timeout_seconds=5.0,
        transport=transport,
    )


async def test_telegram_notifier_posts_formatted_message() -> None:
    captured: list[httpx.Request] = []
    notifier = _notifier(_transport(captured=captured))

    sent = await notifier.notify_event(_device(), _event())

    assert sent is True
    assert len(captured) == 1
    request = captured[0]
    assert request.method == "POST"
    assert str(request.url) == f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    body = json_body(request)
    assert body["chat_id"] == CHAT_ID
    assert body["disable_web_page_preview"] is True
    text = body["text"]
    assert isinstance(text, str)
    assert "[WARNING] Grid Lost" in text
    assert "Test Inverter" in text
    assert "2025-04-01 08:30:00 UTC" in text
    assert "Grid power lost; inverter switched to battery mode." in text


def json_body(request: httpx.Request) -> dict[str, object]:
    import json

    parsed: object = json.loads(request.content.decode("utf-8"))
    assert isinstance(parsed, dict)
    return parsed


async def test_telegram_notifier_skips_filtered_event_type() -> None:
    captured: list[httpx.Request] = []
    notifier = _notifier(_transport(captured=captured), enabled_events=frozenset({"low_battery"}))

    sent = await notifier.notify_event(_device(), _event(event_type="grid_lost"))

    assert sent is False
    assert captured == []


async def test_telegram_notifier_handles_http_error_without_leaking_token(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)
    notifier = _notifier(_transport(status_code=500, payload={"ok": False}))

    sent = await notifier.notify_event(_device(), _event())

    assert sent is False
    assert TOKEN not in caplog.text


async def test_telegram_notifier_handles_ok_false_response() -> None:
    notifier = _notifier(_transport(status_code=200, payload={"ok": False}))

    sent = await notifier.notify_event(_device(), _event())

    assert sent is False


async def test_telegram_notifier_handles_timeout_gracefully(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)
    notifier = _notifier(
        _transport(raise_error=httpx.ReadTimeout("timed out")),
    )

    sent = await notifier.notify_event(_device(), _event())

    assert sent is False
    assert TOKEN not in caplog.text


async def test_telegram_notifier_send_test_message() -> None:
    captured: list[httpx.Request] = []
    notifier = _notifier(_transport(captured=captured))

    sent = await notifier.send_test_message()

    assert sent is True
    assert len(captured) == 1
    body = json_body(captured[0])
    assert body["chat_id"] == CHAT_ID
    assert "test notification" in str(body["text"]).lower()


def test_format_event_message_labels_known_and_unknown_types() -> None:
    known = format_event_message(_device(), _event(event_type="low_battery", severity="critical"))
    assert known.startswith("[CRITICAL] Low Battery")

    unknown = format_event_message(_device(), _event(event_type="custom_event", severity="info"))
    assert unknown.startswith("[INFO] Custom Event")


def test_build_telegram_notifier_returns_none_when_disabled_or_unconfigured() -> None:
    disabled = Settings(
        telegram_alerts_enabled=False,
        telegram_bot_token=SecretStr(TOKEN),
        telegram_chat_id=CHAT_ID,
    )
    assert build_telegram_notifier(disabled) is None

    missing_token = Settings(
        telegram_alerts_enabled=True,
        telegram_bot_token=None,
        telegram_chat_id=CHAT_ID,
    )
    assert build_telegram_notifier(missing_token) is None

    missing_chat = Settings(
        telegram_alerts_enabled=True,
        telegram_bot_token=SecretStr(TOKEN),
        telegram_chat_id=None,
    )
    assert build_telegram_notifier(missing_chat) is None


def test_build_telegram_notifier_uses_normalized_enabled_events() -> None:
    settings = Settings(
        telegram_alerts_enabled=True,
        telegram_bot_token=SecretStr(TOKEN),
        telegram_chat_id=CHAT_ID,
        telegram_enabled_events=" grid_lost , , low_battery ",
    )

    notifier = build_telegram_notifier(settings)

    assert notifier is not None
    assert settings.telegram_event_types() == frozenset({"grid_lost", "low_battery"})


def test_telegram_settings_normalize_blank_strings_to_none() -> None:
    settings = Settings(
        telegram_bot_token="   ",
        telegram_chat_id="",
    )

    assert settings.telegram_bot_token is None
    assert settings.telegram_chat_id is None


@pytest.mark.parametrize(
    "payload",
    [
        {"telegram_timeout_seconds": 0},
        {"telegram_timeout_seconds": -1.0},
    ],
)
def test_telegram_timeout_must_be_positive(payload: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="telegram_timeout_seconds"):
        Settings(**payload)  # type: ignore[arg-type]


async def test_notifications_test_endpoint_returns_400_when_unconfigured(
    app: FastAPI,
    client: AsyncClient,
) -> None:
    # Force the unconfigured state so a developer's local .env with real
    # Telegram credentials cannot turn this into a live send.
    app.state.notifier = None

    response = await client.post("/api/v1/notifications/test")

    assert response.status_code == 400
    assert "Telegram" in response.json()["detail"]


async def test_notifications_test_endpoint_returns_200_on_success(
    app: FastAPI,
    client: AsyncClient,
) -> None:
    app.state.notifier = _notifier(_transport())

    response = await client.post("/api/v1/notifications/test")

    assert response.status_code == 200
    assert response.json() == {"sent": True, "channel": "telegram"}


async def test_notifications_test_endpoint_returns_502_without_leaking_token(
    app: FastAPI,
    client: AsyncClient,
) -> None:
    app.state.notifier = _notifier(_transport(status_code=500, payload={"ok": False}))

    response = await client.post("/api/v1/notifications/test")

    assert response.status_code == 502
    assert TOKEN not in response.text
