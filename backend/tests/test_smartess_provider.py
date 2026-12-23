"""Tests for the SmartESS / DessMonitor provider, signing, and polling integration."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.db.models import BatteryProfile as BatteryProfileModel
from app.db.models import Device
from app.domain.telemetry import AuthSession, DeviceInfo, InverterMode, TelemetrySnapshot
from app.providers.base import BaseInverterProvider, ProviderAuthenticationError, ProviderError
from app.providers.registry import ProviderRegistry, build_default_registry
from app.providers.smartess import (
    AUTH_ACTION,
    DEVICE_LIST_ACTION,
    ENERGY_FLOW_ACTION,
    ENERGY_FLOW_PATH,
    LAST_DATA_ACTION,
    SmartEssProvider,
    build_auth_signature,
    build_microservice_signature,
    build_request_signature,
    compose_external_device_id,
    generate_salt,
    infer_inverter_mode,
    parse_external_device_id,
    parse_power_watts,
    sanitize_payload,
)
from app.services.telemetry import TelemetryService
from tests.fakes import FakeAsyncSession, FakeDatabase

FIXED_NOW = 1_700_000_000.0
FIXED_SALT = str(int(FIXED_NOW * 1000))
FIXED_TIMESTAMP = datetime.fromtimestamp(FIXED_NOW, tz=UTC)
BASE_URL = "https://smartess.example.test/public/"
API_BASE_URL = "https://api.smartess.example.test"
TEST_USERNAME = "operator@example.test"
TEST_PASSWORD = "test-password-not-real"
TEST_COMPANY_KEY = "test-company-key"
DEVICE = DeviceInfo(
    device_id="pn=PN-TEST-1|sn=SN-TEST-1|dc=DC-TEST-1|addr=1",
    name="Garage Inverter",
    provider="smartess",
    model="VP-5000",
    serial_number="SN-TEST-1",
)

RequestHandler = Callable[[httpx.Request], httpx.Response]


def _make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "smartess_base_url": BASE_URL,
        # Most provider tests exercise the legacy signed-GET login flow; the
        # modern JSON login flow is enabled explicitly where it is tested.
        "smartess_auth_url": None,
        "smartess_api_base_url": API_BASE_URL,
        "smartess_username": TEST_USERNAME,
        "smartess_password": TEST_PASSWORD,
        "smartess_company_key": TEST_COMPANY_KEY,
        "smartess_devcode": None,
        "smartess_devaddr": 1,
        "smartess_pn": None,
        "smartess_sn": None,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _make_provider(handler: RequestHandler, **overrides: object) -> SmartEssProvider:
    return SmartEssProvider(
        settings=_make_settings(**overrides),
        transport=httpx.MockTransport(handler),
        clock=lambda: FIXED_NOW,
    )


def _auth_ok(
    token: str = "token-abc",
    secret: str = "secret-xyz",
    uid: object = "uid-001",
    **extra: object,
) -> httpx.Response:
    dat: dict[str, object] = {"token": token, "secret": secret, "uid": uid, **extra}
    return httpx.Response(200, json={"err": 0, "msg": "success", "dat": dat})


def _modern_auth_ok(
    token: str = "token-modern",
    secret: str = "secret-modern",
    uid: object = "uid-modern",
    code: object = 200,
    **extra: object,
) -> httpx.Response:
    data: dict[str, object] = {"token": token, "secret": secret, "uid": uid, **extra}
    return httpx.Response(
        200,
        json={
            "code": code,
            "success": True,
            "errorMessage": None,
            "message": "success",
            "ms": 12,
            "data": data,
        },
    )


def _credentials() -> dict[str, Any]:
    return {
        "username": TEST_USERNAME,
        "password": TEST_PASSWORD,
        "company_key": TEST_COMPANY_KEY,
    }


def _data_list_payload() -> dict[str, object]:
    return {
        "err": 0,
        "dat": {
            "dataList": [
                {"key": "gridVoltage", "title": "Grid voltage", "value": "230.5", "unit": "V"},
                {"title": "Grid frequency", "value": "50.0", "unit": "Hz"},
                {"title": "AC output active power", "value": "650", "unit": "W"},
                {"title": "Output load percent", "value": "32.5", "unit": "%"},
                {"title": "PV voltage", "value": "62.0", "unit": "V"},
                {"title": "PV power", "value": "1200", "unit": "W"},
                {"title": "Battery voltage", "value": "52.8", "unit": "V"},
                {"title": "Battery charging current", "value": "25.0", "unit": "A"},
                {"title": "Battery discharge current", "value": "0", "unit": "A"},
                {"title": "Battery capacity", "value": "62", "unit": "%"},
                {"title": "Temperature", "value": "28.5", "unit": "C"},
            ],
            "token": "vendor-token-leak",
            "password": "vendor-password-leak",
        },
    }


def _snapshot(device_id: str) -> TelemetrySnapshot:
    return TelemetrySnapshot(
        device_id=device_id,
        provider="smartess",
        timestamp=FIXED_TIMESTAMP,
        is_online=True,
        grid_voltage=230.0,
        grid_frequency=50.0,
        load_watts=500.0,
        load_percent=25.0,
        pv_voltage=60.0,
        pv_watts=300.0,
        battery_voltage=52.0,
        battery_current=10.0,
        battery_power=520.0,
        raw_soc=70.0,
        temperature=25.0,
        mode=InverterMode.GRID,
        raw_payload={"source": "test"},
    )


async def _create_smartess_device(session: FakeAsyncSession) -> Device:
    device = Device(
        external_device_id=DEVICE.device_id,
        provider="smartess",
        name="Test Inverter",
        model="VP-TEST",
        serial_number="SN-TEST-1",
        is_active=True,
    )
    device.battery_profile = BatteryProfileModel(chemistry="auto")
    session.add(device)
    await session.flush()
    return device


# --------------------------------------------------------------------- signing


def test_signature_generation_is_deterministic() -> None:
    assert generate_salt(FIXED_NOW) == FIXED_SALT
    assert generate_salt(FIXED_NOW + 0.0009) == FIXED_SALT

    password_hash = hashlib.sha1(TEST_PASSWORD.encode()).hexdigest()
    expected_auth = hashlib.sha1((FIXED_SALT + password_hash + AUTH_ACTION).encode()).hexdigest()
    assert build_auth_signature(FIXED_SALT, TEST_PASSWORD) == expected_auth
    assert build_auth_signature(FIXED_SALT, TEST_PASSWORD) == expected_auth
    assert build_auth_signature(FIXED_SALT + "1", TEST_PASSWORD) != expected_auth
    assert build_auth_signature(FIXED_SALT, TEST_PASSWORD, "auth") != expected_auth

    secret = "secret-value"
    token = "token-value"
    expected_request = hashlib.sha1(
        f"{FIXED_SALT}{secret}{token}{LAST_DATA_ACTION}".encode()
    ).hexdigest()
    signature = build_request_signature(FIXED_SALT, secret, token, LAST_DATA_ACTION)
    assert signature == expected_request
    assert build_request_signature(FIXED_SALT, secret, token, LAST_DATA_ACTION) == signature
    assert build_request_signature(FIXED_SALT, secret, token, DEVICE_LIST_ACTION) != signature
    assert build_request_signature(FIXED_SALT, "other-secret", token, LAST_DATA_ACTION) != signature
    assert build_request_signature(FIXED_SALT, secret, "other-token", LAST_DATA_ACTION) != signature

    expected_microservice = hmac.new(
        secret.encode(), ENERGY_FLOW_PATH.encode(), hashlib.sha256
    ).hexdigest()
    assert build_microservice_signature(ENERGY_FLOW_PATH, secret) == expected_microservice
    assert build_microservice_signature(LAST_DATA_ACTION, secret) != expected_microservice


def test_device_id_composition_round_trip_and_payload_sanitization() -> None:
    composed = compose_external_device_id(
        pn="PN-TEST-1",
        sn="SN-TEST-1",
        devcode="DC-TEST-1",
        devaddr=1,
    )
    assert composed == "pn=PN-TEST-1|sn=SN-TEST-1|dc=DC-TEST-1|addr=1"
    assert parse_external_device_id(composed) == {
        "pn": "PN-TEST-1",
        "sn": "SN-TEST-1",
        "dc": "DC-TEST-1",
        "addr": "1",
    }
    assert parse_external_device_id("SN-TEST-1") == {}
    assert compose_external_device_id(pn=None, sn="SN-TEST-1", devcode=None, devaddr=1) == (
        "sn=SN-TEST-1|addr=1"
    )

    sanitized = sanitize_payload(
        {
            "token": "issued-token",
            "nested": {"secret": "signing-secret", "password": "pw", "ok": 52.8},
            "items": [{"salt": "123", "sign": "abc", "title": "Grid voltage"}],
        }
    )
    serialized = json.dumps(sanitized)
    for forbidden in ("issued-token", "signing-secret", '"pw"', "123", "abc"):
        assert forbidden not in serialized
    assert sanitized["nested"]["ok"] == 52.8
    assert sanitized["items"][0]["title"] == "Grid voltage"


# ---------------------------------------------------------------- registry


def test_default_registry_resolves_mock_and_smartess() -> None:
    registry = build_default_registry(_make_settings())

    assert registry.names() == ("mock", "smartess")
    smartess = registry.get("smartess")
    assert isinstance(smartess, SmartEssProvider)
    assert registry.get("SMARTESS") is smartess
    assert registry.get("mock").name == "mock"


# ------------------------------------------------------------ authentication


async def test_authenticate_parses_session_and_reuses_cache(
    caplog: pytest.LogCaptureFixture,
) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return _auth_ok(token="tok-123", secret="sec-456", uid=987, expires_in=3600)

    provider = _make_provider(handler)
    with caplog.at_level(logging.DEBUG):
        session = await provider.authenticate(dict(_credentials()))

    assert session.provider == "smartess"
    assert session.token == "tok-123"
    assert session.metadata == {
        "uid": "987",
        "secret": "sec-456",
        "username": TEST_USERNAME,
    }
    assert session.expires_at == FIXED_TIMESTAMP + timedelta(seconds=3600)
    assert "sec-456" not in repr(session.token)
    for leaked in (TEST_PASSWORD, "tok-123", "sec-456"):
        assert leaked not in caplog.text

    assert len(captured) == 1
    request = captured[0]
    assert request.method == "GET"
    assert str(request.url).startswith(BASE_URL)
    assert TEST_PASSWORD not in str(request.url)
    params = request.url.params
    assert params["action"] == AUTH_ACTION
    assert params["usr"] == TEST_USERNAME
    assert params["company-key"] == TEST_COMPANY_KEY
    assert params["salt"] == FIXED_SALT
    assert params["sign"] == build_auth_signature(FIXED_SALT, TEST_PASSWORD)

    repeated = await provider.authenticate(
        {"username": TEST_USERNAME, "password": TEST_PASSWORD, "company_key": TEST_COMPANY_KEY}
    )
    assert repeated == session
    assert len(captured) == 1


async def test_authenticate_supports_modern_success_envelope(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return _modern_auth_ok(
            token="modern-tok-123",
            secret="modern-sec-456",
            uid=4321,
            expires_in=1800,
        )

    provider = _make_provider(handler)
    with caplog.at_level(logging.DEBUG):
        session = await provider.authenticate(dict(_credentials()))

    assert session.provider == "smartess"
    assert session.token == "modern-tok-123"
    assert session.metadata == {
        "uid": "4321",
        "secret": "modern-sec-456",
        "username": TEST_USERNAME,
    }
    assert session.expires_at == FIXED_TIMESTAMP + timedelta(seconds=1800)
    for leaked in (TEST_PASSWORD, "modern-tok-123", "modern-sec-456", TEST_USERNAME):
        assert leaked not in caplog.text

    cached = await provider.authenticate(dict(_credentials()))
    assert cached == session


async def test_authenticate_uses_modern_json_post_when_auth_url_configured() -> None:
    auth_url = "https://api.valueclouds.com/ppr/web/dis/account/pub/authSource"
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if str(request.url) == auth_url:
            assert request.method == "POST"
            assert request.headers["i18n"] == "en_US"
            assert request.headers["project"] == "DESS"
            assert request.headers["content-type"].startswith("application/json")
            body = json.loads(request.content.decode("utf-8"))
            assert body == {
                "company-key": TEST_COMPANY_KEY,
                "salt": FIXED_SALT,
                "sign": build_auth_signature(FIXED_SALT, TEST_PASSWORD, AUTH_ACTION),
                "source": 1,
                "usr": TEST_USERNAME,
            }
            expected_sign = hashlib.sha1(
                (
                    f"{FIXED_SALT}{hashlib.sha1(TEST_PASSWORD.encode()).hexdigest()}{AUTH_ACTION}"
                ).encode()
            ).hexdigest()
            assert body["sign"] == expected_sign
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "success": True,
                    "message": None,
                    "errorMessage": None,
                    "data": {
                        "token": "web-token-123",
                        "secret": "web-secret-456",
                        "auth": "ignored-value",
                    },
                },
            )
        assert request.method == "GET"
        assert str(request.url).startswith(BASE_URL)
        assert request.url.params["token"] == "web-token-123"
        return httpx.Response(
            200,
            json={"code": 0, "success": True, "message": None, "data": {"list": []}},
        )

    provider = _make_provider(handler, smartess_auth_url=auth_url)
    session = await provider.authenticate(dict(_credentials()))

    assert session.provider == "smartess"
    assert session.token == "web-token-123"
    assert session.metadata["secret"] == "web-secret-456"
    assert session.metadata["username"] == TEST_USERNAME

    devices = await provider.list_devices(session)
    assert devices == []
    assert len(requests) == 2
    assert requests[0].method == "POST"
    assert requests[1].method == "GET"


async def test_authenticate_modern_post_rejection_redacts_secrets() -> None:
    auth_url = "https://api.valueclouds.com/ppr/web/dis/account/pub/authSource"
    secret_password = "PostFlowSecretPassw0rd!"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert str(request.url) == auth_url
        return httpx.Response(
            200,
            json={
                "code": 401,
                "success": False,
                "errorMessage": f"rejected {secret_password}",
                "message": "unauthorized",
                "data": None,
            },
        )

    provider = _make_provider(
        handler,
        smartess_auth_url=auth_url,
        smartess_password=secret_password,
    )
    with pytest.raises(ProviderAuthenticationError) as exc_info:
        await provider.authenticate(
            {
                "username": TEST_USERNAME,
                "password": secret_password,
                "company_key": TEST_COMPANY_KEY,
            }
        )

    message = str(exc_info.value)
    assert "code=401" in message
    assert "success=False" in message
    assert "rejected" in message
    assert "<redacted>" in message
    assert secret_password not in message


async def test_authenticate_modern_rejection_surfaces_error_without_leaking_secrets() -> None:
    secret_password = "UltraSecretPassw0rd!"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "code": 995000,
                "success": False,
                "errorMessage": f"invalid password {secret_password}",
                "message": "login rejected",
                "ms": 8,
                "data": None,
            },
        )

    provider = _make_provider(handler, smartess_password=secret_password)
    with pytest.raises(ProviderAuthenticationError) as exc_info:
        await provider.authenticate(
            {
                "username": TEST_USERNAME,
                "password": secret_password,
                "company_key": TEST_COMPANY_KEY,
            }
        )
    message = str(exc_info.value)
    assert "authentication failed" in message.lower()
    assert "code=995000" in message
    assert "success=False" in message
    assert "invalid password" in message
    assert "<redacted>" in message
    assert secret_password not in message


async def test_authenticate_legacy_error_falls_back_to_desc_with_redaction() -> None:
    secret_password = "LegacySecretPassw0rd!"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"err": 2, "desc": f"bad sign {secret_password}"})

    provider = _make_provider(handler, smartess_password=secret_password)
    with pytest.raises(ProviderAuthenticationError) as exc_info:
        await provider.authenticate(
            {
                "username": TEST_USERNAME,
                "password": secret_password,
                "company_key": TEST_COMPANY_KEY,
            }
        )

    message = str(exc_info.value)
    assert "err=2" in message
    assert "bad sign" in message
    assert "<redacted>" in message
    assert secret_password not in message


async def test_authenticate_wraps_auth_and_network_errors_without_leaking_secrets() -> None:
    secret_password = "UltraSecretPassw0rd!"

    def auth_error_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"err": 1, "msg": f"invalid password {secret_password}"},
        )

    provider = _make_provider(auth_error_handler)
    with pytest.raises(ProviderAuthenticationError) as exc_info:
        await provider.authenticate({"username": TEST_USERNAME, "password": secret_password})
    message = str(exc_info.value)
    assert "authentication failed" in message.lower()
    assert "err=1" in message
    assert "<redacted>" in message
    assert secret_password not in message

    with pytest.raises(ProviderAuthenticationError, match="not configured"):
        await provider.authenticate({})

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    timeout_provider = _make_provider(timeout_handler)
    with pytest.raises(ProviderError, match="timed out") as timeout_exc:
        await timeout_provider.authenticate(
            {"username": TEST_USERNAME, "password": secret_password}
        )
    assert not isinstance(timeout_exc.value, ProviderAuthenticationError)
    assert secret_password not in str(timeout_exc.value)

    def http_rejected_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"err": 401})

    rejected_provider = _make_provider(http_rejected_handler)
    with pytest.raises(ProviderAuthenticationError, match="HTTP 401"):
        await rejected_provider.authenticate(
            {"username": TEST_USERNAME, "password": secret_password}
        )


# ---------------------------------------------------------------- list_devices


async def test_list_devices_parses_web_query_devices_and_signs_request() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        action = request.url.params.get("action")
        if action == AUTH_ACTION:
            return _auth_ok(token="tok-list", secret="sec-list")
        if action == DEVICE_LIST_ACTION:
            return httpx.Response(
                200,
                json={
                    "err": 0,
                    "dat": {
                        "total": 1,
                        "list": [
                            {
                                "pn": "PN-TEST-1",
                                "sn": "SN-TEST-1",
                                "devcode": "DC-TEST-1",
                                "devaddr": 1,
                                "name": "Garage Inverter",
                                "model": "VP-5000",
                            }
                        ],
                    },
                },
            )
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler)
    session = await provider.authenticate(dict(_credentials()))
    devices = await provider.list_devices(session)

    assert len(devices) == 1
    device = devices[0]
    assert device.device_id == "pn=PN-TEST-1|sn=SN-TEST-1|dc=DC-TEST-1|addr=1"
    assert device.name == "Garage Inverter"
    assert device.provider == "smartess"
    assert device.model == "VP-5000"
    assert device.serial_number == "SN-TEST-1"

    list_request = requests[1]
    params = list_request.url.params
    assert params["action"] == DEVICE_LIST_ACTION
    assert params["token"] == "tok-list"
    assert params["salt"] == FIXED_SALT
    assert params["sign"] == build_request_signature(
        FIXED_SALT, "sec-list", "tok-list", DEVICE_LIST_ACTION
    )
    assert "usr" not in params
    assert "secret" not in params
    assert "sec-list" not in str(list_request.url)


async def test_list_devices_falls_back_to_configured_identifiers() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("action") == AUTH_ACTION:
            return _auth_ok()
        return httpx.Response(200, json={"err": 0, "dat": {"unexpected": "shape"}})

    provider = _make_provider(
        handler,
        smartess_pn="PN-ENV",
        smartess_sn="SN-ENV",
        smartess_devcode="DC-ENV",
        smartess_devaddr=2,
    )
    session = await provider.authenticate(dict(_credentials()))
    devices = await provider.list_devices(session)

    assert len(devices) == 1
    assert devices[0].device_id == "pn=PN-ENV|sn=SN-ENV|dc=DC-ENV|addr=2"
    assert devices[0].serial_number == "SN-ENV"
    assert devices[0].provider == "smartess"


async def test_list_devices_and_fetch_latest_support_modern_envelope() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        action = request.url.params.get("action")
        if action == AUTH_ACTION:
            return _modern_auth_ok(token="tok-modern", secret="sec-modern")
        if action == DEVICE_LIST_ACTION:
            return httpx.Response(
                200,
                json={
                    "code": 200,
                    "success": True,
                    "errorMessage": None,
                    "message": "success",
                    "ms": 5,
                    "data": {
                        "list": [
                            {
                                "pn": "PN-MODERN-1",
                                "sn": "SN-MODERN-1",
                                "devcode": "DC-MODERN-1",
                                "devaddr": 1,
                                "name": "Modern Inverter",
                                "model": "VP-MODERN",
                            }
                        ]
                    },
                },
            )
        if action == LAST_DATA_ACTION:
            return httpx.Response(
                200,
                json={
                    "code": 200,
                    "success": True,
                    "message": "success",
                    "data": {
                        "dataList": [
                            {"title": "Grid voltage", "value": "229.8", "unit": "V"},
                            {"title": "AC output active power", "value": "540", "unit": "W"},
                            {"title": "PV power", "value": "410", "unit": "W"},
                            {"title": "Battery voltage", "value": "51.6", "unit": "V"},
                            {"title": "Battery charging current", "value": "0", "unit": "A"},
                            {"title": "Battery discharge current", "value": "12.5", "unit": "A"},
                            {"title": "Battery capacity", "value": "71", "unit": "%"},
                        ],
                        "token": "vendor-token-leak",
                    },
                },
            )
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler)
    session = await provider.authenticate(dict(_credentials()))
    devices = await provider.list_devices(session)
    snapshot = await provider.fetch_latest(session, DEVICE)

    assert len(devices) == 1
    assert devices[0].device_id == "pn=PN-MODERN-1|sn=SN-MODERN-1|dc=DC-MODERN-1|addr=1"
    assert devices[0].name == "Modern Inverter"
    assert snapshot.grid_voltage == 229.8
    assert snapshot.load_watts == 540.0
    assert snapshot.battery_voltage == 51.6
    assert snapshot.battery_current == -12.5
    assert snapshot.raw_soc == 71.0
    assert snapshot.mode is InverterMode.BATTERY
    serialized = json.dumps(snapshot.raw_payload)
    assert "tok-modern" not in serialized
    assert "sec-modern" not in serialized
    assert "vendor-token-leak" not in serialized


# ----------------------------------------------------------------- fetch_latest


async def test_fetch_latest_maps_last_data_fields_to_snapshot(
    caplog: pytest.LogCaptureFixture,
) -> None:
    last_data_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        action = request.url.params.get("action")
        if action == AUTH_ACTION:
            return _auth_ok(token="tok-data", secret="sec-data")
        if action == LAST_DATA_ACTION:
            last_data_requests.append(request)
            return httpx.Response(200, json=_data_list_payload())
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler)
    with caplog.at_level(logging.DEBUG):
        session = await provider.authenticate(dict(_credentials()))
        snapshot = await provider.fetch_latest(session, DEVICE)

    assert len(last_data_requests) == 1
    params = last_data_requests[0].url.params
    assert params["action"] == LAST_DATA_ACTION
    assert params["devcode"] == "DC-TEST-1"
    assert params["pn"] == "PN-TEST-1"
    assert params["devaddr"] == "1"
    assert params["sn"] == "SN-TEST-1"
    assert params["i18n"] == "en_US"
    assert params["token"] == "tok-data"
    assert params["salt"] == FIXED_SALT
    assert params["sign"] == build_request_signature(
        FIXED_SALT, "sec-data", "tok-data", LAST_DATA_ACTION
    )
    assert "sec-data" not in str(last_data_requests[0].url)

    assert snapshot.device_id == DEVICE.device_id
    assert snapshot.provider == "smartess"
    assert snapshot.timestamp == FIXED_TIMESTAMP
    assert snapshot.is_online is True
    assert snapshot.grid_voltage == 230.5
    assert snapshot.grid_frequency == 50.0
    assert snapshot.load_watts == 650.0
    assert snapshot.load_percent == 32.5
    assert snapshot.pv_voltage == 62.0
    assert snapshot.pv_watts == 1200.0
    assert snapshot.battery_voltage == 52.8
    assert snapshot.battery_current == 25.0
    assert snapshot.battery_power == 1320.0
    assert snapshot.raw_soc == 62.0
    assert snapshot.temperature == 28.5
    assert snapshot.mode is InverterMode.GRID

    serialized = json.dumps(snapshot.raw_payload)
    for forbidden in (
        "tok-data",
        "sec-data",
        "vendor-token-leak",
        "vendor-password-leak",
        FIXED_SALT,
    ):
        assert forbidden not in serialized
    last_data = snapshot.raw_payload["last_data"]
    assert isinstance(last_data, dict)
    assert last_data["token"] == "<redacted>"
    assert last_data["password"] == "<redacted>"
    assert "Grid voltage" in serialized
    assert snapshot.raw_payload["energy_flow"] is None
    assert len(json.loads(json.dumps(last_data))["dataList"]) == 11

    for leaked in (TEST_PASSWORD, "tok-data", "sec-data"):
        assert leaked not in caplog.text


async def test_fetch_latest_merges_energy_flow_for_missing_flow_fields() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        action = request.url.params.get("action") or ""
        calls.append(action)
        if action == AUTH_ACTION:
            return _auth_ok(token="tok-flow", secret="sec-flow")
        if action == LAST_DATA_ACTION:
            return httpx.Response(
                200,
                json={
                    "err": 0,
                    "dat": {
                        "dataList": [
                            {"title": "Battery voltage", "value": "52.4 V"},
                            {"title": "Battery charging current", "value": "10"},
                            {"title": "Battery discharge current", "value": "0"},
                            {"title": "SOC", "value": "80"},
                        ]
                    },
                },
            )
        if action == ENERGY_FLOW_ACTION:
            return httpx.Response(
                200,
                json={
                    "err": 0,
                    "dat": {
                        "Grid voltage": "231.2 V",
                        "Grid frequency": 50.0,
                        "AC output active power": 420,
                        "PV power": "510 W",
                        "PV voltage": "61 V",
                    },
                },
            )
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler)
    session = await provider.authenticate(dict(_credentials()))
    snapshot = await provider.fetch_latest(session, DEVICE)

    assert calls == [AUTH_ACTION, LAST_DATA_ACTION, ENERGY_FLOW_ACTION]
    assert snapshot.grid_voltage == 231.2
    assert snapshot.grid_frequency == 50.0
    assert snapshot.load_watts == 420.0
    assert snapshot.pv_watts == 510.0
    assert snapshot.pv_voltage == 61.0
    assert snapshot.raw_soc == 80.0
    assert snapshot.battery_current == 10.0
    assert snapshot.mode is InverterMode.GRID
    assert snapshot.raw_payload["energy_flow"] == {
        "Grid voltage": "231.2 V",
        "Grid frequency": 50.0,
        "AC output active power": 420,
        "PV power": "510 W",
        "PV voltage": "61 V",
    }
    assert snapshot.raw_payload["energy_flow_skipped"] is False


async def test_fetch_latest_handles_missing_optional_fields_and_flow_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        action = request.url.params.get("action")
        if action == AUTH_ACTION:
            return _auth_ok(token="tok-min", secret="sec-min")
        if action == LAST_DATA_ACTION:
            return httpx.Response(
                200,
                json={"err": 0, "dat": {"Battery voltage": "51.2", "Mode": "Battery mode"}},
            )
        if action == ENERGY_FLOW_ACTION:
            return httpx.Response(503, json={"err": 503, "msg": "unavailable"})
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler)
    session = await provider.authenticate(dict(_credentials()))
    snapshot = await provider.fetch_latest(session, DEVICE)

    assert snapshot.battery_voltage == 51.2
    assert snapshot.battery_current == 0.0
    assert snapshot.battery_power == 0.0
    assert snapshot.grid_voltage is None
    assert snapshot.grid_frequency is None
    assert snapshot.load_watts is None
    assert snapshot.load_percent is None
    assert snapshot.pv_voltage is None
    assert snapshot.pv_watts is None
    assert snapshot.raw_soc is None
    assert snapshot.temperature is None
    assert snapshot.mode is InverterMode.BATTERY
    assert snapshot.raw_payload["energy_flow"] is None
    assert snapshot.raw_payload["energy_flow_skipped"] is True
    assert snapshot.raw_payload["mode_flag"] == "Battery mode"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (640, 640.0),
        ("640", 640.0),
        ("640 W", 640.0),
        ("0.64 kW", 640.0),
        ("1.25 kilowatts", 1250.0),
        ("--", None),
        (None, None),
    ],
)
def test_parse_power_watts_handles_units(raw: object, expected: float | None) -> None:
    parsed = parse_power_watts(raw)
    if expected is None:
        assert parsed is None
    else:
        assert parsed == pytest.approx(expected)


async def test_fetch_latest_parses_compact_ac_output_power_in_modern_pars_groups() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return _modern_auth_ok(token="tok-power", secret="sec-power")
        action = request.url.params.get("action")
        if action == LAST_DATA_ACTION:
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "success": True,
                    "message": None,
                    "data": {
                        "gts": "2026-12-20T12:00:00Z",
                        "pars": {
                            "gd_": [
                                {
                                    "id": "gd_grid_voltage",
                                    "par": "Grid voltage",
                                    "unit": "V",
                                    "val": "230.0",
                                },
                            ],
                            "pv_": [
                                {
                                    "id": "pv_output_power",
                                    "par": "PV Charging power",
                                    "unit": "W",
                                    "val": "100",
                                },
                            ],
                            "bt_": [
                                {
                                    "id": "bt_battery_voltage",
                                    "par": "Battery voltage",
                                    "unit": "V",
                                    "val": "52.0",
                                },
                                {
                                    "id": "bt_charging_current",
                                    "par": "Battery charging current",
                                    "unit": "A",
                                    "val": "0",
                                },
                                {
                                    "id": "bt_discharge_current",
                                    "par": "Battery discharge current",
                                    "unit": "A",
                                    "val": "0",
                                },
                            ],
                            "bc_": [
                                {
                                    "id": "bc_load_percent",
                                    "par": "Output load percent",
                                    "unit": "%",
                                    "val": "5.0",
                                },
                                {
                                    "id": "ac_outputactivepower",
                                    "par": "Ac outputactive power",
                                    "unit": "kW",
                                    "val": "0.42",
                                },
                            ],
                        },
                    },
                },
            )
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler, smartess_auth_url="https://auth.example.test/authSource")
    session = await provider.authenticate(dict(_credentials()))
    snapshot = await provider.fetch_latest(session, DEVICE)

    assert snapshot.load_watts == pytest.approx(420.0)
    assert snapshot.load_percent == pytest.approx(5.0)
    assert snapshot.raw_payload["energy_flow"] is None


async def test_fetch_latest_parses_energy_flow_power_case_and_whitespace_insensitive() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        action = request.url.params.get("action") or ""
        calls.append(action)
        if action == AUTH_ACTION:
            return _auth_ok(token="tok-flow-power", secret="sec-flow-power")
        if action == LAST_DATA_ACTION:
            return httpx.Response(
                200,
                json={
                    "err": 0,
                    "dat": {
                        "Grid voltage": "230.0 V",
                        "PV power": "100 W",
                        "Battery voltage": "52.0 V",
                    },
                },
            )
        if action == ENERGY_FLOW_ACTION:
            return httpx.Response(
                200,
                json={
                    "err": 0,
                    "dat": {
                        "Ac  Output   Active Power": "0.56 kW",
                    },
                },
            )
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler)
    session = await provider.authenticate(dict(_credentials()))
    snapshot = await provider.fetch_latest(session, DEVICE)

    assert calls == [AUTH_ACTION, LAST_DATA_ACTION, ENERGY_FLOW_ACTION]
    assert snapshot.load_watts == pytest.approx(560.0)
    assert snapshot.raw_payload["energy_flow"] == {"Ac  Output   Active Power": "0.56 kW"}


async def test_fetch_latest_keeps_load_watts_none_when_ac_output_power_is_absent() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        action = request.url.params.get("action")
        if action == AUTH_ACTION:
            return _auth_ok(token="tok-absent", secret="sec-absent")
        if action == LAST_DATA_ACTION:
            return httpx.Response(
                200,
                json={
                    "err": 0,
                    "dat": {
                        "Grid voltage": "230.0",
                        "PV power": "200",
                        "Battery voltage": "52.0",
                        "Battery charging current": "0",
                        "Battery discharge current": "0",
                        "Output load percent": "5.0",
                    },
                },
            )
        if action == ENERGY_FLOW_ACTION:
            return httpx.Response(
                200,
                json={"err": 0, "dat": {"Grid voltage": "230.0", "PV power": "200"}},
            )
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler)
    session = await provider.authenticate(dict(_credentials()))
    snapshot = await provider.fetch_latest(session, DEVICE)

    assert snapshot.load_watts is None
    assert snapshot.load_percent == pytest.approx(5.0)


async def test_fetch_latest_parses_modern_pars_groups() -> None:
    flow_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return _modern_auth_ok(token="tok-pars", secret="sec-pars")
        action = request.url.params.get("action")
        if action == LAST_DATA_ACTION:
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "success": True,
                    "message": None,
                    "data": {
                        "gts": "2026-12-20T12:00:00Z",
                        "pars": {
                            "gd_": [
                                {
                                    "id": "gd_grid_voltage",
                                    "par": "Grid voltage",
                                    "unit": "V",
                                    "val": "230.4",
                                },
                                {
                                    "id": "gd_grid_frequency",
                                    "par": "Grid frequency",
                                    "unit": "Hz",
                                    "val": "50.0",
                                },
                            ],
                            "pv_": [
                                {
                                    "id": "pv_voltage",
                                    "par": "PV Input voltage",
                                    "unit": "V",
                                    "val": "61.5",
                                },
                                {
                                    "id": "pv_output_power",
                                    "par": "PV Charging power",
                                    "unit": "W",
                                    "val": "820",
                                },
                            ],
                            "bt_": [
                                {
                                    "id": "bt_battery_voltage",
                                    "par": "Battery voltage",
                                    "unit": "V",
                                    "val": "52.4",
                                },
                                {
                                    "id": "bt_charging_current",
                                    "par": "Battery charging current",
                                    "unit": "A",
                                    "val": "3.5",
                                },
                                {
                                    "id": "bt_discharge_current",
                                    "par": "Battery discharge current",
                                    "unit": "A",
                                    "val": "0",
                                },
                                {
                                    "id": "bt_battery_capacity",
                                    "par": "Battery capacity",
                                    "unit": "%",
                                    "val": "78",
                                },
                            ],
                            "bc_": [
                                {
                                    "id": "bc_load_percent",
                                    "par": "Output load percent",
                                    "unit": "%",
                                    "val": "35",
                                },
                            ],
                        },
                    },
                },
            )
        if request.url.host == "api.smartess.example.test":
            flow_requests.append(request)
            assert request.url.path == ENERGY_FLOW_PATH
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "success": True,
                    "data": {
                        "bc_status": [
                            {
                                "par": "load_active_power",
                                "val": "0.3450",
                                "unit": "kW",
                                "status": -1,
                            }
                        ]
                    },
                },
            )
        if action == ENERGY_FLOW_ACTION:
            raise AssertionError("modern sessions must use the microservice energy flow endpoint")
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler, smartess_auth_url="https://auth.example.test/authSource")
    session = await provider.authenticate(dict(_credentials()))
    snapshot = await provider.fetch_latest(session, DEVICE)

    assert len(flow_requests) == 1
    flow_request = flow_requests[0]
    assert flow_request.method == "GET"
    assert flow_request.url.params["devcode"] == "DC-TEST-1"
    assert flow_request.url.params["pn"] == "PN-TEST-1"
    assert flow_request.url.params["devaddr"] == "1"
    assert flow_request.url.params["sn"] == "SN-TEST-1"
    assert flow_request.headers["token"] == "tok-pars"
    assert flow_request.headers["sign"] == build_microservice_signature(
        ENERGY_FLOW_PATH, "sec-pars"
    )
    assert flow_request.headers["project"] == "DESS"
    assert snapshot.grid_voltage == 230.4
    assert snapshot.grid_frequency == 50.0
    assert snapshot.load_watts == pytest.approx(345.0)
    assert snapshot.load_percent == 35.0
    assert snapshot.pv_voltage == 61.5
    assert snapshot.pv_watts == 820.0
    assert snapshot.battery_voltage == 52.4
    assert snapshot.battery_current == 3.5
    assert snapshot.battery_power == 183.4
    assert snapshot.raw_soc == 78.0
    assert snapshot.mode is InverterMode.GRID
    assert snapshot.raw_payload["energy_flow_skipped"] is False


async def test_fetch_latest_fetches_modern_energy_flow_when_load_watts_missing() -> None:
    flow_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return _modern_auth_ok(token="tok-live", secret="sec-live")
        action = request.url.params.get("action")
        if action == LAST_DATA_ACTION:
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "success": True,
                    "data": {
                        "gts": 1798018735052,
                        "pars": {
                            "gd_": [
                                {
                                    "id": "gd_grid_voltage",
                                    "par": "Grid voltage",
                                    "unit": "V",
                                    "val": "0.00",
                                }
                            ],
                            "pv_": [
                                {
                                    "id": "pv_output_power",
                                    "par": "PV Charging power",
                                    "unit": "W",
                                    "val": "0.00",
                                }
                            ],
                            "bt_": [
                                {
                                    "id": "bt_battery_voltage",
                                    "par": "Battery voltage",
                                    "unit": "V",
                                    "val": "26.30",
                                },
                                {
                                    "id": "bt_charging_current",
                                    "par": "Battery charging current",
                                    "unit": "A",
                                    "val": "0.00",
                                },
                                {
                                    "id": "bt_discharge_current",
                                    "par": "Battery discharge current",
                                    "unit": "A",
                                    "val": "12.00",
                                },
                            ],
                            "bc_": [
                                {
                                    "id": "bc_load_percent",
                                    "par": "Output load percent",
                                    "unit": "%",
                                    "val": "10.00",
                                }
                            ],
                        },
                    },
                },
            )
        if request.url.host == "api.smartess.example.test":
            flow_requests.append(request)
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "brand": 0,
                        "status": 4,
                        "pv_status": [{"par": "pv_output_power", "val": "0.0000", "unit": "kW"}],
                        "gd_status": [{"par": "grid_active_power", "val": "0.0", "unit": "V"}],
                        "bc_status": [
                            {
                                "par": "load_active_power",
                                "val": "0.3420",
                                "unit": "kW",
                                "status": -1,
                            }
                        ],
                    },
                },
            )
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler, smartess_auth_url="https://auth.example.test/authSource")
    session = await provider.authenticate(dict(_credentials()))
    snapshot = await provider.fetch_latest(session, DEVICE)

    assert len(flow_requests) == 1
    request = flow_requests[0]
    assert request.url.path == ENERGY_FLOW_PATH
    assert request.headers["token"] == "tok-live"
    assert request.headers["sign"] == build_microservice_signature(ENERGY_FLOW_PATH, "sec-live")
    assert request.url.params["devcode"] == "DC-TEST-1"
    assert snapshot.load_watts == pytest.approx(342.0)
    assert snapshot.load_percent == pytest.approx(10.0)
    assert snapshot.grid_voltage == 0.0
    assert snapshot.pv_watts == 0.0
    assert snapshot.battery_voltage == 26.3
    assert snapshot.battery_current == -12.0
    assert snapshot.battery_power == pytest.approx(-315.6)
    assert snapshot.mode is InverterMode.BATTERY
    assert snapshot.raw_payload["energy_flow_skipped"] is False
    energy_flow = snapshot.raw_payload["energy_flow"]
    assert isinstance(energy_flow, dict)
    assert energy_flow["bc_status"][0]["par"] == "load_active_power"
    serialized = json.dumps(snapshot.raw_payload)
    for secret_value in ("tok-live", "sec-live"):
        assert secret_value not in serialized


async def test_fetch_latest_skips_disabled_energy_flow_action_without_invalidating_session() -> (
    None
):
    auth_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal auth_calls
        action = request.url.params.get("action")
        if action == AUTH_ACTION:
            auth_calls += 1
            return _auth_ok(token="tok-flow", secret="sec-flow")
        if action == LAST_DATA_ACTION:
            return httpx.Response(
                200,
                json={
                    "err": 0,
                    "dat": {"Battery voltage": "51.2", "Grid voltage": "230.0"},
                },
            )
        if action == ENERGY_FLOW_ACTION:
            return httpx.Response(
                200,
                json={
                    "err": 8,
                    "desc": "ERR_FORBIDDEN(can not found action: queryDeviceEnergyFlow)",
                },
            )
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler)
    session = await provider.authenticate(dict(_credentials()))
    snapshot = await provider.fetch_latest(session, DEVICE)
    cached = await provider.authenticate(dict(_credentials()))

    assert snapshot.battery_voltage == 51.2
    assert snapshot.grid_voltage == 230.0
    assert snapshot.raw_payload["energy_flow"] is None
    assert snapshot.raw_payload["energy_flow_skipped"] is True
    assert cached == session
    assert auth_calls == 1


async def test_fetch_latest_without_grid_reading_and_no_discharge_is_unknown() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        action = request.url.params.get("action")
        if action == AUTH_ACTION:
            return _auth_ok(token="tok-u", secret="sec-u")
        if action == LAST_DATA_ACTION:
            return httpx.Response(
                200,
                json={"err": 0, "dat": {"Battery voltage": "26.1", "Battery charging current": 0}},
            )
        if action == ENERGY_FLOW_ACTION:
            return httpx.Response(200, json={"err": 0, "dat": {}})
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler)
    session = await provider.authenticate(dict(_credentials()))
    snapshot = await provider.fetch_latest(session, DEVICE)

    assert snapshot.mode is InverterMode.UNKNOWN
    assert snapshot.grid_voltage is None
    assert snapshot.battery_current == 0.0


async def test_fetch_latest_requires_battery_voltage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        action = request.url.params.get("action")
        if action == AUTH_ACTION:
            return _auth_ok()
        if action == LAST_DATA_ACTION:
            return httpx.Response(200, json={"err": 0, "dat": {"Grid voltage": "230"}})
        if action == ENERGY_FLOW_ACTION:
            return httpx.Response(200, json={"err": 0, "dat": {}})
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler)
    session = await provider.authenticate(dict(_credentials()))
    with pytest.raises(ProviderError, match="battery voltage"):
        await provider.fetch_latest(session, DEVICE)


async def test_fetch_latest_rejects_foreign_device() -> None:
    provider = _make_provider(lambda request: _auth_ok())
    session = await provider.authenticate(dict(_credentials()))
    foreign = DeviceInfo(
        device_id="mock-inverter-001",
        name="Mock",
        provider="mock",
        model="VP-MOCK-48",
        serial_number="MOCK-0001",
    )
    with pytest.raises(Exception, match="belongs to provider"):
        await provider.fetch_latest(session, foreign)


@pytest.mark.parametrize(
    ("charge", "discharge", "expected_current"),
    [
        ("12.5", "4.0", 8.5),
        ("0", "18.0", -18.0),
        ("5.0", "5.0", 0.0),
        ("0", "0", 0.0),
    ],
)
async def test_fetch_latest_normalizes_current_as_charge_minus_discharge(
    charge: str,
    discharge: str,
    expected_current: float,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        action = request.url.params.get("action")
        if action == AUTH_ACTION:
            return _auth_ok()
        if action == LAST_DATA_ACTION:
            return httpx.Response(
                200,
                json={
                    "err": 0,
                    "dat": {
                        "Battery voltage": 52.0,
                        "Battery charging current": charge,
                        "Battery discharge current": discharge,
                        "Grid voltage": 230.0,
                        "AC output active power": 400,
                        "PV power": 100,
                    },
                },
            )
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler)
    session = await provider.authenticate(dict(_credentials()))
    snapshot = await provider.fetch_latest(session, DEVICE)

    assert snapshot.battery_current == expected_current
    assert snapshot.battery_power == round(52.0 * expected_current, 2)
    computed = snapshot.raw_payload["computed"]
    assert isinstance(computed, dict)
    assert computed["charge_current"] == float(charge)
    assert computed["discharge_current"] == float(discharge)


async def test_fetch_latest_heavy_discharge_with_grid_voltage_infers_battery_mode() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        action = request.url.params.get("action")
        if action == AUTH_ACTION:
            return _auth_ok()
        if action == LAST_DATA_ACTION:
            return httpx.Response(
                200,
                json={
                    "err": 0,
                    "dat": {
                        "Grid voltage": "229.4",
                        "Battery voltage": "51.2",
                        "Battery charging current": "0",
                        "Battery discharge current": "18",
                        "AC output active power": "900",
                        "PV power": "600",
                    },
                },
            )
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler)
    session = await provider.authenticate(dict(_credentials()))
    snapshot = await provider.fetch_latest(session, DEVICE)

    assert snapshot.mode is InverterMode.BATTERY
    assert snapshot.battery_current == -18.0


@pytest.mark.parametrize(
    ("grid_voltage", "discharge_current", "mode_flag", "expected"),
    [
        (230.0, 0.0, None, InverterMode.GRID),
        (230.0, 0.2, None, InverterMode.GRID),
        (230.0, 18.0, None, InverterMode.BATTERY),
        (0.0, 0.0, None, InverterMode.BATTERY),
        (12.0, 2.0, None, InverterMode.BATTERY),
        (None, 5.0, None, InverterMode.BATTERY),
        (None, 0.0, None, InverterMode.UNKNOWN),
        (230.0, 0.0, "Bypass mode", InverterMode.BYPASS),
        (230.0, 0.0, "Fault", InverterMode.FAULT),
        (230.0, 0.0, "Battery mode", InverterMode.BATTERY),
        (12.0, 0.0, "Grid mode", InverterMode.GRID),
        (None, 0.0, "unrecognized", InverterMode.UNKNOWN),
    ],
)
def test_infer_inverter_mode(
    grid_voltage: float | None,
    discharge_current: float,
    mode_flag: str | None,
    expected: InverterMode,
) -> None:
    assert infer_inverter_mode(grid_voltage, discharge_current, mode_flag) is expected


# ------------------------------------------------------ session expiry / retry


async def test_auth_error_invalidates_cache_and_next_authenticate_logs_in_again() -> None:
    auth_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal auth_calls
        action = request.url.params.get("action")
        if action == AUTH_ACTION:
            auth_calls += 1
            return _auth_ok(token=f"tok-{auth_calls}", secret=f"sec-{auth_calls}", uid="u")
        if action == LAST_DATA_ACTION:
            if request.url.params.get("token") == "tok-1":
                return httpx.Response(200, json={"err": 401, "msg": "token expired"})
            return httpx.Response(
                200,
                json={
                    "err": 0,
                    "dat": {
                        "Battery voltage": 52.8,
                        "Battery charging current": 5,
                        "Battery discharge current": 0,
                        "Grid voltage": 230.0,
                        "AC output active power": 500,
                        "PV power": 200,
                    },
                },
            )
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler)
    first = await provider.authenticate(dict(_credentials()))
    assert first.token == "tok-1"

    with pytest.raises(ProviderAuthenticationError, match="rejected the session"):
        await provider.fetch_latest(first, DEVICE)

    second = await provider.authenticate(dict(_credentials()))
    assert second.token == "tok-2"
    assert auth_calls == 2

    snapshot = await provider.fetch_latest(second, DEVICE)
    assert snapshot.battery_current == 5.0
    assert snapshot.mode is InverterMode.GRID


async def test_modern_envelope_rejection_on_signed_request_invalidates_session() -> None:
    auth_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal auth_calls
        action = request.url.params.get("action")
        if action == AUTH_ACTION:
            auth_calls += 1
            return _modern_auth_ok(token=f"tok-{auth_calls}", secret=f"sec-{auth_calls}")
        if action == LAST_DATA_ACTION:
            if request.url.params.get("token") == "tok-1":
                return httpx.Response(
                    200,
                    json={
                        "code": 401,
                        "success": False,
                        "errorMessage": "session expired for tok-1",
                        "message": "unauthorized",
                        "data": None,
                    },
                )
            return httpx.Response(
                200,
                json={
                    "code": 200,
                    "success": True,
                    "data": {
                        "Battery voltage": 52.8,
                        "Battery charging current": 5,
                        "Battery discharge current": 0,
                        "Grid voltage": 230.0,
                        "AC output active power": 500,
                        "PV power": 200,
                    },
                },
            )
        raise AssertionError(f"unexpected action {action}")

    provider = _make_provider(handler)
    first = await provider.authenticate(dict(_credentials()))
    assert first.token == "tok-1"

    with pytest.raises(ProviderAuthenticationError, match="rejected the session") as exc_info:
        await provider.fetch_latest(first, DEVICE)
    message = str(exc_info.value)
    assert "code=401" in message
    assert "success=False" in message
    assert "session expired" in message
    assert "tok-1" not in message

    second = await provider.authenticate(dict(_credentials()))
    assert second.token == "tok-2"
    assert auth_calls == 2

    snapshot = await provider.fetch_latest(second, DEVICE)
    assert snapshot.battery_current == 5.0
    assert snapshot.mode is InverterMode.GRID


async def test_expired_cached_session_is_replaced_on_authenticate() -> None:
    auth_calls = 0
    now = [FIXED_NOW]

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal auth_calls
        auth_calls += 1
        return _auth_ok(token=f"tok-{auth_calls}", secret=f"sec-{auth_calls}", expires_in=300)

    settings = _make_settings()
    provider = SmartEssProvider(
        settings=settings,
        transport=httpx.MockTransport(handler),
        clock=lambda: now[0],
    )
    first = await provider.authenticate(dict(_credentials()))
    assert first.token == "tok-1"

    now[0] = FIXED_NOW + 250.0  # Within the 60 s refresh margin.
    second = await provider.authenticate(dict(_credentials()))
    assert second.token == "tok-2"
    assert auth_calls == 2

    now[0] = FIXED_NOW + 600.0  # Expired: signed requests must fail locally.
    with pytest.raises(ProviderAuthenticationError, match="expired"):
        await provider.fetch_latest(second, DEVICE)


# ---------------------------------------------------- TelemetryService / poller


async def test_poll_device_retries_once_with_fresh_session_after_auth_error() -> None:
    class _ExpiringOnceProvider(BaseInverterProvider):
        name = "smartess"

        def __init__(self) -> None:
            self.auth_calls = 0
            self.fetch_calls = 0

        async def authenticate(self, credentials: dict[str, Any]) -> AuthSession:
            self.auth_calls += 1
            return AuthSession(provider=self.name, token=f"tok-{self.auth_calls}")

        async def list_devices(self, session: AuthSession) -> list[DeviceInfo]:
            return []

        async def fetch_latest(
            self,
            session: AuthSession,
            device: DeviceInfo,
        ) -> TelemetrySnapshot:
            self.fetch_calls += 1
            if self.fetch_calls == 1:
                raise ProviderAuthenticationError("cached session expired")
            return _snapshot(device.device_id)

    db = FakeDatabase()
    session = db.new_session()
    device = await _create_smartess_device(session)
    provider = _ExpiringOnceProvider()
    registry = ProviderRegistry()
    registry.register("smartess", lambda: provider)
    service = TelemetryService(smartess_credentials={"username": "u", "password": "p"})

    result = await service.poll_device(session, device, registry)

    assert result.succeeded is True
    assert provider.auth_calls == 2
    assert provider.fetch_calls == 2
    assert len(db.state.telemetry_samples) == 1


async def test_poll_device_uses_smartess_credentials_from_settings_by_default() -> None:
    captured: dict[str, Any] = {}

    class _CapturingProvider(BaseInverterProvider):
        name = "smartess"

        async def authenticate(self, credentials: dict[str, Any]) -> AuthSession:
            captured.update(credentials)
            return AuthSession(provider=self.name, token="tok-settings")

        async def list_devices(self, session: AuthSession) -> list[DeviceInfo]:
            return []

        async def fetch_latest(
            self,
            session: AuthSession,
            device: DeviceInfo,
        ) -> TelemetrySnapshot:
            return _snapshot(device.device_id)

    db = FakeDatabase()
    session = db.new_session()
    device = await _create_smartess_device(session)
    registry = ProviderRegistry()
    registry.register("smartess", _CapturingProvider)
    settings = _make_settings(
        smartess_username="env-operator@example.test",
        smartess_password="env-password-not-real",
        smartess_company_key="env-company-key",
        smartess_pn="PN-ENV",
        smartess_sn="SN-ENV",
        smartess_devcode="DC-ENV",
        smartess_devaddr=3,
    )
    service = TelemetryService.from_settings(settings)

    result = await service.poll_device(session, device, registry)

    assert result.succeeded is True
    assert captured == {
        "username": "env-operator@example.test",
        "password": "env-password-not-real",
        "company_key": "env-company-key",
        "pn": "PN-ENV",
        "sn": "SN-ENV",
        "devcode": "DC-ENV",
        "devaddr": 3,
    }
