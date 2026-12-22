"""FastAPI application factory and process lifespan for volt-pulse."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.api.v1 import router as api_v1_router
from app.core.auth import ApiTokenMiddleware
from app.core.config import Settings, get_settings
from app.core.db import async_session_factory, dispose_engine
from app.core.logging import configure_logging, get_logger
from app.db.models import Device
from app.providers.registry import build_default_registry
from app.services.daily_delivery import deliver_daily_chart
from app.services.notifications import build_telegram_notifier
from app.services.poller import BackgroundPoller
from app.services.telegram_bot import TelegramBotCommandPoller
from app.services.telemetry import TelemetryService

logger = get_logger(__name__)


class LivenessResponse(BaseModel):
    """Process-level liveness response for ``GET /health``."""

    model_config = ConfigDict(frozen=True)

    status: Literal["ok"] = "ok"
    service: str
    version: str


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage startup and graceful shutdown of shared resources."""
    settings: Settings = app.state.settings
    poller: BackgroundPoller | None = None
    logger.info(
        "volt-pulse API starting",
        extra={
            "event": "app.startup",
            "app_env": settings.app_env,
            "version": settings.app_version,
            "polling_enabled": settings.polling_enabled,
        },
    )
    if settings.polling_enabled:
        poller = BackgroundPoller(
            session_factory=async_session_factory,
            registry=app.state.registry,
            interval_seconds=float(settings.poll_interval_seconds),
            service=app.state.telemetry_service,
            smartess_credentials=settings.smartess_credentials(),
        )
        poller.start()
    app.state.poller = poller

    bot_poller: TelegramBotCommandPoller | None = None
    notifier = getattr(app.state, "notifier", None)
    if (
        settings.telegram_bot_commands_enabled
        and notifier is not None
        and settings.telegram_chat_id is not None
    ):
        bot_poller = TelegramBotCommandPoller(
            notifier=notifier,
            chat_id=settings.telegram_chat_id,
            settings=settings,
            send_daily_chart=app.state.send_daily_chart,
            interval_seconds=float(settings.telegram_bot_poll_interval_seconds),
        )
        bot_poller.start()
    app.state.bot_poller = bot_poller
    try:
        yield
    finally:
        if bot_poller is not None:
            await bot_poller.stop()
        app.state.bot_poller = None
        if poller is not None:
            await poller.stop()
        app.state.poller = None
        await dispose_engine()
        logger.info("volt-pulse API stopped", extra={"event": "app.shutdown"})


def _make_daily_chart_sender(app: FastAPI) -> Callable[[str], Awaitable[bool]]:
    """Build the callback the Telegram bot uses to send today's chart.

    Opens its own database session and targets the first active device, so the
    bot can answer commands without a request context.
    """

    async def send_daily_chart(locale: str | None = None) -> bool:
        notifier = getattr(app.state, "notifier", None)
        if notifier is None:
            return False
        async with async_session_factory() as session:
            result = await session.execute(
                select(Device).where(Device.is_active.is_(True)).order_by(Device.created_at.asc())
            )
            device = result.scalars().first()
            if device is None:
                return False
            _, _, sent = await deliver_daily_chart(
                session,
                device.id,
                notifier,
                tz_name="Europe/Kyiv",
                locale=locale,
            )
            return sent

    return send_daily_chart


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build a configured FastAPI application.

    The database engine in ``app.core.db`` is created from ``get_settings()`` at
    import time. Pass ``settings`` to override API metadata and logging in tests
    or embedding scenarios.
    """
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)
    is_production = resolved_settings.app_env == "production"

    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        description="Universal inverter monitoring platform API.",
        lifespan=lifespan,
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
    )
    application.state.settings = resolved_settings
    application.state.registry = build_default_registry(resolved_settings)
    application.state.notifier = build_telegram_notifier(resolved_settings)
    application.state.telemetry_service = TelemetryService.from_settings(resolved_settings)
    application.state.poller = None
    application.state.bot_poller = None
    application.state.send_daily_chart = _make_daily_chart_sender(application)

    # Add auth before CORS so CORS stays outermost and 401 responses still get
    # CORS headers (and OPTIONS preflights are answered without a token).
    application.add_middleware(ApiTokenMiddleware, api_token=resolved_settings.api_token)

    if resolved_settings.cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_settings.cors_origins,
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["Accept", "Authorization", "Content-Type", "X-API-Key"],
        )

    @application.get(
        "/health",
        response_model=LivenessResponse,
        tags=["health"],
        summary="Liveness probe",
    )
    async def liveness() -> LivenessResponse:
        """Report that the API process is running; this probe does not touch the database."""
        return LivenessResponse(
            service=resolved_settings.app_name,
            version=resolved_settings.app_version,
        )

    @application.head("/health", include_in_schema=False)
    async def liveness_head() -> Response:
        """HEAD variant of the liveness probe with an empty body."""
        return Response(status_code=200)

    application.include_router(api_v1_router, prefix="/api/v1")
    return application


app = create_app()
