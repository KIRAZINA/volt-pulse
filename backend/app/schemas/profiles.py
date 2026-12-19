"""Pydantic schemas for battery profile overrides and resolved defaults."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.telemetry import BatteryChemistry, NominalVoltage


class BatteryProfileUpdate(BaseModel):
    """Partial update of battery profile overrides.

    Omitted fields keep their current values; sending an explicit ``null``
    clears an optional override.
    """

    model_config = ConfigDict(extra="forbid")

    chemistry: BatteryChemistry | None = None
    nominal_voltage: NominalVoltage | None = None
    capacity_ah: float | None = Field(default=None, gt=0)
    full_charge_voltage: float | None = Field(default=None, gt=0)
    cutoff_voltage: float | None = Field(default=None, gt=0)
    charge_efficiency: float | None = Field(default=None, ge=0.5, le=1.0)
    tail_current_amps: float | None = Field(default=None, ge=0.0)
    internal_resistance_ohms: float | None = Field(default=None, ge=0.0, le=10.0)

    @model_validator(mode="after")
    def _reject_null_chemistry(self) -> Self:
        if "chemistry" in self.model_fields_set and self.chemistry is None:
            raise ValueError("chemistry cannot be null; use 'auto' to reset detection.")
        return self


class ResolvedBatteryProfileRead(BaseModel):
    """Concrete battery parameters after resolving overrides and defaults."""

    model_config = ConfigDict(from_attributes=True)

    chemistry: BatteryChemistry
    nominal_voltage: NominalVoltage
    capacity_ah: float
    full_charge_voltage: float
    cutoff_voltage: float
    charge_efficiency: float
    tail_current_amps: float
    internal_resistance_ohms: float


class BatteryProfileRead(BaseModel):
    """Saved battery profile overrides plus currently resolved defaults."""

    model_config = ConfigDict(from_attributes=True)

    device_id: UUID
    chemistry: BatteryChemistry
    nominal_voltage: NominalVoltage | None
    capacity_ah: float | None
    full_charge_voltage: float | None
    cutoff_voltage: float | None
    charge_efficiency: float | None
    tail_current_amps: float | None
    internal_resistance_ohms: float | None
    updated_at: datetime
    resolved: ResolvedBatteryProfileRead
    observed_voltage_used: float
    observed_voltage_source: Literal["latest_telemetry", "placeholder"]
