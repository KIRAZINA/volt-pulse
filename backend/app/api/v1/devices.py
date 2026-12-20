"""Device CRUD endpoints for API v1."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.v1.deps import DbSession, RegistryDep, get_device_or_404
from app.core.locale import normalize_locale
from app.db.models import BatteryProfile, Device
from app.schemas.devices import DeviceCreate, DeviceRead, DeviceUpdate

router = APIRouter(tags=["devices"])

_DUPLICATE_DEVICE_DETAIL = "A device with this provider and external_device_id already exists."


@router.get(
    "/devices",
    response_model=list[DeviceRead],
    summary="List registered devices",
)
async def list_devices(db: DbSession) -> list[DeviceRead]:
    """Return all registered devices ordered by creation time."""
    statement = select(Device).order_by(Device.created_at.asc(), Device.id.asc())
    result = await db.execute(statement)
    return [DeviceRead.model_validate(device) for device in result.scalars().all()]


@router.post(
    "/devices",
    response_model=DeviceRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a device",
    responses={
        status.HTTP_400_BAD_REQUEST: {"description": "Unknown provider."},
        status.HTTP_409_CONFLICT: {"description": "Duplicate provider/external device id."},
    },
)
async def create_device(
    payload: DeviceCreate,
    db: DbSession,
    registry: RegistryDep,
) -> DeviceRead:
    """Register a device and auto-create its default battery profile."""
    normalized_provider = payload.provider.strip().lower()
    if normalized_provider not in registry:
        available = ", ".join(registry.names()) or "<none>"
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(f"Unknown provider {normalized_provider!r}. Available providers: {available}."),
        )

    existing_statement = (
        select(Device)
        .where(
            Device.provider == normalized_provider,
            Device.external_device_id == payload.external_device_id,
        )
        .limit(1)
    )
    existing = (await db.execute(existing_statement)).scalars().first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_DUPLICATE_DEVICE_DETAIL,
        )

    device = Device(
        external_device_id=payload.external_device_id,
        provider=normalized_provider,
        name=payload.name,
        model=payload.model,
        serial_number=payload.serial_number,
        is_active=payload.is_active,
    )
    device.battery_profile = BatteryProfile(chemistry="auto")
    db.add(device)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_DUPLICATE_DEVICE_DETAIL,
        ) from None

    return DeviceRead.model_validate(device)


@router.get(
    "/devices/{device_id}",
    response_model=DeviceRead,
    summary="Get a device",
)
async def get_device(device_id: UUID, db: DbSession) -> DeviceRead:
    """Return a single registered device."""
    device = await get_device_or_404(db, device_id)
    return DeviceRead.model_validate(device)


@router.patch(
    "/devices/{device_id}",
    response_model=DeviceRead,
    summary="Update a device",
)
async def update_device(
    device_id: UUID,
    payload: DeviceUpdate,
    db: DbSession,
) -> DeviceRead:
    """Update mutable device metadata and active state."""
    device = await get_device_or_404(db, device_id)
    updates = payload.model_dump(exclude_unset=True)
    if "preferred_locale" in updates and updates["preferred_locale"] is not None:
        updates["preferred_locale"] = normalize_locale(str(updates["preferred_locale"]))
    if updates:
        for field_name, value in updates.items():
            setattr(device, field_name, value)
        device.updated_at = datetime.now(UTC)
        await db.commit()
    return DeviceRead.model_validate(device)


@router.delete(
    "/devices/{device_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete a device",
)
async def delete_device(device_id: UUID, db: DbSession) -> Response:
    """Delete a device; related profile, telemetry, and events cascade."""
    device = await get_device_or_404(db, device_id)
    await db.delete(device)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
