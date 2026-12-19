"""Deterministic in-memory provider for development and tests."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

from app.domain.telemetry import AuthSession, DeviceInfo, InverterMode, TelemetrySnapshot
from app.providers.base import (
    BaseInverterProvider,
    ProviderAuthenticationError,
    UnsupportedDeviceError,
)

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class _CyclePhase:
    label: str
    mode: InverterMode
    grid_voltage: float
    grid_frequency: float
    load_watts: float
    load_percent: float
    pv_voltage: float
    pv_watts: float
    battery_voltage: float
    battery_current: float
    raw_soc: float
    temperature: float


_CHARGE_PHASE = _CyclePhase(
    label="charge",
    mode=InverterMode.GRID,
    grid_voltage=230.0,
    grid_frequency=50.0,
    load_watts=650.0,
    load_percent=32.5,
    pv_voltage=62.0,
    pv_watts=1200.0,
    battery_voltage=52.8,
    battery_current=25.0,
    raw_soc=62.0,
    temperature=28.5,
)

_DISCHARGE_PHASE = _CyclePhase(
    label="discharge",
    mode=InverterMode.BATTERY,
    grid_voltage=229.4,
    grid_frequency=50.0,
    load_watts=900.0,
    load_percent=45.0,
    pv_voltage=58.0,
    pv_watts=600.0,
    battery_voltage=51.2,
    battery_current=-18.0,
    raw_soc=61.0,
    temperature=29.0,
)

_CYCLE: tuple[_CyclePhase, ...] = (_CHARGE_PHASE, _DISCHARGE_PHASE)


class MockInverterProvider(BaseInverterProvider):
    """Deterministic simulator that alternates between charging and discharging.

    For each device, calls to :meth:`fetch_latest` follow this repeating cycle:

    * even calls: ``GRID`` mode, +25.0 A (charging), 62.0 % raw SoC
    * odd calls: ``BATTERY`` mode, -18.0 A (discharging), 61.0 % raw SoC

    State is held in memory per provider instance. Inject ``clock`` to make
    timestamps reproducible in tests.
    """

    name: ClassVar[str] = "mock"
    MOCK_DEVICE: ClassVar[DeviceInfo] = DeviceInfo(
        device_id="mock-inverter-001",
        name="Mock Inverter 001",
        provider="mock",
        model="VP-MOCK-48",
        serial_number="MOCK-0001",
    )

    def __init__(self, *, clock: Clock | None = None) -> None:
        self._clock: Clock = clock or _utc_now
        self._ticks: dict[str, int] = {}

    async def authenticate(self, credentials: dict[str, Any]) -> AuthSession:
        """Issue a deterministic mock session without retaining the password."""
        username = str(credentials.get("username") or "mock-user").strip() or "mock-user"
        token_digest = hashlib.sha256(f"volt-pulse-mock:{username}".encode()).hexdigest()[:24]
        return AuthSession(
            provider=self.name,
            token=f"mock-{token_digest}",
            expires_at=self._clock() + timedelta(hours=1),
            metadata={"username": username, "simulated": True},
        )

    async def list_devices(self, session: AuthSession) -> list[DeviceInfo]:
        """Return the single simulated inverter."""
        self._ensure_session(session)
        return [self.MOCK_DEVICE]

    async def fetch_latest(self, session: AuthSession, device: DeviceInfo) -> TelemetrySnapshot:
        """Return the next deterministic snapshot in the charge/discharge cycle."""
        self._ensure_session(session)
        if device.provider != self.name:
            raise UnsupportedDeviceError(
                f"Device {device.device_id!r} belongs to provider {device.provider!r}, "
                f"not {self.name!r}."
            )

        tick = self._ticks.get(device.device_id, 0)
        phase = _CYCLE[tick % len(_CYCLE)]
        snapshot = TelemetrySnapshot(
            device_id=device.device_id,
            provider=self.name,
            timestamp=self._clock(),
            is_online=True,
            grid_voltage=phase.grid_voltage,
            grid_frequency=phase.grid_frequency,
            load_watts=phase.load_watts,
            load_percent=phase.load_percent,
            pv_voltage=phase.pv_voltage,
            pv_watts=phase.pv_watts,
            battery_voltage=phase.battery_voltage,
            battery_current=phase.battery_current,
            battery_power=round(phase.battery_voltage * phase.battery_current, 2),
            raw_soc=phase.raw_soc,
            temperature=phase.temperature,
            mode=phase.mode,
            raw_payload={
                "simulator": "mock",
                "simulation_tick": tick,
                "cycle_phase": phase.label,
                "battery_current_convention": "positive=charging,negative=discharging",
            },
        )
        self._ticks[device.device_id] = tick + 1
        return snapshot

    def _ensure_session(self, session: AuthSession) -> None:
        if session.provider != self.name:
            raise ProviderAuthenticationError(
                f"Session was issued by provider {session.provider!r}, not {self.name!r}."
            )
        if session.expires_at is not None and session.expires_at <= self._clock():
            raise ProviderAuthenticationError("The mock provider session has expired.")
