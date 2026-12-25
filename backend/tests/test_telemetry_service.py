"""Tests for the telemetry ingestion service and provider polling wrapper."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI

from app import main
from app.db.models import BatteryProfile as BatteryProfileModel
from app.db.models import Device, DeviceEvent
from app.domain.telemetry import InverterMode, TelemetrySnapshot
from app.providers.base import BaseInverterProvider, ProviderAuthenticationError
from app.providers.mock import MockInverterProvider
from app.providers.registry import ProviderRegistry, build_default_registry
from app.services.telemetry import TelemetryService
from tests.fakes import FakeAsyncSession, FakeDatabase

BASE_TIME = datetime(2025, 2, 1, 12, 0, tzinfo=UTC)


def _make_snapshot(
    *,
    timestamp: datetime,
    voltage: float = 12.05,
    current: float = -10.0,
    mode: InverterMode = InverterMode.GRID,
    raw_payload: dict[str, object] | None = None,
    provider: str = "mock",
    load_watts: float | None = None,
) -> TelemetrySnapshot:
    return TelemetrySnapshot(
        device_id="test-device-001",
        provider=provider,
        timestamp=timestamp,
        is_online=True,
        load_watts=load_watts,
        battery_voltage=voltage,
        battery_current=current,
        mode=mode,
        raw_payload=raw_payload if raw_payload is not None else {"source": "test"},
    )


async def _create_device(
    session: FakeAsyncSession,
    *,
    provider: str = "mock",
    external_device_id: str = "mock-inverter-001",
    chemistry: str = "agm",
    nominal_voltage: int | None = 12,
    capacity_ah: float | None = 100.0,
) -> Device:
    device = Device(
        external_device_id=external_device_id,
        provider=provider,
        name="Test Inverter",
        model="VP-TEST",
        serial_number="SN-001",
        is_active=True,
    )
    device.battery_profile = BatteryProfileModel(
        chemistry=chemistry,
        nominal_voltage=nominal_voltage,
        capacity_ah=capacity_ah,
    )
    session.add(device)
    await session.flush()
    return device


async def test_first_sample_initializes_soc_from_ocv() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session)
    service = TelemetryService()
    snapshot = _make_snapshot(
        timestamp=BASE_TIME,
        voltage=12.05,
        current=-5.0,
        raw_payload={"raw": {"voltage": 12.05}},
    )

    result = await service.ingest_snapshot(session, device, snapshot)

    assert result.soc_state.method == "ocv_init"
    assert result.sample.id is not None
    # -5 A * 0.02 ohm raises 12.05 V to 12.15 V -> 56.67 % on the AGM curve.
    initial_soc = 50.0 + ((12.15 - 12.05) / (12.2 - 12.05)) * 10.0
    assert result.sample.calc_soc == pytest.approx(initial_soc)
    assert result.sample.soc_method == "ocv_init"
    assert result.sample.raw_payload == {"raw": {"voltage": 12.05}}
    assert result.sample.soc_method == result.soc_state.method
    assert result.runtime_hours == pytest.approx(initial_soc / 5.0)
    assert result.events == []
    assert db.state.telemetry_samples == [result.sample]


async def test_subsequent_sample_uses_coulomb_counting() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session)
    service = TelemetryService()

    first = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME,
            voltage=12.05,
            current=-10.0,
        ),
    )
    assert first.soc_state.method == "ocv_init"
    # -10 A * 0.02 ohm raises 12.05 V to 12.25 V -> 65 % on the AGM curve.
    assert first.sample.calc_soc == pytest.approx(65.0)

    second_snapshot = _make_snapshot(
        timestamp=BASE_TIME + timedelta(minutes=10),
        voltage=12.0,
        current=-10.0,
    )
    second = await service.ingest_snapshot(session, device, second_snapshot)

    # 10 A for 10 minutes removes 1.6667 Ah from a 100 Ah battery.
    assert second.soc_state.method == "coulomb"
    assert second.sample.calc_soc == pytest.approx(65.0 - (10.0 * (600.0 / 3600.0)))
    assert second.sample.soc_method == "coulomb"
    assert len(db.state.telemetry_samples) == 2


async def test_grid_transitions_emit_once_and_do_not_spam() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, chemistry="agm", nominal_voltage=12)
    service = TelemetryService()

    initial = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME,
            voltage=12.8,
            current=0.0,
            mode=InverterMode.GRID,
        ),
    )
    assert initial.events == []

    grid_lost = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=1),
            voltage=12.7,
            current=0.0,
            mode=InverterMode.BATTERY,
        ),
    )
    assert [event.event_type for event in grid_lost.events] == ["grid_lost"]
    assert grid_lost.events[0].severity == "warning"
    assert grid_lost.events[0].metadata_json == {
        "previous_mode": "grid",
        "mode": "battery",
    }

    repeated_battery = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=2),
            voltage=12.7,
            current=0.0,
            mode=InverterMode.BATTERY,
        ),
    )
    assert repeated_battery.events == []

    grid_restored = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=3),
            voltage=12.7,
            current=0.0,
            mode=InverterMode.GRID,
        ),
    )
    assert [event.event_type for event in grid_restored.events] == ["grid_restored"]
    assert grid_restored.events[0].severity == "info"
    metadata = grid_restored.events[0].metadata_json
    assert metadata is not None
    assert metadata["outage_seconds"] == pytest.approx(120.0)
    assert metadata["calc_soc"] == pytest.approx(grid_restored.sample.calc_soc)

    repeated_grid = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=4),
            voltage=12.7,
            current=0.0,
            mode=InverterMode.GRID,
        ),
    )
    assert repeated_grid.events == []

    event_types = [event.event_type for event in db.state.device_events]
    assert event_types == ["grid_lost", "grid_restored"]


async def test_bypass_to_battery_emits_grid_lost_and_battery_to_bypass_emits_restored() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, nominal_voltage=12)
    service = TelemetryService()

    await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME,
            voltage=12.8,
            current=0.0,
            mode=InverterMode.BYPASS,
        ),
    )
    lost = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=1),
            voltage=12.7,
            current=0.0,
            mode=InverterMode.BATTERY,
        ),
    )
    restored = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=2),
            voltage=12.7,
            current=0.0,
            mode=InverterMode.BYPASS,
        ),
    )

    assert [event.event_type for event in lost.events] == ["grid_lost"]
    assert [event.event_type for event in restored.events] == ["grid_restored"]


async def test_soc_calibration_emits_once_when_entering_full_calibration() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, chemistry="agm", nominal_voltage=12)
    service = TelemetryService()

    initial = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME,
            voltage=14.2,
            current=8.0,
            mode=InverterMode.GRID,
        ),
    )
    assert initial.soc_state.method == "ocv_init"
    assert initial.events == []

    calibrated = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=5),
            voltage=14.4,
            current=1.0,
            mode=InverterMode.GRID,
        ),
    )
    assert calibrated.soc_state.method == "full_calibration"
    assert calibrated.sample.calc_soc == 100.0
    assert [event.event_type for event in calibrated.events] == ["soc_calibrated"]
    assert calibrated.events[0].severity == "info"
    assert calibrated.events[0].metadata_json == {
        "soc_percent": 100.0,
        "method": "full_calibration",
    }

    repeated = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=10),
            voltage=14.4,
            current=1.0,
            mode=InverterMode.GRID,
        ),
    )
    assert repeated.soc_state.method == "full_calibration"
    assert repeated.events == []


async def test_low_battery_event_emits_on_crossing_and_does_not_spam() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, chemistry="agm", nominal_voltage=12)
    service = TelemetryService(low_battery_soc_threshold=20.0)

    # First sample is already low: OCV at 11.5 V AGM is ~12.5 %, so alert once.
    first = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME,
            voltage=11.5,
            current=0.0,
            mode=InverterMode.BATTERY,
        ),
    )
    assert first.sample.calc_soc is not None
    assert first.sample.calc_soc <= 20.0
    assert [event.event_type for event in first.events] == ["low_battery"]
    assert first.events[0].severity == "critical"

    still_low = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=10),
            voltage=11.45,
            current=0.0,
            mode=InverterMode.BATTERY,
        ),
    )
    assert still_low.sample.calc_soc is not None
    assert still_low.sample.calc_soc <= 20.0
    assert still_low.events == []

    # Recover above threshold. Trapezoidal integration averages the previous
    # 0 A with 100 A over 30 min at 0.85 efficiency: +21.25 % -> 33.75 %.
    recovered = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=40),
            voltage=12.8,
            current=100.0,
            mode=InverterMode.GRID,
        ),
    )
    assert recovered.sample.calc_soc is not None
    assert recovered.sample.calc_soc == pytest.approx(33.75)
    assert [event.event_type for event in recovered.events] == ["grid_restored"]

    # Now discharge. Average of +100 A and -100 A is 0 for 30 min, so insert
    # a zero-current anchor before the discharge step.
    anchored = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=41),
            voltage=12.8,
            current=0.0,
            mode=InverterMode.GRID,
        ),
    )
    assert anchored.events == []

    # Discharge from 0 A to -100 A over 29 min: average -50 A -> -24.17 %.
    low_again = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=70),
            voltage=11.5,
            current=-100.0,
            mode=InverterMode.BATTERY,
        ),
    )
    assert low_again.sample.calc_soc is not None
    assert low_again.sample.calc_soc <= 20.0
    assert [event.event_type for event in low_again.events] == [
        "grid_lost",
        "low_battery",
    ]

    low_events = [event for event in db.state.device_events if event.event_type == "low_battery"]
    assert len(low_events) == 2


async def test_soc_threshold_hysteresis_events_and_rearm() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, chemistry="agm", nominal_voltage=12)
    service = TelemetryService(
        alert_soc_thresholds=(30.0, 20.0),
        alert_soc_hysteresis_pct=5.0,
    )

    async def ingest_v(voltage: float, minutes: int) -> list[str]:
        result = await service.ingest_snapshot(
            session,
            device,
            _make_snapshot(
                timestamp=BASE_TIME + timedelta(minutes=minutes),
                voltage=voltage,
                current=0.0,
                mode=InverterMode.GRID,
            ),
        )
        return [event.event_type for event in result.events]

    assert await ingest_v(12.45, 0) == []
    # OCV 11.78 V is ~28.7% SoC: crosses the upper 30% warning threshold.
    assert await ingest_v(11.78, 31) == ["low_battery"]
    upper = db.state.device_events[-1]
    assert upper.severity == "warning"
    assert upper.metadata_json is not None
    assert upper.metadata_json["threshold"] == pytest.approx(30.0)

    # 24.7% is between thresholds and must not repeat the 30% alert.
    assert await ingest_v(11.72, 62) == []
    # 33.3% is recovered but below 30% + 5% hysteresis, so it stays armed.
    assert await ingest_v(11.85, 93) == []
    assert await ingest_v(11.72, 124) == []
    # 45% clears the hysteresis band and re-arms the 30% threshold.
    assert await ingest_v(12.0, 155) == []
    # Dropping again re-fires the upper warning threshold.
    assert await ingest_v(11.72, 186) == ["low_battery"]
    assert db.state.device_events[-1].metadata_json is not None
    assert db.state.device_events[-1].metadata_json["threshold"] == pytest.approx(30.0)
    # Crossing the lowest threshold fires once as a critical alert.
    assert await ingest_v(11.6, 217) == ["low_battery"]
    critical = db.state.device_events[-1]
    assert critical.severity == "critical"
    assert critical.metadata_json is not None
    assert critical.metadata_json["threshold"] == pytest.approx(20.0)
    assert await ingest_v(11.6, 248) == []


async def test_high_discharge_alert_requires_sustained_window_and_rearms() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, chemistry="agm", nominal_voltage=12)
    service = TelemetryService(
        alert_high_discharge_amps=45.0,
        alert_high_discharge_seconds=180.0,
    )

    async def ingest(current: float, seconds: int) -> list[str]:
        result = await service.ingest_snapshot(
            session,
            device,
            _make_snapshot(
                timestamp=BASE_TIME + timedelta(seconds=seconds),
                voltage=12.45,
                current=current,
                mode=InverterMode.BATTERY,
            ),
        )
        return [event.event_type for event in result.events]

    assert await ingest(-50.0, 0) == []
    assert await ingest(-50.0, 60) == []
    assert await ingest(-50.0, 120) == []
    assert await ingest(-50.0, 180) == ["high_discharge"]
    alert = db.state.device_events[-1]
    assert alert.severity == "warning"
    assert alert.metadata_json is not None
    assert alert.metadata_json["discharge_amps"] == pytest.approx(50.0)
    assert await ingest(-50.0, 240) == []

    # Dropping into the hysteresis band (<= 40 A) re-arms the detector.
    assert await ingest(-35.0, 300) == []
    assert await ingest(-50.0, 360) == []
    assert await ingest(-50.0, 420) == []
    assert await ingest(-50.0, 540) == ["high_discharge"]


async def test_high_discharge_is_disabled_by_default() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, chemistry="agm", nominal_voltage=12)
    service = TelemetryService()
    assert service.alert_high_discharge_amps == 0.0

    await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME,
            voltage=12.45,
            current=-100.0,
            mode=InverterMode.BATTERY,
        ),
    )
    result = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=10),
            voltage=12.45,
            current=-100.0,
            mode=InverterMode.BATTERY,
        ),
    )
    assert [event.event_type for event in result.events] == []


async def test_telemetry_watchdog_alerts_once_and_emits_recovery() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, chemistry="agm", nominal_voltage=12)
    notifier = _RecordingNotifier()
    service = TelemetryService(
        notifier=notifier,
        telemetry_stale_seconds=900.0,
        clock=lambda: BASE_TIME + timedelta(seconds=1300),
    )

    await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME,
            voltage=12.8,
            current=0.0,
            mode=InverterMode.GRID,
        ),
    )

    assert (
        await service.check_telemetry_watchdog(
            session,
            device,
            now=BASE_TIME + timedelta(seconds=899),
        )
        == []
    )
    stale = await service.check_telemetry_watchdog(
        session,
        device,
        now=BASE_TIME + timedelta(seconds=900),
    )
    assert [event.event_type for event in stale] == ["telemetry_stale"]
    assert stale[0].severity == "warning"
    assert stale[0].metadata_json is not None
    assert stale[0].metadata_json["age_seconds"] == pytest.approx(900.0)

    assert (
        await service.check_telemetry_watchdog(
            session,
            device,
            now=BASE_TIME + timedelta(seconds=1200),
        )
        == []
    )
    assert notifier.events == [("Test Inverter", "telemetry_stale")]

    recovered = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(seconds=1300),
            voltage=12.8,
            current=0.0,
            mode=InverterMode.GRID,
        ),
    )
    assert [event.event_type for event in recovered.events] == ["telemetry_recovered"]
    assert notifier.events == [
        ("Test Inverter", "telemetry_stale"),
        ("Test Inverter", "telemetry_recovered"),
    ]
    assert (
        await service.check_telemetry_watchdog(
            session,
            device,
            now=BASE_TIME + timedelta(seconds=1400),
        )
        == []
    )

    stale_again = await service.check_telemetry_watchdog(
        session,
        device,
        now=BASE_TIME + timedelta(seconds=2200),
    )
    assert [event.event_type for event in stale_again] == ["telemetry_stale"]
    assert (
        await service.check_telemetry_watchdog(
            session,
            device,
            now=BASE_TIME + timedelta(seconds=2300),
        )
        == []
    )


async def test_cached_telemetry_does_not_clear_watchdog_until_fresh_sample() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session)
    now = BASE_TIME + timedelta(seconds=1200)
    notifier = _RecordingNotifier()
    service = TelemetryService(notifier=notifier, clock=lambda: now)

    await service.ingest_snapshot(session, device, _make_snapshot(timestamp=BASE_TIME))
    assert [
        event.event_type for event in await service.check_telemetry_watchdog(session, device)
    ] == ["telemetry_stale"]

    for timestamp in (BASE_TIME, BASE_TIME + timedelta(seconds=100)):
        result = await service.ingest_snapshot(session, device, _make_snapshot(timestamp=timestamp))
        assert "telemetry_recovered" not in [event.event_type for event in result.events]
        assert await service.check_telemetry_watchdog(session, device) == []

    result = await service.ingest_snapshot(session, device, _make_snapshot(timestamp=now))
    assert [event.event_type for event in result.events] == ["telemetry_recovered"]
    assert notifier.events == [
        ("Test Inverter", "telemetry_stale"),
        ("Test Inverter", "telemetry_recovered"),
    ]


async def test_cached_readings_do_not_extend_high_discharge_window() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session)
    now = BASE_TIME + timedelta(seconds=1200)
    service = TelemetryService(
        alert_high_discharge_amps=45.0,
        alert_high_discharge_seconds=180.0,
        clock=lambda: now,
    )

    def reading(timestamp: datetime) -> TelemetrySnapshot:
        return _make_snapshot(timestamp=timestamp, current=-50.0, mode=InverterMode.BATTERY)

    await service.ingest_snapshot(session, device, reading(BASE_TIME))
    await service.check_telemetry_watchdog(session, device)
    await service.ingest_snapshot(session, device, reading(BASE_TIME))
    result = await service.ingest_snapshot(session, device, reading(now))
    assert "high_discharge" not in [event.event_type for event in result.events]

    result = await service.ingest_snapshot(session, device, reading(now + timedelta(seconds=180)))
    assert [event.event_type for event in result.events] == ["high_discharge"]


async def test_status_grid_duration_uses_start_of_current_run(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session)
    service = TelemetryService()
    monkeypatch.setattr(main, "async_session_factory", db.session_factory)
    get_status = main._make_status_getter(app)

    async def ingest(mode: InverterMode, seconds: int) -> None:
        await service.ingest_snapshot(
            session,
            device,
            _make_snapshot(timestamp=BASE_TIME + timedelta(seconds=seconds), mode=mode),
        )

    await ingest(InverterMode.GRID, 0)
    await ingest(InverterMode.BYPASS, 60)
    status = await get_status()
    assert status is not None
    assert (status.grid_state, status.grid_state_since) == ("online", BASE_TIME)

    await ingest(InverterMode.BATTERY, 120)
    await ingest(InverterMode.BATTERY, 180)
    status = await get_status()
    assert status is not None
    assert (status.grid_state, status.grid_state_since) == (
        "offline",
        BASE_TIME + timedelta(seconds=120),
    )

    await ingest(InverterMode.UNKNOWN, 240)
    status = await get_status()
    assert status is not None
    assert (status.grid_state, status.grid_state_since) == ("unknown", None)

    await ingest(InverterMode.GRID, 300)
    await ingest(InverterMode.BYPASS, 360)
    status = await get_status()
    assert status is not None
    assert (status.grid_state, status.grid_state_since) == (
        "online",
        BASE_TIME + timedelta(seconds=300),
    )


async def test_gap_larger_than_max_gap_reanchors_from_ocv() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, chemistry="lifepo4", nominal_voltage=12)
    service = TelemetryService(max_gap_seconds=60.0)

    first = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(timestamp=BASE_TIME, voltage=13.4, current=-10.0),
    )
    assert first.soc_state.method == "ocv_init"

    second = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(seconds=120),
            voltage=13.0,
            current=-10.0,
        ),
    )
    # LIFEPO4 12 V 100 Ah has 0.01 ohm IR; -10 A lifts 13.0 V to 13.1 V (60 %).
    assert second.soc_state.method == "ocv_init"
    assert second.sample.calc_soc == pytest.approx(60.0)


async def test_poll_device_with_mock_provider_end_to_end() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(
        session,
        provider="mock",
        external_device_id="mock-inverter-001",
        chemistry="auto",
        nominal_voltage=None,
    )
    service = TelemetryService()
    registry = build_default_registry()

    result = await service.poll_device(session, device, registry)

    assert result.succeeded is True
    assert result.error is None
    assert result.sample is not None
    assert result.sample.id is not None
    assert result.sample.mode == "grid"
    assert result.sample.raw_payload["cycle_phase"] == "charge"
    assert result.sample.calc_soc is not None
    assert result.soc_state is not None
    assert result.soc_state.method == "ocv_init"
    assert result.resolved_profile is not None
    assert result.resolved_profile.nominal_voltage == 48
    assert result.runtime_hours is None
    assert len(db.state.telemetry_samples) == 1


async def test_poll_device_wraps_unknown_provider_error() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, provider="missing-provider")
    service = TelemetryService()

    result = await service.poll_device(session, device, ProviderRegistry())

    assert result.succeeded is False
    assert result.sample is None
    assert result.events == []
    assert result.runtime_hours is None
    assert result.error is not None
    assert "UnknownProviderError" in result.error


class _FailingProvider(BaseInverterProvider):
    name = "failing"

    async def authenticate(self, credentials: dict[str, object]) -> object:
        raise ProviderAuthenticationError("bad credentials")

    async def list_devices(self, session: object) -> list[object]:
        return []

    async def fetch_latest(self, session: object, device: object) -> TelemetrySnapshot:
        raise AssertionError("fetch_latest should not be reached")


async def test_poll_device_wraps_provider_authentication_error() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, provider="failing")
    registry = ProviderRegistry()
    registry.register("failing", _FailingProvider)
    service = TelemetryService()

    result = await service.poll_device(
        session,
        device,
        registry,
        provider_credentials={"username": "user", "password": "secret"},
    )

    assert result.succeeded is False
    assert result.error == "ProviderAuthenticationError: bad credentials"
    assert result.sample is None
    assert db.state.telemetry_samples == []


class _RecordingNotifier:
    """Capture dispatched events without any network access."""

    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []

    async def notify_event(self, device: Device, event: DeviceEvent) -> bool:
        self.events.append((device.name, event.event_type))
        return True

    async def send_test_message(self) -> bool:
        return True


class _ExplodingNotifier:
    """Raise on every dispatch to prove notifier failures are contained."""

    async def notify_event(self, device: Device, event: DeviceEvent) -> bool:
        raise RuntimeError("notifier exploded")

    async def send_test_message(self) -> bool:
        raise RuntimeError("notifier exploded")


async def test_ingest_dispatches_emitted_events_to_notifier() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session)
    notifier = _RecordingNotifier()
    service = TelemetryService(notifier=notifier)

    first = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(timestamp=BASE_TIME, mode=InverterMode.GRID),
    )
    assert first.events == []
    assert notifier.events == []

    second = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(timestamp=BASE_TIME + timedelta(minutes=5), mode=InverterMode.BATTERY),
    )

    assert [event.event_type for event in second.events] == ["grid_lost"]
    assert notifier.events == [("Test Inverter", "grid_lost")]


async def test_notifier_exception_does_not_break_ingestion() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session)
    service = TelemetryService(notifier=_ExplodingNotifier())

    await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(timestamp=BASE_TIME, mode=InverterMode.GRID),
    )
    result = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(timestamp=BASE_TIME + timedelta(minutes=5), mode=InverterMode.BATTERY),
    )

    assert [event.event_type for event in result.events] == ["grid_lost"]
    assert len(db.state.telemetry_samples) == 2
    assert len(db.state.device_events) == 1


async def test_poll_device_dispatches_events_with_notifier() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session)
    notifier = _RecordingNotifier()
    service = TelemetryService(notifier=notifier)
    # A shared provider instance advances its tick between polls, so the second
    # poll moves from the charge phase to the discharge phase.
    provider = MockInverterProvider()
    registry = ProviderRegistry()
    registry.register(MockInverterProvider.name, lambda: provider)

    first = await service.poll_device(session, device, registry)
    assert first.succeeded is True
    assert notifier.events == []

    second = await service.poll_device(session, device, registry)

    assert second.succeeded is True
    assert [event.event_type for event in second.events] == ["grid_lost"]
    assert notifier.events == [("Test Inverter", "grid_lost")]


async def test_smartess_identical_gts_skips_duplicate_sample() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, provider="smartess")
    service = TelemetryService()

    first = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME,
            provider="smartess",
            raw_payload={"source": "smartess", "last_data": {"gts": 1798018735052}},
        ),
    )
    duplicate = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(seconds=30),
            provider="smartess",
            raw_payload={"source": "smartess", "last_data": {"gts": "1798018735052"}},
        ),
    )

    assert len(db.state.telemetry_samples) == 1
    assert duplicate.sample.id == first.sample.id
    assert duplicate.sample.timestamp == BASE_TIME
    assert duplicate.sample.calc_soc == pytest.approx(first.sample.calc_soc)
    assert duplicate.soc_state.soc_percent == pytest.approx(first.soc_state.soc_percent)
    assert duplicate.soc_state.method == first.soc_state.method
    assert duplicate.events == []
    assert db.state.device_events == []


async def test_smartess_same_gts_with_changed_values_inserts_sample() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, provider="smartess")
    service = TelemetryService()
    payload = {"source": "smartess", "last_data": {"gts": "2025-02-01T06:00:00Z"}}

    first = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME,
            provider="smartess",
            load_watts=300.0,
            raw_payload=payload,
        ),
    )
    changed = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(seconds=30),
            provider="smartess",
            load_watts=450.0,
            raw_payload=payload,
        ),
    )

    assert len(db.state.telemetry_samples) == 2
    assert changed.sample.id != first.sample.id
    assert changed.sample.timestamp == BASE_TIME + timedelta(seconds=30)
    assert changed.sample.load_watts == pytest.approx(450.0)
    assert changed.events == []


async def test_smartess_new_gts_inserts_and_preserves_coulomb_counting_dt() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, provider="smartess")
    service = TelemetryService()

    first = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME,
            provider="smartess",
            voltage=12.05,
            current=-10.0,
            raw_payload={"source": "smartess", "last_data": {"gts": 1000}},
        ),
    )
    assert first.sample.calc_soc == pytest.approx(65.0)

    duplicate = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=2),
            provider="smartess",
            voltage=12.05,
            current=-10.0,
            raw_payload={"source": "smartess", "last_data": {"gts": 1000}},
        ),
    )
    assert duplicate.sample.id == first.sample.id
    assert len(db.state.telemetry_samples) == 1

    fresh = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(minutes=5),
            provider="smartess",
            voltage=12.0,
            current=-10.0,
            raw_payload={"source": "smartess", "last_data": {"gts": 2000}},
        ),
    )

    assert len(db.state.telemetry_samples) == 2
    assert fresh.sample.id != first.sample.id
    assert fresh.sample.timestamp == BASE_TIME + timedelta(minutes=5)
    # dt is measured from the last stored sample (BASE_TIME), not the skipped poll.
    assert fresh.sample.calc_soc == pytest.approx(65.0 - (10.0 * (300.0 / 3600.0)))
    assert fresh.soc_state.method == "coulomb"


async def test_smartess_missing_gts_inserts_normally() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, provider="smartess")
    service = TelemetryService()

    await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME,
            provider="smartess",
            raw_payload={"source": "smartess", "last_data": {"gts": "2025-02-01T06:00:00Z"}},
        ),
    )
    missing_after_gts = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(seconds=30),
            provider="smartess",
            raw_payload={"source": "smartess", "last_data": {}},
        ),
    )
    missing_again = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(seconds=60),
            provider="smartess",
            raw_payload={"source": "smartess"},
        ),
    )

    assert len(db.state.telemetry_samples) == 3
    assert missing_after_gts.sample.timestamp == BASE_TIME + timedelta(seconds=30)
    assert missing_again.sample.timestamp == BASE_TIME + timedelta(seconds=60)


async def test_duplicate_smartess_poll_succeeds_and_stays_live() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, provider="smartess")
    payload = {"source": "smartess", "last_data": {"gts": "2025-02-01T06:00:00Z"}}
    snapshots = [
        _make_snapshot(timestamp=BASE_TIME, provider="smartess", raw_payload=payload),
        _make_snapshot(
            timestamp=BASE_TIME + timedelta(seconds=30),
            provider="smartess",
            raw_payload=payload,
        ),
    ]

    class _SmartEssSequenceProvider(BaseInverterProvider):
        name = "smartess"

        async def authenticate(self, credentials: dict[str, object]) -> object:
            return object()

        async def list_devices(self, session: object) -> list[object]:
            return []

        async def fetch_latest(self, session: object, device: object) -> TelemetrySnapshot:
            return snapshots.pop(0)

    registry = ProviderRegistry()
    registry.register("smartess", _SmartEssSequenceProvider)
    now = BASE_TIME + timedelta(seconds=30)
    service = TelemetryService(clock=lambda: now)

    first = await service.poll_device(session, device, registry)
    second = await service.poll_device(session, device, registry)

    assert first.succeeded is True
    assert second.succeeded is True
    assert second.error is None
    assert second.sample is not None
    assert second.sample.id == first.sample.id
    assert second.events == []
    assert len(db.state.telemetry_samples) == 1
    assert await service.check_telemetry_watchdog(session, device) == []


async def test_duplicate_smartess_snapshot_preserves_stale_state_until_new_gts() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, provider="smartess")
    now = [BASE_TIME]
    service = TelemetryService(
        telemetry_stale_seconds=900.0,
        clock=lambda: now[0],
    )

    first = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME,
            provider="smartess",
            voltage=12.8,
            current=0.0,
            raw_payload={"source": "smartess", "last_data": {"gts": 1000}},
        ),
    )

    now[0] = BASE_TIME + timedelta(seconds=1200)
    stale_events = await service.check_telemetry_watchdog(session, device)
    assert [event.event_type for event in stale_events] == ["telemetry_stale"]

    duplicate = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=now[0],
            provider="smartess",
            voltage=12.8,
            current=0.0,
            raw_payload={"source": "smartess", "last_data": {"gts": 1000}},
        ),
    )
    assert duplicate.sample.id == first.sample.id
    assert duplicate.events == []
    assert await service.check_telemetry_watchdog(session, device) == []
    assert [event.event_type for event in db.state.device_events] == ["telemetry_stale"]

    now[0] = BASE_TIME + timedelta(seconds=1500)
    recovered = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=now[0],
            provider="smartess",
            voltage=12.8,
            current=0.0,
            raw_payload={"source": "smartess", "last_data": {"gts": 2000}},
        ),
    )
    assert [event.event_type for event in recovered.events] == ["telemetry_recovered"]
    assert len(db.state.telemetry_samples) == 2


async def test_smartess_gts_offset_is_not_treated_as_stale_or_outage() -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session, provider="smartess")
    service = TelemetryService(
        telemetry_stale_seconds=900.0,
        clock=lambda: BASE_TIME + timedelta(seconds=60),
    )

    # SmartESS gts is ~6 hours behind UTC; it must not drive sample freshness.
    result = await service.ingest_snapshot(
        session,
        device,
        _make_snapshot(
            timestamp=BASE_TIME,
            provider="smartess",
            voltage=12.8,
            current=0.0,
            raw_payload={"source": "smartess", "last_data": {"gts": "2025-02-01T06:00:00Z"}},
        ),
    )

    assert result.sample.timestamp == BASE_TIME
    assert (
        await service.check_telemetry_watchdog(
            session,
            device,
            now=BASE_TIME + timedelta(seconds=60),
        )
        == []
    )
    assert (
        await service.check_telemetry_watchdog(
            session,
            device,
            now=BASE_TIME + timedelta(seconds=899),
        )
        == []
    )
    stale = await service.check_telemetry_watchdog(
        session,
        device,
        now=BASE_TIME + timedelta(seconds=900),
    )
    assert [event.event_type for event in stale] == ["telemetry_stale"]


async def test_status_snapshot_includes_charge_eta(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = FakeDatabase()
    session = db.new_session()
    device = await _create_device(session)
    result = await TelemetryService().ingest_snapshot(
        session, device, _make_snapshot(timestamp=BASE_TIME, current=10.0)
    )
    monkeypatch.setattr(main, "async_session_factory", db.session_factory)
    status = await main._make_status_getter(app)()

    assert status is not None
    assert status.runtime_hours is None
    assert status.soc_percent == pytest.approx(result.soc_state.soc_percent)
    assert status.estimated_charge_minutes == pytest.approx(
        (100.0 * (1.0 - result.soc_state.soc_percent / 100.0) / (10.0 * 0.85)) * 60.0
    )
