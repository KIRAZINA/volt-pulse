"""Tests for display-timezone conversion and Telegram timestamp formatting."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app.core.time_display import (
    DEFAULT_DISPLAY_TIMEZONE,
    format_display_datetime,
    parse_display_timezone,
    resolve_display_timezone,
)

WINTER_UTC = datetime(2026, 12, 25, 7, 47, tzinfo=UTC)
SUMMER_UTC = datetime(2026, 7, 15, 6, 47, tzinfo=UTC)


def test_display_timezone_default_is_kiev() -> None:
    assert DEFAULT_DISPLAY_TIMEZONE == "Europe/Kyiv"
    assert str(parse_display_timezone("Europe/Kyiv")) == "Europe/Kyiv"
    assert str(parse_display_timezone("  Europe/Kyiv  ")) == "Europe/Kyiv"


def test_winter_utc_converts_to_eet_in_english_and_ukrainian() -> None:
    assert format_display_datetime(WINTER_UTC, "en", "Europe/Kyiv") == "2026-12-25 09:47 EET"
    assert format_display_datetime(WINTER_UTC, "uk", "Europe/Kyiv") == "25 груд., 09:47 EET"
    assert format_display_datetime(WINTER_UTC, "uk", "UTC") == "25 груд., 07:47 UTC"


def test_summer_utc_converts_to_eest_and_handles_dst_automatically() -> None:
    assert format_display_datetime(SUMMER_UTC, "en", "Europe/Kyiv") == "2026-07-15 09:47 EEST"
    assert format_display_datetime(SUMMER_UTC, "uk", "Europe/Kyiv") == "15 лип., 09:47 EEST"


def test_naive_datetime_is_treated_as_utc() -> None:
    naive = datetime.fromisoformat("2026-12-25T07:47")
    assert format_display_datetime(naive, "en", "Europe/Kyiv") == "2026-12-25 09:47 EET"


def test_resolve_display_timezone_falls_back_to_utc_for_invalid_values() -> None:
    assert resolve_display_timezone("Mars/Phobos") == ZoneInfo("UTC")
    assert resolve_display_timezone("") == ZoneInfo("UTC")
    assert resolve_display_timezone(None) == ZoneInfo(DEFAULT_DISPLAY_TIMEZONE)
    assert format_display_datetime(WINTER_UTC, "en", "Not/AZone") == "2026-12-25 07:47 UTC"


@pytest.mark.parametrize("value", [None, "", "  ", "Mars/Phobos"])
def test_parse_display_timezone_rejects_blank_and_unknown_names(value: str | None) -> None:
    with pytest.raises(ValueError, match="timezone"):
        parse_display_timezone(value)
