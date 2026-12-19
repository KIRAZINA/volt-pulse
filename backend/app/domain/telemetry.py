"""Canonical telemetry and provider domain models.

These models form the provider-agnostic language of volt-pulse. Providers
translate vendor-specific payloads into these types; vendor-specific behavior
and state-of-charge calculations do not belong here.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

NominalVoltage = Literal[12, 24, 48]


class InverterMode(StrEnum):
    """Operating mode reported by an inverter."""

    GRID = "grid"
    BATTERY = "battery"
    BYPASS = "bypass"
    FAULT = "fault"
    UNKNOWN = "unknown"


class BatteryChemistry(StrEnum):
    """Battery chemistry identifiers used by battery profiles."""

    LIFEPO4 = "lifepo4"
    AGM = "agm"
    GEL = "gel"
    LI_ION = "li_ion"
    AUTO = "auto"


def _normalize_utc(value: datetime) -> datetime:
    """Convert an already timezone-aware datetime to UTC."""
    return value.astimezone(UTC)


class TelemetrySnapshot(BaseModel):
    """A normalized, point-in-time reading from an inverter.

    ``battery_current`` follows one strict convention across every provider:
    positive values mean the battery is charging and negative values mean it is
    discharging. Consumers must never infer the sign from raw vendor payloads.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    device_id: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    timestamp: AwareDatetime
    is_online: bool
    grid_voltage: float | None = Field(default=None, ge=0)
    grid_frequency: float | None = Field(default=None, ge=0)
    load_watts: float | None = Field(default=None, ge=0)
    load_percent: float | None = Field(default=None, ge=0, le=100)
    pv_voltage: float | None = Field(default=None, ge=0)
    pv_watts: float | None = Field(default=None, ge=0)
    battery_voltage: float = Field(ge=0)
    battery_current: float = Field(
        description=(
            "Battery current in amperes. Positive means charging; negative means discharging."
        )
    )
    battery_power: float | None = Field(
        default=None,
        description=(
            "Battery power in watts. Positive means charging; negative means discharging."
        ),
    )
    raw_soc: float | None = Field(default=None, ge=0, le=100)
    temperature: float | None = None
    mode: InverterMode
    raw_payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("timestamp")
    @classmethod
    def _timestamp_to_utc(cls, value: datetime) -> datetime:
        return _normalize_utc(value)


class BatteryProfile(BaseModel):
    """Optional user overrides for a battery configuration.

    Fields left as ``None``, and ``chemistry=BatteryChemistry.AUTO``, are
    resolved by ``SoCEngine`` using safe, chemistry-specific defaults and the
    observed battery voltage. State-of-charge estimation itself lives in
    ``app.domain.soc_engine``.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    chemistry: BatteryChemistry = BatteryChemistry.AUTO
    nominal_voltage: NominalVoltage | None = Field(
        default=None,
        description="Battery bank nominal voltage in volts: 12, 24, or 48.",
    )
    capacity_ah: float | None = Field(default=None, gt=0)
    full_charge_voltage: float | None = Field(default=None, gt=0)
    cutoff_voltage: float | None = Field(default=None, gt=0)
    charge_efficiency: float | None = Field(
        default=None,
        ge=0.5,
        le=1.0,
        description="Charging efficiency as a ratio in [0.5, 1.0].",
    )
    tail_current_amps: float | None = Field(default=None, ge=0)
    internal_resistance_ohms: float | None = Field(
        default=None,
        ge=0,
        le=10.0,
        description=(
            "Optional battery internal resistance in ohms used for OCV voltage "
            "compensation; resolved from chemistry/voltage/capacity defaults when omitted. "
            "Zero disables compensation."
        ),
    )

    @model_validator(mode="after")
    def _validate_voltage_window(self) -> Self:
        if (
            self.full_charge_voltage is not None
            and self.cutoff_voltage is not None
            and self.full_charge_voltage <= self.cutoff_voltage
        ):
            raise ValueError("full_charge_voltage must be greater than cutoff_voltage")
        return self


class DeviceInfo(BaseModel):
    """Identity of an inverter discovered through a provider."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    device_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    serial_number: str = Field(min_length=1)


class AuthSession(BaseModel):
    """An authenticated provider session used to query devices."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: str = Field(min_length=1)
    token: str = Field(min_length=1, repr=False)
    expires_at: AwareDatetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("expires_at")
    @classmethod
    def _expires_at_to_utc(cls, value: datetime | None) -> datetime | None:
        return _normalize_utc(value) if value is not None else None
