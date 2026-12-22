"""Pydantic schemas for telemetry samples, runtime, and device events."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.soc_engine import SoCMethod
from app.domain.telemetry import InverterMode


class TelemetrySampleRead(BaseModel):
    """Serialized normalized telemetry sample."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: UUID
    timestamp: datetime
    is_online: bool
    grid_voltage: float | None
    grid_frequency: float | None
    load_watts: float | None
    load_percent: float | None
    pv_voltage: float | None
    pv_watts: float | None
    battery_voltage: float
    battery_current: float
    battery_power: float | None
    raw_soc: float | None
    temperature: float | None
    mode: InverterMode
    calc_soc: float | None
    soc_method: SoCMethod | None
    raw_payload: dict[str, Any]


class DeviceEventRead(BaseModel):
    """Serialized device event."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: UUID
    event_type: str
    severity: Literal["info", "warning", "critical"]
    message: str
    timestamp: datetime
    metadata_json: dict[str, Any] | None


class TelemetryLatestResponse(BaseModel):
    """Latest sample with discharge runtime and charging ETA when applicable."""

    model_config = ConfigDict(from_attributes=True)

    sample: TelemetrySampleRead
    runtime_hours: float | None
    estimated_charge_minutes: float | None = None


class PollResponse(BaseModel):
    """Result of a manual device poll."""

    model_config = ConfigDict(from_attributes=True)

    sample: TelemetrySampleRead
    runtime_hours: float | None
    estimated_charge_minutes: float | None = None
    events: list[DeviceEventRead]


class SoCCalibrationRequest(BaseModel):
    """Manual state-of-charge anchor for a device's latest sample."""

    model_config = ConfigDict(extra="forbid")

    soc_percent: float = Field(ge=0.0, le=100.0, allow_inf_nan=False)
    note: str | None = Field(default=None, max_length=500)


class TelemetryRecalculationResponse(BaseModel):
    """Summary of replaying stored telemetry samples through the SoC engine."""

    updated_count: int = Field(ge=0)
    latest_calc_soc: float | None
    latest_soc_method: SoCMethod | None
