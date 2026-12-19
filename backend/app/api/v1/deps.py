"""Shared FastAPI dependencies and lookup helpers for API v1."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.db import get_db
from app.db.models import BatteryProfile, Device, TelemetrySample
from app.providers.registry import ProviderRegistry
from app.services.telemetry import TelemetryService

DbSession = Annotated[AsyncSession, Depends(get_db)]


def get_registry(request: Request) -> ProviderRegistry:
    """Return the provider registry configured on the application."""
    return request.app.state.registry


def get_telemetry_service(request: Request) -> TelemetryService:
    """Return the configured telemetry ingestion service."""
    return request.app.state.telemetry_service


RegistryDep = Annotated[ProviderRegistry, Depends(get_registry)]
TelemetryServiceDep = Annotated[TelemetryService, Depends(get_telemetry_service)]


async def get_device_or_404(session: AsyncSession, device_id: UUID) -> Device:
    """Load a device by primary key or raise HTTP 404."""
    device = await session.get(Device, device_id)
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Device not found.",
        )
    return device


async def get_device_with_profile_or_404(session: AsyncSession, device_id: UUID) -> Device:
    """Load a device with its battery profile eagerly loaded, or raise HTTP 404."""
    statement = (
        select(Device)
        .options(selectinload(Device.battery_profile))
        .where(Device.id == device_id)
        .limit(1)
    )
    result = await session.execute(statement)
    device = result.scalars().first()
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Device not found.",
        )
    return device


async def load_battery_profile(
    session: AsyncSession,
    device_id: UUID,
) -> BatteryProfile | None:
    """Return the saved battery profile for a device, if present."""
    statement = select(BatteryProfile).where(BatteryProfile.device_id == device_id).limit(1)
    result = await session.execute(statement)
    return result.scalars().first()


async def load_latest_sample(
    session: AsyncSession,
    device_id: UUID,
) -> TelemetrySample | None:
    """Return the newest telemetry sample for a device, if any."""
    statement = (
        select(TelemetrySample)
        .where(TelemetrySample.device_id == device_id)
        .order_by(TelemetrySample.timestamp.desc(), TelemetrySample.id.desc())
        .limit(1)
    )
    result = await session.execute(statement)
    return result.scalars().first()
