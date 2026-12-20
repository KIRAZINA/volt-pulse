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
from app.core.locale import locale_from_accept_language, normalize_locale
from app.db.models import Device, DeviceEvent
from app.services.notifications import (
    TelegramNotifier,
    build_telegram_notifier,
    format_event_message,
    format_test_message,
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
    metadata: dict[str, object] | None = None,
) -> DeviceEvent:
    return DeviceEvent(
        device_id=None,
        event_type=event_type,
        severity=severity,
        message=message,
        timestamp=BASE_TIME,
        metadata_json=metadata,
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
    default_locale: str = "en",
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
        default_locale=default_locale,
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


def test_normalize_locale_supports_ukrainian_and_falls_back_to_english() -> None:
    assert normalize_locale("uk-UA") == "uk"
    assert normalize_locale("UK_ua") == "uk"
    assert normalize_locale("en-GB") == "en"
    assert normalize_locale("de-DE") == "en"
    assert normalize_locale(None) == "en"


def test_locale_from_accept_language_prefers_highest_supported_weight() -> None:
    assert locale_from_accept_language("uk-UA,en;q=0.8") == "uk"
    assert locale_from_accept_language("en-US,uk;q=0.9") == "en"
    assert locale_from_accept_language("de-DE,uk-UA;q=0.5") == "uk"
    assert locale_from_accept_language("fr-FR,de;q=0.8") == "en"
    assert locale_from_accept_language(None) == "en"


def test_format_test_message_localizes_and_falls_back() -> None:
    assert "test notification" in format_test_message("en").lower()
    assert format_test_message("uk-UA") == format_test_message("uk")
    assert "Telegram" in format_test_message("uk")
    assert format_test_message("de-DE") == format_test_message("en")
    assert format_test_message(None) == format_test_message("en")


def test_format_event_message_localizes_all_event_types() -> None:
    device = _device()

    grid_lost = format_event_message(
        device, _event(event_type="grid_lost", severity="warning"), "uk"
    )
    assert grid_lost.startswith("[ПОПЕРЕДЖЕННЯ] Зникло світло")
    assert "Пристрій: Test Inverter" in grid_lost
    assert "Час: 2025-04-01 08:30:00 UTC" in grid_lost
    assert "Інвертор перейшов на живлення від батареї." in grid_lost

    grid_restored = format_event_message(
        device,
        _event(
            event_type="grid_restored",
            severity="info",
            message="Grid power restored; inverter left battery mode.",
        ),
        "uk",
    )
    assert grid_restored.startswith("[ІНФО] Електропостачання відновлено")
    assert "Інвертор повернувся до режиму мережі." in grid_restored

    low_battery_event = _event(
        event_type="low_battery",
        severity="critical",
        message="Battery state of charge 14.4% is at or below the 20.0% threshold.",
        metadata={"calc_soc": 14.36, "threshold": 20.0},
    )
    low_battery_uk = format_event_message(device, low_battery_event, "uk")
    assert low_battery_uk.startswith("[КРИТИЧНО] Низький заряд батареї")
    assert "14.4%" in low_battery_uk
    assert "20.0%" in low_battery_uk

    low_battery_en = format_event_message(device, low_battery_event, "en")
    assert "[CRITICAL] Low Battery" in low_battery_en
    assert "14.4%" in low_battery_en
    assert "20.0%" in low_battery_en

    calibrated_manual = _event(
        event_type="soc_calibrated",
        severity="info",
        message="Battery state of charge manually calibrated to 57.5%.",
        metadata={
            "soc_percent": 57.46,
            "method": "manual_calibration",
            "note": "<b>after</b> & check",
        },
    )
    calibrated_uk = format_event_message(device, calibrated_manual, "uk")
    assert "57.5%" in calibrated_uk
    assert "Примітка: <b>after</b> & check" in calibrated_uk

    calibrated_en = format_event_message(device, calibrated_manual, "en")
    assert "57.5%" in calibrated_en
    assert "Note: <b>after</b> & check" in calibrated_en

    calibrated_full = _event(
        event_type="soc_calibrated",
        severity="info",
        message="Battery state of charge calibrated to 100% at full charge.",
        metadata={"soc_percent": 100.0, "method": "full_calibration"},
    )
    assert "100.0%" in format_event_message(device, calibrated_full, "uk")
    assert "100.0%" in format_event_message(device, calibrated_full, "en")


async def test_telegram_notifier_uses_device_preferred_locale_for_background_alerts() -> None:
    captured: list[httpx.Request] = []
    notifier = _notifier(_transport(captured=captured))
    device = _device()
    device.preferred_locale = "uk"
    event = _event(
        event_type="low_battery",
        severity="critical",
        message="Battery state of charge 14.4% is at or below the 20.0% threshold.",
        metadata={"calc_soc": 14.36, "threshold": 20.0},
    )

    sent = await notifier.notify_event(device, event)

    assert sent is True
    body = json_body(captured[0])
    text = body["text"]
    assert isinstance(text, str)
    assert "Низький заряд батареї" in text
    assert "14.4%" in text
    assert "parse_mode" not in body


async def test_telegram_notifier_uses_default_locale_when_device_has_none() -> None:
    captured: list[httpx.Request] = []
    notifier = _notifier(_transport(captured=captured), default_locale="uk")

    sent = await notifier.notify_event(_device(), _event(event_type="grid_lost"))

    assert sent is True
    text = json_body(captured[0])["text"]
    assert isinstance(text, str)
    assert "Зникло світло" in text


def test_alert_locale_setting_normalizes_values_and_reads_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert Settings(alert_locale="uk-UA").alert_locale == "uk"
    assert Settings(alert_locale="de-DE").alert_locale == "en"

    monkeypatch.setenv("TELEGRAM_ALERT_LOCALE", "uk-UA")
    settings = Settings(_env_file=None)

    assert settings.alert_locale == "uk"
    notifier = build_telegram_notifier(
        Settings(
            _env_file=None,
            telegram_alerts_enabled=True,
            telegram_bot_token=SecretStr(TOKEN),
            telegram_chat_id=CHAT_ID,
            alert_locale=settings.alert_locale,
        )
    )
    assert notifier is not None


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


async def test_notifications_test_endpoint_accepts_explicit_locale(
    app: FastAPI,
    client: AsyncClient,
) -> None:
    captured: list[httpx.Request] = []
    app.state.notifier = _notifier(_transport(captured=captured))

    response = await client.post(
        "/api/v1/notifications/test?locale=uk-UA",
        headers={"Accept-Language": "en-US"},
    )

    assert response.status_code == 200
    text = json_body(captured[0])["text"]
    assert isinstance(text, str)
    assert "Тестове сповіщення" in text


async def test_notifications_test_endpoint_uses_accept_language_header(
    app: FastAPI,
    client: AsyncClient,
) -> None:
    captured: list[httpx.Request] = []
    app.state.notifier = _notifier(_transport(captured=captured))

    response = await client.post(
        "/api/v1/notifications/test",
        headers={"Accept-Language": "uk-UA,en;q=0.8"},
    )

    assert response.status_code == 200
    text = json_body(captured[0])["text"]
    assert isinstance(text, str)
    assert "Тестове сповіщення" in text


async def test_notifications_test_endpoint_falls_back_for_unsupported_locale(
    app: FastAPI,
    client: AsyncClient,
) -> None:
    captured: list[httpx.Request] = []
    app.state.notifier = _notifier(_transport(captured=captured))

    response = await client.post(
        "/api/v1/notifications/test?locale=fr-FR",
        headers={"Accept-Language": "de-DE"},
    )

    assert response.status_code == 200
    text = json_body(captured[0])["text"]
    assert isinstance(text, str)
    assert "test notification" in text.lower()


async def test_notifications_test_endpoint_returns_502_without_leaking_token(
    app: FastAPI,
    client: AsyncClient,
) -> None:
    app.state.notifier = _notifier(_transport(status_code=500, payload={"ok": False}))

    response = await client.post("/api/v1/notifications/test")

    assert response.status_code == 502
    assert TOKEN not in response.text
