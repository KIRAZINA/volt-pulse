#!/usr/bin/env python
"""Read-only reconnaissance CLI for the SmartESS / DessMonitor cloud API.

The probe mirrors the production provider's signed query-string protocol
against ``https://api.valueclouds.com/public/`` (or ``--base-url``):

1. ``action=authSource`` with ``usr``, ``company-key``,
   ``sign=sha1(salt + sha1(password) + action)`` and ``salt``.
2. ``action=webQueryDeviceEs`` signed with ``sha1(salt + secret + token + action)``.
3. ``action=querySPDeviceLastData`` and ``action=queryDeviceEnergyFlow`` for the
   first listed device (or the identifiers supplied on the command line).

Every printed request and response is passed through strict redaction:
passwords, session secrets, tokens, signatures, cookies, and authorization
headers never reach stdout. ``--dry-run`` prints the request plan without
constructing an HTTP client.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from collections.abc import Sequence
from typing import Any

import httpx

DEFAULT_BASE_URL = "https://api.valueclouds.com"
DEFAULT_COMPANY_KEY = "bnrl_frRFjjf8M"
DEFAULT_TIMEOUT_SECONDS = 15.0
AUTH_ACTION = "authSource"
DEVICE_LIST_ACTION = "webQueryDeviceEs"
LAST_DATA_ACTION = "querySPDeviceLastData"
ENERGY_FLOW_ACTION = "queryDeviceEnergyFlow"
WEB_AUTH_PATH = "/ppr/web/dis/account/pub/authSource"
_MODERN_SUCCESS_CODES = frozenset({0, 200})

_SENSITIVE_KEY_PARTS = (
    "password",
    "passwd",
    "pwd",
    "secret",
    "token",
    "sign",
    "authorization",
    "cookie",
    "session",
    "credential",
    "api_key",
    "apikey",
    "username",
    "company-key",
    "company_key",
    "companykey",
    "usr",
    "uid",
)
_BEARER_PREFIX = "bearer "
_JWT_LIKE = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")
_REQUEST_HEADERS = {"Accept": "application/json", "User-Agent": "volt-pulse-probe/0.1"}


def sha1_hex(value: str) -> str:
    """Return the lowercase hexadecimal SHA-1 digest of ``value``."""
    return hashlib.sha1(value.encode("utf-8")).hexdigest()


def generate_salt(now_seconds: float | None = None) -> str:
    """Return the current Unix time in milliseconds as the protocol salt string."""
    seconds = time.time() if now_seconds is None else now_seconds
    return str(int(seconds * 1000))


def build_auth_signature(salt: str, password: str, action: str = AUTH_ACTION) -> str:
    """Compute ``sha1(salt + sha1(password) + action)`` for the login request.

    Verified live against the modern web-portal JSON auth endpoint as well as
    the legacy ``GET /public/`` endpoint.
    """
    return sha1_hex(f"{salt}{sha1_hex(password)}{action}")


def build_request_signature(salt: str, secret: str, token: str, action: str) -> str:
    """Compute ``sha1(salt + secret + token + action)`` for signed requests."""
    return sha1_hex(f"{salt}{secret}{token}{action}")


def endpoint_url(base_url: str) -> str:
    """Normalize a vendor base URL to the ``.../public/`` API endpoint."""
    normalized = base_url.strip().rstrip("/")
    if not normalized:
        normalized = DEFAULT_BASE_URL
    if not normalized.endswith("/public"):
        normalized = f"{normalized}/public"
    return f"{normalized}/"


def _is_sensitive_key(key: str) -> bool:
    lowered = key.strip().lower()
    return any(part in lowered for part in _SENSITIVE_KEY_PARTS)


def _scrub_text(text: str, secrets: Sequence[str]) -> str:
    redacted = text
    for secret in sorted({item for item in secrets if item}, key=len, reverse=True):
        redacted = redacted.replace(secret, "<redacted>")
    return redacted


def redact_data(
    value: object,
    *,
    key: str | None = None,
    secrets: Sequence[str] = (),
) -> object:
    """Recursively return a copy of ``value`` with sensitive values redacted."""
    if key is not None and _is_sensitive_key(key):
        return "<redacted>"
    if isinstance(value, dict):
        return {
            str(item_key): redact_data(item_value, key=str(item_key), secrets=secrets)
            for item_key, item_value in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_data(item, secrets=secrets) for item in value]
    if isinstance(value, str):
        if value.lower().startswith(_BEARER_PREFIX):
            return "Bearer <redacted>"
        if _JWT_LIKE.fullmatch(value):
            return "<redacted>"
        return _scrub_text(value, secrets)
    return value


def build_request_plan(
    *,
    base_url: str,
    username: str | None,
    company_key: str,
    pn: str | None,
    sn: str | None,
    devcode: str | None,
    devaddr: int,
    auth_url: str | None = None,
) -> list[dict[str, Any]]:
    """Describe the read-only signed requests for dry-run output."""
    url = endpoint_url(base_url)
    identifiers = {
        "pn": pn or "<from-device-list>",
        "sn": sn or "<from-device-list>",
        "devcode": devcode or "<from-device-list>",
        "devaddr": str(devaddr),
    }
    token_placeholder = "<token-from-auth-response>"
    auth_placeholder = "<computed: sha1(salt + sha1(password) + action)>"
    web_auth_placeholder = "<computed: sha1(salt + sha1(password) + action)>"
    signed_placeholder = "<computed: sha1(salt + secret + token + action)>"
    salt_placeholder = "<current-unix-ms>"
    if auth_url:
        auth_request: dict[str, Any] = {
            "name": "authenticate",
            "method": "POST",
            "url": auth_url,
            "headers": {
                "Content-Type": "application/json",
                "i18n": "en_US",
                "project": "DESS",
            },
            "json": {
                "company-key": company_key,
                "salt": salt_placeholder,
                "sign": web_auth_placeholder,
                "source": 1,
                "usr": username or "",
            },
        }
    else:
        auth_request = {
            "name": "authenticate",
            "method": "GET",
            "url": url,
            "params": {
                "action": AUTH_ACTION,
                "usr": username or "",
                "company-key": company_key,
                "sign": auth_placeholder,
                "salt": salt_placeholder,
            },
        }
    return [
        auth_request,
        {
            "name": "list_devices",
            "method": "GET",
            "url": url,
            "params": {
                "action": DEVICE_LIST_ACTION,
                "sign": signed_placeholder,
                "salt": salt_placeholder,
                "token": token_placeholder,
                "page": "1",
                "pagesize": "100",
                "i18n": "en_US",
            },
        },
        {
            "name": "last_data",
            "method": "GET",
            "url": url,
            "params": {
                "action": LAST_DATA_ACTION,
                "sign": signed_placeholder,
                "salt": salt_placeholder,
                "token": token_placeholder,
                **identifiers,
                "i18n": "en_US",
            },
        },
        {
            "name": "energy_flow",
            "method": "GET",
            "url": url,
            "params": {
                "action": ENERGY_FLOW_ACTION,
                "sign": signed_placeholder,
                "salt": salt_placeholder,
                "token": token_placeholder,
                **identifiers,
                "i18n": "en_US",
            },
        },
    ]


def _safe_json_response(response: httpx.Response, secrets: Sequence[str]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "status_code": response.status_code,
        "content_type": response.headers.get("content-type"),
        "headers": redact_data(dict(response.headers), secrets=secrets),
    }
    try:
        body = response.json()
    except ValueError:
        result["body"] = "<non-JSON response omitted>"
        return result
    result["body"] = redact_data(body, secrets=secrets)
    return result


def _print_json(payload: object) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def _parse_json(response: httpx.Response) -> object | None:
    try:
        return response.json()
    except ValueError:
        return None


def _clean_text(value: object) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return None


def _is_missing_marker(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _coerce_int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _coerce_bool(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in {0, 1}:
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1"}:
            return True
        if lowered in {"false", "0"}:
            return False
    return None


def _extract_envelope_data(payload: object) -> object | None:
    """Return legacy ``dat`` when present and non-null, otherwise modern ``data``."""
    if not isinstance(payload, dict):
        return None
    dat = payload.get("dat")
    if dat is not None:
        return dat
    return payload.get("data")


def _envelope_error(payload: object) -> str | None:
    """Describe a legacy or modern envelope error, or return ``None`` on success."""
    if not isinstance(payload, dict):
        return None
    legacy_raw = payload.get("err")
    if legacy_raw is None:
        legacy_raw = payload.get("error")
    if not _is_missing_marker(legacy_raw):
        if _coerce_int(legacy_raw) == 0:
            return None
        message = (
            _clean_text(payload.get("msg"))
            or _clean_text(payload.get("message"))
            or _clean_text(payload.get("desc"))
        )
        detail = f": {message}" if message else ""
        return f"err={legacy_raw}{detail}"

    success_raw = payload.get("success")
    code_raw = payload.get("code")
    has_success = not _is_missing_marker(success_raw)
    has_code = not _is_missing_marker(code_raw)
    if not has_success and not has_code:
        return None
    success = _coerce_bool(success_raw) if has_success else None
    numeric_code = _coerce_int(code_raw) if has_code else None
    success_ok = not has_success or success is True
    code_ok = not has_code or numeric_code in _MODERN_SUCCESS_CODES
    if success_ok and code_ok:
        return None
    parts: list[str] = []
    if has_code:
        parts.append(f"code={code_raw}")
    if has_success:
        parts.append(f"success={success_raw}")
    label = ", ".join(parts)
    message = (
        _clean_text(payload.get("errorMessage"))
        or _clean_text(payload.get("message"))
        or _clean_text(payload.get("msg"))
        or _clean_text(payload.get("desc"))
    )
    detail = f": {message}" if message else ""
    return f"{label}{detail}"


def _extract_session(payload: object) -> tuple[str, str] | None:
    if _envelope_error(payload) is not None:
        return None
    dat = _extract_envelope_data(payload)
    if not isinstance(dat, dict):
        return None
    token = _clean_text(dat.get("token"))
    secret = _clean_text(dat.get("secret"))
    if token is None or secret is None:
        return None
    return token, secret


def _find_identifiers(payload: object) -> dict[str, str] | None:
    if isinstance(payload, dict):
        pn = _clean_text(payload.get("pn"))
        sn = _clean_text(payload.get("sn"))
        devcode = _clean_text(payload.get("devcode") or payload.get("devCode"))
        if pn or sn or devcode:
            devaddr = _clean_text(payload.get("devaddr") or payload.get("devAddr")) or "1"
            return {
                "pn": pn or "",
                "sn": sn or "",
                "devcode": devcode or "",
                "devaddr": devaddr,
            }
        for value in payload.values():
            if isinstance(value, (dict, list)):
                found = _find_identifiers(value)
                if found is not None:
                    return found
    elif isinstance(payload, list):
        for item in payload:
            found = _find_identifiers(item)
            if found is not None:
                return found
    return None


def _signed_params(
    *,
    salt: str,
    secret: str,
    token: str,
    action: str,
    extra: dict[str, str],
) -> dict[str, str]:
    params = {
        "action": action,
        "sign": build_request_signature(salt, secret, token, action),
        "salt": salt,
        "token": token,
    }
    params.update(extra)
    return params


def _print_request(name: str, url: str, params: dict[str, str], secrets: Sequence[str]) -> None:
    _print_json(
        {
            "event": "request",
            "name": name,
            "method": "GET",
            "url": url,
            "params": redact_data(params, secrets=secrets),
        }
    )


def _print_post_request(
    name: str,
    url: str,
    body: dict[str, object],
    headers: dict[str, str],
    secrets: Sequence[str],
) -> None:
    _print_json(
        {
            "event": "request",
            "name": name,
            "method": "POST",
            "url": url,
            "headers": redact_data(headers, secrets=secrets),
            "json": redact_data(body, secrets=secrets),
        }
    )


def _print_error(name: str, exc: Exception, secrets: Sequence[str]) -> None:
    _print_json(
        {
            "event": "error",
            "name": name,
            "type": type(exc).__name__,
            "message": _scrub_text(str(exc), secrets),
        }
    )


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def run_probe(args: argparse.Namespace) -> int:
    """Run dry-run planning or a live read-only reconnaissance request."""
    base_url = str(args.base_url or DEFAULT_BASE_URL).strip()
    username = args.username if args.username is not None else os.environ.get("SMARTESS_USERNAME")
    password = args.password if args.password is not None else os.environ.get("SMARTESS_PASSWORD")
    company_key = (
        args.company_key
        if args.company_key is not None
        else os.environ.get("SMARTESS_COMPANY_KEY") or DEFAULT_COMPANY_KEY
    )
    raw_auth_url = (
        args.auth_url if args.auth_url is not None else os.environ.get("SMARTESS_AUTH_URL")
    )
    auth_url = raw_auth_url.strip() if isinstance(raw_auth_url, str) else ""
    if not auth_url:
        auth_url = None
    pn = args.pn if args.pn is not None else os.environ.get("SMARTESS_PN")
    sn = args.sn if args.sn is not None else os.environ.get("SMARTESS_SN")
    devcode = args.devcode if args.devcode is not None else os.environ.get("SMARTESS_DEVCODE")
    devaddr = args.devaddr if args.devaddr is not None else _env_int("SMARTESS_DEVADDR", 1)
    base_secrets = [item for item in (username, password, company_key) if item]

    if args.dry_run:
        plan = build_request_plan(
            base_url=base_url,
            username=username,
            company_key=company_key,
            pn=pn,
            sn=sn,
            devcode=devcode,
            devaddr=devaddr,
            auth_url=auth_url,
        )
        _print_json(
            {
                "dry_run": True,
                "note": (
                    "Signed query-string protocol (authSource / webQueryDeviceEs / "
                    "querySPDeviceLastData / queryDeviceEnergyFlow). No network call was made."
                ),
                "credentials_provided": bool(username and password),
                "requests": redact_data(plan, secrets=base_secrets),
            }
        )
        return 0

    if not username or not password:
        print(
            json.dumps(
                {
                    "error": (
                        "Credentials required. Pass --username/--password or set "
                        "SMARTESS_USERNAME and SMARTESS_PASSWORD (or use --dry-run)."
                    )
                }
            )
        )
        return 2

    url = endpoint_url(base_url)
    secrets: list[str] = list(base_secrets)

    try:
        with httpx.Client(timeout=float(args.timeout), follow_redirects=True) as client:
            auth_salt = generate_salt()
            if auth_url is not None:
                auth_signature = build_auth_signature(auth_salt, password, AUTH_ACTION)
                secrets.append(auth_signature)
                auth_body: dict[str, object] = {
                    "company-key": company_key,
                    "salt": auth_salt,
                    "sign": auth_signature,
                    "source": 1,
                    "usr": username,
                }
                auth_headers = {
                    **_REQUEST_HEADERS,
                    "Content-Type": "application/json",
                    "i18n": "en_US",
                    "project": "DESS",
                }
                _print_post_request("authenticate", auth_url, auth_body, auth_headers, secrets)
                auth_response = client.post(auth_url, json=auth_body, headers=auth_headers)
            else:
                auth_params = {
                    "action": AUTH_ACTION,
                    "usr": username,
                    "company-key": company_key,
                    "sign": build_auth_signature(auth_salt, password, AUTH_ACTION),
                    "salt": auth_salt,
                }
                secrets.append(auth_params["sign"])
                _print_request("authenticate", url, auth_params, secrets)
                auth_response = client.get(url, params=auth_params, headers=_REQUEST_HEADERS)
            _print_json(
                {
                    "event": "response",
                    "name": "authenticate",
                    **_safe_json_response(auth_response, secrets),
                }
            )
            if not auth_response.is_success:
                return 1
            auth_payload = _parse_json(auth_response)
            session = _extract_session(auth_payload)
            if session is None:
                envelope_error = _envelope_error(auth_payload)
                if envelope_error is not None:
                    message = _scrub_text(
                        f"SmartESS authentication failed ({envelope_error}).",
                        secrets,
                    )
                else:
                    message = (
                        "Authentication response did not include dat.token/dat.secret "
                        "or data.token/data.secret."
                    )
                _print_json(
                    {
                        "event": "error",
                        "name": "authenticate",
                        "message": message,
                    }
                )
                return 1
            token, secret = session
            secrets.extend([token, secret])

            list_salt = generate_salt()
            list_params = _signed_params(
                salt=list_salt,
                secret=secret,
                token=token,
                action=DEVICE_LIST_ACTION,
                extra={"page": "1", "pagesize": "100", "i18n": "en_US"},
            )
            secrets.append(list_params["sign"])
            _print_request("list_devices", url, list_params, secrets)
            list_response = client.get(url, params=list_params, headers=_REQUEST_HEADERS)
            _print_json(
                {
                    "event": "response",
                    "name": "list_devices",
                    **_safe_json_response(list_response, secrets),
                }
            )
            list_payload = _parse_json(list_response) if list_response.is_success else None

            identifiers: dict[str, str] | None = None
            if pn or sn or devcode:
                identifiers = {
                    "pn": pn or "",
                    "sn": sn or "",
                    "devcode": devcode or "",
                    "devaddr": str(devaddr),
                }
            elif list_response.is_success:
                identifiers = _find_identifiers(_extract_envelope_data(list_payload))

            if identifiers is None:
                _print_json(
                    {
                        "event": "notice",
                        "message": (
                            "No device identifiers were supplied or discovered in the device "
                            "list; skipped telemetry requests."
                        ),
                    }
                )
                return 0

            for action, name in (
                (LAST_DATA_ACTION, "last_data"),
                (ENERGY_FLOW_ACTION, "energy_flow"),
            ):
                extra = {
                    "devcode": identifiers.get("devcode", ""),
                    "pn": identifiers.get("pn", ""),
                    "devaddr": identifiers.get("devaddr", "1"),
                    "sn": identifiers.get("sn", ""),
                    "i18n": "en_US",
                }
                salt = generate_salt()
                params = _signed_params(
                    salt=salt,
                    secret=secret,
                    token=token,
                    action=action,
                    extra=extra,
                )
                secrets.append(params["sign"])
                _print_request(name, url, params, secrets)
                try:
                    response = client.get(url, params=params, headers=_REQUEST_HEADERS)
                except httpx.HTTPError as exc:
                    _print_error(name, exc, secrets)
                    continue
                _print_json(
                    {
                        "event": "response",
                        "name": name,
                        **_safe_json_response(response, secrets),
                    }
                )
    except httpx.HTTPError as exc:
        _print_error("authenticate", exc, secrets)
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Read-only SmartESS / DessMonitor reconnaissance probe. "
            "Never run this against production accounts without authorization."
        )
    )
    parser.add_argument(
        "--username",
        default=None,
        help="SmartESS username/email (or SMARTESS_USERNAME environment variable).",
    )
    parser.add_argument(
        "--password",
        default=None,
        help="SmartESS password (or SMARTESS_PASSWORD environment variable).",
    )
    parser.add_argument(
        "--company-key",
        default=None,
        help=(
            "SmartESS company key (or SMARTESS_COMPANY_KEY environment variable; "
            f"defaults to the public client key {DEFAULT_COMPANY_KEY})."
        ),
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("SMARTESS_BASE_URL", DEFAULT_BASE_URL),
        help=(
            f"Vendor API base URL (default: {DEFAULT_BASE_URL}); the /public/ path is "
            "appended automatically when missing."
        ),
    )
    parser.add_argument(
        "--auth-url",
        default=os.environ.get("SMARTESS_AUTH_URL") or None,
        help=(
            "Modern web-portal JSON login URL (or SMARTESS_AUTH_URL). When set, "
            "authentication uses a signed JSON POST here instead of the legacy "
            "GET /public/?action=authSource flow."
        ),
    )
    parser.add_argument(
        "--pn",
        default=None,
        help="Device product number (or SMARTESS_PN environment variable).",
    )
    parser.add_argument(
        "--sn",
        default=None,
        help="Device serial number (or SMARTESS_SN environment variable).",
    )
    parser.add_argument(
        "--devcode",
        default=None,
        help="Device devcode (or SMARTESS_DEVCODE environment variable).",
    )
    parser.add_argument(
        "--devaddr",
        type=int,
        default=None,
        help="Device address integer (or SMARTESS_DEVADDR environment variable; default 1).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"HTTP timeout in seconds (default: {DEFAULT_TIMEOUT_SECONDS}).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the redacted request plan without making network calls.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return run_probe(args)


if __name__ == "__main__":
    raise SystemExit(main())
