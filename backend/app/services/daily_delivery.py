"""Shared daily-chart delivery used by the API endpoint and the bot poller."""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import TelemetrySample
from app.domain.daily import (
    DailyAggregator,
    DailyReport,
    DailySample,
    local_day_bounds,
    parse_timezone,
    today_in,
)
from app.services.chart_render import render_daily_png_cached as render_daily_png
from app.services.notifications import EventNotifier, format_daily_caption

logger = get_logger(__name__)

DeliveryMode = Literal["photo", "text_fallback"]


def _accepts_reply_markup(callback: Callable[..., Awaitable[bool]]) -> bool:
    try:
        parameters = inspect.signature(callback).parameters
    except (TypeError, ValueError):
        return False
    parameter = parameters.get("reply_markup")
    if parameter is not None:
        return parameter.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        )
    return any(item.kind == inspect.Parameter.VAR_KEYWORD for item in parameters.values())


async def _send_photo(
    notifier: EventNotifier,
    png: bytes,
    caption: str,
    reply_markup: dict[str, Any] | None,
) -> bool:
    if reply_markup is not None and _accepts_reply_markup(notifier.send_photo):
        return await notifier.send_photo(png, caption, reply_markup=reply_markup)
    return await notifier.send_photo(png, caption)


async def _send_text(
    notifier: EventNotifier,
    text: str,
    reply_markup: dict[str, Any] | None = None,
) -> bool:
    if reply_markup is not None and _accepts_reply_markup(notifier.send_text):
        return await notifier.send_text(text, reply_markup=reply_markup)
    return await notifier.send_text(text)


async def load_daily_report(
    session: AsyncSession,
    device_id: UUID,
    day: date,
    tz_name: str | None,
) -> DailyReport:
    """Load one local day of samples and aggregate them into a daily report."""
    tz = parse_timezone(tz_name)
    window_start, window_end = local_day_bounds(day, tz)
    statement = (
        select(
            TelemetrySample.timestamp,
            TelemetrySample.battery_voltage,
            TelemetrySample.battery_current,
            TelemetrySample.mode,
            TelemetrySample.grid_voltage,
            TelemetrySample.load_watts,
            TelemetrySample.load_percent,
        )
        .where(
            TelemetrySample.device_id == device_id,
            TelemetrySample.timestamp >= window_start,
            TelemetrySample.timestamp < window_end,
        )
        .order_by(TelemetrySample.timestamp.asc(), TelemetrySample.id.asc())
    )
    result = await session.execute(statement)
    rows = result.all()
    samples = [
        DailySample(
            timestamp=row.timestamp,
            battery_voltage=float(row.battery_voltage),
            battery_current=float(row.battery_current),
            mode=str(row.mode),
            grid_voltage=row.grid_voltage,
            load_watts=row.load_watts,
            load_percent=row.load_percent,
        )
        for row in rows
    ]
    return DailyAggregator.build(str(device_id), day, tz, samples)


async def deliver_daily_chart(
    session: AsyncSession,
    device_id: UUID,
    notifier: EventNotifier,
    *,
    day: date | None = None,
    tz_name: str | None = "Europe/Kyiv",
    locale: str | None = None,
    reply_markup: dict[str, Any] | None = None,
) -> tuple[DailyReport, DeliveryMode, bool]:
    """Render and send the daily chart, falling back to text on failure.

    Returns ``(report, mode, sent)``. Rendering failures never raise; they
    degrade to a text-only summary so the numbers still arrive.
    """
    resolved_tz = parse_timezone(tz_name)
    target_day = day if day is not None else today_in(resolved_tz)
    report = await load_daily_report(session, device_id, target_day, tz_name)
    caption = format_daily_caption(report, locale)

    png: bytes | None = None
    try:
        png = await asyncio.to_thread(render_daily_png, report, locale)
    except Exception as exc:
        logger.warning(
            "Daily chart rendering failed; falling back to text",
            extra={
                "event": "notifications.daily_chart_render_failed",
                "error_type": type(exc).__name__,
            },
        )

    sent = False
    if png is not None:
        try:
            sent = await _send_photo(notifier, png, caption, reply_markup)
        except Exception as exc:
            logger.warning(
                "Daily chart photo upload failed; falling back to text",
                extra={
                    "event": "notifications.daily_chart_photo_failed",
                    "error_type": type(exc).__name__,
                },
            )
            sent = False

    if sent:
        return report, "photo", True

    try:
        sent = await _send_text(notifier, caption, reply_markup)
    except Exception as exc:
        logger.warning(
            "Daily chart text fallback failed",
            extra={
                "event": "notifications.daily_chart_text_failed",
                "error_type": type(exc).__name__,
            },
        )
        return report, "text_fallback", False
    return report, "text_fallback", sent


async def deliver_daily_summary(
    session: AsyncSession,
    device_id: UUID,
    notifier: EventNotifier,
    *,
    day: date | None = None,
    tz_name: str | None = "Europe/Kyiv",
    locale: str | None = None,
) -> tuple[DailyReport, bool]:
    """Send a text-only daily summary for one local day."""
    resolved_tz = parse_timezone(tz_name)
    target_day = day if day is not None else today_in(resolved_tz)
    report = await load_daily_report(session, device_id, target_day, tz_name)
    caption = format_daily_caption(report, locale)
    try:
        sent = await _send_text(notifier, caption)
    except Exception as exc:
        logger.warning(
            "Daily summary text delivery failed",
            extra={
                "event": "notifications.daily_summary_text_failed",
                "error_type": type(exc).__name__,
            },
        )
        return report, False
    return report, sent
