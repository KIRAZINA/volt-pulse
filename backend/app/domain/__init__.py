"""Canonical domain types shared across providers and application services."""

from __future__ import annotations

from app.domain.soc_engine import (
    ResolvedBatteryProfile,
    SoCEngine,
    SoCMethod,
    SoCState,
)
from app.domain.telemetry import (
    AuthSession,
    BatteryChemistry,
    BatteryProfile,
    DeviceInfo,
    InverterMode,
    NominalVoltage,
    TelemetrySnapshot,
)

__all__ = [
    "AuthSession",
    "BatteryChemistry",
    "BatteryProfile",
    "DeviceInfo",
    "InverterMode",
    "NominalVoltage",
    "ResolvedBatteryProfile",
    "SoCEngine",
    "SoCMethod",
    "SoCState",
    "TelemetrySnapshot",
]
