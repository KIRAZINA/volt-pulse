"""FastAPI application factory and process lifespan for volt-pulse."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict

from app.api.v1 import router as api_v1_router
from app.core.config import Settings, get_settings
from app.core.db import async_session_factory, dispose_engine
from app.core.logging import configure_logging, get_logger
from app.providers.registry import build_default_registry
from app.services.notifications import build_telegram_notifier
from app.services.poller import BackgroundPoller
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
    try:
        yield
    finally:
        if poller is not None:
            await poller.stop()
        app.state.poller = None
        await dispose_engine()
        logger.info("volt-pulse API stopped", extra={"event": "app.shutdown"})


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

    application.include_router(api_v1_router, prefix="/api/v1")
    return application


app = create_app()
