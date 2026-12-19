"""Tests for telemetry-derived battery diagnostics."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.diagnostics import DiagnosticsEngine, DiagnosticsSample
from app.domain.telemetry import BatteryChemistry, BatteryProfile

BASE_TIME = datetime(2026, 1, 1, tzinfo=UTC)
PROFILE = BatteryProfile(
    chemistry=BatteryChemistry.LIFEPO4,
    nominal_voltage=12,
    capacity_ah=100.0,
    charge_efficiency=0.8,
    internal_resistance_ohms=0.02,
)


def _sample(
    offset_seconds: int = 0,
    *,
    voltage: float = 12.0,
    current: float = 0.0,
    calc_soc: float | None = 50.0,
    raw_soc: float | None = 50.0,
    method: str | None = "coulomb",
) -> DiagnosticsSample:
    return DiagnosticsSample(
        timestamp=BASE_TIME + timedelta(seconds=offset_seconds),
        battery_voltage=voltage,
        battery_current=current,
        calc_soc=calc_soc,
        raw_soc=raw_soc,
        soc_method=method,
    )


def test_empty_and_single_sample_reports_are_safe() -> None:
    empty = DiagnosticsEngine.analyze("device-1", [], PROFILE)
    assert empty.sample_count == 0
    assert empty.window_start is None
    assert empty.soc_comparison.confidence == "low"
    assert empty.health.efc_cycles == 0.0
    assert empty.health.soh_percent is None

    single = DiagnosticsEngine.analyze("device-1", [_sample()], PROFILE)
    assert single.sample_count == 1
    assert single.soc_comparison.confidence == "low"
    assert single.health.ir_sample_count == 0


def test_duplicate_timestamps_do_not_integrate_or_crash() -> None:
    report = DiagnosticsEngine.analyze(
        "device-1",
        [
            _sample(current=10.0, calc_soc=50.0, method="manual_calibration"),
            _sample(current=10.0, calc_soc=60.0),
        ],
        PROFILE,
    )

    assert report.sample_count == 2
    assert report.soc_comparison.energy_wh_soc == pytest.approx(50.0)
    assert report.health.total_discharged_ah == 0.0
    assert report.health.total_charged_ah == 0.0


def test_energy_wh_replay_applies_charge_efficiency_and_discharge() -> None:
    report = DiagnosticsEngine.analyze(
        "device-1",
        [
            _sample(current=10.0, calc_soc=50.0, method="manual_calibration"),
            _sample(3600, current=10.0, calc_soc=50.0),
            _sample(7200, current=-10.0, calc_soc=50.0),
            _sample(10800, current=-10.0, calc_soc=50.0),
        ],
        PROFILE,
        max_gap_seconds=3600.0,
    )

    assert report.soc_comparison.energy_wh_soc == pytest.approx(48.0)


def test_energy_wh_replay_skips_large_gaps() -> None:
    report = DiagnosticsEngine.analyze(
        "device-1",
        [
            _sample(current=10.0, calc_soc=50.0, method="manual_calibration"),
            _sample(3601, current=10.0, calc_soc=50.0),
        ],
        PROFILE,
        max_gap_seconds=1800.0,
    )

    assert report.soc_comparison.energy_wh_soc == pytest.approx(50.0)
    assert report.health.total_discharged_ah == 0.0


def test_health_counts_amp_hours_and_equivalent_full_cycles() -> None:
    report = DiagnosticsEngine.analyze(
        "device-1",
        [
            _sample(current=-10.0),
            _sample(3600, current=-10.0),
            _sample(7200, current=10.0),
            _sample(10800, current=10.0),
        ],
        PROFILE,
        max_gap_seconds=3600.0,
    )

    assert report.health.total_discharged_ah == pytest.approx(10.0)
    assert report.health.total_charged_ah == pytest.approx(10.0)
    assert report.health.efc_cycles == pytest.approx(0.1)


def test_internal_resistance_uses_median_and_rejects_outlier() -> None:
    report = DiagnosticsEngine.analyze(
        "device-1",
        [
            _sample(current=0.0, voltage=12.0),
            _sample(60, current=10.0, voltage=12.2),
            _sample(120, current=20.0, voltage=12.5),
            _sample(180, current=30.0, voltage=17.5),
        ],
        PROFILE,
        max_gap_seconds=3600.0,
    )

    assert report.health.estimated_ir_ohms == pytest.approx(0.025)
    assert report.health.ir_sample_count == 2


def test_confidence_classification_uses_spread_and_calibration_age() -> None:
    anchor = _sample(
        voltage=13.2,
        current=0.0,
        calc_soc=70.0,
        raw_soc=70.0,
        method="manual_calibration",
    )
    latest = _sample(3600, voltage=13.2, current=0.0, calc_soc=70.0, raw_soc=70.0)

    high = DiagnosticsEngine.analyze(
        "device-1",
        [anchor, latest],
        PROFILE,
        as_of=BASE_TIME + timedelta(hours=24),
    )
    medium = DiagnosticsEngine.analyze(
        "device-1",
        [anchor, latest],
        PROFILE,
        as_of=BASE_TIME + timedelta(days=5),
    )
    low = DiagnosticsEngine.analyze(
        "device-1",
        [_sample(), _sample(3600)],
        PROFILE,
    )

    assert high.soc_comparison.confidence == "high"
    assert medium.soc_comparison.confidence == "medium"
    assert low.soc_comparison.confidence == "low"


def test_soh_remains_unavailable_without_a_deep_discharge_segment() -> None:
    report = DiagnosticsEngine.analyze(
        "device-1",
        [
            _sample(current=-10.0, calc_soc=50.0),
            _sample(3600, current=-10.0, calc_soc=45.0),
        ],
        PROFILE,
        max_gap_seconds=3600.0,
    )

    assert report.health.soh_percent is None
    assert report.health.soh_status == "insufficient_discharge_data"
    assert "25% SoC" in report.health.note


def test_soh_estimates_capacity_from_deep_continuous_discharge() -> None:
    report = DiagnosticsEngine.analyze(
        "device-1",
        [
            _sample(current=-25.0, calc_soc=80.0, method="manual_calibration"),
            _sample(3600, current=-25.0, calc_soc=55.0),
        ],
        PROFILE,
        max_gap_seconds=3600.0,
    )

    assert report.health.soh_status == "estimated"
    assert report.health.soh_percent == pytest.approx(100.0)
