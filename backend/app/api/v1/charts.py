"""Server-rendered chart endpoints for API v1."""

from __future__ import annotations

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.v1.deps import DbSession, get_device_or_404
from app.core.locale import normalize_locale
from app.domain.daily import resolve_timezone, today_in
from app.services.chart_render import render_daily_png
from app.services.daily_delivery import load_daily_report

router = APIRouter(tags=["charts"])


@router.get(
    "/devices/{device_id}/charts/daily.png",
    summary="Render the daily chart as a PNG",
    responses={
        status.HTTP_200_OK: {
            "content": {"image/png": {}},
            "description": "Dark-theme daily consumption and grid-voltage chart.",
        },
        status.HTTP_404_NOT_FOUND: {"description": "Device not found."},
    },
)
async def get_daily_chart_png(
    device_id: UUID,
    db: DbSession,
    day: Annotated[
        date | None,
        Query(alias="date", description="Local calendar day (YYYY-MM-DD). Defaults to today."),
    ] = None,
    tz: Annotated[str, Query(description="IANA timezone for the day window.")] = "Europe/Kyiv",
    locale: Annotated[str | None, Query(description="Chart language: en or uk.")] = None,
) -> Response:
    """Render the daily report as a PNG image."""
    await get_device_or_404(db, device_id)
    resolved_tz = resolve_timezone(tz)
    target_day = day if day is not None else today_in(resolved_tz)
    report = await load_daily_report(db, device_id, target_day, tz)
    png = render_daily_png(report, normalize_locale(locale))
    return Response(
        content=png,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )
