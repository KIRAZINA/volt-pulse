"""SmartESS / DessMonitor (Eybond ``api.valueclouds.com``) inverter provider.

The DessMonitor public API is a signed query-parameter protocol:

* ``salt`` is the current Unix time in milliseconds as a string.
* Login (``action=authSource``) signs ``salt + sha1(password) + action`` and
  returns ``dat.token``, ``dat.secret``, and ``dat.uid`` (legacy envelope) or
  the equivalent fields inside ``data`` (modern envelope).
* Authenticated requests sign ``salt + secret + token + action`` and send
  ``sign``, ``salt``, ``token``, and ``action`` as query parameters.
* Both response envelopes are accepted: legacy ``{err, msg/desc, dat}`` and
  modern ``{success, code, errorMessage/message, data}``.

Passwords, secrets, tokens, signatures, and salts are never logged or stored in
``TelemetrySnapshot.raw_payload``.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import math
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

import httpx

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.domain.telemetry import AuthSession, DeviceInfo, InverterMode, TelemetrySnapshot
from app.providers.base import (
    BaseInverterProvider,
    ProviderAuthenticationError,
    ProviderError,
    UnsupportedDeviceError,
)

logger = get_logger(__name__)

# httpx logs complete request URLs at INFO; SmartESS carries its session token
# and signature in the query string, so keep those loggers quiet even if the
# application has not called ``configure_logging``.
for _http_logger_name in ("httpx", "httpcore"):
    logging.getLogger(_http_logger_name).setLevel(logging.WARNING)

AUTH_ACTION = "authSource"
DEVICE_LIST_ACTION = "webQueryDeviceEs"
LAST_DATA_ACTION = "querySPDeviceLastData"
ENERGY_FLOW_ACTION = "queryDeviceEnergyFlow"
ENERGY_FLOW_PATH = "/ppe/api/auth/web/queryDeviceEnergyFlow"

# Modern web-portal login endpoint (JSON POST) captured from DessMonitor.
WEB_AUTH_PATH = "/ppr/web/dis/account/pub/authSource"

_USER_AGENT = "volt-pulse/0.1 (SmartESS provider)"
_GRID_VOLTAGE_THRESHOLD = 50.0
_HEAVY_DISCHARGE_THRESHOLD_AMPS = 1.0
_DEFAULT_SESSION_TTL_SECONDS = 1800.0
_SESSION_REFRESH_MARGIN_SECONDS = 60.0
_AUTH_ERROR_CODES = frozenset({401, 403, 1001, 1002, 1003, 1004, 1005, 1006, 1007})
_MODERN_SUCCESS_CODES = frozenset({0, 200})
_AUTH_MESSAGE_HINTS = (
    "auth",
    "token",
    "expire",
    "expired",
    "login",
    "log in",
    "session",
    "unauthorized",
    "forbidden",
    "invalid user",
    "登录",
    "失效",
    "过期",
)
# Some hosts wrap an unknown/disabled action in "ERR_FORBIDDEN(...)" while the
# session itself is still valid; do not treat those as authentication failures.
_NON_AUTH_ACTION_HINTS = (
    "not found action",
    "unknown action",
    "unsupported action",
    "format error",
)

_NUMBER_PATTERN = re.compile(r"[-+]?\d+(?:\.\d+)?")
_KILOWATT_PATTERN = re.compile(r"(?<![a-z])k(?:ilo)?w(?:att)?s?(?![a-z])")
_UNIT_SUFFIX_PATTERN = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_NON_ALNUM_PATTERN = re.compile(r"[^a-z0-9]+")
_ID_PAIR_SPLIT = re.compile(r"[|&]")
_POWER_CANONICALS = frozenset({"load_watts", "pv_watts"})

_LABEL_KEYS = (
    "title",
    "name",
    "par",
    "label",
    "fieldName",
    "fieldTitle",
    "key",
    "field",
    "item",
    "id",
)
_VALUE_KEYS = ("value", "val", "data", "reading", "content")

_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "grid_voltage": (
        "grid voltage",
        "grid volt",
        "grid_voltage",
        "gridvoltage",
        "ac input voltage",
        "utility voltage",
        "input voltage",
        "line voltage",
    ),
    "grid_frequency": (
        "grid frequency",
        "grid freq",
        "grid_frequency",
        "gridfrequency",
        "ac input frequency",
        "input frequency",
    ),
    "load_watts": (
        "ac output active power",
        "ac outputactive power",
        "ac output activepower",
        "ac outputactivepower",
        "acoutputactivepower",
        "output active power",
        "outputactive power",
        "output activepower",
        "outputactivepower",
        "load active power",
        "loadactive power",
        "ac output power",
        "ac outputpower",
        "output power",
        "outputpower",
        "load power",
        "loadpower",
        "load watts",
        "loadwatts",
        "active power",
        "activepower",
    ),
    "load_percent": (
        "load percent",
        "load percentage",
        "load rate",
        "output load percent",
        "load_percent",
        "loadratio",
    ),
    "pv_voltage": (
        "pv voltage",
        "pv1 voltage",
        "pv input voltage",
        "pv_voltage",
        "pvvoltage",
        "solar voltage",
    ),
    "pv_watts": (
        "pv power",
        "pv1 power",
        "pv input power",
        "pv total power",
        "pv charging power",
        "pv output power",
        "pv_power",
        "pvpower",
        "solar power",
    ),
    "battery_voltage": (
        "battery voltage",
        "battery volt",
        "batt voltage",
        "battery_voltage",
        "batteryvoltage",
    ),
    "charge_current": (
        "battery charging current",
        "battery charge current",
        "charging current",
        "charge current",
        "batt charging current",
        "chargecurrent",
    ),
    "discharge_current": (
        "battery discharge current",
        "battery discharging current",
        "discharge current",
        "discharging current",
        "batt discharge current",
        "dischargecurrent",
    ),
    "raw_soc": (
        "battery capacity",
        "battery soc",
        "battery percentage",
        "battery level",
        "state of charge",
        "battery_capacity",
        "batterysoc",
        "soc",
    ),
    "temperature": (
        "inverter temperature",
        "battery temperature",
        "device temperature",
        "internal temperature",
        "temperature",
        "temp",
    ),
    "mode_flag": (
        "working mode",
        "work mode",
        "inverter mode",
        "machine mode",
        "running mode",
        "output mode",
        "device mode",
        "mode",
    ),
}

_SENSITIVE_KEY_PARTS = (
    "password",
    "passwd",
    "pwd",
    "secret",
    "token",
    "sign",
    "salt",
    "authorization",
    "cookie",
    "session",
    "credential",
    "username",
    "company-key",
    "company_key",
    "companykey",
    "uid",
)


def generate_salt(now_seconds: float | None = None) -> str:
    """Return the current Unix time in milliseconds as the protocol salt string."""
    seconds = time.time() if now_seconds is None else now_seconds
    return str(int(seconds * 1000))


def sha1_hex(value: str) -> str:
    """Return the lowercase hexadecimal SHA-1 digest of ``value``."""
    return hashlib.sha1(value.encode("utf-8")).hexdigest()


def build_auth_signature(salt: str, password: str, action: str = AUTH_ACTION) -> str:
    """Compute ``sha1(salt + sha1(password) + action)`` for the login request.

    Verified live against the modern web-portal JSON auth endpoint as well as
    the legacy ``GET /public/`` endpoint.
    """
    return sha1_hex(f"{salt}{sha1_hex(password)}{action}")


def build_request_signature(salt: str, secret: str, token: str, action: str) -> str:
    """Compute ``sha1(salt + secret + token + action)`` for signed requests."""
    return sha1_hex(f"{salt}{secret}{token}{action}")


def build_microservice_signature(path: str, secret: str) -> str:
    """Compute the HMAC-SHA256 header signature used by modern web microservices."""
    return hmac.new(secret.encode("utf-8"), path.encode("utf-8"), hashlib.sha256).hexdigest()


def normalize_label(label: str) -> str:
    """Normalize a vendor field title/key for case- and punctuation-insensitive lookup."""
    without_units = _UNIT_SUFFIX_PATTERN.sub(" ", label.lower())
    return " ".join(_NON_ALNUM_PATTERN.sub(" ", without_units).split())


def parse_number(value: object) -> float | None:
    """Parse a numeric value or a numeric string such as ``"52.8 V"``."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        if not text or text.lower() in {"--", "-", "n/a", "null", "none", "nan"}:
            return None
        match = _NUMBER_PATTERN.search(text)
        if match is None:
            return None
        try:
            number = float(match.group(0))
        except ValueError:
            return None
        return number if math.isfinite(number) else None
    return None


def parse_power_watts(value: object) -> float | None:
    """Parse a power reading and normalize ``kW`` strings to watts."""
    number = parse_number(value)
    if number is None:
        return None
    if isinstance(value, str) and _KILOWATT_PATTERN.search(value.lower()):
        number *= 1000.0
    return number if math.isfinite(number) else None


def parse_mode_flag(raw: object) -> InverterMode | None:
    """Translate a vendor mode string into a canonical inverter mode, if recognizable."""
    text = _clean_text(raw)
    if text is None:
        return None
    compact = normalize_label(text).replace(" ", "")
    if not compact:
        return None
    if any(token in compact for token in ("fault", "error", "alarm")):
        return InverterMode.FAULT
    if "bypass" in compact:
        return InverterMode.BYPASS
    if any(token in compact for token in ("battery", "batt", "offgrid", "discharge")):
        return InverterMode.BATTERY
    if any(token in compact for token in ("grid", "utility", "line", "mains", "ongrid", "normal")):
        return InverterMode.GRID
    return None


def infer_inverter_mode(
    grid_voltage: float | None,
    discharge_current: float,
    mode_flag: str | None = None,
) -> InverterMode:
    """Infer the canonical inverter mode from grid voltage, discharge current, and flags.

    An explicit, recognizable mode flag wins. Otherwise high grid voltage with
    no heavy battery discharge indicates ``GRID``; lost/absent grid or active
    discharge indicates ``BATTERY``; an absent grid reading with no discharge is
    ambiguous and yields ``UNKNOWN``.
    """
    explicit = parse_mode_flag(mode_flag)
    if explicit is not None:
        return explicit
    grid_is_high = grid_voltage is not None and grid_voltage > _GRID_VOLTAGE_THRESHOLD
    heavy_discharge = discharge_current > _HEAVY_DISCHARGE_THRESHOLD_AMPS
    if grid_is_high:
        return InverterMode.BATTERY if heavy_discharge else InverterMode.GRID
    if grid_voltage is not None:
        return InverterMode.BATTERY
    if discharge_current > 0.0:
        return InverterMode.BATTERY
    return InverterMode.UNKNOWN


def compose_external_device_id(
    *,
    pn: str | None,
    sn: str | None,
    devcode: str | None,
    devaddr: str | int | None,
) -> str:
    """Compose a stable, parseable ``external_device_id`` from DessMonitor identifiers."""
    parts: list[str] = []
    if pn:
        parts.append(f"pn={pn}")
    if sn:
        parts.append(f"sn={sn}")
    if devcode:
        parts.append(f"dc={devcode}")
    if devaddr is not None and str(devaddr).strip():
        parts.append(f"addr={str(devaddr).strip()}")
    return "|".join(parts) or "smartess-device"


def parse_external_device_id(external_device_id: str) -> dict[str, str]:
    """Parse ``pn=...|sn=...|dc=...|addr=...`` (or ``&``-separated) identifiers."""
    text = external_device_id.strip()
    if "=" not in text:
        return {}
    parsed: dict[str, str] = {}
    for chunk in _ID_PAIR_SPLIT.split(text):
        if "=" not in chunk:
            continue
        key, value = chunk.split("=", 1)
        normalized_key = key.strip().lower()
        cleaned_value = value.strip()
        if normalized_key == "devcode":
            normalized_key = "dc"
        elif normalized_key == "devaddr":
            normalized_key = "addr"
        if normalized_key in {"pn", "sn", "dc", "addr"} and cleaned_value:
            parsed[normalized_key] = cleaned_value
    return parsed


def sanitize_payload(value: object, *, key: str | None = None) -> object:
    """Recursively redact credential-like keys before persisting vendor payloads."""
    if key is not None:
        lowered = key.lower()
        if any(part in lowered for part in _SENSITIVE_KEY_PARTS):
            return "<redacted>"
    if isinstance(value, Mapping):
        return {
            str(item_key): sanitize_payload(item_value, key=str(item_key))
            for item_key, item_value in value.items()
        }
    if isinstance(value, list | tuple):
        return [sanitize_payload(item) for item in value]
    return value


def _redact_text(text: str, sensitive: Sequence[str]) -> str:
    redacted = text
    for value in sensitive:
        if value:
            redacted = redacted.replace(value, "<redacted>")
    return redacted


def _clean_text(value: object) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        text = value.strip()
        return text or None
    if isinstance(value, int | float):
        return str(value)
    return None


def _coerce_int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _looks_like_auth_error(message: str) -> bool:
    lowered = message.lower()
    if any(hint in lowered for hint in _NON_AUTH_ACTION_HINTS):
        return False
    return any(hint in lowered for hint in _AUTH_MESSAGE_HINTS)


def _is_missing_marker(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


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


def _extract_envelope_data(payload: Mapping[str, object]) -> object | None:
    """Return legacy ``dat`` when present and non-null, otherwise modern ``data``."""
    dat = payload.get("dat")
    if dat is not None:
        return dat
    return payload.get("data")


def _first_mapping_value(mapping: Mapping[object, object], keys: Sequence[str]) -> object | None:
    lowered = {str(key).lower(): value for key, value in mapping.items()}
    for key in keys:
        if key.lower() in lowered:
            return lowered[key.lower()]
    return None


def _record_value(out: dict[str, object], label: str, value: object) -> None:
    if value is None or isinstance(value, Mapping | list | tuple):
        return
    normalized = normalize_label(label)
    if normalized:
        out.setdefault(normalized, value)


def _record_value_with_unit(
    out: dict[str, object], label: str, value: object, unit: object
) -> None:
    if (
        isinstance(unit, str)
        and unit.strip()
        and isinstance(value, str | int | float)
        and not isinstance(value, bool)
    ):
        unit_text = unit.strip()
        if isinstance(value, str):
            value_text = value.strip()
            if value_text and unit_text.lower() not in value_text.lower():
                value = f"{value_text} {unit_text}"
        else:
            value = f"{value} {unit_text}"
    _record_value(out, label, value)


def _collect_fields(node: object, out: dict[str, object]) -> None:
    """Flatten arbitrary vendor payload structures into normalized label -> value."""
    if isinstance(node, Mapping):
        label = _clean_text(_first_mapping_value(node, _LABEL_KEYS))
        if label is not None:
            unit = _first_mapping_value(node, ("unit", "units"))
            for value_key in _VALUE_KEYS:
                candidate = _first_mapping_value(node, (value_key,))
                if candidate is not None and not isinstance(candidate, Mapping | list | tuple):
                    _record_value_with_unit(out, label, candidate, unit)
                    break
        for raw_key, raw_value in node.items():
            if not isinstance(raw_key, str):
                continue
            if isinstance(raw_value, Mapping | list | tuple):
                _collect_fields(raw_value, out)
            else:
                _record_value(out, raw_key, raw_value)
    elif isinstance(node, list | tuple):
        for item in node:
            _collect_fields(item, out)


def _lookup_field(sources: Sequence[Mapping[str, object]], canonical: str) -> object | None:
    aliases = _FIELD_ALIASES[canonical]
    for source in sources:
        for alias in aliases:
            normalized = normalize_label(alias)
            if normalized in source:
                return source[normalized]
        compact_source = {key.replace(" ", ""): value for key, value in source.items()}
        for alias in aliases:
            compact = normalize_label(alias).replace(" ", "")
            if compact in compact_source:
                return compact_source[compact]
    return None


def _number_from_sources(
    sources: Sequence[Mapping[str, object]],
    canonical: str,
    *,
    minimum: float | None = 0.0,
    clamp_max: float | None = None,
) -> float | None:
    raw_value = _lookup_field(sources, canonical)
    number = (
        parse_power_watts(raw_value) if canonical in _POWER_CANONICALS else parse_number(raw_value)
    )
    if number is None:
        return None
    if minimum is not None and number < minimum:
        return None
    if clamp_max is not None and number > clamp_max:
        return clamp_max
    return number


def _extract_device_list(node: object) -> list[object] | None:
    if isinstance(node, list):
        return node
    if isinstance(node, Mapping):
        lowered = {str(key).lower(): value for key, value in node.items()}
        for key in (
            "list",
            "devices",
            "rows",
            "items",
            "records",
            "data",
            "devicelist",
            "device_list",
            "content",
            "result",
        ):
            if key in lowered:
                found = _extract_device_list(lowered[key])
                if found is not None:
                    return found
        identifier_keys = {"pn", "sn", "devcode", "devaddr", "devcodeid"}
        if identifier_keys & lowered.keys():
            return [node]
        candidate_values = [value for value in node.values() if isinstance(value, Mapping)]
        if candidate_values and all(
            identifier_keys & {str(key).lower() for key in value} for value in candidate_values
        ):
            return list(candidate_values)
    return None


def _find_value(node: object, keys: Sequence[str]) -> object | None:
    """Recursively find the first non-empty value for any of ``keys``."""
    if isinstance(node, Mapping):
        lowered = {str(key).lower(): value for key, value in node.items()}
        for key in keys:
            candidate = lowered.get(key.lower())
            if _clean_text(candidate) is not None:
                return candidate
        for value in node.values():
            if isinstance(value, Mapping | list | tuple):
                found = _find_value(value, keys)
                if found is not None:
                    return found
    elif isinstance(node, list | tuple):
        for item in node:
            found = _find_value(item, keys)
            if found is not None:
                return found
    return None


@dataclass(frozen=True, slots=True)
class _DeviceRef:
    pn: str
    sn: str
    devcode: str
    devaddr: str


class SmartEssProvider(BaseInverterProvider):
    """DessMonitor / Eybond SmartESS cloud provider.

    A single provider instance caches its last authenticated session per
    credential set and reuses it until shortly before expiry. The session is
    invalidated when the API reports an authentication/expiry error, so the
    next ``authenticate`` call performs a fresh login.
    """

    name: ClassVar[str] = "smartess"

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        resolved = settings or get_settings()
        if timeout_seconds is not None and timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive.")
        self._base_url = resolved.smartess_base_url
        self._api_base_url = resolved.smartess_api_base_url.rstrip("/")
        configured_auth_url = _clean_text(resolved.smartess_auth_url)
        if configured_auth_url is None and WEB_AUTH_PATH in resolved.smartess_base_url:
            configured_auth_url = resolved.smartess_base_url
        self._auth_url = configured_auth_url
        self._default_company_key = resolved.smartess_company_key
        self._fallback_devaddr = resolved.smartess_devaddr
        self._fallback_devcode = resolved.smartess_devcode
        self._fallback_pn = resolved.smartess_pn
        self._fallback_sn = resolved.smartess_sn
        self._timeout_seconds = float(
            timeout_seconds if timeout_seconds is not None else resolved.smartess_timeout_seconds
        )
        self._transport = transport
        self._clock: Callable[[], float] = clock or time.time
        self._cached_session: AuthSession | None = None
        self._cache_key: tuple[str, str, str, str, str] | None = None

    # ------------------------------------------------------------------ public

    @property
    def endpoint_url(self) -> str:
        """Return the normalized API endpoint URL (trailing slash enforced)."""
        return f"{self._base_url.rstrip('/')}/"

    async def authenticate(self, credentials: dict[str, Any]) -> AuthSession:
        """Log in with ``usr``/``company-key`` and cache the returned session."""
        username = _clean_text(credentials.get("username"))
        password = _clean_text(credentials.get("password"))
        company_key = _clean_text(credentials.get("company_key")) or self._default_company_key
        if username is None or password is None:
            raise ProviderAuthenticationError(
                "SmartESS credentials are not configured. Set SMARTESS_USERNAME and "
                "SMARTESS_PASSWORD in the backend environment."
            )

        cache_key = (
            self._auth_url or "",
            self.endpoint_url,
            username,
            company_key,
            sha1_hex(password),
        )
        cached = self._cached_session
        if cached is not None and self._cache_key == cache_key and not self._is_near_expiry(cached):
            return cached

        salt = generate_salt(self._clock())
        signature = build_auth_signature(salt, password, AUTH_ACTION)
        if self._auth_url is not None:
            payload = await self._post_json(
                self._auth_url,
                {
                    "company-key": company_key,
                    "salt": salt,
                    "sign": signature,
                    "source": 1,
                    "usr": username,
                },
                action=AUTH_ACTION,
                sensitive=(password, signature, username, company_key),
                auth_context=True,
            )
        else:
            params = {
                "action": AUTH_ACTION,
                "usr": username,
                "company-key": company_key,
                "sign": signature,
                "salt": salt,
            }
            payload = await self._get_json(
                AUTH_ACTION,
                params,
                sensitive=(password, signature, username, company_key),
                auth_context=True,
            )
        dat = _extract_envelope_data(payload)
        if not isinstance(dat, Mapping):
            raise ProviderAuthenticationError(
                "SmartESS authentication response did not include session data."
            )
        token = _clean_text(dat.get("token"))
        secret = _clean_text(dat.get("secret"))
        if token is None or secret is None:
            raise ProviderAuthenticationError(
                "SmartESS authentication response was missing token or secret."
            )
        uid_value = dat.get("uid")
        session = AuthSession(
            provider=self.name,
            token=token,
            expires_at=self._now() + timedelta(seconds=self._session_ttl_seconds(dat)),
            metadata={
                "uid": "" if uid_value is None else str(uid_value),
                "secret": secret,
                "username": username,
            },
        )
        self._cached_session = session
        self._cache_key = cache_key
        logger.info(
            "SmartESS session established",
            extra={
                "event": "provider.smartess.authenticated",
                "expires_at": session.expires_at.isoformat() if session.expires_at else None,
            },
        )
        return session

    async def list_devices(self, session: AuthSession) -> list[DeviceInfo]:
        """List devices visible to the session, falling back to configured identifiers."""
        payload = await self._signed_get(
            session,
            DEVICE_LIST_ACTION,
            {"page": "1", "pagesize": "100", "i18n": "en_US"},
        )
        raw_devices = _extract_device_list(_extract_envelope_data(payload))
        devices: list[DeviceInfo] = []
        if raw_devices is not None:
            for item in raw_devices:
                info = self._device_info_from_item(item)
                if info is not None:
                    devices.append(info)
        if devices:
            return devices
        fallback = self._fallback_device_info()
        if fallback is not None:
            return [fallback]
        if raw_devices is not None and raw_devices == []:
            return []
        if raw_devices:
            raise ProviderError(
                "SmartESS device list response contained entries without recognizable identifiers."
            )
        raise ProviderError("SmartESS device list response did not contain a device list.")

    async def fetch_latest(self, session: AuthSession, device: DeviceInfo) -> TelemetrySnapshot:
        """Fetch ``querySPDeviceLastData`` (plus optional energy flow) and normalize it."""
        if device.provider.strip().lower() != self.name:
            raise UnsupportedDeviceError(
                f"Device {device.device_id!r} belongs to provider {device.provider!r}, "
                f"not {self.name!r}."
            )
        ref = self._resolve_device_ref(device)
        identity = {
            "devcode": ref.devcode,
            "pn": ref.pn,
            "devaddr": ref.devaddr,
            "sn": ref.sn,
            "i18n": "en_US",
        }
        last_payload = await self._signed_get(session, LAST_DATA_ACTION, identity)
        last_dat = _extract_envelope_data(last_payload)
        last_fields: dict[str, object] = {}
        _collect_fields(last_dat if last_dat is not None else last_payload, last_fields)
        sources: list[Mapping[str, object]] = [last_fields]

        energy_dat: object | None = None
        energy_skipped = False
        if self._needs_energy_flow(last_fields):
            try:
                energy_payload = await self._fetch_energy_flow(session, identity)
            except ProviderAuthenticationError:
                raise
            except ProviderError as exc:
                energy_skipped = True
                logger.warning(
                    "SmartESS energy flow request failed; using last-data fields only",
                    extra={
                        "event": "provider.smartess.energy_flow_failed",
                        "error": str(exc),
                    },
                )
            else:
                energy_dat = _extract_envelope_data(energy_payload)
                flow_fields: dict[str, object] = {}
                _collect_fields(
                    energy_dat if energy_dat is not None else energy_payload,
                    flow_fields,
                )
                sources.append(flow_fields)

        battery_voltage = _number_from_sources(sources, "battery_voltage")
        if battery_voltage is None:
            raise ProviderError(
                "SmartESS telemetry payload did not include a usable battery voltage."
            )
        charge_current = _number_from_sources(sources, "charge_current") or 0.0
        discharge_current = _number_from_sources(sources, "discharge_current") or 0.0
        battery_current = round(charge_current - discharge_current, 4)
        grid_voltage = _number_from_sources(sources, "grid_voltage")
        mode_flag = _clean_text(_lookup_field(sources, "mode_flag"))
        mode = infer_inverter_mode(grid_voltage, discharge_current, mode_flag)

        raw_payload: dict[str, object] = {
            "source": self.name,
            "device": {
                "pn": ref.pn,
                "sn": ref.sn,
                "devcode": ref.devcode,
                "devaddr": ref.devaddr,
            },
            "last_data": sanitize_payload(last_dat if last_dat is not None else {}),
            "energy_flow": sanitize_payload(energy_dat) if energy_dat is not None else None,
            "energy_flow_skipped": energy_skipped,
            "computed": {
                "charge_current": charge_current,
                "discharge_current": discharge_current,
                "battery_current": battery_current,
                "current_convention": "positive=charging,negative=discharging",
            },
        }
        if mode_flag is not None:
            raw_payload["mode_flag"] = mode_flag

        return TelemetrySnapshot(
            device_id=device.device_id,
            provider=self.name,
            timestamp=self._now(),
            is_online=True,
            grid_voltage=grid_voltage,
            grid_frequency=_number_from_sources(sources, "grid_frequency"),
            load_watts=_number_from_sources(sources, "load_watts"),
            load_percent=_number_from_sources(sources, "load_percent", clamp_max=100.0),
            pv_voltage=_number_from_sources(sources, "pv_voltage"),
            pv_watts=_number_from_sources(sources, "pv_watts"),
            battery_voltage=battery_voltage,
            battery_current=battery_current,
            battery_power=round(battery_voltage * battery_current, 2),
            raw_soc=_number_from_sources(sources, "raw_soc", clamp_max=100.0),
            temperature=_number_from_sources(sources, "temperature", minimum=None),
            mode=mode,
            raw_payload=raw_payload,
        )

    # ---------------------------------------------------------------- internals

    def _now(self) -> datetime:
        return datetime.fromtimestamp(self._clock(), tz=UTC)

    async def _signed_get(
        self,
        session: AuthSession,
        action: str,
        extra: Mapping[str, str],
    ) -> dict[str, Any]:
        params, sensitive = self._signed_params(session, action, extra)
        return await self._get_json(action, params, sensitive=sensitive)

    async def _fetch_energy_flow(
        self,
        session: AuthSession,
        identity: Mapping[str, str],
    ) -> dict[str, Any]:
        """Fetch energy-flow readings through the modern web microservice when available.

        Modern DessMonitor web-portal sessions authenticate against
        ``api.valueclouds.com`` and call ``/ppe/api/auth/web/...`` endpoints with
        ``token`` and HMAC-SHA256 ``sign`` headers. The legacy ``/public/``
        endpoint does not recognize ``queryDeviceEnergyFlow`` on those hosts, so
        use the microservice for modern sessions and keep the signed query-string
        action for legacy/regional hosts.
        """
        if self._auth_url is None:
            return await self._signed_get(session, ENERGY_FLOW_ACTION, identity)
        self._ensure_session(session)
        secret = _clean_text(session.metadata.get("secret")) or ""
        token = session.token
        sign = build_microservice_signature(ENERGY_FLOW_PATH, secret)
        params = {
            key: identity[key]
            for key in ("devcode", "pn", "devaddr", "sn")
            if _clean_text(identity.get(key)) is not None
        }
        sensitive = [secret, token, sign]
        for key in ("devcode", "pn", "sn"):
            identifier = params.get(key)
            if identifier and len(identifier) >= 4:
                sensitive.append(identifier)
        return await self._request_json(
            "GET",
            f"{self._api_base_url}{ENERGY_FLOW_PATH}",
            action=ENERGY_FLOW_ACTION,
            params=params,
            headers={
                "token": token,
                "sign": sign,
                "project": "DESS",
                "i18n": "en_US",
            },
            sensitive=tuple(sensitive),
        )

    def _signed_params(
        self,
        session: AuthSession,
        action: str,
        extra: Mapping[str, str],
    ) -> tuple[dict[str, str], tuple[str, ...]]:
        self._ensure_session(session)
        secret = _clean_text(session.metadata.get("secret")) or ""
        salt = generate_salt(self._clock())
        signature = build_request_signature(salt, secret, session.token, action)
        params: dict[str, str] = {
            "action": action,
            "sign": signature,
            "salt": salt,
            "token": session.token,
        }
        params.update(extra)
        sensitive_values = [secret, session.token, signature]
        for key in ("pn", "sn", "devcode"):
            identifier = extra.get(key)
            if identifier and len(identifier) >= 4:
                sensitive_values.append(identifier)
        return params, tuple(sensitive_values)

    def _ensure_session(self, session: AuthSession) -> None:
        if session.provider != self.name:
            raise ProviderAuthenticationError(
                f"Session was issued by provider {session.provider!r}, not {self.name!r}."
            )
        if session.expires_at is not None and session.expires_at <= self._now():
            raise ProviderAuthenticationError("The SmartESS session has expired.")
        if _clean_text(session.metadata.get("secret")) is None:
            raise ProviderAuthenticationError(
                "SmartESS session is missing its signing secret; please re-authenticate."
            )

    def _invalidate_session(self) -> None:
        self._cached_session = None
        self._cache_key = None

    def _is_near_expiry(self, session: AuthSession) -> bool:
        if session.expires_at is None:
            return True
        remaining = session.expires_at - self._now()
        return remaining <= timedelta(seconds=_SESSION_REFRESH_MARGIN_SECONDS)

    def _session_ttl_seconds(self, dat: Mapping[object, object]) -> float:
        raw_ttl = _first_mapping_value(dat, ("expires_in", "expiresIn", "expire_in", "expireIn"))
        ttl = parse_number(raw_ttl)
        if ttl is not None and ttl > 0:
            return ttl
        return _DEFAULT_SESSION_TTL_SECONDS

    async def _get_json(
        self,
        action: str,
        params: Mapping[str, str],
        *,
        sensitive: Sequence[str] = (),
        auth_context: bool = False,
    ) -> dict[str, Any]:
        return await self._request_json(
            "GET",
            self.endpoint_url,
            action=action,
            params=params,
            sensitive=sensitive,
            auth_context=auth_context,
        )

    async def _post_json(
        self,
        url: str,
        body: Mapping[str, object],
        *,
        action: str,
        sensitive: Sequence[str] = (),
        auth_context: bool = False,
    ) -> dict[str, Any]:
        return await self._request_json(
            "POST",
            url,
            action=action,
            json_body=body,
            headers={
                "Content-Type": "application/json",
                "i18n": "en_US",
                "project": "DESS",
            },
            sensitive=sensitive,
            auth_context=auth_context,
        )

    async def _request_json(
        self,
        method: str,
        url: str,
        *,
        action: str,
        params: Mapping[str, str] | None = None,
        json_body: Mapping[str, object] | None = None,
        headers: Mapping[str, str] | None = None,
        sensitive: Sequence[str] = (),
        auth_context: bool = False,
    ) -> dict[str, Any]:
        request_headers = {"Accept": "application/json", "User-Agent": _USER_AGENT}
        if headers:
            request_headers.update(headers)
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self._timeout_seconds),
                follow_redirects=True,
                transport=self._transport,
            ) as client:
                if method == "POST":
                    response = await client.post(
                        url,
                        json=dict(json_body) if json_body is not None else None,
                        headers=request_headers,
                    )
                else:
                    response = await client.get(
                        url,
                        params=dict(params) if params is not None else None,
                        headers=request_headers,
                    )
        except httpx.TimeoutException:
            raise ProviderError(
                f"SmartESS {action!r} request timed out after {self._timeout_seconds:g}s."
            ) from None
        except httpx.HTTPError as exc:
            detail = _redact_text(str(exc), sensitive) or type(exc).__name__
            raise ProviderError(
                f"SmartESS {action!r} request failed ({type(exc).__name__}): {detail}"
            ) from None

        if response.status_code in {401, 403}:
            if not auth_context:
                self._invalidate_session()
            raise ProviderAuthenticationError(
                f"SmartESS {action!r} request was rejected with HTTP {response.status_code}."
            )
        if response.status_code >= 400:
            raise ProviderError(
                f"SmartESS {action!r} request failed with HTTP {response.status_code}."
            )
        try:
            payload = response.json()
        except ValueError:
            raise ProviderError(f"SmartESS {action!r} returned a non-JSON response.") from None
        if not isinstance(payload, dict):
            raise ProviderError(f"SmartESS {action!r} returned an unexpected response shape.")
        self._check_envelope(
            payload,
            action=action,
            sensitive=sensitive,
            auth_context=auth_context,
        )
        return payload

    def _check_envelope(
        self,
        payload: Mapping[str, object],
        *,
        action: str,
        sensitive: Sequence[str],
        auth_context: bool,
    ) -> None:
        legacy_raw = payload.get("err")
        if legacy_raw is None:
            legacy_raw = payload.get("error")

        numeric_code: int | None
        reference: str
        raw_message: str
        if not _is_missing_marker(legacy_raw):
            numeric_code = _coerce_int(legacy_raw)
            if numeric_code == 0:
                return
            reference = f"err={legacy_raw}"
            raw_message = (
                _clean_text(payload.get("msg"))
                or _clean_text(payload.get("message"))
                or _clean_text(payload.get("desc"))
                or ""
            )
        else:
            success_raw = payload.get("success")
            code_raw = payload.get("code")
            has_success = not _is_missing_marker(success_raw)
            has_code = not _is_missing_marker(code_raw)
            if not has_success and not has_code:
                return
            success = _coerce_bool(success_raw) if has_success else None
            numeric_code = _coerce_int(code_raw) if has_code else None
            success_ok = not has_success or success is True
            code_ok = not has_code or numeric_code in _MODERN_SUCCESS_CODES
            if success_ok and code_ok:
                return
            parts: list[str] = []
            if has_code:
                parts.append(f"code={code_raw}")
            if has_success:
                parts.append(f"success={success_raw}")
            reference = ", ".join(parts)
            raw_message = (
                _clean_text(payload.get("errorMessage"))
                or _clean_text(payload.get("message"))
                or _clean_text(payload.get("msg"))
                or _clean_text(payload.get("desc"))
                or ""
            )

        redacted_message = _redact_text(raw_message, sensitive)
        detail = f": {redacted_message}" if redacted_message else ""
        if auth_context:
            raise ProviderAuthenticationError(
                f"SmartESS authentication failed ({reference}){detail}."
            )
        if numeric_code in _AUTH_ERROR_CODES or _looks_like_auth_error(raw_message):
            self._invalidate_session()
            raise ProviderAuthenticationError(
                f"SmartESS {action!r} rejected the session ({reference}){detail}."
            )
        raise ProviderError(f"SmartESS {action!r} returned an error ({reference}){detail}.")

    def _needs_energy_flow(self, fields: Mapping[str, object]) -> bool:
        for canonical in ("grid_voltage", "load_watts", "pv_watts"):
            if _number_from_sources((fields,), canonical) is None:
                return True
        return False

    # ----------------------------------------------------------- device mapping

    def _resolve_device_ref(self, device: DeviceInfo) -> _DeviceRef:
        parsed = parse_external_device_id(device.device_id)
        raw_id = device.device_id.strip()
        serial_hint = device.serial_number.strip()
        if serial_hint.lower() == "unknown":
            serial_hint = ""
        sn = parsed.get("sn") or self._fallback_sn or serial_hint or (raw_id if not parsed else "")
        ref = _DeviceRef(
            pn=parsed.get("pn") or self._fallback_pn or "",
            sn=sn or "",
            devcode=parsed.get("dc") or self._fallback_devcode or "",
            devaddr=parsed.get("addr") or str(self._fallback_devaddr),
        )
        if not (ref.pn or ref.sn or ref.devcode):
            raise ProviderError(
                "SmartESS device identifiers are missing. Use a device ID in the form "
                "pn=...|sn=...|dc=...|addr=... or configure SMARTESS_PN, SMARTESS_SN, "
                "or SMARTESS_DEVCODE."
            )
        return ref

    def _fallback_device_info(self) -> DeviceInfo | None:
        pn = self._fallback_pn
        sn = self._fallback_sn
        devcode = self._fallback_devcode
        if not (pn or sn or devcode):
            return None
        device_id = compose_external_device_id(
            pn=pn,
            sn=sn,
            devcode=devcode,
            devaddr=self._fallback_devaddr,
        )
        label = sn or pn or devcode or device_id
        return DeviceInfo(
            device_id=device_id,
            name=f"SmartESS {label}",
            provider=self.name,
            model="SmartESS",
            serial_number=sn or pn or devcode or device_id,
        )

    def _device_info_from_item(self, item: object) -> DeviceInfo | None:
        if not isinstance(item, Mapping):
            return None
        pn = _clean_text(_find_value(item, ("pn",)))
        sn = _clean_text(_find_value(item, ("sn", "serialnumber", "serial_number", "serial")))
        devcode = _clean_text(_find_value(item, ("devcode", "dev_code", "devcodeid", "devicecode")))
        devaddr = _clean_text(_find_value(item, ("devaddr", "dev_addr", "address", "addr")))
        if not (pn or sn or devcode):
            return None
        name = _clean_text(
            _find_value(
                item,
                ("devicename", "device_name", "name", "alias", "stationname", "title"),
            )
        )
        model = _clean_text(
            _find_value(
                item,
                ("model", "devicemodel", "device_model", "productmodel", "product", "devtype"),
            )
        )
        device_id = compose_external_device_id(pn=pn, sn=sn, devcode=devcode, devaddr=devaddr)
        label = sn or pn or devcode or device_id
        return DeviceInfo(
            device_id=device_id,
            name=name or f"SmartESS {label}",
            provider=self.name,
            model=model or "SmartESS",
            serial_number=sn or pn or devcode or device_id,
        )
