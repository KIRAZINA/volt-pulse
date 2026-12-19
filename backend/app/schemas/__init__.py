"""Pydantic request and response schemas for the REST API."""

from __future__ import annotations

from app.schemas.devices import DeviceCreate, DeviceRead, DeviceUpdate
from app.schemas.diagnostics import (
    BatteryHealthSummaryRead,
    DiagnosticsReportRead,
    SoCComparisonRead,
)
from app.schemas.profiles import (
    BatteryProfileRead,
    BatteryProfileUpdate,
    ResolvedBatteryProfileRead,
)
from app.schemas.telemetry import (
    DeviceEventRead,
    PollResponse,
    SoCCalibrationRequest,
    TelemetryLatestResponse,
    TelemetryRecalculationResponse,
    TelemetrySampleRead,
)

__all__ = [
    "BatteryHealthSummaryRead",
    "BatteryProfileRead",
    "BatteryProfileUpdate",
    "DeviceCreate",
    "DeviceEventRead",
    "DeviceRead",
    "DeviceUpdate",
    "DiagnosticsReportRead",
    "PollResponse",
    "ResolvedBatteryProfileRead",
    "SoCCalibrationRequest",
    "SoCComparisonRead",
    "TelemetryLatestResponse",
    "TelemetryRecalculationResponse",
    "TelemetrySampleRead",
]
