"""Tests for the lightweight background poller."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import BatteryProfile as BatteryProfileModel
from app.db.models import Device
from app.providers.mock import MockInverterProvider
from app.providers.registry import ProviderRegistry, build_default_registry
from app.services.poller import BackgroundPoller
from app.services.telemetry import PollResult, TelemetryService
from tests.fakes import FakeDatabase


async def _register_device(
    db: FakeDatabase,
    *,
    external_device_id: str,
    provider: str = "mock",
    is_active: bool = True,
) -> Device:
    session = db.new_session()
    device = Device(
        external_device_id=external_device_id,
        provider=provider,
        name=f"Inverter {external_device_id}",
        model="VP-TEST",
        serial_number=f"SN-{external_device_id}",
        is_active=is_active,
    )
    device.battery_profile = BatteryProfileModel(
        chemistry="agm",
        nominal_voltage=12,
        capacity_ah=100.0,
    )
    session.add(device)
    await session.flush()
    return device


def _deterministic_mock_registry(step_seconds: float = 60.0) -> ProviderRegistry:
    """Build a registry whose mock snapshots advance on a fixed clock.

    The real clock can return identical timestamps for two back-to-back polls,
    which the SoC engine correctly treats as duplicates (leaving ``ocv_init``
    in place). A fixed step keeps this test about poller behaviour.
    """
    current = [datetime(2026, 1, 1, tzinfo=UTC)]

    def clock() -> datetime:
        current[0] = current[0] + timedelta(seconds=step_seconds)
        return current[0]

    registry = ProviderRegistry()
    registry.register(MockInverterProvider.name, lambda: MockInverterProvider(clock=clock))
    return registry


async def test_poll_once_only_polls_active_devices() -> None:
    db = FakeDatabase()
    active = await _register_device(db, external_device_id="active-001", is_active=True)
    await _register_device(db, external_device_id="inactive-001", is_active=False)
    poller = BackgroundPoller(
        session_factory=db.session_factory,  # type: ignore[arg-type]
        registry=_deterministic_mock_registry(),
        interval_seconds=60.0,
    )

    await poller.poll_once()

    assert len(db.state.telemetry_samples) == 1
    assert db.state.telemetry_samples[0].device_id == active.id
    assert db.state.telemetry_samples[0].soc_method == "ocv_init"

    await poller.poll_once()

    assert len(db.state.telemetry_samples) == 2
    assert all(sample.device_id == active.id for sample in db.state.telemetry_samples)
    assert db.state.telemetry_samples[1].soc_method == "coulomb"


class _FlakyTelemetryService(TelemetryService):
    """Raise for one device and ingest normally for all others."""

    async def poll_device(
        self,
        session: AsyncSession,
        device: Device,
        registry: ProviderRegistry,
        provider_credentials: dict[str, Any] | None = None,
    ) -> PollResult:
        if device.external_device_id == "broken-001":
            raise RuntimeError("simulated persistence failure")
        return await super().poll_device(
            session,
            device,
            registry,
            provider_credentials=provider_credentials,
        )


async def test_per_device_failure_does_not_stop_remaining_devices() -> None:
    db = FakeDatabase()
    broken = await _register_device(db, external_device_id="broken-001")
    healthy = await _register_device(db, external_device_id="healthy-001")
    poller = BackgroundPoller(
        session_factory=db.session_factory,  # type: ignore[arg-type]
        registry=build_default_registry(),
        interval_seconds=60.0,
        service=_FlakyTelemetryService(),
    )

    await poller.poll_once()

    assert [sample.device_id for sample in db.state.telemetry_samples] == [healthy.id]
    assert all(sample.device_id != broken.id for sample in db.state.telemetry_samples)
    assert any(session.rollback_count >= 1 for session in db.sessions)


async def test_provider_error_is_logged_and_cycle_continues() -> None:
    db = FakeDatabase()
    broken = await _register_device(
        db,
        external_device_id="unknown-provider-001",
        provider="does-not-exist",
    )
    healthy = await _register_device(db, external_device_id="mock-healthy-001")
    poller = BackgroundPoller(
        session_factory=db.session_factory,  # type: ignore[arg-type]
        registry=build_default_registry(),
        interval_seconds=60.0,
    )

    await poller.poll_once()

    assert [sample.device_id for sample in db.state.telemetry_samples] == [healthy.id]
    assert all(sample.device_id != broken.id for sample in db.state.telemetry_samples)


async def test_start_is_idempotent_and_stop_cancels_gracefully() -> None:
    db = FakeDatabase()
    poller = BackgroundPoller(
        session_factory=db.session_factory,  # type: ignore[arg-type]
        registry=build_default_registry(),
        interval_seconds=3600.0,
    )

    poller.start()
    poller.start()
    assert poller.is_running is True

    # Let the first poll cycle run and reach the long sleep.
    await asyncio.sleep(0)
    await asyncio.sleep(0)

    await poller.stop()
    assert poller.is_running is False

    # Stopping again is a no-op.
    await poller.stop()


def test_invalid_interval_is_rejected() -> None:
    db = FakeDatabase()
    with pytest.raises(ValueError, match="interval_seconds"):
        BackgroundPoller(
            session_factory=db.session_factory,  # type: ignore[arg-type]
            registry=build_default_registry(),
            interval_seconds=0.0,
        )


async def test_poller_runs_watchdog_on_provider_failure_and_does_not_spam() -> None:
    db = FakeDatabase()
    await _register_device(
        db,
        external_device_id="unknown-provider-watchdog",
        provider="does-not-exist",
    )
    future_now = datetime.now(UTC) + timedelta(hours=1)
    service = TelemetryService(
        telemetry_stale_seconds=900.0,
        clock=lambda: future_now,
    )
    poller = BackgroundPoller(
        session_factory=db.session_factory,  # type: ignore[arg-type]
        registry=build_default_registry(),
        interval_seconds=60.0,
        service=service,
    )

    await poller.poll_once()
    await poller.poll_once()

    assert [event.event_type for event in db.state.device_events] == ["telemetry_stale"]
