"""Battery profile endpoints for API v1."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import ValidationError

from app.api.v1.deps import (
    DbSession,
    get_device_or_404,
    load_battery_profile,
    load_latest_sample,
)
from app.db.models import BatteryProfile, Device, TelemetrySample
from app.domain.soc_engine import SoCEngine
from app.domain.telemetry import BatteryChemistry
from app.domain.telemetry import BatteryProfile as DomainBatteryProfile
from app.schemas.profiles import (
    BatteryProfileRead,
    BatteryProfileUpdate,
    ResolvedBatteryProfileRead,
)
from app.services.telemetry import domain_profile_from_orm

router = APIRouter(tags=["profiles"])

_PROFILE_FIELDS = (
    "chemistry",
    "nominal_voltage",
    "capacity_ah",
    "full_charge_voltage",
    "cutoff_voltage",
    "charge_efficiency",
    "tail_current_amps",
    "internal_resistance_ohms",
)


def _build_profile_read(
    device: Device,
    profile: BatteryProfile | None,
    latest_sample: TelemetrySample | None,
) -> BatteryProfileRead:
    domain_profile = domain_profile_from_orm(profile)
    if latest_sample is not None:
        observed_voltage = float(latest_sample.battery_voltage)
        source: Literal["latest_telemetry", "placeholder"] = "latest_telemetry"
    else:
        # Without telemetry we cannot auto-detect bank voltage. Use an explicit
        # nominal override as the placeholder when present, otherwise assume 12 V.
        nominal_override = domain_profile.nominal_voltage
        observed_voltage = float(nominal_override) if nominal_override is not None else 12.0
        source = "placeholder"

    resolved = SoCEngine.resolve_profile(domain_profile, observed_voltage)
    return BatteryProfileRead(
        device_id=device.id,
        chemistry=domain_profile.chemistry,
        nominal_voltage=domain_profile.nominal_voltage,
        capacity_ah=domain_profile.capacity_ah,
        full_charge_voltage=domain_profile.full_charge_voltage,
        cutoff_voltage=domain_profile.cutoff_voltage,
        charge_efficiency=domain_profile.charge_efficiency,
        tail_current_amps=domain_profile.tail_current_amps,
        internal_resistance_ohms=domain_profile.internal_resistance_ohms,
        updated_at=profile.updated_at if profile is not None else device.updated_at,
        resolved=ResolvedBatteryProfileRead.model_validate(resolved),
        observed_voltage_used=observed_voltage,
        observed_voltage_source=source,
    )


@router.get(
    "/devices/{device_id}/profile",
    response_model=BatteryProfileRead,
    summary="Get battery profile overrides and resolved defaults",
)
async def get_battery_profile(device_id: UUID, db: DbSession) -> BatteryProfileRead:
    """Return saved overrides plus defaults resolved from latest telemetry.

    If no telemetry has been recorded yet, the returned
    ``observed_voltage_source`` is ``"placeholder"`` and
    ``observed_voltage_used`` is the explicit nominal override if set, else
    ``12.0`` V.
    """
    device = await get_device_or_404(db, device_id)
    profile = await load_battery_profile(db, device_id)
    latest_sample = await load_latest_sample(db, device_id)
    return _build_profile_read(device, profile, latest_sample)


@router.put(
    "/devices/{device_id}/profile",
    response_model=BatteryProfileRead,
    summary="Update battery profile overrides",
)
async def update_battery_profile(
    device_id: UUID,
    payload: BatteryProfileUpdate,
    db: DbSession,
) -> BatteryProfileRead:
    """Update profile overrides, validating the merged battery configuration."""
    device = await get_device_or_404(db, device_id)
    profile = await load_battery_profile(db, device_id)

    merged: dict[str, object] = {
        "chemistry": profile.chemistry if profile is not None else BatteryChemistry.AUTO.value
    }
    for field_name in _PROFILE_FIELDS[1:]:
        merged[field_name] = getattr(profile, field_name) if profile is not None else None

    updates = payload.model_dump(exclude_unset=True, mode="json")
    merged.update(updates)
    try:
        DomainBatteryProfile(**merged)
    except ValidationError as exc:
        first_error = exc.errors()[0]
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid battery profile: {first_error['msg']}",
        ) from None

    if profile is None:
        profile = BatteryProfile(device_id=device.id, chemistry="auto")
        db.add(profile)
    for field_name in _PROFILE_FIELDS:
        setattr(profile, field_name, merged[field_name])
    profile.updated_at = datetime.now(UTC)
    await db.commit()

    latest_sample = await load_latest_sample(db, device_id)
    return _build_profile_read(device, profile, latest_sample)
