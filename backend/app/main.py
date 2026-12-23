"""FastAPI application factory and process lifespan for volt-pulse."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import date
from typing import Any, Literal

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1 import router as api_v1_router
from app.core.auth import ApiTokenMiddleware
from app.core.config import Settings, get_settings
from app.core.db import async_session_factory, dispose_engine
from app.core.logging import configure_logging, get_logger
from app.db.models import Device, TelemetrySample
from app.providers.registry import build_default_registry
from app.services.alerts import AlertState, MuteState
from app.services.daily_delivery import deliver_daily_chart, deliver_daily_summary
from app.services.notifications import build_telegram_notifier
from app.services.poller import BackgroundPoller
from app.services.telegram_bot import StatusSnapshot, TelegramBotCommandPoller
from app.services.telemetry import (
    TelemetryService,
    estimate_charge_for_sample,
    estimate_runtime_for_sample,
)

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
            send_daily_summary=getattr(app.state, "send_daily_summary", None),
            get_status=getattr(app.state, "get_status", None),
            mute_state=getattr(app.state, "mute_state", None),
            interval_seconds=float(settings.telegram_bot_poll_interval_seconds),
        )
        bot_poller.start()
    app.state.bot_poller = bot_poller
    try:
        yield
    finally:
        if bot_poller is not None:
            await bot_poller.stop()
            await bot_poller.aclose()
        app.state.bot_poller = None
        if poller is not None:
            await poller.stop()
        app.state.poller = None
        aclose_notifier = getattr(notifier, "aclose", None)
        if callable(aclose_notifier):
            await aclose_notifier()
        await dispose_engine()
        logger.info("volt-pulse API stopped", extra={"event": "app.shutdown"})


async def _load_first_active_device(session: AsyncSession) -> Device | None:
    """Return the oldest active device with its battery profile eager-loaded."""
    result = await session.execute(
        select(Device)
        .options(selectinload(Device.battery_profile))
        .where(Device.is_active.is_(True))
        .order_by(Device.created_at.asc(), Device.id.asc())
    )
    return result.scalars().first()


def _make_daily_chart_sender(app: FastAPI) -> Callable[..., Awaitable[bool]]:
    """Build the callback the Telegram bot uses to send a daily chart.

    Opens its own database session and targets the first active device, so the
    bot can answer commands without a request context.
    """

    async def send_daily_chart(
        locale: str | None = None,
        *,
        day: date | None = None,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        notifier = getattr(app.state, "notifier", None)
        if notifier is None:
            return False
        async with async_session_factory() as session:
            device = await _load_first_active_device(session)
            if device is None:
                return False
            _, _, sent = await deliver_daily_chart(
                session,
                device.id,
                notifier,
                day=day,
                tz_name="Europe/Kyiv",
                locale=locale,
                reply_markup=reply_markup,
            )
            return sent

    return send_daily_chart


def _make_daily_summary_sender(app: FastAPI) -> Callable[..., Awaitable[bool]]:
    """Build the callback used by ``/yesterday`` to send a text summary."""

    async def send_daily_summary(
        locale: str | None = None,
        *,
        day: date | None = None,
    ) -> bool:
        notifier = getattr(app.state, "notifier", None)
        if notifier is None:
            return False
        async with async_session_factory() as session:
            device = await _load_first_active_device(session)
            if device is None:
                return False
            _, sent = await deliver_daily_summary(
                session,
                device.id,
                notifier,
                day=day,
                tz_name="Europe/Kyiv",
                locale=locale,
            )
            return sent

    return send_daily_summary


def _make_status_getter(app: FastAPI) -> Callable[[], Awaitable[StatusSnapshot | None]]:
    """Build the callback used by ``/status`` to read the latest device state."""

    async def get_status() -> StatusSnapshot | None:
        async with async_session_factory() as session:
            device = await _load_first_active_device(session)
            if device is None:
                return None
            sample_result = await session.execute(
                select(TelemetrySample)
                .where(TelemetrySample.device_id == device.id)
                .order_by(TelemetrySample.timestamp.desc(), TelemetrySample.id.desc())
                .limit(1)
            )
            sample = sample_result.scalars().first()
            if sample is None:
                return StatusSnapshot(device_name=device.name)

            mode = str(sample.mode).strip().lower()
            if mode == "battery":
                grid_state, modes = "offline", ("battery",)
            elif mode in {"grid", "bypass"}:
                grid_state, modes = "online", ("grid", "bypass")
            else:
                grid_state, modes = "unknown", ()

            grid_state_since = None
            if modes:
                # The first reading in the current run also covers devices that
                # were already online or offline when monitoring began.
                previous_result = await session.execute(
                    select(TelemetrySample.timestamp)
                    .where(
                        TelemetrySample.device_id == device.id,
                        *(TelemetrySample.mode != value for value in modes),
                    )
                    .order_by(TelemetrySample.timestamp.desc(), TelemetrySample.id.desc())
                    .limit(1)
                )
                previous_timestamp = previous_result.scalars().first()
                if previous_timestamp is None:
                    since_query = select(TelemetrySample.timestamp).where(
                        TelemetrySample.device_id == device.id
                    )
                elif previous_timestamp == sample.timestamp:
                    since_query = None
                    grid_state_since = sample.timestamp
                else:
                    since_query = select(TelemetrySample.timestamp).where(
                        TelemetrySample.device_id == device.id,
                        TelemetrySample.timestamp > previous_timestamp,
                    )
                if since_query is not None:
                    since_result = await session.execute(
                        since_query.order_by(TelemetrySample.timestamp.asc()).limit(1)
                    )
                    grid_state_since = since_result.scalars().first() or sample.timestamp

            runtime_hours = estimate_runtime_for_sample(sample, device.battery_profile)
            return StatusSnapshot(
                device_name=device.name,
                grid_state=grid_state,
                grid_state_since=grid_state_since,
                mode=mode,
                battery_voltage=float(sample.battery_voltage),
                battery_current=float(sample.battery_current),
                battery_power=(
                    float(sample.battery_power) if sample.battery_power is not None else None
                ),
                soc_percent=float(sample.calc_soc) if sample.calc_soc is not None else None,
                runtime_hours=runtime_hours,
                estimated_charge_minutes=estimate_charge_for_sample(sample, device.battery_profile),
                sample_timestamp=sample.timestamp,
            )

    return get_status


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
    mute_state = MuteState()
    alert_state = AlertState()
    notifier = build_telegram_notifier(resolved_settings, mute_state=mute_state)
    application.state.mute_state = mute_state
    application.state.alert_state = alert_state
    application.state.notifier = notifier
    application.state.telemetry_service = TelemetryService.from_settings(
        resolved_settings,
        notifier=notifier,
        alert_state=alert_state,
    )
    application.state.poller = None
    application.state.bot_poller = None
    application.state.send_daily_chart = _make_daily_chart_sender(application)
    application.state.send_daily_summary = _make_daily_summary_sender(application)
    application.state.get_status = _make_status_getter(application)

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

    # Added last so it is outermost: large JSON payloads (telemetry history,
    # diagnostics, daily reports) are compressed while CORS and auth headers
    # pass through untouched.
    application.add_middleware(GZipMiddleware, minimum_size=1024)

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
