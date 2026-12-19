"""Read-only battery diagnostics derived from stored telemetry."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from itertools import pairwise
from statistics import median
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from app.domain.soc_engine import DEFAULT_MAX_GAP_SECONDS, ResolvedBatteryProfile, SoCEngine
from app.domain.telemetry import BatteryProfile

SoCConfidence = Literal["high", "medium", "low"]
SoHStatus = Literal["estimated", "insufficient_discharge_data"]
_CALIBRATION_METHODS = frozenset({"full_calibration", "manual_calibration"})
_MIN_CURRENT_AMPS = 0.05


class DiagnosticsSample(BaseModel):
    """Minimal immutable input row needed for a diagnostics replay."""

    model_config = ConfigDict(frozen=True, extra="forbid", from_attributes=True)

    timestamp: AwareDatetime
    battery_voltage: float = Field(ge=0)
    battery_current: float
    calc_soc: float | None = Field(default=None, ge=0, le=100)
    raw_soc: float | None = Field(default=None, ge=0, le=100)
    soc_method: str | None = None

    @field_validator("timestamp")
    @classmethod
    def _normalize_timestamp(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)


class SoCComparison(BaseModel):
    """Latest state-of-charge estimates and their agreement."""

    model_config = ConfigDict(frozen=True)

    coulomb_soc: float | None
    energy_wh_soc: float | None
    ocv_compensated_soc: float | None
    raw_inverter_soc: float | None
    spread_percent: float | None
    confidence: SoCConfidence
    hours_since_calibration: float | None


class BatteryHealthSummary(BaseModel):
    """Cumulative battery-bank health indicators derived from telemetry."""

    model_config = ConfigDict(frozen=True)

    total_discharged_ah: float
    total_charged_ah: float
    efc_cycles: float
    estimated_ir_ohms: float | None
    ir_sample_count: int
    configured_ir_ohms: float
    soh_percent: float | None
    soh_status: SoHStatus
    note: str


class DiagnosticsReport(BaseModel):
    """Complete diagnostics response for one device and telemetry window."""

    model_config = ConfigDict(frozen=True)

    device_id: str
    sample_count: int
    window_start: datetime | None
    window_end: datetime | None
    soc_comparison: SoCComparison
    health: BatteryHealthSummary


class DiagnosticsEngine:
    """Stateless diagnostics calculations over caller-provided telemetry."""

    @staticmethod
    def analyze(
        device_id: str,
        samples: Sequence[DiagnosticsSample],
        profile: BatteryProfile,
        *,
        as_of: datetime | None = None,
        max_gap_seconds: float = DEFAULT_MAX_GAP_SECONDS,
    ) -> DiagnosticsReport:
        """Analyze ascending samples without reading external state or mutating inputs."""
        ordered = sorted(samples, key=lambda sample: sample.timestamp)
        latest = ordered[-1] if ordered else None
        observed_voltage = (
            latest.battery_voltage if latest is not None else float(profile.nominal_voltage or 12)
        )
        resolved = SoCEngine.resolve_profile(profile, observed_voltage)
        comparison = DiagnosticsEngine._compare_soc(
            ordered,
            resolved,
            as_of,
            max_gap_seconds,
        )
        health = DiagnosticsEngine._summarize_health(ordered, resolved, max_gap_seconds)
        return DiagnosticsReport(
            device_id=device_id,
            sample_count=len(ordered),
            window_start=ordered[0].timestamp if ordered else None,
            window_end=latest.timestamp if latest is not None else None,
            soc_comparison=comparison,
            health=health,
        )

    @staticmethod
    def _compare_soc(
        samples: Sequence[DiagnosticsSample],
        profile: ResolvedBatteryProfile,
        as_of: datetime | None,
        max_gap_seconds: float,
    ) -> SoCComparison:
        if not samples:
            return SoCComparison(
                coulomb_soc=None,
                energy_wh_soc=None,
                ocv_compensated_soc=None,
                raw_inverter_soc=None,
                spread_percent=None,
                confidence="low",
                hours_since_calibration=None,
            )

        latest = samples[-1]
        compensated_voltage = SoCEngine.compensate_voltage_for_ocv(
            latest.battery_voltage,
            latest.battery_current,
            profile,
        )
        ocv_soc = SoCEngine.estimate_ocv_soc(compensated_voltage, profile)
        energy_soc = DiagnosticsEngine._replay_energy_soc(
            samples,
            profile,
            max_gap_seconds,
        )
        estimates = [
            estimate
            for estimate in (
                latest.calc_soc,
                energy_soc,
                ocv_soc,
                latest.raw_soc,
            )
            if estimate is not None
        ]
        spread = max(estimates) - min(estimates) if len(estimates) >= 2 else None
        calibrations = [
            sample
            for sample in samples
            if sample.soc_method in _CALIBRATION_METHODS and sample.calc_soc is not None
        ]
        hours_since_calibration: float | None = None
        if calibrations:
            reference = as_of or latest.timestamp
            if reference.tzinfo is None or reference.utcoffset() is None:
                raise ValueError("as_of must be timezone-aware.")
            elapsed = (reference.astimezone(UTC) - calibrations[-1].timestamp).total_seconds()
            hours_since_calibration = max(elapsed, 0.0) / 3600.0

        if (
            len(estimates) >= 2
            and spread is not None
            and spread <= 8.0
            and hours_since_calibration is not None
            and hours_since_calibration <= 48.0
        ):
            confidence: SoCConfidence = "high"
        elif (
            len(samples) < 2
            or hours_since_calibration is None
            or (spread is not None and spread > 15.0)
        ):
            confidence = "low"
        else:
            confidence = "medium"

        return SoCComparison(
            coulomb_soc=latest.calc_soc,
            energy_wh_soc=energy_soc,
            ocv_compensated_soc=ocv_soc,
            raw_inverter_soc=latest.raw_soc,
            spread_percent=spread,
            confidence=confidence,
            hours_since_calibration=hours_since_calibration,
        )

    @staticmethod
    def _replay_energy_soc(
        samples: Sequence[DiagnosticsSample],
        profile: ResolvedBatteryProfile,
        max_gap_seconds: float = DEFAULT_MAX_GAP_SECONDS,
    ) -> float | None:
        if not samples:
            return None

        anchor_index: int | None = None
        for index, sample in enumerate(samples):
            if sample.soc_method in _CALIBRATION_METHODS and sample.calc_soc is not None:
                anchor_index = index

        start_index = anchor_index if anchor_index is not None else 0
        first = samples[start_index]
        if first.calc_soc is not None:
            soc_percent = first.calc_soc
        else:
            compensated = SoCEngine.compensate_voltage_for_ocv(
                first.battery_voltage,
                first.battery_current,
                profile,
            )
            soc_percent = SoCEngine.estimate_ocv_soc(compensated, profile)

        nominal_energy_wh = profile.nominal_voltage * profile.capacity_ah
        for previous, current in pairwise(samples[start_index:]):
            elapsed = (current.timestamp - previous.timestamp).total_seconds()
            if current.soc_method in _CALIBRATION_METHODS and current.calc_soc is not None:
                soc_percent = current.calc_soc
                continue
            if elapsed <= 0.0 or elapsed > max_gap_seconds:
                continue
            previous_watts = previous.battery_voltage * previous.battery_current
            current_watts = current.battery_voltage * current.battery_current
            delta_wh = ((previous_watts + current_watts) / 2.0) * (elapsed / 3600.0)
            if delta_wh > 0.0:
                delta_wh *= profile.charge_efficiency
            soc_percent = min(
                100.0,
                max(0.0, soc_percent + (delta_wh / nominal_energy_wh) * 100.0),
            )
        return soc_percent

    @staticmethod
    def _summarize_health(
        samples: Sequence[DiagnosticsSample],
        profile: ResolvedBatteryProfile,
        max_gap_seconds: float,
    ) -> BatteryHealthSummary:
        discharged_ah = 0.0
        charged_ah = 0.0
        resistance_candidates: list[float] = []
        soh_candidates: list[tuple[float, float]] = []
        segment_start_soc: float | None = None
        segment_discharged_ah = 0.0
        nominal_capacity_ah = profile.capacity_ah

        for previous, current in pairwise(samples):
            elapsed = (current.timestamp - previous.timestamp).total_seconds()
            if elapsed <= 0.0 or elapsed > max_gap_seconds:
                segment_start_soc = None
                segment_discharged_ah = 0.0
                continue

            previous_current = (
                previous.battery_current
                if abs(previous.battery_current) >= _MIN_CURRENT_AMPS
                else 0.0
            )
            current_current = (
                current.battery_current
                if abs(current.battery_current) >= _MIN_CURRENT_AMPS
                else 0.0
            )
            average_current = (previous_current + current_current) / 2.0
            delta_ah = average_current * elapsed / 3600.0
            if delta_ah < 0.0:
                interval_discharged_ah = abs(delta_ah)
                discharged_ah += interval_discharged_ah
                if segment_start_soc is None:
                    segment_start_soc = previous.calc_soc
                    segment_discharged_ah = 0.0
                segment_discharged_ah += interval_discharged_ah
                if segment_start_soc is not None and current.calc_soc is not None:
                    depth = segment_start_soc - current.calc_soc
                    if depth >= 25.0 and segment_discharged_ah > 0.0:
                        soh_candidates.append((depth, segment_discharged_ah))
            else:
                charged_ah += max(delta_ah, 0.0)
                segment_start_soc = None
                segment_discharged_ah = 0.0

            delta_current = current.battery_current - previous.battery_current
            if abs(delta_current) >= 5.0 and elapsed <= 180.0:
                resistance = abs(
                    (current.battery_voltage - previous.battery_voltage) / delta_current
                )
                if 0.0 <= resistance <= 1.0:
                    resistance_candidates.append(resistance)

        filtered_resistance = DiagnosticsEngine._reject_ir_outliers(resistance_candidates)
        measured_ir = median(filtered_resistance) if filtered_resistance else None
        soh_percent: float | None = None
        if soh_candidates:
            depth, segment_ah = max(soh_candidates, key=lambda item: item[0])
            estimated_capacity_ah = segment_ah / (depth / 100.0)
            soh_percent = estimated_capacity_ah / nominal_capacity_ah * 100.0
            soh_status: SoHStatus = "estimated"
            note = (
                "Estimated from a continuous deep-discharge segment; values are for the "
                "combined battery bank (no per-cell BMS telemetry)."
            )
        else:
            soh_status = "insufficient_discharge_data"
            note = (
                "SoH unavailable: a continuous discharge of at least 25% SoC is required. "
                "Metrics represent the combined battery bank (no per-cell BMS telemetry)."
            )

        return BatteryHealthSummary(
            total_discharged_ah=discharged_ah,
            total_charged_ah=charged_ah,
            efc_cycles=discharged_ah / nominal_capacity_ah,
            estimated_ir_ohms=measured_ir,
            ir_sample_count=len(filtered_resistance),
            configured_ir_ohms=profile.internal_resistance_ohms or 0.0,
            soh_percent=soh_percent,
            soh_status=soh_status,
            note=note,
        )

    @staticmethod
    def _reject_ir_outliers(values: Sequence[float]) -> list[float]:
        if len(values) < 3:
            return list(values)
        center = median(values)
        deviations = [abs(value - center) for value in values]
        mad = median(deviations)
        tolerance = max(5.0 * mad, center * 4.0, 0.005)
        return [value for value in values if abs(value - center) <= tolerance]
