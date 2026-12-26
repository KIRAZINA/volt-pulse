"""Display-timezone helpers for user-facing Telegram timestamps.

Database timestamps remain UTC; formatting converts to the configured IANA
timezone only when composing messages, with the active abbreviation (for
example ``EET`` in winter and ``EEST`` in summer) derived from ``zoneinfo``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.core.locale import normalize_locale

DEFAULT_DISPLAY_TIMEZONE = "Europe/Kyiv"

_UK_MONTHS_SHORT: tuple[str, ...] = (
    "січ.",
    "лют.",
    "бер.",  # noqa: RUF001
    "квіт.",
    "трав.",
    "черв.",
    "лип.",
    "серп.",
    "вер.",
    "жовт.",
    "лист.",
    "груд.",
)


def parse_display_timezone(value: str | None) -> ZoneInfo:
    """Validate and resolve a non-empty IANA timezone name."""
    if not value or not value.strip():
        raise ValueError("DISPLAY_TIMEZONE must be a non-empty IANA timezone name.")
    cleaned = value.strip()
    try:
        return ZoneInfo(cleaned)
    except Exception as exc:
        raise ValueError(f"Unknown display timezone: {cleaned!r}.") from exc


def resolve_display_timezone(value: str | ZoneInfo | None) -> ZoneInfo:
    """Resolve a display timezone, falling back to UTC for invalid input."""
    if isinstance(value, ZoneInfo):
        return value
    try:
        return parse_display_timezone(value if value is not None else DEFAULT_DISPLAY_TIMEZONE)
    except ValueError:
        return ZoneInfo("UTC")


def format_display_datetime(
    value: datetime,
    locale: str | None = None,
    timezone: str | ZoneInfo | None = None,
) -> str:
    """Format an instant in the display timezone with a short zone label.

    Examples (``Europe/Kyiv``): ``2026-12-25 09:47 EET`` in English and
    ``25 груд., 09:47 EET`` in Ukrainian; summer dates show ``EEST``.
    """
    tz = resolve_display_timezone(timezone)
    normalized = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    local = normalized.astimezone(tz)
    zone_label = local.tzname() or local.strftime("%Z") or local.strftime("%z") or "UTC"
    if normalize_locale(locale) == "uk":
        month = _UK_MONTHS_SHORT[local.month - 1]
        return f"{local.day} {month}, {local:%H:%M} {zone_label}"
    return f"{local:%Y-%m-%d %H:%M} {zone_label}"
