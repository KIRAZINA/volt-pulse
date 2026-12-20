"""Notification endpoints for API v1."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict

from app.api.v1.deps import DbSession, get_device_or_404
from app.core.locale import locale_from_accept_language, normalize_locale
from app.services.daily_delivery import deliver_daily_chart
from app.services.notifications import EventNotifier

router = APIRouter(tags=["notifications"])


class NotificationTestResponse(BaseModel):
    """Result of a manual notification connectivity check."""

    model_config = ConfigDict(frozen=True)

    sent: bool
    channel: Literal["telegram"]


@router.post(
    "/notifications/test",
    response_model=NotificationTestResponse,
    summary="Send a test notification",
    responses={
        status.HTTP_400_BAD_REQUEST: {
            "description": "Telegram alerting is disabled or not fully configured.",
        },
        status.HTTP_502_BAD_GATEWAY: {
            "description": "The notification provider rejected or failed the request.",
        },
    },
)
async def send_test_notification(
    request: Request,
    locale: str | None = Query(default=None),
) -> NotificationTestResponse:
    """Send a test message through the configured notifier.

    An explicit ``locale`` query parameter takes precedence over the request's
    ``Accept-Language`` header. Unsupported locales fall back to English.
    """
    notifier: EventNotifier | None = getattr(request.app.state, "notifier", None)
    if notifier is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Telegram alerts are disabled or not configured. Set TELEGRAM_ALERTS_ENABLED=true, "
                "TELEGRAM_BOT_TOKEN, and TELEGRAM_CHAT_ID."
            ),
        )

    accept_language = request.headers.get("accept-language")
    if locale is not None and locale.strip():
        resolved_locale: str | None = normalize_locale(locale)
    elif accept_language and accept_language.strip():
        resolved_locale = locale_from_accept_language(accept_language)
    else:
        resolved_locale = None
    try:
        sent = await notifier.send_test_message(resolved_locale)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Telegram notification failed ({type(exc).__name__}).",
        ) from None

    if not sent:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                "Telegram rejected the test notification. Check the bot token, chat id, and logs."
            ),
        )
    return NotificationTestResponse(sent=True, channel="telegram")


class DailyChartNotificationResponse(BaseModel):
    """Result of sending the daily chart to Telegram."""

    model_config = ConfigDict(frozen=True)

    sent: bool
    channel: Literal["telegram"]
    day: str
    mode: Literal["photo", "text_fallback"]


@router.post(
    "/devices/{device_id}/notifications/daily-charts",
    response_model=DailyChartNotificationResponse,
    summary="Send the daily chart image to Telegram",
    responses={
        status.HTTP_400_BAD_REQUEST: {
            "description": "Telegram alerting is disabled or not fully configured.",
        },
        status.HTTP_404_NOT_FOUND: {"description": "Device not found."},
        status.HTTP_502_BAD_GATEWAY: {
            "description": "Telegram rejected the notification.",
        },
    },
)
async def send_daily_chart(
    device_id: UUID,
    db: DbSession,
    request: Request,
    day: Annotated[
        date | None,
        Query(alias="date", description="Local calendar day (YYYY-MM-DD). Defaults to today."),
    ] = None,
    tz: Annotated[str, Query(description="IANA timezone for the day window.")] = "Europe/Kyiv",
    locale: Annotated[str | None, Query(description="Caption language: en or uk.")] = None,
) -> DailyChartNotificationResponse:
    """Render today's chart and deliver it to Telegram as an inline photo.

    If PNG rendering fails the endpoint falls back to a text-only summary so the
    user still receives the numbers.
    """
    await get_device_or_404(db, device_id)
    notifier = getattr(request.app.state, "notifier", None)
    if notifier is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Telegram alerts are disabled or not configured. Set TELEGRAM_ALERTS_ENABLED=true, "
                "TELEGRAM_BOT_TOKEN, and TELEGRAM_CHAT_ID."
            ),
        )

    accept_language = request.headers.get("accept-language")
    if locale is not None and locale.strip():
        resolved_locale = normalize_locale(locale)
    elif accept_language and accept_language.strip():
        resolved_locale = locale_from_accept_language(accept_language)
    else:
        settings_locale = getattr(request.app.state.settings, "alert_locale", None)
        resolved_locale = normalize_locale(settings_locale)

    report, mode, sent = await deliver_daily_chart(
        db,
        device_id,
        notifier,
        day=day,
        tz_name=tz,
        locale=resolved_locale,
    )
    if not sent:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Telegram rejected the daily chart notification.",
        )
    return DailyChartNotificationResponse(
        sent=True,
        channel="telegram",
        day=report.day,
        mode=mode,
    )
