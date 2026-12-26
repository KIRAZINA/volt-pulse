"""Tests for the Telegram notification service and its wiring."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr

from app.core.config import Settings
from app.core.db import get_db
from app.core.locale import locale_from_accept_language, normalize_locale
from app.db.models import Device, DeviceEvent, TelemetrySample
from app.services.alerts import MuteState
from app.services.notifications import (
    TELEGRAM_MESSAGE_MAX,
    TELEGRAM_PHOTO_CAPTION_MAX,
    TelegramNotifier,
    build_telegram_notifier,
    format_event_message,
    format_test_message,
    truncate_telegram_text,
)
from tests.fakes import FakeAsyncSession, FakeDatabase


@pytest.fixture
def fake_db(app: FastAPI) -> Iterator[FakeDatabase]:
    """Override ``get_db`` with a fresh in-memory fake session per request."""
    database = FakeDatabase()

    async def _override_get_db() -> AsyncIterator[FakeAsyncSession]:
        session = database.new_session()
        try:
            yield session
        finally:
            session.closed = True

    app.dependency_overrides[get_db] = _override_get_db
    yield database
    app.dependency_overrides.clear()


async def _create_device(
    client: AsyncClient,
    *,
    external_device_id: str = "dev-001",
) -> dict[str, object]:
    response = await client.post(
        "/api/v1/devices",
        json={
            "provider": "mock",
            "external_device_id": external_device_id,
            "name": "Test Inverter",
            "model": "VP-TEST",
            "serial_number": "SN-001",
        },
    )
    assert response.status_code == 201, response.text
    payload: dict[str, object] = response.json()
    return payload


def _seed_sample(
    database: FakeDatabase,
    *,
    sample_id: int,
    device_id: UUID,
    timestamp: datetime,
) -> TelemetrySample:
    sample = TelemetrySample(
        id=sample_id,
        device_id=device_id,
        timestamp=timestamp,
        is_online=True,
        grid_voltage=None,
        grid_frequency=None,
        load_watts=None,
        load_percent=None,
        pv_voltage=None,
        pv_watts=None,
        battery_voltage=25.0,
        battery_current=-8.0,
        battery_power=-200.0,
        raw_soc=50.0,
        temperature=25.0,
        mode="battery",
        calc_soc=50.0,
        soc_method="ocv_init",
        raw_payload={"seed": sample_id},
    )
    database.state.telemetry_samples.append(sample)
    database.state.next_telemetry_id = max(database.state.next_telemetry_id, sample_id + 1)
    return sample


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
    display_timezone: str = "Europe/Kyiv",
    mute_state: MuteState | None = None,
) -> TelegramNotifier:
    return TelegramNotifier(
        bot_token=TOKEN,
        chat_id=CHAT_ID,
        enabled_events=(
            enabled_events
            if enabled_events is not None
            else frozenset(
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
        ),
        timeout_seconds=5.0,
        default_locale=default_locale,
        display_timezone=display_timezone,
        transport=transport,
        mute_state=mute_state,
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
    assert "2025-04-01 11:30 EEST" in text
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


async def test_telegram_notifier_reuses_and_closes_http_client() -> None:
    notifier = _notifier(_transport())

    await notifier.send_text("first")
    client = notifier._client
    assert client is not None
    await notifier.send_text("second")
    assert notifier._client is client

    await notifier.aclose()
    assert client.is_closed
    assert notifier._client is None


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
    assert "Час: 1 квіт., 11:30 EEST" in grid_lost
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


def test_format_event_message_formats_winter_timestamp_in_configured_timezone() -> None:
    device = _device()
    event = _event(event_type="grid_lost", severity="warning")
    event.timestamp = datetime(2026, 12, 25, 7, 47, tzinfo=UTC)

    ukrainian = format_event_message(device, event, "uk", display_timezone="Europe/Kyiv")
    assert "Час: 25 груд., 09:47 EET" in ukrainian

    english = format_event_message(device, event, "en", display_timezone="Europe/Kyiv")
    assert "Time: 2026-12-25 09:47 EET" in english

    event.timestamp = datetime(2026, 7, 15, 6, 47, tzinfo=UTC)
    assert "Time: 2026-07-15 09:47 EEST" in format_event_message(
        device, event, "en", display_timezone="Europe/Kyiv"
    )

    new_york = format_event_message(device, event, "en", display_timezone="America/New_York")
    assert "Time: 2026-07-15 02:47 EDT" in new_york


def test_format_event_message_includes_restore_outage_and_soc() -> None:
    device = _device()
    event = _event(
        event_type="grid_restored",
        severity="info",
        message="Grid power restored; inverter left battery mode.",
        metadata={"outage_seconds": 13320.0, "calc_soc": 55.4},
    )

    english = format_event_message(device, event, "en")
    assert "Outage duration: 3h 42m." in english
    assert "Battery SoC: 55.4%." in english

    ukrainian = format_event_message(device, event, "uk")
    assert "Тривалість відключення: 3 год 42 хв." in ukrainian
    assert "Заряд батареї: 55.4%." in ukrainian


def test_format_event_message_handles_stale_recovered_and_high_discharge() -> None:
    device = _device()

    stale_en = format_event_message(
        device,
        _event(
            event_type="telemetry_stale",
            severity="warning",
            metadata={"age_seconds": 900.0},
        ),
        "en",
    )
    assert "Telemetry Stale" in stale_en
    assert "for 15 min" in stale_en

    stale_uk = format_event_message(
        device,
        _event(
            event_type="telemetry_stale",
            severity="warning",
            metadata={"age_seconds": 900.0},
        ),
        "uk",
    )
    assert "15 хв" in stale_uk

    recovered = format_event_message(
        device,
        _event(event_type="telemetry_recovered", severity="info"),
        "en",
    )
    assert "Telemetry Resumed" in recovered
    assert "Telemetry has resumed." in recovered

    high_en = format_event_message(
        device,
        _event(
            event_type="high_discharge",
            severity="warning",
            metadata={"battery_current": -48.5, "duration_seconds": 180.0},
        ),
        "en",
    )
    assert "High Discharge" in high_en
    assert "48.5 A for 3m" in high_en

    high_uk = format_event_message(
        device,
        _event(
            event_type="high_discharge",
            severity="warning",
            metadata={"battery_current": -48.5, "duration_seconds": 180.0},
        ),
        "uk",
    )
    assert "48.5 А" in high_uk  # noqa: RUF001


async def test_telegram_notifier_suppresses_non_critical_alerts_while_muted() -> None:
    captured: list[httpx.Request] = []
    mute = MuteState()
    mute.mute_for(7200)
    notifier = _notifier(_transport(captured=captured), mute_state=mute)
    device = _device()

    for event_type, severity in (
        ("telemetry_stale", "warning"),
        ("high_discharge", "warning"),
        ("grid_restored", "info"),
        ("low_battery", "warning"),
    ):
        sent = await notifier.notify_event(
            device,
            _event(event_type=event_type, severity=severity),
        )
        assert sent is False

    critical = _event(
        event_type="low_battery",
        severity="critical",
        message="Battery state of charge 14.4% is at or below the 20.0% threshold.",
        metadata={"calc_soc": 14.4, "threshold": 20.0},
    )
    assert await notifier.notify_event(device, critical) is True
    assert len(captured) == 1
    assert "[CRITICAL] Low Battery" in json_body(captured[0])["text"]

    # Command replies still work while muted; only alert dispatch checks mute.
    assert await notifier.send_text("status reply") is True
    assert len(captured) == 2


async def test_telegram_notifier_resumes_non_critical_alerts_after_mute_expires() -> None:
    captured: list[httpx.Request] = []
    now = [BASE_TIME]
    mute = MuteState(clock=lambda: now[0])
    mute.mute_for(3600, now=now[0])
    notifier = _notifier(_transport(captured=captured), mute_state=mute)

    assert (
        await notifier.notify_event(_device(), _event(event_type="grid_restored", severity="info"))
        is False
    )
    now[0] = BASE_TIME + timedelta(hours=1)
    assert (
        await notifier.notify_event(_device(), _event(event_type="grid_restored", severity="info"))
        is True
    )
    assert len(captured) == 1


async def test_telegram_notifier_sends_reply_markup_for_text_and_photo() -> None:
    captured: list[httpx.Request] = []
    notifier = _notifier(_transport(captured=captured))
    markup = {"inline_keyboard": [[{"text": "Refresh", "callback_data": "status:refresh"}]]}

    assert await notifier.send_text("status", reply_markup=markup) is True
    assert json_body(captured[0])["reply_markup"] == markup

    assert await notifier.send_photo(b"\x89PNG\r\n\x1a\nfake", "chart", reply_markup=markup) is True
    assert markup["inline_keyboard"][0][0]["callback_data"] in _multipart_field(
        captured[1], "reply_markup"
    )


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


async def test_telegram_notifier_uses_configured_display_timezone() -> None:
    captured: list[httpx.Request] = []
    notifier = _notifier(_transport(captured=captured), display_timezone="America/New_York")
    event = _event(event_type="grid_lost")
    event.timestamp = datetime(2026, 12, 25, 7, 47, tzinfo=UTC)

    sent = await notifier.notify_event(_device(), event)

    assert sent is True
    text = json_body(captured[0])["text"]
    assert isinstance(text, str)
    assert "2026-12-25 02:47 EST" in text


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
            display_timezone="America/New_York",
        )
    )
    assert notifier is not None
    assert notifier._display_timezone == "America/New_York"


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


async def test_telegram_notifier_send_photo_uses_multipart_sendphoto() -> None:
    captured: list[httpx.Request] = []
    notifier = _notifier(_transport(captured=captured))

    sent = await notifier.send_photo(b"\x89PNG\r\n\x1a\nfake", "caption text")

    assert sent is True
    assert len(captured) == 1
    request = captured[0]
    assert str(request.url) == f"https://api.telegram.org/bot{TOKEN}/sendPhoto"
    assert request.headers["content-type"].startswith("multipart/form-data")
    body = request.content
    assert b'name="chat_id"' in body
    assert CHAT_ID.encode() in body
    assert b'name="photo"' in body
    assert b"caption text" in body


async def test_telegram_notifier_send_photo_handles_http_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)
    notifier = _notifier(_transport(status_code=500, payload={"ok": False}))

    sent = await notifier.send_photo(b"\x89PNG\r\n\x1a\nfake", "caption")

    assert sent is False
    assert TOKEN not in caplog.text


def test_truncate_telegram_text_enforces_limit_with_ellipsis() -> None:
    assert truncate_telegram_text("short", 10) == "short"
    assert truncate_telegram_text("anything", 0) == ""
    truncated = truncate_telegram_text("a" * 2000, 1024)
    assert len(truncated) == 1024
    assert truncated.endswith("…")


def _multipart_field(request: httpx.Request, name: str) -> str:
    content = request.content
    marker = f'name="{name}"'.encode()
    marker_index = content.index(marker)
    value_start = content.index(b"\r\n\r\n", marker_index) + 4
    value_end = content.index(b"\r\n--", value_start)
    return content[value_start:value_end].decode("utf-8")


async def test_telegram_notifier_truncates_photo_caption_and_message_text() -> None:
    photo_requests: list[httpx.Request] = []
    photo_notifier = _notifier(_transport(captured=photo_requests))
    long_caption = "caption-" + "x" * 3000

    photo_sent = await photo_notifier.send_photo(b"\x89PNG\r\n\x1a\nfake", long_caption)

    assert photo_sent is True
    caption = _multipart_field(photo_requests[0], "caption")
    assert len(caption) == TELEGRAM_PHOTO_CAPTION_MAX
    assert caption.endswith("…")

    text_requests: list[httpx.Request] = []
    text_notifier = _notifier(_transport(captured=text_requests))
    text_sent = await text_notifier.send_text("y" * (TELEGRAM_MESSAGE_MAX + 100))

    assert text_sent is True
    sent_text = json_body(text_requests[0])["text"]
    assert isinstance(sent_text, str)
    assert len(sent_text) == TELEGRAM_MESSAGE_MAX
    assert sent_text.endswith("…")


@pytest.mark.parametrize("tz", ["", "Mars/Phobos"])
async def test_daily_charts_endpoint_rejects_invalid_timezone(
    app: FastAPI,
    client: AsyncClient,
    fake_db: FakeDatabase,
    tz: str,
) -> None:
    captured: list[httpx.Request] = []
    app.state.notifier = _notifier(_transport(captured=captured))
    device = await _create_device(client, external_device_id="daily-bad-tz")

    response = await client.post(
        f"/api/v1/devices/{device['id']}/notifications/daily-charts",
        params={"date": "2026-12-20", "tz": tz},
    )

    assert response.status_code == 422
    assert captured == []


async def test_daily_charts_endpoint_sends_photo(
    app: FastAPI,
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    captured: list[httpx.Request] = []
    app.state.notifier = _notifier(_transport(captured=captured))
    device = await _create_device(client, external_device_id="daily-photo")
    device_id = UUID(str(device["id"]))
    day_start = datetime(2026, 12, 19, 22, 0, tzinfo=UTC)
    _seed_sample(fake_db, sample_id=1, device_id=device_id, timestamp=day_start)

    response = await client.post(
        f"/api/v1/devices/{device_id}/notifications/daily-charts",
        params={"date": "2026-12-20", "tz": "Europe/Kyiv", "locale": "uk"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["sent"] is True
    assert body["channel"] == "telegram"
    assert body["mode"] == "photo"
    assert len(captured) == 1
    assert "/sendPhoto" in str(captured[0].url)


async def test_daily_charts_endpoint_returns_400_when_unconfigured(
    app: FastAPI,
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    app.state.notifier = None
    device = await _create_device(client, external_device_id="daily-unconfigured")

    response = await client.post(f"/api/v1/devices/{device['id']}/notifications/daily-charts")

    assert response.status_code == 400


async def test_daily_charts_endpoint_falls_back_to_text_when_photo_fails(
    app: FastAPI,
    client: AsyncClient,
    fake_db: FakeDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[httpx.Request] = []
    app.state.notifier = _notifier(_transport(captured=captured))
    device = await _create_device(client, external_device_id="daily-fallback")
    device_id = UUID(str(device["id"]))
    day_start = datetime(2026, 12, 19, 22, 0, tzinfo=UTC)
    _seed_sample(fake_db, sample_id=1, device_id=device_id, timestamp=day_start)

    from app.services import daily_delivery

    def _boom(*args: object, **kwargs: object) -> bytes:
        raise RuntimeError("render failed")

    monkeypatch.setattr(daily_delivery, "render_daily_png", _boom)

    response = await client.post(
        f"/api/v1/devices/{device_id}/notifications/daily-charts",
        params={"date": "2026-12-20", "tz": "Europe/Kyiv"},
    )

    assert response.status_code == 200
    assert response.json()["mode"] == "text_fallback"
    assert len(captured) == 1
    assert "/sendMessage" in str(captured[0].url)


def _bot_update(chat_id: str, text: str, update_id: int = 1) -> dict[str, object]:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "chat": {"id": chat_id},
            "text": text,
        },
    }


async def test_bot_ignores_unauthorized_chat_id() -> None:
    from app.services.telegram_bot import TelegramBotCommandPoller

    sent: list[str] = []

    async def _send_daily(locale: str | None = None) -> bool:
        sent.append("daily")
        return True

    settings = Settings(
        telegram_alerts_enabled=True,
        telegram_bot_token=SecretStr(TOKEN),
        telegram_chat_id=CHAT_ID,
    )
    notifier = _notifier(_transport())
    poller = TelegramBotCommandPoller(
        notifier=notifier,
        chat_id=CHAT_ID,
        settings=settings,
        send_daily_chart=_send_daily,
    )

    await poller._handle_update(_bot_update("999999", "/today"))

    assert sent == []


async def test_bot_answers_help_and_today_for_configured_chat() -> None:
    from app.services.telegram_bot import TelegramBotCommandPoller

    captured: list[httpx.Request] = []
    sent_daily: list[str | None] = []

    async def _send_daily(locale: str | None = None) -> bool:
        sent_daily.append(locale)
        return True

    settings = Settings(
        telegram_alerts_enabled=True,
        telegram_bot_token=SecretStr(TOKEN),
        telegram_chat_id=CHAT_ID,
        alert_locale="uk",
    )
    notifier = _notifier(_transport(captured=captured))
    poller = TelegramBotCommandPoller(
        notifier=notifier,
        chat_id=CHAT_ID,
        settings=settings,
        send_daily_chart=_send_daily,
    )

    await poller._handle_update(_bot_update(CHAT_ID, "/help"))
    await poller._handle_update(_bot_update(CHAT_ID, "/today"))

    assert len(captured) == 1
    assert "/sendMessage" in str(captured[0].url)
    assert sent_daily == ["uk"]


async def test_parse_command_handles_bot_suffix_and_plain_text() -> None:
    from app.services.telegram_bot import parse_command

    assert parse_command("/today") == "/today"
    assert parse_command("/today@volt_pulse_bot") == "/today"
    assert parse_command("/HELP") == "/help"
    assert parse_command("hello") is None
    assert parse_command(None) is None
