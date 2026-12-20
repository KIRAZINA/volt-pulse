"""Notification endpoints for API v1."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict

from app.core.locale import locale_from_accept_language, normalize_locale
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
