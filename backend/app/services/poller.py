"""Lightweight background polling loop for active devices."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.core.logging import get_logger
from app.db.models import Device
from app.providers.registry import ProviderRegistry
from app.services.telemetry import TelemetryService

logger = get_logger(__name__)


class BackgroundPoller:
    """Periodically poll every active device using its registered provider.

    The poller runs as a single ``asyncio.Task`` and is only started when
    ``POLLING_ENABLED=True``. Each device is polled in its own database session
    so one provider or database failure cannot poison the rest of the cycle.
    """

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        registry: ProviderRegistry,
        interval_seconds: float = 30.0,
        service: TelemetryService | None = None,
        smartess_credentials: Mapping[str, Any] | None = None,
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive.")
        self._session_factory = session_factory
        self._registry = registry
        self._interval_seconds = float(interval_seconds)
        self._service = service or TelemetryService()
        self._smartess_credentials: dict[str, Any] | None = (
            dict(smartess_credentials) if smartess_credentials is not None else None
        )
        self._task: asyncio.Task[None] | None = None

    @property
    def is_running(self) -> bool:
        """Return whether the background task is currently active."""
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        """Start the polling task if it is not already running."""
        if self.is_running:
            return
        self._task = asyncio.create_task(
            self._run(),
            name="volt-pulse-background-poller",
        )
        logger.info(
            "Background poller started",
            extra={
                "event": "poller.started",
                "interval_seconds": self._interval_seconds,
            },
        )

    async def stop(self) -> None:
        """Cancel and await the polling task, handling cancellation gracefully."""
        task = self._task
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        finally:
            self._task = None
        logger.info("Background poller stopped", extra={"event": "poller.stopped"})

    async def poll_once(self) -> None:
        """Poll all currently active devices exactly once."""
        device_ids = await self._load_active_device_ids()
        for device_id in device_ids:
            await self._poll_one(device_id)

    async def _load_active_device_ids(self) -> list[UUID]:
        statement = (
            select(Device.id)
            .where(Device.is_active.is_(True))
            .order_by(Device.created_at.asc(), Device.id.asc())
        )
        async with self._session_factory() as session:
            result = await session.execute(statement)
            return list(result.scalars().all())

    async def _poll_one(self, device_id: UUID) -> None:
        async with self._session_factory() as session:
            try:
                statement = (
                    select(Device)
                    .options(selectinload(Device.battery_profile))
                    .where(Device.id == device_id)
                    .limit(1)
                )
                result = await session.execute(statement)
                device = result.scalars().first()
                if device is None or not device.is_active:
                    return
                credentials: dict[str, Any] | None = None
                if (
                    device.provider.strip().lower() == "smartess"
                    and self._smartess_credentials is not None
                ):
                    credentials = dict(self._smartess_credentials)
                poll_result = await self._service.poll_device(
                    session,
                    device,
                    self._registry,
                    provider_credentials=credentials,
                )
                if poll_result.error is not None:
                    logger.warning(
                        "Device poll failed",
                        extra={
                            "event": "poller.device_failed",
                            "device_id": str(device_id),
                            "provider": device.provider,
                            "error": poll_result.error,
                        },
                    )
                    watchdog_events = await self._service.check_telemetry_watchdog(
                        session,
                        device,
                    )
                    if watchdog_events:
                        await session.commit()
                        logger.info(
                            "Telemetry watchdog emitted stale alert",
                            extra={
                                "event": "poller.telemetry_stale",
                                "device_id": str(device_id),
                                "events": len(watchdog_events),
                            },
                        )
                    return
                watchdog_events = await self._service.check_telemetry_watchdog(
                    session,
                    device,
                )
                await session.commit()
                logger.info(
                    "Device polled",
                    extra={
                        "event": "poller.device_polled",
                        "device_id": str(device_id),
                        "provider": device.provider,
                        "sample_id": (
                            poll_result.sample.id if poll_result.sample is not None else None
                        ),
                        "events": len(poll_result.events) + len(watchdog_events),
                    },
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                try:
                    await session.rollback()
                except Exception:
                    logger.exception(
                        "Failed to roll back poller session",
                        extra={
                            "event": "poller.rollback_failed",
                            "device_id": str(device_id),
                        },
                    )
                logger.warning(
                    "Unexpected poller error for device",
                    extra={
                        "event": "poller.device_error",
                        "device_id": str(device_id),
                        "error": f"{type(exc).__name__}: {exc}",
                    },
                )

    async def _run(self) -> None:
        try:
            while True:
                try:
                    await self.poll_once()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning(
                        "Background poll cycle failed",
                        extra={
                            "event": "poller.cycle_failed",
                            "error": f"{type(exc).__name__}: {exc}",
                        },
                    )
                await asyncio.sleep(self._interval_seconds)
        except asyncio.CancelledError:
            logger.info(
                "Background poller cancelled",
                extra={"event": "poller.cancelled"},
            )
            raise
