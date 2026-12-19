"""Response schemas for derived battery diagnostics."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

SoCConfidence = Literal["high", "medium", "low"]
SoHStatus = Literal["estimated", "insufficient_discharge_data"]


class SoCComparisonRead(BaseModel):
    """Multiple SoC estimates and their confidence metadata."""

    model_config = ConfigDict(from_attributes=True)

    coulomb_soc: float | None
    energy_wh_soc: float | None
    ocv_compensated_soc: float | None
    raw_inverter_soc: float | None
    spread_percent: float | None
    confidence: SoCConfidence
    hours_since_calibration: float | None


class BatteryHealthSummaryRead(BaseModel):
    """Cumulative battery health metrics and the limits of each estimate."""

    model_config = ConfigDict(from_attributes=True)

    total_discharged_ah: float
    total_charged_ah: float
    efc_cycles: float
    estimated_ir_ohms: float | None
    ir_sample_count: int
    configured_ir_ohms: float
    soh_percent: float | None
    soh_status: SoHStatus
    note: str


class DiagnosticsReportRead(BaseModel):
    """Serialized read-only diagnostics report."""

    model_config = ConfigDict(from_attributes=True)

    device_id: str
    sample_count: int
    window_start: datetime | None
    window_end: datetime | None
    soc_comparison: SoCComparisonRead
    health: BatteryHealthSummaryRead
