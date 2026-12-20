"""Shared daily-chart delivery used by the API endpoint and the bot poller."""

from __future__ import annotations

from datetime import date
from typing import Literal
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
    resolve_timezone,
    today_in,
)
from app.services.chart_render import render_daily_png
from app.services.notifications import EventNotifier, format_daily_caption

logger = get_logger(__name__)

DeliveryMode = Literal["photo", "text_fallback"]


async def load_daily_report(
    session: AsyncSession,
    device_id: UUID,
    day: date,
    tz_name: str | None,
) -> DailyReport:
    """Load one local day of samples and aggregate them into a daily report."""
    tz = resolve_timezone(tz_name)
    window_start, window_end = local_day_bounds(day, tz)
    statement = (
        select(TelemetrySample)
        .where(
            TelemetrySample.device_id == device_id,
            TelemetrySample.timestamp >= window_start,
            TelemetrySample.timestamp < window_end,
        )
        .order_by(TelemetrySample.timestamp.asc(), TelemetrySample.id.asc())
    )
    result = await session.execute(statement)
    rows = result.scalars().all()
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
) -> tuple[DailyReport, DeliveryMode, bool]:
    """Render and send the daily chart, falling back to text on failure.

    Returns ``(report, mode, sent)``. Rendering failures never raise; they
    degrade to a text-only summary so the numbers still arrive.
    """
    resolved_tz = resolve_timezone(tz_name)
    target_day = day if day is not None else today_in(resolved_tz)
    report = await load_daily_report(session, device_id, target_day, tz_name)
    caption = format_daily_caption(report, locale)

    sent = False
    try:
        png = render_daily_png(report, locale)
        sent = await notifier.send_photo(png, caption)
    except Exception as exc:
        logger.warning(
            "Daily chart rendering failed; falling back to text",
            extra={
                "event": "notifications.daily_chart_render_failed",
                "error_type": type(exc).__name__,
            },
        )
        sent = False

    if sent:
        return report, "photo", True

    try:
        sent = await notifier.send_text(caption)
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
