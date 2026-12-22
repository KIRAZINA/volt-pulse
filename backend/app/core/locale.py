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
    # Kept as a standalone helper because callers may only have a header.
    # ``resolve_locale`` below layers explicit query/default precedence on top.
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


def resolve_locale(
    explicit: str | None = None,
    accept_language: str | None = None,
    fallback: str | None = None,
) -> str | None:
    """Resolve locale precedence shared by chart and notification endpoints.

    An explicit ``locale`` value wins, then ``Accept-Language``, then the
    configured fallback. When no fallback is supplied (the test-notification
    endpoint lets the notifier choose its own default), ``None`` is returned.
    """
    if explicit is not None and explicit.strip():
        return normalize_locale(explicit)
    if accept_language is not None and accept_language.strip():
        return locale_from_accept_language(accept_language)
    if fallback is None:
        return None
    return normalize_locale(fallback)
