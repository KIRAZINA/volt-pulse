"""Tests for the provider registry and deterministic mock inverter provider."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.telemetry import AuthSession, DeviceInfo, InverterMode, TelemetrySnapshot
from app.providers.base import ProviderAuthenticationError, UnsupportedDeviceError
from app.providers.mock import MockInverterProvider
from app.providers.registry import (
    ProviderAlreadyRegisteredError,
    ProviderRegistry,
    UnknownProviderError,
    build_default_registry,
)

FIXED_NOW = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)


def _fixed_clock() -> datetime:
    return FIXED_NOW


async def _collect_snapshots(
    provider: MockInverterProvider,
    count: int,
) -> list[TelemetrySnapshot]:
    session = await provider.authenticate({"username": "test-user"})
    devices = await provider.list_devices(session)
    return [await provider.fetch_latest(session, devices[0]) for _ in range(count)]


def test_default_registry_resolves_mock_provider() -> None:
    registry = build_default_registry()

    provider = registry.get("mock")

    assert isinstance(provider, MockInverterProvider)
    assert registry.names() == ("mock", "smartess")
    assert " MOCK " in registry
    assert "smartess" in registry
    assert len(registry) == 2


def test_registry_reports_unknown_provider_with_available_names() -> None:
    registry = build_default_registry()

    with pytest.raises(
        UnknownProviderError,
        match=r"Unknown provider 'does-not-exist'.*mock, smartess",
    ):
        registry.get("does-not-exist")


def test_registry_registration_is_case_insensitive_and_guards_duplicates() -> None:
    registry = ProviderRegistry()
    registry.register(" Mock ", MockInverterProvider)

    with pytest.raises(ProviderAlreadyRegisteredError, match="already registered"):
        registry.register("mock", MockInverterProvider)

    registry.register("mock", MockInverterProvider, replace=True)
    assert isinstance(registry.get("MOCK"), MockInverterProvider)

    registry.unregister("mock")
    assert len(registry) == 0
    with pytest.raises(UnknownProviderError, match="<none>"):
        registry.get("mock")


async def test_authenticate_and_list_devices_are_deterministic() -> None:
    provider = MockInverterProvider(clock=_fixed_clock)

    session = await provider.authenticate({"username": "operator", "password": "not-retained"})
    repeat_session = await provider.authenticate({"username": "operator"})

    assert session.provider == "mock"
    assert session.token.startswith("mock-")
    assert session.token == repeat_session.token
    assert "not-retained" not in session.metadata.values()
    assert session.metadata == {"username": "operator", "simulated": True}
    assert session.expires_at == FIXED_NOW + timedelta(hours=1)

    devices = await provider.list_devices(session)

    assert devices == [MockInverterProvider.MOCK_DEVICE]
    device = devices[0]
    assert device.device_id == "mock-inverter-001"
    assert device.provider == "mock"


async def test_fetch_latest_alternates_between_charge_and_discharge() -> None:
    provider = MockInverterProvider(clock=_fixed_clock)

    snapshots = await _collect_snapshots(provider, 4)

    assert [snapshot.mode for snapshot in snapshots] == [
        InverterMode.GRID,
        InverterMode.BATTERY,
        InverterMode.GRID,
        InverterMode.BATTERY,
    ]
    assert [snapshot.battery_current for snapshot in snapshots] == [25.0, -18.0, 25.0, -18.0]
    assert [snapshot.raw_soc for snapshot in snapshots] == [62.0, 61.0, 62.0, 61.0]
    assert [snapshot.raw_payload["cycle_phase"] for snapshot in snapshots] == [
        "charge",
        "discharge",
        "charge",
        "discharge",
    ]

    for tick, snapshot in enumerate(snapshots):
        assert snapshot.device_id == MockInverterProvider.MOCK_DEVICE.device_id
        assert snapshot.provider == "mock"
        assert snapshot.is_online is True
        assert snapshot.timestamp == FIXED_NOW
        assert snapshot.timestamp.utcoffset() == timedelta(0)
        assert snapshot.raw_payload["simulation_tick"] == tick
        expected_power = round(snapshot.battery_voltage * snapshot.battery_current, 2)
        assert snapshot.battery_power == expected_power
        assert (snapshot.battery_current > 0) is (snapshot.mode is InverterMode.GRID)


async def test_fetch_latest_is_reproducible_across_provider_instances() -> None:
    first_run = await _collect_snapshots(MockInverterProvider(clock=_fixed_clock), 4)
    second_run = await _collect_snapshots(MockInverterProvider(clock=_fixed_clock), 4)

    assert [snapshot.model_dump() for snapshot in first_run] == [
        snapshot.model_dump() for snapshot in second_run
    ]


async def test_invalid_or_expired_session_is_rejected() -> None:
    provider = MockInverterProvider(clock=_fixed_clock)
    device = MockInverterProvider.MOCK_DEVICE

    foreign_session = AuthSession(provider="smartess", token="external-token")
    with pytest.raises(ProviderAuthenticationError, match="issued by provider"):
        await provider.fetch_latest(foreign_session, device)

    expired_session = AuthSession(
        provider="mock",
        token="expired-token",
        expires_at=FIXED_NOW - timedelta(seconds=1),
    )
    with pytest.raises(ProviderAuthenticationError, match="expired"):
        await provider.list_devices(expired_session)


async def test_foreign_device_is_rejected() -> None:
    provider = MockInverterProvider(clock=_fixed_clock)
    session = await provider.authenticate({})
    foreign_device = DeviceInfo(
        device_id="foreign-001",
        name="Foreign Inverter",
        provider="smartess",
        model="EXT-1",
        serial_number="EXT-0001",
    )

    with pytest.raises(UnsupportedDeviceError, match="smartess"):
        await provider.fetch_latest(session, foreign_device)
