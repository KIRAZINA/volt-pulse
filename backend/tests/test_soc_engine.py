"""Unit tests for the pure-Python hybrid SoC engine."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import cast

import pytest

from app.domain.soc_engine import (
    DEFAULT_MAX_GAP_SECONDS,
    ResolvedBatteryProfile,
    SoCEngine,
    SoCMethod,
    SoCState,
)
from app.domain.telemetry import (
    BatteryChemistry,
    BatteryProfile,
    InverterMode,
    NominalVoltage,
    TelemetrySnapshot,
)

BASE_TIME = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)


def _snapshot(
    *,
    timestamp: datetime = BASE_TIME,
    battery_voltage: float = 12.8,
    battery_current: float = 0.0,
) -> TelemetrySnapshot:
    return TelemetrySnapshot(
        device_id="dev-001",
        provider="mock",
        timestamp=timestamp,
        is_online=True,
        battery_voltage=battery_voltage,
        battery_current=battery_current,
        mode=InverterMode.GRID if battery_current >= 0.0 else InverterMode.BATTERY,
        raw_payload={"test": True},
    )


def _state(
    *,
    soc_percent: float = 50.0,
    last_timestamp: datetime = BASE_TIME,
    last_voltage: float = 12.05,
    last_current: float = 0.0,
    method: SoCMethod = "coulomb",
) -> SoCState:
    return SoCState(
        soc_percent=soc_percent,
        last_timestamp=last_timestamp,
        last_voltage=last_voltage,
        last_current=last_current,
        method=method,
    )


def _resolved_48v_lifepo4(capacity_ah: float = 200.0) -> ResolvedBatteryProfile:
    return ResolvedBatteryProfile(
        chemistry=BatteryChemistry.LIFEPO4,
        nominal_voltage=48,
        capacity_ah=capacity_ah,
        full_charge_voltage=57.6,
        cutoff_voltage=44.8,
        charge_efficiency=0.95,
        tail_current_amps=8.0,
    )


@pytest.mark.parametrize(
    ("observed_voltage", "expected_nominal_voltage"),
    [
        (12.8, 12),
        (17.99, 12),
        (18.0, 24),
        (25.6, 24),
        (35.99, 24),
        (36.0, 48),
        (51.2, 48),
    ],
)
def test_resolve_profile_auto_detects_nominal_voltage_and_defaults_to_agm(
    observed_voltage: float,
    expected_nominal_voltage: int,
) -> None:
    resolved = SoCEngine.resolve_profile(BatteryProfile(), observed_voltage)
    scale = expected_nominal_voltage / 12.0

    assert resolved.chemistry is BatteryChemistry.AGM
    assert resolved.nominal_voltage == expected_nominal_voltage
    assert resolved.capacity_ah == pytest.approx(100.0)
    assert resolved.full_charge_voltage == pytest.approx(14.4 * scale)
    assert resolved.cutoff_voltage == pytest.approx(10.8 * scale)
    assert resolved.charge_efficiency == pytest.approx(0.85)
    assert resolved.tail_current_amps == pytest.approx(2.5 * scale)


@pytest.mark.parametrize(
    ("chemistry", "nominal_voltage", "full", "cutoff", "efficiency", "tail"),
    [
        (BatteryChemistry.LIFEPO4, 12, 14.4, 11.2, 0.95, 2.0),
        (BatteryChemistry.LIFEPO4, 24, 28.8, 22.4, 0.95, 4.0),
        (BatteryChemistry.AGM, 48, 57.6, 43.2, 0.85, 10.0),
        (BatteryChemistry.GEL, 48, 56.4, 43.2, 0.85, 10.0),
        (BatteryChemistry.LI_ION, 24, 25.2, 19.2, 0.94, 4.0),
        (BatteryChemistry.LI_ION, 48, 50.4, 38.4, 0.94, 8.0),
    ],
)
def test_resolve_profile_scales_chemistry_defaults_from_explicit_nominal_voltage(
    chemistry: BatteryChemistry,
    nominal_voltage: int,
    full: float,
    cutoff: float,
    efficiency: float,
    tail: float,
) -> None:
    profile = BatteryProfile(chemistry=chemistry, nominal_voltage=nominal_voltage)

    # The explicit 48 V rating must win over an observed 12 V reading.
    resolved = SoCEngine.resolve_profile(profile, 12.8)

    assert resolved.chemistry is chemistry
    assert resolved.nominal_voltage == nominal_voltage
    assert resolved.capacity_ah == pytest.approx(100.0)
    assert resolved.full_charge_voltage == pytest.approx(full)
    assert resolved.cutoff_voltage == pytest.approx(cutoff)
    assert resolved.charge_efficiency == pytest.approx(efficiency)
    assert resolved.tail_current_amps == pytest.approx(tail)


def test_resolve_profile_respects_explicit_overrides() -> None:
    profile = BatteryProfile(
        chemistry=BatteryChemistry.LIFEPO4,
        nominal_voltage=48,
        capacity_ah=280.0,
        full_charge_voltage=56.8,
        cutoff_voltage=44.0,
        charge_efficiency=0.96,
        tail_current_amps=5.5,
    )

    resolved = SoCEngine.resolve_profile(profile, 12.8)

    assert resolved.chemistry is BatteryChemistry.LIFEPO4
    assert resolved.nominal_voltage == 48
    assert resolved.capacity_ah == 280.0
    assert resolved.full_charge_voltage == 56.8
    assert resolved.cutoff_voltage == 44.0
    assert resolved.charge_efficiency == 0.96
    assert resolved.tail_current_amps == 5.5


def test_estimate_ocv_soc_interpolates_and_clamps_for_12v_agm() -> None:
    profile = SoCEngine.resolve_profile(BatteryProfile(), 12.8)

    assert SoCEngine.estimate_ocv_soc(9.5, profile) == 0.0
    assert SoCEngine.estimate_ocv_soc(10.5, profile) == 0.0
    assert SoCEngine.estimate_ocv_soc(11.55, profile) == pytest.approx(15.0)
    assert SoCEngine.estimate_ocv_soc(12.05, profile) == pytest.approx(50.0)
    assert SoCEngine.estimate_ocv_soc(12.7, profile) == pytest.approx(95.0)
    assert SoCEngine.estimate_ocv_soc(12.8, profile) == 100.0
    assert SoCEngine.estimate_ocv_soc(15.0, profile) == 100.0


@pytest.mark.parametrize(
    ("chemistry", "voltage", "expected_soc"),
    [
        (BatteryChemistry.LIFEPO4, 13.0, 50.0),
        (BatteryChemistry.LIFEPO4, 13.6, 100.0),
        (BatteryChemistry.GEL, 12.0, 50.0),
        (BatteryChemistry.LI_ION, 11.35, 50.0),
    ],
)
def test_estimate_ocv_soc_uses_chemistry_specific_curves(
    chemistry: BatteryChemistry,
    voltage: float,
    expected_soc: float,
) -> None:
    profile = SoCEngine.resolve_profile(
        BatteryProfile(chemistry=chemistry, nominal_voltage=12),
        12.8,
    )

    assert SoCEngine.estimate_ocv_soc(voltage, profile) == pytest.approx(expected_soc)


def test_estimate_ocv_soc_scales_curve_for_higher_nominal_voltages() -> None:
    profile_48v = SoCEngine.resolve_profile(BatteryProfile(nominal_voltage=48), 51.2)

    assert SoCEngine.estimate_ocv_soc(46.2, profile_48v) == pytest.approx(15.0)
    assert SoCEngine.estimate_ocv_soc(48.2, profile_48v) == pytest.approx(50.0)
    assert SoCEngine.estimate_ocv_soc(51.2, profile_48v) == 100.0
    assert SoCEngine.estimate_ocv_soc(40.0, profile_48v) == 0.0


def test_update_without_previous_initializes_from_ocv() -> None:
    snapshot = _snapshot(
        timestamp=BASE_TIME,
        battery_voltage=12.05,
        battery_current=-4.0,
    )

    state = SoCEngine.update(None, snapshot, BatteryProfile())

    # Discharging current raises the IR-compensated voltage from 12.05 V to
    # 12.13 V (0.02 ohm * 4 A), which interpolates to ~55.33 % on the AGM curve.
    assert state.soc_percent == pytest.approx(50.0 + (0.08 / 0.15) * 10.0)
    assert state.method == "ocv_init"
    assert state.last_timestamp == BASE_TIME
    assert state.last_voltage == 12.05
    assert state.last_current == -4.0


def test_update_coulomb_counts_steady_discharge() -> None:
    profile = BatteryProfile(
        chemistry=BatteryChemistry.AGM,
        nominal_voltage=12,
        capacity_ah=100.0,
    )
    previous = _state(
        soc_percent=50.0,
        last_timestamp=BASE_TIME,
        last_voltage=12.05,
        last_current=-10.0,
    )
    snapshot = _snapshot(
        timestamp=BASE_TIME + timedelta(minutes=30),
        battery_voltage=12.0,
        battery_current=-10.0,
    )

    state = SoCEngine.update(previous, snapshot, profile)

    # 10 A for 0.5 h removes 5 Ah from a 100 Ah battery: -5 percentage points.
    assert state.soc_percent == pytest.approx(45.0)
    assert state.method == "coulomb"
    assert state.last_timestamp == snapshot.timestamp
    assert state.last_voltage == 12.0
    assert state.last_current == -10.0


def test_update_coulomb_counting_uses_trapezoidal_average_current() -> None:
    profile = BatteryProfile(
        chemistry=BatteryChemistry.AGM,
        nominal_voltage=12,
        capacity_ah=100.0,
    )
    previous = _state(
        soc_percent=50.0,
        last_timestamp=BASE_TIME,
        last_voltage=12.1,
        last_current=-10.0,
    )
    snapshot = _snapshot(
        timestamp=BASE_TIME + timedelta(minutes=30),
        battery_voltage=11.95,
        battery_current=-20.0,
    )

    state = SoCEngine.update(previous, snapshot, profile)

    # Average current is -15 A for 0.5 h, so 7.5 Ah leaves a 100 Ah battery.
    assert state.soc_percent == pytest.approx(42.5)
    assert state.method == "coulomb"


def test_update_charge_applies_charge_efficiency() -> None:
    profile = BatteryProfile(
        chemistry=BatteryChemistry.LIFEPO4,
        nominal_voltage=12,
        capacity_ah=100.0,
    )
    previous = _state(
        soc_percent=50.0,
        last_timestamp=BASE_TIME,
        last_voltage=13.2,
        last_current=10.0,
    )
    snapshot = _snapshot(
        timestamp=BASE_TIME + timedelta(minutes=30),
        battery_voltage=13.3,
        battery_current=10.0,
    )

    state = SoCEngine.update(previous, snapshot, profile)

    # LIFEPO4 default efficiency is 0.95: 5 Ah * 0.95 = +4.75 percentage points.
    assert state.soc_percent == pytest.approx(54.75)
    assert state.method == "coulomb"


def test_update_clamps_soc_to_zero_and_one_hundred() -> None:
    profile = BatteryProfile(
        chemistry=BatteryChemistry.AGM,
        nominal_voltage=12,
        capacity_ah=100.0,
    )
    empty_previous = _state(
        soc_percent=2.0,
        last_timestamp=BASE_TIME,
        last_voltage=11.0,
        last_current=-100.0,
    )
    empty_snapshot = _snapshot(
        timestamp=BASE_TIME + timedelta(minutes=30),
        battery_voltage=10.6,
        battery_current=-100.0,
    )
    full_previous = _state(
        soc_percent=98.0,
        last_timestamp=BASE_TIME,
        last_voltage=14.2,
        last_current=100.0,
    )
    full_snapshot = _snapshot(
        timestamp=BASE_TIME + timedelta(minutes=30),
        battery_voltage=14.3,
        battery_current=100.0,
    )

    empty_state = SoCEngine.update(empty_previous, empty_snapshot, profile)
    full_state = SoCEngine.update(full_previous, full_snapshot, profile)

    assert empty_state.soc_percent == 0.0
    assert empty_state.method == "coulomb"
    # Below the full-charge voltage threshold, clamping does not calibrate.
    assert full_state.soc_percent == 100.0
    assert full_state.method == "coulomb"


def test_update_top_charge_snaps_to_100_percent_and_marks_full_calibration() -> None:
    profile = BatteryProfile()  # AGM 12 V: full 14.4 V, tail 2.5 A.
    previous = _state(
        soc_percent=82.0,
        last_timestamp=BASE_TIME,
        last_voltage=14.2,
        last_current=8.0,
    )
    snapshot = _snapshot(
        timestamp=BASE_TIME + timedelta(minutes=10),
        battery_voltage=14.4,
        battery_current=1.5,
    )

    state = SoCEngine.update(previous, snapshot, profile)

    assert state.soc_percent == 100.0
    assert state.method == "full_calibration"
    assert state.last_timestamp == snapshot.timestamp
    assert state.last_voltage == 14.4
    assert state.last_current == 1.5


@pytest.mark.parametrize(
    ("voltage", "current", "calibrates"),
    [
        (14.4, 0.0, True),
        (14.5, 2.5, True),
        (14.39, 1.0, False),
        (14.4, -0.1, False),
        (14.4, 2.51, False),
    ],
)
def test_update_top_charge_calibration_boundaries(
    voltage: float,
    current: float,
    calibrates: bool,
) -> None:
    profile = BatteryProfile()  # AGM 12 V: full 14.4 V, tail 2.5 A.
    previous = _state(
        soc_percent=82.0,
        last_timestamp=BASE_TIME,
        last_voltage=14.2,
        last_current=current,
    )
    snapshot = _snapshot(
        timestamp=BASE_TIME + timedelta(minutes=1),
        battery_voltage=voltage,
        battery_current=current,
    )

    state = SoCEngine.update(previous, snapshot, profile)

    if calibrates:
        assert state.soc_percent == 100.0
        assert state.method == "full_calibration"
    else:
        assert state.soc_percent < 100.0
        assert state.method == "coulomb"


@pytest.mark.parametrize("offset_seconds", [0, -1, -3600])
def test_update_ignores_duplicate_and_out_of_order_timestamps(offset_seconds: int) -> None:
    previous = _state(
        soc_percent=42.0,
        last_timestamp=BASE_TIME,
        last_voltage=12.0,
        last_current=-5.0,
    )
    snapshot = _snapshot(
        timestamp=BASE_TIME + timedelta(seconds=offset_seconds),
        battery_voltage=14.6,
        battery_current=1.0,
    )

    state = SoCEngine.update(previous, snapshot, BatteryProfile())

    assert state is previous


def test_update_reanchors_from_ocv_after_large_gap() -> None:
    profile = BatteryProfile(chemistry=BatteryChemistry.LIFEPO4, nominal_voltage=12)
    previous = _state(
        soc_percent=80.0,
        last_timestamp=BASE_TIME,
        last_voltage=13.3,
        last_current=-20.0,
    )
    snapshot = _snapshot(
        timestamp=BASE_TIME + timedelta(seconds=DEFAULT_MAX_GAP_SECONDS + 1),
        battery_voltage=13.0,
        battery_current=-20.0,
    )

    state = SoCEngine.update(previous, snapshot, profile)

    # LIFEPO4 12 V 100 Ah has 0.01 ohm IR; -20 A lifts 13.0 V to 13.2 V (70 %).
    assert state.method == "ocv_init"
    assert state.soc_percent == pytest.approx(70.0)
    assert state.last_timestamp == snapshot.timestamp
    assert state.last_voltage == 13.0
    assert state.last_current == -20.0


def test_update_integrates_at_exact_max_gap_boundary() -> None:
    profile = BatteryProfile(
        chemistry=BatteryChemistry.AGM,
        nominal_voltage=12,
        capacity_ah=100.0,
    )
    previous = _state(
        soc_percent=50.0,
        last_timestamp=BASE_TIME,
        last_voltage=12.0,
        last_current=-10.0,
    )
    snapshot = _snapshot(
        timestamp=BASE_TIME + timedelta(seconds=DEFAULT_MAX_GAP_SECONDS),
        battery_voltage=12.0,
        battery_current=-10.0,
    )

    state = SoCEngine.update(previous, snapshot, profile)

    assert state.soc_percent == pytest.approx(45.0)
    assert state.method == "coulomb"


def test_update_accepts_custom_max_gap_seconds() -> None:
    profile = BatteryProfile(
        chemistry=BatteryChemistry.AGM,
        nominal_voltage=12,
        capacity_ah=100.0,
    )
    previous = _state(
        soc_percent=50.0,
        last_timestamp=BASE_TIME,
        last_voltage=12.05,
        last_current=-10.0,
    )
    snapshot = _snapshot(
        timestamp=BASE_TIME + timedelta(seconds=120),
        battery_voltage=12.05,
        battery_current=-10.0,
    )

    state = SoCEngine.update(previous, snapshot, profile, max_gap_seconds=60.0)

    # AGM 12 V 100 Ah: -10 A * 0.02 ohm raises 12.05 V to 12.25 V (65 %).
    assert state.method == "ocv_init"
    assert state.soc_percent == pytest.approx(65.0)
    assert state.last_timestamp == snapshot.timestamp


@pytest.mark.parametrize(
    ("chemistry", "nominal_voltage", "capacity_ah", "expected_ohms"),
    [
        (BatteryChemistry.AGM, 12, 100.0, 0.02),
        (BatteryChemistry.GEL, 12, 100.0, 0.02),
        (BatteryChemistry.LIFEPO4, 12, 100.0, 0.01),
        (BatteryChemistry.LI_ION, 12, 100.0, 0.01),
        (BatteryChemistry.AGM, 24, 100.0, 0.04),
        (BatteryChemistry.LIFEPO4, 24, 200.0, 0.01),
        (BatteryChemistry.AGM, 48, 100.0, 0.08),
        (BatteryChemistry.AGM, 48, 200.0, 0.04),
        (BatteryChemistry.AGM, 48, 400.0, 0.02),
    ],
)
def test_resolve_profile_internal_resistance_defaults_scale_with_voltage_and_capacity(
    chemistry: BatteryChemistry,
    nominal_voltage: NominalVoltage,
    capacity_ah: float,
    expected_ohms: float,
) -> None:
    resolved = SoCEngine.resolve_profile(
        BatteryProfile(
            chemistry=chemistry,
            nominal_voltage=nominal_voltage,
            capacity_ah=capacity_ah,
        ),
        12.8,
    )

    assert resolved.internal_resistance_ohms == pytest.approx(expected_ohms)


def test_capacity_scaling_halves_internal_resistance_for_200ah_bank() -> None:
    profile_100 = SoCEngine.resolve_profile(
        BatteryProfile(chemistry=BatteryChemistry.LIFEPO4, nominal_voltage=24, capacity_ah=100.0),
        25.6,
    )
    profile_200 = SoCEngine.resolve_profile(
        BatteryProfile(chemistry=BatteryChemistry.LIFEPO4, nominal_voltage=24, capacity_ah=200.0),
        25.6,
    )

    assert profile_100.internal_resistance_ohms == pytest.approx(0.02)
    assert profile_200.internal_resistance_ohms == pytest.approx(0.01)
    assert profile_200.internal_resistance_ohms == pytest.approx(
        profile_100.internal_resistance_ohms / 2.0
    )


def test_resolve_profile_respects_explicit_internal_resistance_override() -> None:
    resolved = SoCEngine.resolve_profile(
        BatteryProfile(
            chemistry=BatteryChemistry.AGM,
            nominal_voltage=12,
            capacity_ah=100.0,
            internal_resistance_ohms=0.05,
        ),
        12.8,
    )
    disabled = SoCEngine.resolve_profile(
        BatteryProfile(
            chemistry=BatteryChemistry.AGM,
            nominal_voltage=12,
            capacity_ah=100.0,
            internal_resistance_ohms=0.0,
        ),
        12.8,
    )

    assert resolved.internal_resistance_ohms == pytest.approx(0.05)
    assert disabled.internal_resistance_ohms == pytest.approx(0.0)


def test_compensate_voltage_for_ocv_lowers_charging_and_raises_discharging() -> None:
    profile = SoCEngine.resolve_profile(
        BatteryProfile(chemistry=BatteryChemistry.LIFEPO4, nominal_voltage=24, capacity_ah=200.0),
        25.6,
    )
    assert profile.internal_resistance_ohms == pytest.approx(0.01)

    resting = SoCEngine.compensate_voltage_for_ocv(27.0, 0.0, profile)
    charging = SoCEngine.compensate_voltage_for_ocv(27.0, 20.0, profile)
    discharging = SoCEngine.compensate_voltage_for_ocv(27.0, -20.0, profile)

    assert resting == pytest.approx(27.0)
    assert charging == pytest.approx(26.8)
    assert discharging == pytest.approx(27.2)
    assert charging < resting < discharging


def test_update_initial_ocv_compensates_loaded_voltage_before_lookup() -> None:
    profile = BatteryProfile(
        chemistry=BatteryChemistry.LIFEPO4,
        nominal_voltage=24,
        capacity_ah=200.0,
    )
    # Raw 27.3 V reads 100 % on the resting curve. At +20 A the 0.01 ohm
    # compensation drops it to 27.1 V (97.5 %), below the active-charge guard.
    charging = SoCEngine.update(
        None,
        _snapshot(battery_voltage=27.3, battery_current=20.0),
        profile,
    )
    discharging = SoCEngine.update(
        None,
        _snapshot(battery_voltage=26.6, battery_current=-20.0),
        profile,
    )

    assert charging.method == "ocv_init"
    assert charging.soc_percent == pytest.approx(97.5)
    # -20 A * 0.01 ohm raises 26.6 V to 26.8 V (90 % on the LIFEPO4 24 V curve).
    assert discharging.method == "ocv_init"
    assert discharging.soc_percent == pytest.approx(90.0)


def test_update_active_charge_guard_caps_initial_ocv_at_95_percent() -> None:
    profile = BatteryProfile(
        chemistry=BatteryChemistry.LIFEPO4,
        nominal_voltage=24,
        capacity_ah=100.0,
    )
    # 27.6 V at +20 A compensates to 27.2 V (100 % OCV) with 20 A > 4 A tail.
    state = SoCEngine.update(
        None,
        _snapshot(battery_voltage=27.6, battery_current=20.0),
        profile,
    )

    assert state.method == "ocv_init"
    assert state.soc_percent == pytest.approx(95.0)


def test_update_active_charge_guard_applies_after_large_gap_reanchor() -> None:
    profile = BatteryProfile(
        chemistry=BatteryChemistry.LIFEPO4,
        nominal_voltage=24,
        capacity_ah=100.0,
    )
    previous = _state(
        soc_percent=90.0,
        last_timestamp=BASE_TIME,
        last_voltage=27.0,
        last_current=20.0,
    )
    snapshot = _snapshot(
        timestamp=BASE_TIME + timedelta(seconds=DEFAULT_MAX_GAP_SECONDS + 60),
        battery_voltage=27.6,
        battery_current=20.0,
    )

    state = SoCEngine.update(previous, snapshot, profile)

    assert state.method == "ocv_init"
    assert state.soc_percent == pytest.approx(95.0)


def test_update_active_charge_guard_allows_tail_current_or_lower_ocv() -> None:
    profile = BatteryProfile(
        chemistry=BatteryChemistry.LIFEPO4,
        nominal_voltage=24,
        capacity_ah=100.0,
    )
    # 2 A is inside the 4 A tail window, so a full resting voltage may read 100 %.
    at_tail = SoCEngine.update(
        None,
        _snapshot(battery_voltage=27.24, battery_current=2.0),
        profile,
    )
    # 20 A > tail, but compensated OCV (26.0 V) is well below 99 %.
    below_guard = SoCEngine.update(
        None,
        _snapshot(battery_voltage=26.4, battery_current=20.0),
        profile,
    )

    assert at_tail.method == "ocv_init"
    assert at_tail.soc_percent == pytest.approx(100.0)
    assert below_guard.method == "ocv_init"
    assert below_guard.soc_percent < 99.0


def test_manual_calibration_is_a_valid_soc_state_method() -> None:
    state = SoCState(
        soc_percent=42.0,
        last_timestamp=BASE_TIME,
        last_voltage=12.8,
        last_current=0.0,
        method="manual_calibration",
    )

    assert state.method == "manual_calibration"


def test_estimate_runtime_hours_discharging_reserve_and_idle_cases() -> None:
    profile = _resolved_48v_lifepo4(capacity_ah=200.0)

    assert SoCEngine.estimate_runtime_hours(80.0, -20.0, profile) == pytest.approx(8.0)
    assert SoCEngine.estimate_runtime_hours(
        80.0,
        -20.0,
        profile,
        reserve_soc=30.0,
    ) == pytest.approx(5.0)
    assert SoCEngine.estimate_runtime_hours(80.0, 5.0, profile) is None
    assert SoCEngine.estimate_runtime_hours(80.0, 0.0, profile) is None
    assert SoCEngine.estimate_runtime_hours(80.0, -0.05, profile) is None
    assert SoCEngine.estimate_runtime_hours(80.0, -0.06, profile) is not None
    assert SoCEngine.estimate_runtime_hours(30.0, -10.0, profile, reserve_soc=30.0) is None
    assert SoCEngine.estimate_runtime_hours(20.0, -10.0, profile, reserve_soc=30.0) is None


def test_estimate_charge_minutes_uses_capacity_and_efficiency() -> None:
    profile = _resolved_48v_lifepo4(capacity_ah=200.0)
    assert SoCEngine.estimate_charge_minutes(80.0, 20.0, profile) == pytest.approx(
        (200.0 * 0.2 / (20.0 * 0.95)) * 60.0
    )
    assert SoCEngine.estimate_charge_minutes(80.0, 1.0, profile) is not None


@pytest.mark.parametrize(
    ("soc", "current"),
    [
        (None, 10.0),
        (50.0, 0.99),
        (50.0, 0.0),
        (50.0, -10.0),
        (99.5, 10.0),
        (100.0, 10.0),
        (-1.0, 10.0),
        (float("nan"), 10.0),
        (50.0, float("inf")),
    ],
)
def test_estimate_charge_minutes_requires_valid_active_charging(
    soc: float | None, current: float
) -> None:
    assert SoCEngine.estimate_charge_minutes(soc, current, _resolved_48v_lifepo4()) is None


@pytest.mark.parametrize("capacity", [0.0, -1.0, float("inf"), float("nan")])
def test_estimate_charge_minutes_rejects_invalid_capacity(capacity: float) -> None:
    # Simulate a malformed profile even though normal profile construction rejects zero.
    profile = cast(
        ResolvedBatteryProfile, SimpleNamespace(capacity_ah=capacity, charge_efficiency=0.95)
    )
    assert SoCEngine.estimate_charge_minutes(50.0, 10.0, profile) is None


def test_estimate_charge_minutes_rejects_excessive_eta() -> None:
    assert SoCEngine.estimate_charge_minutes(0.0, 1.0, _resolved_48v_lifepo4(10000.0)) is None


@pytest.mark.parametrize("efficiency", [0.0, -1.0, 1.1, float("inf"), float("nan")])
def test_estimate_charge_minutes_rejects_invalid_efficiency(efficiency: float) -> None:
    profile = cast(
        ResolvedBatteryProfile, SimpleNamespace(capacity_ah=100.0, charge_efficiency=efficiency)
    )
    assert SoCEngine.estimate_charge_minutes(50.0, 10.0, profile) is None


def test_soc_state_is_immutable_and_normalizes_timestamp_to_utc() -> None:
    non_utc = datetime(2025, 1, 1, 14, 0, tzinfo=timezone(timedelta(hours=2)))
    state = SoCState(
        soc_percent=50.0,
        last_timestamp=non_utc,
        last_voltage=12.0,
        last_current=0.0,
        method="coulomb",
    )

    assert state.last_timestamp == BASE_TIME
    assert state.last_timestamp.tzinfo is UTC

    with pytest.raises(FrozenInstanceError):
        state.soc_percent = 10.0
