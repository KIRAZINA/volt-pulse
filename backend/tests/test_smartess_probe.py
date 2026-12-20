"""Tests for the standalone SmartESS signed-API probe and its redaction."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "smartess_probe.py"


def _load_probe_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("smartess_probe", SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_probe(
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    merged_env = {
        key: value for key, value in os.environ.items() if not key.startswith("SMARTESS_")
    }
    if env:
        merged_env.update(env)
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        capture_output=True,
        text=True,
        check=False,
        env=merged_env,
        timeout=30,
    )


def test_dry_run_exits_zero_and_redacts_cli_credentials() -> None:
    secret_password = "UltraSecretPassw0rd!"
    secret_username = "owner@example.com"

    completed = _run_probe(
        "--dry-run",
        "--username",
        secret_username,
        "--password",
        secret_password,
        "--base-url",
        "https://smartess.example.test",
    )

    assert completed.returncode == 0, completed.stderr
    assert secret_password not in completed.stdout
    assert secret_password not in completed.stderr
    assert secret_username not in completed.stdout
    assert secret_username not in completed.stderr

    payload = json.loads(completed.stdout)
    assert payload["dry_run"] is True
    assert payload["credentials_provided"] is True
    assert "no network call" in payload["note"].lower()
    requests = payload["requests"]
    assert [request["name"] for request in requests] == [
        "authenticate",
        "list_devices",
        "last_data",
        "energy_flow",
    ]
    assert all(request["method"] == "GET" for request in requests)
    assert all(request["url"] == "https://smartess.example.test/public/" for request in requests)
    assert requests[0]["params"]["action"] == "authSource"
    assert requests[0]["params"]["usr"] == "<redacted>"
    assert requests[0]["params"]["sign"] == "<redacted>"
    assert requests[0]["params"]["salt"] == "<current-unix-ms>"
    assert requests[1]["params"]["action"] == "webQueryDeviceEs"
    assert requests[1]["params"]["token"] == "<redacted>"
    assert requests[1]["params"]["sign"] == "<redacted>"
    assert requests[2]["params"]["action"] == "querySPDeviceLastData"
    assert requests[2]["params"]["i18n"] == "en_US"
    assert requests[3]["params"]["action"] == "queryDeviceEnergyFlow"


def test_dry_run_uses_environment_credentials_and_default_vendor_host() -> None:
    secret_password = "EnvSecretPassw0rd!"
    secret_username = "env-owner@example.com"

    completed = _run_probe(
        "--dry-run",
        env={
            "SMARTESS_USERNAME": secret_username,
            "SMARTESS_PASSWORD": secret_password,
            "SMARTESS_PN": "PN-ENV",
            "SMARTESS_SN": "SN-ENV",
        },
    )

    assert completed.returncode == 0, completed.stderr
    assert secret_password not in completed.stdout
    assert secret_username not in completed.stdout
    payload = json.loads(completed.stdout)
    assert payload["credentials_provided"] is True
    assert payload["requests"][0]["url"] == "https://api.valueclouds.com/public/"
    assert payload["requests"][2]["params"]["pn"] == "PN-ENV"
    assert payload["requests"][2]["params"]["sn"] == "SN-ENV"
    assert "password" not in payload["requests"][0]["params"]


def test_dry_run_makes_no_network_call(monkeypatch: pytest.MonkeyPatch) -> None:
    probe = _load_probe_module()

    def _fail_client(*args: object, **kwargs: object) -> object:
        raise AssertionError("Dry-run must not construct an HTTP client.")

    monkeypatch.setattr(probe.httpx, "Client", _fail_client)
    monkeypatch.setenv("SMARTESS_PASSWORD", "never-leak-this")

    exit_code = probe.main(
        [
            "--dry-run",
            "--username",
            "demo@example.com",
            "--base-url",
            "https://example.invalid",
        ]
    )

    assert exit_code == 0


def test_redaction_handles_nested_secrets_tokens_signatures_and_cookies() -> None:
    probe = _load_probe_module()
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.signature"
    raw: dict[str, Any] = {
        "username": "person@example.com",
        "usr": "person@example.com",
        "password": "plain-password",
        "sign": "deadbeefsignature",
        "company-key": "secret-company-key",
        "nested": {
            "access_token": "opaque-token-value",
            "secret": "signing-secret",
            "profile": {"apiKey": "key-value", "label": jwt},
            "items": [
                {"note": "Bearer abc.def.ghi"},
                {"message": "failed for hunter2"},
            ],
        },
        "headers": {
            "Authorization": "Bearer opaque-auth",
            "Cookie": "sessionid=abc123",
        },
        "salt": "1700000000000",
    }

    redacted = probe.redact_data(raw, secrets=["hunter2", "plain-password"])

    serialized = json.dumps(redacted)
    for forbidden in (
        "person@example.com",
        "plain-password",
        "deadbeefsignature",
        "secret-company-key",
        "opaque-token-value",
        "signing-secret",
        "key-value",
        jwt,
        "abc.def.ghi",
        "opaque-auth",
        "sessionid=abc123",
        "hunter2",
    ):
        assert forbidden not in serialized
    assert redacted["nested"]["profile"]["label"] == "<redacted>"
    assert redacted["headers"]["Authorization"] == "<redacted>"
    assert redacted["salt"] == "1700000000000"


def test_live_mode_runs_signed_flow_and_redacts_output(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    probe = _load_probe_module()
    secret_password = "LiveSecretPassw0rd!"
    secret_username = "live@example.com"
    issued_token = "issued-opaque-token"
    issued_secret = "issued-signing-secret"
    calls: list[dict[str, str]] = []

    class _FakeResponse:
        def __init__(self, status_code: int, payload: dict[str, object]) -> None:
            self.status_code = status_code
            self.headers = {
                "content-type": "application/json",
                "set-cookie": "sessionid=very-secret-cookie",
            }
            self._payload = payload
            self.is_success = 200 <= status_code < 300

        def json(self) -> dict[str, object]:
            return self._payload

    class _FakeClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def __enter__(self) -> _FakeClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def get(
            self,
            url: str,
            *,
            params: dict[str, str],
            headers: dict[str, str],
        ) -> _FakeResponse:
            assert url == "https://api.valueclouds.com/public/"
            assert headers["Accept"] == "application/json"
            calls.append(dict(params))
            action = params["action"]
            if action == probe.AUTH_ACTION:
                assert params["usr"] == secret_username
                assert params["sign"] == probe.build_auth_signature(params["salt"], secret_password)
                return _FakeResponse(
                    200,
                    {
                        "err": 0,
                        "msg": f"welcome {secret_username} with {secret_password}",
                        "dat": {
                            "token": issued_token,
                            "secret": issued_secret,
                            "uid": "uid-001",
                        },
                    },
                )
            assert params["token"] == issued_token
            assert params["sign"] == probe.build_request_signature(
                params["salt"], issued_secret, issued_token, action
            )
            if action == probe.DEVICE_LIST_ACTION:
                return _FakeResponse(
                    200,
                    {
                        "err": 0,
                        "dat": {
                            "list": [
                                {
                                    "pn": "PN-123",
                                    "sn": "SN-123",
                                    "devcode": "DC-123",
                                    "devaddr": 1,
                                    "password": "device-password",
                                }
                            ]
                        },
                    },
                )
            if action == probe.LAST_DATA_ACTION:
                assert params["pn"] == "PN-123"
                assert params["sn"] == "SN-123"
                assert params["devcode"] == "DC-123"
                return _FakeResponse(
                    200,
                    {
                        "err": 0,
                        "dat": {
                            "dataList": [
                                {"title": "Battery voltage", "value": "52.8", "unit": "V"},
                                {"title": "Grid voltage", "value": "230.1", "unit": "V"},
                            ],
                            "token": "vendor-token-leak",
                        },
                    },
                )
            if action == probe.ENERGY_FLOW_ACTION:
                return _FakeResponse(200, {"err": 0, "dat": {"PV power": "510 W"}})
            raise AssertionError(f"unexpected action {action}")

    monkeypatch.setattr(probe.httpx, "Client", _FakeClient)

    exit_code = probe.main(
        [
            "--username",
            secret_username,
            "--password",
            secret_password,
            "--base-url",
            "https://api.valueclouds.com",
        ]
    )
    output = capsys.readouterr().out

    assert exit_code == 0
    assert [call["action"] for call in calls] == [
        probe.AUTH_ACTION,
        probe.DEVICE_LIST_ACTION,
        probe.LAST_DATA_ACTION,
        probe.ENERGY_FLOW_ACTION,
    ]
    for forbidden in (
        secret_password,
        issued_token,
        issued_secret,
        secret_username,
        "very-secret-cookie",
        "device-password",
        "vendor-token-leak",
        calls[0]["sign"],
        calls[1]["sign"],
    ):
        assert forbidden not in output
    assert "authenticate" in output
    assert "list_devices" in output
    assert "last_data" in output
    assert "energy_flow" in output
    assert "SN-123" in output
    assert "<redacted>" in output


def test_live_mode_redacts_token_when_telemetry_request_errors(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    probe = _load_probe_module()
    issued_token = "issued-token-must-not-leak"
    issued_secret = "issued-secret-must-not-leak"

    class _FakeResponse:
        def __init__(self, payload: dict[str, object]) -> None:
            self.status_code = 200
            self.headers = {"content-type": "application/json"}
            self._payload = payload
            self.is_success = True

        def json(self) -> dict[str, object]:
            return self._payload

    class _FakeClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def __enter__(self) -> _FakeClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def get(
            self,
            url: str,
            *,
            params: dict[str, str],
            headers: dict[str, str],
        ) -> _FakeResponse:
            action = params["action"]
            if action == probe.AUTH_ACTION:
                return _FakeResponse(
                    {"err": 0, "dat": {"token": issued_token, "secret": issued_secret}}
                )
            if action == probe.DEVICE_LIST_ACTION:
                return _FakeResponse(
                    {"err": 0, "dat": {"list": [{"pn": "PN-1", "sn": "SN-1", "devcode": "DC-1"}]}}
                )
            if action == probe.LAST_DATA_ACTION:
                raise httpx.ConnectError(f"boom {url}?token={issued_token}&secret={issued_secret}")
            return _FakeResponse({"err": 0, "dat": {}})

    monkeypatch.setattr(probe.httpx, "Client", _FakeClient)

    exit_code = probe.main(
        [
            "--username",
            "demo@example.com",
            "--password",
            "never-print-this",
            "--pn",
            "PN-1",
        ]
    )
    output = capsys.readouterr().out

    assert exit_code == 0
    assert issued_token not in output
    assert issued_secret not in output
    assert "never-print-this" not in output
    assert '"event": "error"' in output
    assert "ConnectError" in output
    assert '"name": "energy_flow"' in output


def test_live_mode_requires_credentials_without_network(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    probe = _load_probe_module()
    monkeypatch.delenv("SMARTESS_USERNAME", raising=False)
    monkeypatch.delenv("SMARTESS_PASSWORD", raising=False)

    def _fail_client(*args: object, **kwargs: object) -> object:
        raise AssertionError("No client should be constructed without credentials.")

    monkeypatch.setattr(probe.httpx, "Client", _fail_client)

    exit_code = probe.main(["--base-url", "https://example.invalid"])
    captured = capsys.readouterr().out

    assert exit_code == 2
    assert "error" in json.loads(captured)


def test_live_network_error_is_reported_and_redacted(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    probe = _load_probe_module()

    class _FailingClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def __enter__(self) -> _FailingClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def get(self, *args: object, **kwargs: object) -> object:
            raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(probe.httpx, "Client", _FailingClient)

    exit_code = probe.main(
        [
            "--username",
            "demo@example.com",
            "--password",
            "never-print-this",
            "--base-url",
            "https://example.invalid",
        ]
    )
    output = capsys.readouterr().out

    assert exit_code == 1
    assert "never-print-this" not in output
    assert "demo@example.com" not in output
    assert '"event": "error"' in output
    assert "ConnectError" in output


def test_live_mode_supports_modern_envelope(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    probe = _load_probe_module()
    secret_password = "ModernPassw0rd!"
    issued_token = "modern-opaque-token"
    issued_secret = "modern-signing-secret"
    calls: list[str] = []

    class _FakeResponse:
        def __init__(self, payload: dict[str, object]) -> None:
            self.status_code = 200
            self.headers = {"content-type": "application/json"}
            self._payload = payload
            self.is_success = True

        def json(self) -> dict[str, object]:
            return self._payload

    class _FakeClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def __enter__(self) -> _FakeClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def get(
            self,
            url: str,
            *,
            params: dict[str, str],
            headers: dict[str, str],
        ) -> _FakeResponse:
            action = params["action"]
            calls.append(action)
            if action == probe.AUTH_ACTION:
                return _FakeResponse(
                    {
                        "code": 200,
                        "success": True,
                        "errorMessage": None,
                        "message": "success",
                        "ms": 3,
                        "data": {"token": issued_token, "secret": issued_secret},
                    }
                )
            if action == probe.DEVICE_LIST_ACTION:
                return _FakeResponse(
                    {
                        "code": 200,
                        "success": True,
                        "data": {"list": [{"pn": "PN-1", "sn": "SN-1", "devcode": "DC-1"}]},
                    }
                )
            if action == probe.LAST_DATA_ACTION:
                return _FakeResponse(
                    {
                        "code": 200,
                        "success": True,
                        "data": {"Battery voltage": "26.1", "Grid voltage": "230.0"},
                    }
                )
            return _FakeResponse({"code": 200, "success": True, "data": {}})

    monkeypatch.setattr(probe.httpx, "Client", _FakeClient)
    exit_code = probe.main(
        [
            "--username",
            "demo@example.com",
            "--password",
            secret_password,
            "--pn",
            "PN-1",
            "--sn",
            "SN-1",
        ]
    )
    output = capsys.readouterr().out

    assert exit_code == 0
    assert calls[:2] == [probe.AUTH_ACTION, probe.DEVICE_LIST_ACTION]
    assert issued_token not in output
    assert issued_secret not in output
    assert secret_password not in output


def test_live_mode_surfaces_modern_auth_rejection(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    probe = _load_probe_module()
    secret_password = "RejectedPassw0rd!"

    class _FakeResponse:
        def __init__(self, payload: dict[str, object]) -> None:
            self.status_code = 200
            self.headers = {"content-type": "application/json"}
            self._payload = payload
            self.is_success = True

        def json(self) -> dict[str, object]:
            return self._payload

    class _FakeClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def __enter__(self) -> _FakeClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def get(self, *args: object, **kwargs: object) -> _FakeResponse:
            return _FakeResponse(
                {
                    "code": 995000,
                    "success": False,
                    "errorMessage": "404 NOT_FOUND",
                    "message": "Server exception(-1-995000), please try again later",
                    "ms": 1,
                    "data": None,
                }
            )

    monkeypatch.setattr(probe.httpx, "Client", _FakeClient)
    exit_code = probe.main(
        [
            "--username",
            "demo@example.com",
            "--password",
            secret_password,
            "--pn",
            "PN-1",
        ]
    )
    output = capsys.readouterr().out

    assert exit_code == 1
    assert '"event": "error"' in output
    assert "code=995000" in output
    assert "success=False" in output
    assert "404 NOT_FOUND" in output
    assert secret_password not in output
    assert "demo@example.com" not in output


def test_live_mode_uses_modern_json_post_auth_when_auth_url_set(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    probe = _load_probe_module()
    secret_password = "WebPortalPassw0rd!"
    issued_token = "web-opaque-token"
    issued_secret = "web-signing-secret"
    auth_url = "https://api.valueclouds.com/ppr/web/dis/account/pub/authSource"
    calls: list[tuple[str, str]] = []

    class _FakeResponse:
        def __init__(self, payload: dict[str, object]) -> None:
            self.status_code = 200
            self.headers = {"content-type": "application/json"}
            self.is_success = True
            self._payload = payload

        def json(self) -> dict[str, object]:
            return self._payload

    class _FakeClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def __enter__(self) -> _FakeClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def post(
            self,
            url: str,
            *,
            json: dict[str, object],
            headers: dict[str, str],
        ) -> _FakeResponse:
            calls.append(("POST", url))
            assert url == auth_url
            assert headers["i18n"] == "en_US"
            assert headers["project"] == "DESS"
            assert headers["Content-Type"] == "application/json"
            assert json["source"] == 1
            assert json["usr"] == "demo@example.com"
            assert json["company-key"] == "test-company-key"
            assert "sign" in json
            assert "salt" in json
            return _FakeResponse(
                {
                    "code": 0,
                    "success": True,
                    "message": None,
                    "errorMessage": None,
                    "data": {
                        "token": issued_token,
                        "secret": issued_secret,
                        "auth": "ignored",
                    },
                }
            )

        def get(
            self,
            url: str,
            *,
            params: dict[str, str],
            headers: dict[str, str],
        ) -> _FakeResponse:
            action = params["action"]
            calls.append(("GET", action))
            assert params["token"] == issued_token
            if action == probe.DEVICE_LIST_ACTION:
                return _FakeResponse(
                    {
                        "code": 0,
                        "success": True,
                        "data": {"list": [{"pn": "PN-1", "sn": "SN-1", "devcode": "DC-1"}]},
                    }
                )
            return _FakeResponse(
                {
                    "code": 0,
                    "success": True,
                    "data": {"Battery voltage": "26.1", "Grid voltage": "230.0"},
                }
            )

    monkeypatch.setattr(probe.httpx, "Client", _FakeClient)
    exit_code = probe.main(
        [
            "--username",
            "demo@example.com",
            "--password",
            secret_password,
            "--company-key",
            "test-company-key",
            "--auth-url",
            auth_url,
            "--pn",
            "PN-1",
            "--sn",
            "SN-1",
        ]
    )
    output = capsys.readouterr().out

    assert exit_code == 0
    assert calls[0] == ("POST", auth_url)
    assert calls[1] == ("GET", probe.DEVICE_LIST_ACTION)
    assert issued_token not in output
    assert issued_secret not in output
    assert secret_password not in output
    assert "demo@example.com" not in output
