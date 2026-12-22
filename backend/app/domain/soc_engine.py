"""Pure-Python state-of-charge estimation for volt-pulse batteries.

The engine combines three complementary techniques:

* Coulomb counting between consecutive telemetry snapshots.
* Top-charge auto-calibration when the battery reaches its full-charge voltage
  with current inside the configured tail-current window.
* A chemistry-specific open-circuit-voltage (OCV) fallback for initial states,
  large telemetry gaps, and out-of-order data protection. OCV lookups use an
  internal-resistance compensation so loaded charging/discharging readings do
  not masquerade as a resting full or empty battery.
* Manual calibration anchors (``manual_calibration``), which are persisted by
  the API and respected during historical replays.

This module performs no I/O and reads no clock: all inputs come from canonical
domain models, which keeps every calculation deterministic and easy to test.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from math import isfinite
from typing import Literal

from app.domain.telemetry import (
    BatteryChemistry,
    BatteryProfile,
    NominalVoltage,
    TelemetrySnapshot,
)

SoCMethod = Literal["ocv_init", "coulomb", "full_calibration", "manual_calibration"]

DEFAULT_CAPACITY_AH = 100.0
DEFAULT_MAX_GAP_SECONDS = 1800.0
RUNTIME_IDLE_CURRENT_THRESHOLD_AMPS = -0.05
# Ignore small positive currents and stop estimating near full charge.
MIN_CHARGE_CURRENT_AMPS = 1.0
FULL_CHARGE_SOC_THRESHOLD = 99.5
MAX_CHARGE_ESTIMATE_MINUTES = 7 * 24 * 60
ACTIVE_CHARGE_OCV_CAP = 95.0

_SOC_METHODS: frozenset[str] = frozenset(
    {"ocv_init", "coulomb", "full_calibration", "manual_calibration"}
)
_AUTO_CHEMISTRY_FALLBACK = BatteryChemistry.AGM
_NOMINAL_VOLTAGES: tuple[NominalVoltage, ...] = (12, 24, 48)


@dataclass(frozen=True, slots=True)
class _ChemistryDefaults:
    """Default charging parameters and resting OCV curve per 12 V block."""

    full_charge_voltage_per_12v: float
    cutoff_voltage_per_12v: float
    charge_efficiency: float
    tail_current_amps_per_12v: float
    # Conservative internal resistance, in ohms, for a 12 V 100 Ah block.
    internal_resistance_ohms_per_12v: float
    # Pairs of (soc_percent, resting_voltage_per_12v_block), both ascending.
    ocv_curve: tuple[tuple[float, float], ...]


# Conservative resting-voltage curves for a single 12 V block. Voltages and
# tail currents scale linearly with nominal_voltage / 12; charge efficiency is
# dimensionless and is never scaled.
_CHEMISTRY_DEFAULTS: dict[BatteryChemistry, _ChemistryDefaults] = {
    BatteryChemistry.LIFEPO4: _ChemistryDefaults(
        full_charge_voltage_per_12v=14.4,
        cutoff_voltage_per_12v=11.2,
        charge_efficiency=0.95,
        tail_current_amps_per_12v=2.0,
        internal_resistance_ohms_per_12v=0.01,
        ocv_curve=(
            (0.0, 10.0),
            (10.0, 12.0),
            (20.0, 12.6),
            (30.0, 12.8),
            (40.0, 12.9),
            (50.0, 13.0),
            (60.0, 13.1),
            (70.0, 13.2),
            (80.0, 13.3),
            (90.0, 13.4),
            (100.0, 13.6),
        ),
    ),
    BatteryChemistry.AGM: _ChemistryDefaults(
        full_charge_voltage_per_12v=14.4,
        cutoff_voltage_per_12v=10.8,
        charge_efficiency=0.85,
        tail_current_amps_per_12v=2.5,
        internal_resistance_ohms_per_12v=0.02,
        ocv_curve=(
            (0.0, 10.5),
            (10.0, 11.45),
            (20.0, 11.65),
            (30.0, 11.8),
            (40.0, 11.95),
            (50.0, 12.05),
            (60.0, 12.2),
            (70.0, 12.3),
            (80.0, 12.45),
            (90.0, 12.6),
            (100.0, 12.8),
        ),
    ),
    BatteryChemistry.GEL: _ChemistryDefaults(
        full_charge_voltage_per_12v=14.1,
        cutoff_voltage_per_12v=10.8,
        charge_efficiency=0.85,
        tail_current_amps_per_12v=2.5,
        internal_resistance_ohms_per_12v=0.02,
        ocv_curve=(
            (0.0, 10.5),
            (10.0, 11.35),
            (20.0, 11.55),
            (30.0, 11.7),
            (40.0, 11.85),
            (50.0, 12.0),
            (60.0, 12.1),
            (70.0, 12.25),
            (80.0, 12.4),
            (90.0, 12.55),
            (100.0, 12.7),
        ),
    ),
    BatteryChemistry.LI_ION: _ChemistryDefaults(
        full_charge_voltage_per_12v=12.6,
        cutoff_voltage_per_12v=9.6,
        charge_efficiency=0.94,
        tail_current_amps_per_12v=2.0,
        internal_resistance_ohms_per_12v=0.01,
        ocv_curve=(
            (0.0, 9.0),
            (10.0, 10.0),
            (20.0, 10.5),
            (30.0, 10.85),
            (40.0, 11.1),
            (50.0, 11.35),
            (60.0, 11.55),
            (70.0, 11.75),
            (80.0, 12.0),
            (90.0, 12.3),
            (100.0, 12.6),
        ),
    ),
}


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def _detect_nominal_voltage(observed_voltage: float) -> NominalVoltage:
    """Infer a 12 V, 24 V, or 48 V bank from an observed battery voltage."""
    if observed_voltage < 18.0:
        return 12
    if observed_voltage < 36.0:
        return 24
    return 48


@dataclass(frozen=True, slots=True)
class ResolvedBatteryProfile:
    """Concrete battery parameters after resolving ``None`` and ``AUTO`` fields."""

    chemistry: BatteryChemistry
    nominal_voltage: NominalVoltage
    capacity_ah: float
    full_charge_voltage: float
    cutoff_voltage: float
    charge_efficiency: float
    tail_current_amps: float
    internal_resistance_ohms: float | None = None

    def __post_init__(self) -> None:
        if self.chemistry is BatteryChemistry.AUTO:
            raise ValueError("ResolvedBatteryProfile.chemistry cannot be AUTO.")
        if self.nominal_voltage not in _NOMINAL_VOLTAGES:
            raise ValueError("nominal_voltage must be 12, 24, or 48.")
        if self.capacity_ah <= 0.0:
            raise ValueError("capacity_ah must be positive.")
        if self.full_charge_voltage <= 0.0 or self.cutoff_voltage <= 0.0:
            raise ValueError("Battery voltage thresholds must be positive.")
        if self.full_charge_voltage <= self.cutoff_voltage:
            raise ValueError("full_charge_voltage must be greater than cutoff_voltage.")
        if not 0.5 <= self.charge_efficiency <= 1.0:
            raise ValueError("charge_efficiency must be between 0.5 and 1.0.")
        if self.tail_current_amps < 0.0:
            raise ValueError("tail_current_amps must be non-negative.")
        if self.internal_resistance_ohms is None:
            defaults = _CHEMISTRY_DEFAULTS.get(
                self.chemistry,
                _CHEMISTRY_DEFAULTS[_AUTO_CHEMISTRY_FALLBACK],
            )
            object.__setattr__(
                self,
                "internal_resistance_ohms",
                defaults.internal_resistance_ohms_per_12v
                * (self.nominal_voltage / 12.0)
                * (DEFAULT_CAPACITY_AH / self.capacity_ah),
            )
        elif self.internal_resistance_ohms < 0.0:
            raise ValueError("internal_resistance_ohms must be non-negative.")


@dataclass(frozen=True, slots=True)
class SoCState:
    """Immutable estimator state carried between consecutive snapshots."""

    soc_percent: float
    last_timestamp: datetime
    last_voltage: float
    last_current: float
    method: SoCMethod

    def __post_init__(self) -> None:
        if not 0.0 <= self.soc_percent <= 100.0:
            raise ValueError("soc_percent must be between 0.0 and 100.0.")
        if self.method not in _SOC_METHODS:
            raise ValueError(f"Unsupported SoC method: {self.method!r}.")
        if self.last_timestamp.tzinfo is None or self.last_timestamp.utcoffset() is None:
            raise ValueError("last_timestamp must be timezone-aware.")
        object.__setattr__(self, "last_timestamp", self.last_timestamp.astimezone(UTC))


class SoCEngine:
    """Stateless hybrid SoC estimator.

    Every method can be called on the class itself or on an instance; the
    engine keeps no internal state, so callers persist ``SoCState`` explicitly.
    """

    @staticmethod
    def resolve_profile(
        profile: BatteryProfile,
        observed_voltage: float,
    ) -> ResolvedBatteryProfile:
        """Resolve user overrides and safe defaults into concrete battery values.

        ``AUTO`` chemistry falls back to ``AGM`` as the most conservative
        mainstream lead-acid default. Missing nominal voltage is inferred from
        ``observed_voltage``; missing voltage thresholds and tail current use
        chemistry defaults scaled by ``nominal_voltage / 12``. Internal
        resistance defaults to a conservative per-12 V value scaled by
        ``nominal_voltage / 12`` and ``100 / capacity_ah``; explicit overrides
        (including ``0`` to disable compensation) are used verbatim.
        """
        chemistry = (
            _AUTO_CHEMISTRY_FALLBACK
            if profile.chemistry is BatteryChemistry.AUTO
            else profile.chemistry
        )
        defaults = _CHEMISTRY_DEFAULTS[chemistry]
        nominal_voltage: NominalVoltage = (
            profile.nominal_voltage
            if profile.nominal_voltage is not None
            else _detect_nominal_voltage(observed_voltage)
        )
        scale = nominal_voltage / 12.0
        capacity_ah = (
            profile.capacity_ah if profile.capacity_ah is not None else DEFAULT_CAPACITY_AH
        )
        internal_resistance_ohms = (
            profile.internal_resistance_ohms
            if profile.internal_resistance_ohms is not None
            else defaults.internal_resistance_ohms_per_12v
            * scale
            * (DEFAULT_CAPACITY_AH / capacity_ah)
        )

        return ResolvedBatteryProfile(
            chemistry=chemistry,
            nominal_voltage=nominal_voltage,
            capacity_ah=capacity_ah,
            full_charge_voltage=(
                profile.full_charge_voltage
                if profile.full_charge_voltage is not None
                else defaults.full_charge_voltage_per_12v * scale
            ),
            cutoff_voltage=(
                profile.cutoff_voltage
                if profile.cutoff_voltage is not None
                else defaults.cutoff_voltage_per_12v * scale
            ),
            charge_efficiency=(
                profile.charge_efficiency
                if profile.charge_efficiency is not None
                else defaults.charge_efficiency
            ),
            tail_current_amps=(
                profile.tail_current_amps
                if profile.tail_current_amps is not None
                else defaults.tail_current_amps_per_12v * scale
            ),
            internal_resistance_ohms=internal_resistance_ohms,
        )

    @staticmethod
    def estimate_ocv_soc(voltage: float, profile: ResolvedBatteryProfile) -> float:
        """Estimate SoC by linear interpolation over a resting-voltage curve.

        Curve voltages are defined per 12 V block and scaled by
        ``profile.nominal_voltage / 12``. Results below the lowest curve point
        clamp to ``0.0``; results above the highest clamp to ``100.0``.
        """
        defaults = _CHEMISTRY_DEFAULTS.get(
            profile.chemistry,
            _CHEMISTRY_DEFAULTS[_AUTO_CHEMISTRY_FALLBACK],
        )
        scale = profile.nominal_voltage / 12.0
        points = defaults.ocv_curve

        if voltage <= points[0][1] * scale:
            return 0.0
        if voltage >= points[-1][1] * scale:
            return 100.0

        for (low_soc, low_voltage), (high_soc, high_voltage) in pairwise(points):
            low_scaled = low_voltage * scale
            high_scaled = high_voltage * scale
            if voltage <= high_scaled:
                ratio = (voltage - low_scaled) / (high_scaled - low_scaled)
                estimate = low_soc + ratio * (high_soc - low_soc)
                return _clamp(estimate, 0.0, 100.0)

        return 100.0

    @staticmethod
    def compensate_voltage_for_ocv(
        voltage: float,
        current_amps: float,
        profile: ResolvedBatteryProfile,
    ) -> float:
        """Estimate resting open-circuit voltage from a loaded terminal reading.

        Positive current means charging, which lifts terminal voltage above the
        resting OCV; subtracting ``I * R`` removes that rise. Negative
        (discharging) current sags terminal voltage, so the same formula raises
        the apparent voltage back toward OCV.
        """
        resistance = profile.internal_resistance_ohms
        if resistance is None:
            resistance = 0.0
        return voltage - current_amps * resistance

    @staticmethod
    def update(
        previous: SoCState | None,
        snapshot: TelemetrySnapshot,
        profile: BatteryProfile,
        max_gap_seconds: float = DEFAULT_MAX_GAP_SECONDS,
    ) -> SoCState:
        """Advance the estimator with one normalized telemetry snapshot.

        * Without a previous state, initialise from IR-compensated OCV
          (``ocv_init``). While significant charge current is still flowing,
          an OCV result at or above 99 % is capped at 95 % because only top
          charge calibration confirms a truly full battery.
        * Duplicate or out-of-order timestamps return ``previous`` unchanged.
        * Gaps longer than ``max_gap_seconds`` re-anchor from IR-compensated OCV
          rather than integrating across a blind interval.
        * Otherwise integrate trapezoidal average current (``coulomb``), then
          snap to 100 % when the full-charge voltage and tail-current window
          are both satisfied (``full_calibration``).
        """
        if previous is None:
            resolved = SoCEngine.resolve_profile(profile, snapshot.battery_voltage)
            return SoCEngine._ocv_anchor(snapshot, resolved)

        elapsed_seconds = (snapshot.timestamp - previous.last_timestamp).total_seconds()
        if elapsed_seconds <= 0.0:
            return previous

        resolved = SoCEngine.resolve_profile(profile, snapshot.battery_voltage)
        if elapsed_seconds > max_gap_seconds:
            return SoCEngine._ocv_anchor(snapshot, resolved)

        average_current = (previous.last_current + snapshot.battery_current) / 2.0
        delta_ah = (average_current * elapsed_seconds) / 3600.0
        if average_current > 0.0:
            delta_ah *= resolved.charge_efficiency

        soc_percent = _clamp(
            previous.soc_percent + (delta_ah / resolved.capacity_ah) * 100.0,
            0.0,
            100.0,
        )
        method: SoCMethod = "coulomb"
        if (
            snapshot.battery_voltage >= resolved.full_charge_voltage
            and 0.0 <= snapshot.battery_current <= resolved.tail_current_amps
        ):
            soc_percent = 100.0
            method = "full_calibration"

        return SoCState(
            soc_percent=soc_percent,
            last_timestamp=snapshot.timestamp,
            last_voltage=snapshot.battery_voltage,
            last_current=snapshot.battery_current,
            method=method,
        )

    @staticmethod
    def estimate_runtime_hours(
        soc_percent: float,
        current_amps: float,
        profile: ResolvedBatteryProfile,
        reserve_soc: float = 0.0,
    ) -> float | None:
        """Estimate hours until the reserve SoC is reached at constant current.

        Returns ``None`` unless the battery is meaningfully discharging
        (negative current beyond the idle threshold) and usable SoC is
        positive.
        """
        if current_amps >= RUNTIME_IDLE_CURRENT_THRESHOLD_AMPS:
            return None
        usable_soc = _clamp(soc_percent, 0.0, 100.0) - _clamp(reserve_soc, 0.0, 100.0)
        if usable_soc <= 0.0:
            return None
        usable_ah = profile.capacity_ah * (usable_soc / 100.0)
        return usable_ah / abs(current_amps)

    @staticmethod
    def estimate_charge_minutes(
        soc_percent: float | None,
        current_amps: float,
        profile: ResolvedBatteryProfile,
    ) -> float | None:
        """Estimate time to full at the current charge rate, up to seven days.

        Positive current of at least 1 A indicates active charging. The estimate
        assumes constant current and applies the profile's charge efficiency.
        """
        if soc_percent is None or not all(
            isfinite(value)
            for value in (soc_percent, current_amps, profile.capacity_ah, profile.charge_efficiency)
        ):
            return None
        if (
            not 0.0 <= soc_percent < FULL_CHARGE_SOC_THRESHOLD
            or current_amps < MIN_CHARGE_CURRENT_AMPS
            or profile.capacity_ah <= 0.0
            or not 0.0 < profile.charge_efficiency <= 1.0
        ):
            return None
        remaining_ah = profile.capacity_ah * max(0.0, 1.0 - soc_percent / 100.0)
        effective_amps = current_amps * profile.charge_efficiency
        minutes = (remaining_ah / effective_amps) * 60.0
        if not isfinite(minutes) or not 0.0 < minutes <= MAX_CHARGE_ESTIMATE_MINUTES:
            return None
        return minutes

    @staticmethod
    def _ocv_anchor(
        snapshot: TelemetrySnapshot,
        profile: ResolvedBatteryProfile,
    ) -> SoCState:
        compensated_voltage = SoCEngine.compensate_voltage_for_ocv(
            snapshot.battery_voltage,
            snapshot.battery_current,
            profile,
        )
        ocv_soc = SoCEngine.estimate_ocv_soc(compensated_voltage, profile)
        if snapshot.battery_current > profile.tail_current_amps and ocv_soc >= 99.0:
            # A battery still accepting substantial charge current is not
            # confirmed full; only full_calibration may report 100 %.
            ocv_soc = ACTIVE_CHARGE_OCV_CAP
        return SoCState(
            soc_percent=ocv_soc,
            last_timestamp=snapshot.timestamp,
            last_voltage=snapshot.battery_voltage,
            last_current=snapshot.battery_current,
            method="ocv_init",
        )
