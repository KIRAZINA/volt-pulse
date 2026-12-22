"""Shared alert state and quiet-mode tracking for smart notifications.

The state in this module is intentionally process-local and explicitly
encapsulated. Alert notifications are best-effort and the database remains the
source of truth for telemetry and persisted ``DeviceEvent`` rows; a process
restart therefore re-arms notification edge detection rather than losing data.
The single background poller and Telegram notifier run in one asyncio event
loop, so no cross-thread locking is required.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

# Re-arm a high-discharge alert only after current falls this far below the
# configured threshold (or below 0 A), preventing chatter around the boundary.
DEFAULT_HIGH_DISCHARGE_HYSTERESIS_AMPS = 5.0


class MuteState:
    """Track a global notification quiet window in memory.

    ``TelegramNotifier.notify_event`` consults this state to suppress
    non-critical alerts, while command replies use ``send_text``/``send_photo``
    directly and keep working while muted.
    """

    def __init__(self, *, clock: Callable[[], datetime] | None = None) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._mute_until: datetime | None = None

    @property
    def mute_until(self) -> datetime | None:
        """Return the UTC instant when mute expires, if currently set."""
        return self._mute_until

    def _now(self, now: datetime | None) -> datetime:
        value = now if now is not None else self._clock()
        if value.tzinfo is None or value.utcoffset() is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    def mute_for(self, seconds: float, *, now: datetime | None = None) -> datetime:
        """Mute non-critical alerts for ``seconds`` and return expiry time."""
        if seconds <= 0:
            raise ValueError("Mute duration must be positive.")
        self._mute_until = self._now(now) + timedelta(seconds=seconds)
        return self._mute_until

    def mute_until_instant(self, until: datetime) -> None:
        """Set an explicit mute expiry (used by callers restoring state)."""
        value = until if until.tzinfo is not None else until.replace(tzinfo=UTC)
        self._mute_until = value.astimezone(UTC)

    def unmute(self) -> None:
        """Clear the quiet window immediately."""
        self._mute_until = None

    def is_muted(self, *, now: datetime | None = None) -> bool:
        """Return whether the quiet window is currently active."""
        until = self._mute_until
        if until is None:
            return False
        if self._now(now) >= until:
            self._mute_until = None
            return False
        return True

    def remaining(self, *, now: datetime | None = None) -> timedelta:
        """Return the remaining quiet time, or zero when not muted."""
        until = self._mute_until
        if until is None:
            return timedelta(0)
        remaining = until - self._now(now)
        if remaining.total_seconds() <= 0:
            self._mute_until = None
            return timedelta(0)
        return remaining


@dataclass
class _DeviceAlertState:
    active_soc_thresholds: set[float] = field(default_factory=set)
    high_discharge_started_at: datetime | None = None
    high_discharge_active: bool = False
    stale_notified: bool = False


class AlertState:
    """Encapsulated per-device edge-detection state for smart alerts."""

    def __init__(self) -> None:
        self._devices: dict[object, _DeviceAlertState] = {}

    def _device(self, device_id: object) -> _DeviceAlertState:
        state = self._devices.get(device_id)
        if state is None:
            state = _DeviceAlertState()
            self._devices[device_id] = state
        return state

    def reset_device(self, device_id: object) -> None:
        """Drop tracked state for one device (used by tests/diagnostics)."""
        self._devices.pop(device_id, None)

    def evaluate_soc_thresholds(
        self,
        device_id: object,
        soc_percent: float,
        thresholds: tuple[float, ...],
        hysteresis_pct: float,
    ) -> float | None:
        """Return the lowest newly crossed threshold, or ``None``.

        Each threshold fires at most once until SoC recovers to at least
        ``threshold + hysteresis``. When one sample falls through several
        thresholds, only the lowest (most severe) alerts immediately and the
        upper ones are marked active to avoid a burst of duplicate messages.
        """
        if not thresholds:
            return None
        state = self._device(device_id)
        for threshold in thresholds:
            rearm_at = min(100.0, threshold + hysteresis_pct)
            if threshold in state.active_soc_thresholds and soc_percent >= rearm_at:
                state.active_soc_thresholds.remove(threshold)
        crossed = [
            threshold
            for threshold in thresholds
            if soc_percent <= threshold and threshold not in state.active_soc_thresholds
        ]
        if not crossed:
            return None
        fired = min(crossed)
        state.active_soc_thresholds.update(crossed)
        return fired

    def evaluate_high_discharge(
        self,
        device_id: object,
        *,
        mode: str,
        current_amps: float,
        timestamp: datetime,
        threshold_amps: float,
        duration_seconds: float,
        hysteresis_amps: float = DEFAULT_HIGH_DISCHARGE_HYSTERESIS_AMPS,
    ) -> bool:
        """Return ``True`` when sustained high discharge should alert once."""
        if threshold_amps <= 0.0:
            return False
        state = self._device(device_id)
        discharge_amps = abs(current_amps) if current_amps < 0.0 else 0.0
        reset_amps = max(threshold_amps - hysteresis_amps, 0.0)
        on_battery_discharge = mode.strip().lower() == "battery" and current_amps < 0.0
        if not on_battery_discharge or discharge_amps <= reset_amps:
            state.high_discharge_started_at = None
            state.high_discharge_active = False
            return False
        if state.high_discharge_active:
            return False
        if discharge_amps < threshold_amps:
            # Inside the hysteresis band before any alert: the sustained run
            # was interrupted, so restart the timer when it crosses again.
            state.high_discharge_started_at = None
            return False
        started = state.high_discharge_started_at
        if started is None:
            state.high_discharge_started_at = timestamp
            started = timestamp
        elapsed = (timestamp - started).total_seconds()
        if elapsed >= duration_seconds:
            state.high_discharge_active = True
            return True
        return False

    def mark_stale(self, device_id: object) -> bool:
        """Mark a device stale; return ``True`` only on the first transition."""
        state = self._device(device_id)
        if state.stale_notified:
            return False
        state.stale_notified = True
        # A telemetry gap interrupts an unconfirmed sustained-load window.
        state.high_discharge_started_at = None
        return True

    def clear_stale(self, device_id: object) -> bool:
        """Clear stale state; return ``True`` when telemetry recovered."""
        state = self._device(device_id)
        if not state.stale_notified:
            return False
        state.stale_notified = False
        return True

    def is_stale(self, device_id: object) -> bool:
        """Return whether the device currently has an active stale alert."""
        return self._device(device_id).stale_notified
