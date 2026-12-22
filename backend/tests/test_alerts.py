"""Unit tests for process-local smart-alert and quiet-mode state."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.services.alerts import AlertState, MuteState

T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
THRESHOLDS = (30.0, 20.0)


def test_soc_threshold_hysteresis_fires_once_and_rearms_after_recovery() -> None:
    state = AlertState()

    assert state.evaluate_soc_thresholds("dev-1", 50.0, THRESHOLDS, 5.0) is None
    assert state.evaluate_soc_thresholds("dev-1", 28.0, THRESHOLDS, 5.0) == 30.0

    # Bouncing below threshold + hysteresis (35%) does not re-fire.
    assert state.evaluate_soc_thresholds("dev-1", 26.0, THRESHOLDS, 5.0) is None
    assert state.evaluate_soc_thresholds("dev-1", 34.0, THRESHOLDS, 5.0) is None
    assert state.evaluate_soc_thresholds("dev-1", 27.0, THRESHOLDS, 5.0) is None

    # Recovering to 35% re-arms the 30% threshold, so the next drop alerts again.
    assert state.evaluate_soc_thresholds("dev-1", 35.0, THRESHOLDS, 5.0) is None
    assert state.evaluate_soc_thresholds("dev-1", 29.0, THRESHOLDS, 5.0) == 30.0

    # The lowest threshold is independent and still fires when crossed.
    assert state.evaluate_soc_thresholds("dev-1", 19.0, THRESHOLDS, 5.0) == 20.0
    assert state.evaluate_soc_thresholds("dev-1", 18.0, THRESHOLDS, 5.0) is None


def test_soc_single_drop_through_multiple_thresholds_emits_only_lowest() -> None:
    state = AlertState()

    assert state.evaluate_soc_thresholds("dev-1", 10.0, THRESHOLDS, 5.0) == 20.0
    # 31% re-arms 20% (>=25) but stays below 30% + 5%, so 30% stays active.
    assert state.evaluate_soc_thresholds("dev-1", 31.0, THRESHOLDS, 5.0) is None
    assert state.evaluate_soc_thresholds("dev-1", 29.0, THRESHOLDS, 5.0) is None
    assert state.evaluate_soc_thresholds("dev-1", 36.0, THRESHOLDS, 5.0) is None
    assert state.evaluate_soc_thresholds("dev-1", 29.0, THRESHOLDS, 5.0) == 30.0


def test_high_discharge_requires_sustained_window_hysteresis_and_rearms() -> None:
    state = AlertState()

    def evaluate(current: float, seconds: int) -> bool:
        return state.evaluate_high_discharge(
            "dev-1",
            mode="battery",
            current_amps=current,
            timestamp=T0 + timedelta(seconds=seconds),
            threshold_amps=45.0,
            duration_seconds=180.0,
        )

    assert evaluate(-50.0, 0) is False
    assert evaluate(-50.0, 120) is False
    assert evaluate(-50.0, 179) is False
    assert evaluate(-50.0, 180) is True
    assert evaluate(-50.0, 240) is False

    # Still inside the hysteresis band (> 45 - 5 A): alert stays active.
    assert evaluate(-42.0, 300) is False
    # Dropping to the reset threshold re-arms the detector.
    assert evaluate(-40.0, 360) is False
    # The sustained timer restarts from scratch.
    assert evaluate(-50.0, 420) is False
    assert evaluate(-50.0, 600) is True


def test_high_discharge_is_disabled_by_default_and_ignores_non_battery() -> None:
    state = AlertState()
    assert (
        state.evaluate_high_discharge(
            "dev-1",
            mode="battery",
            current_amps=-100.0,
            timestamp=T0,
            threshold_amps=0.0,
            duration_seconds=0.0,
        )
        is False
    )

    assert (
        state.evaluate_high_discharge(
            "dev-1",
            mode="battery",
            current_amps=-50.0,
            timestamp=T0,
            threshold_amps=45.0,
            duration_seconds=0.0,
        )
        is True
    )

    state.reset_device("dev-1")
    assert (
        state.evaluate_high_discharge(
            "dev-1",
            mode="grid",
            current_amps=-50.0,
            timestamp=T0,
            threshold_amps=45.0,
            duration_seconds=0.0,
        )
        is False
    )


def test_alert_state_stale_marks_once_and_clears_on_recovery() -> None:
    state = AlertState()
    assert state.is_stale("dev-1") is False
    assert state.mark_stale("dev-1") is True
    assert state.is_stale("dev-1") is True
    assert state.mark_stale("dev-1") is False
    assert state.clear_stale("dev-1") is True
    assert state.is_stale("dev-1") is False
    assert state.clear_stale("dev-1") is False


def test_stale_telemetry_interrupts_pending_high_discharge_window() -> None:
    state = AlertState()

    def evaluate(seconds: int) -> bool:
        return state.evaluate_high_discharge(
            "dev-1",
            mode="battery",
            current_amps=-50.0,
            timestamp=T0 + timedelta(seconds=seconds),
            threshold_amps=45.0,
            duration_seconds=180.0,
        )

    assert evaluate(0) is False
    assert state.mark_stale("dev-1") is True
    assert evaluate(300) is False
    assert evaluate(480) is True


def test_mute_state_tracks_window_expiry_and_unmute() -> None:
    now = [T0]
    mute = MuteState(clock=lambda: now[0])

    assert mute.is_muted() is False
    until = mute.mute_for(7200)
    assert until == T0 + timedelta(hours=2)
    assert mute.mute_until == until
    assert mute.is_muted() is True
    assert mute.remaining() == timedelta(hours=2)

    now[0] = T0 + timedelta(hours=1)
    assert mute.remaining() == timedelta(hours=1)

    now[0] = T0 + timedelta(hours=2)
    assert mute.is_muted() is False
    assert mute.mute_until is None

    mute.mute_until_instant(T0 + timedelta(hours=3))
    assert mute.is_muted() is True
    mute.unmute()
    assert mute.is_muted() is False
    assert mute.remaining() == timedelta(0)
