"""Locale normalization helpers for user-facing alerts."""

from __future__ import annotations

SUPPORTED_LOCALES: frozenset[str] = frozenset({"en", "uk"})
DEFAULT_LOCALE = "en"


def normalize_locale(value: str | None) -> str:
    """Normalize a locale tag to a supported language code, defaulting to ``en``."""
    if not value or not isinstance(value, str):
        return DEFAULT_LOCALE
    primary = value.strip().replace("_", "-").split("-")[0].lower()
    return primary if primary in SUPPORTED_LOCALES else DEFAULT_LOCALE


def locale_from_accept_language(header: str | None) -> str:
    """Pick the best supported locale from an ``Accept-Language`` header."""
    if not header:
        return DEFAULT_LOCALE
    candidates: list[tuple[float, int, str]] = []
    for index, raw_part in enumerate(header.split(",")):
        parts = [part.strip() for part in raw_part.split(";")]
        tag = parts[0]
        if not tag:
            continue
        quality = 1.0
        for param in parts[1:]:
            if param.lower().startswith("q="):
                try:
                    quality = float(param[2:].strip())
                except ValueError:
                    quality = 0.0
        if quality <= 0.0:
            continue
        primary = tag.strip().replace("_", "-").split("-")[0].lower()
        if primary in SUPPORTED_LOCALES:
            candidates.append((-quality, index, primary))
    if not candidates:
        return DEFAULT_LOCALE
    candidates.sort()
    return candidates[0][2]
