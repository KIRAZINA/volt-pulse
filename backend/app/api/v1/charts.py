"""Server-rendered chart endpoints for API v1."""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response, status

from app.api.v1.deps import DbSession, get_device_or_404
from app.core.locale import resolve_locale
from app.domain.daily import parse_timezone, today_in
from app.services.chart_render import render_daily_png_cached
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
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Invalid timezone."},
    },
)
async def get_daily_chart_png(
    device_id: UUID,
    db: DbSession,
    request: Request,
    day: Annotated[
        date | None,
        Query(alias="date", description="Local calendar day (YYYY-MM-DD). Defaults to today."),
    ] = None,
    tz: Annotated[str, Query(description="IANA timezone for the day window.")] = "Europe/Kyiv",
    locale: Annotated[str | None, Query(description="Chart language: en or uk.")] = None,
) -> Response:
    """Render the daily report as a PNG image."""
    await get_device_or_404(db, device_id)
    try:
        resolved_tz = parse_timezone(tz)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None
    settings_locale = getattr(request.app.state.settings, "alert_locale", None)
    resolved_locale = resolve_locale(
        locale,
        request.headers.get("accept-language"),
        settings_locale,
    )
    target_day = day if day is not None else today_in(resolved_tz)
    report = await load_daily_report(db, device_id, target_day, tz)
    png = await asyncio.to_thread(render_daily_png_cached, report, resolved_locale)
    return Response(
        content=png,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )
