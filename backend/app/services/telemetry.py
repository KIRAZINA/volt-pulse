"""Telemetry ingestion service: normalize snapshots, update SoC, and emit events."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import DEFAULT_SOC_THRESHOLDS, Settings
from app.core.logging import get_logger
from app.db.models import BatteryProfile as BatteryProfileModel
from app.db.models import Device, DeviceEvent, TelemetrySample
from app.domain.soc_engine import (
    DEFAULT_MAX_GAP_SECONDS,
    ResolvedBatteryProfile,
    SoCEngine,
    SoCMethod,
    SoCState,
)
from app.domain.telemetry import (
    BatteryChemistry,
    DeviceInfo,
    InverterMode,
    NominalVoltage,
    TelemetrySnapshot,
)
from app.domain.telemetry import BatteryProfile as DomainBatteryProfile
from app.providers.base import ProviderAuthenticationError
from app.providers.registry import ProviderRegistry
from app.services.alerts import AlertState
from app.services.notifications import EventNotifier, build_telegram_notifier

logger = get_logger(__name__)

DEFAULT_LOW_BATTERY_SOC_THRESHOLD = 20.0
_GRID_MODES = frozenset({InverterMode.GRID.value, InverterMode.BYPASS.value})
_BATTERY_MODE = InverterMode.BATTERY.value


@dataclass(frozen=True, slots=True)
class IngestionResult:
    """Structured result of persisting one telemetry snapshot."""

    sample: TelemetrySample
    events: list[DeviceEvent]
    runtime_hours: float | None
    soc_state: SoCState
    resolved_profile: ResolvedBatteryProfile


@dataclass(frozen=True, slots=True)
class CalibrationResult:
    """Result of manually anchoring a device's latest SoC sample."""

    sample: TelemetrySample
    event: DeviceEvent


@dataclass(frozen=True, slots=True)
class RecalculationResult:
    """Summary of replaying stored telemetry samples through the SoC engine."""

    updated_count: int
    latest_calc_soc: float | None
    latest_soc_method: SoCMethod | None


@dataclass(frozen=True, slots=True)
class PollResult:
    """Structured result of polling a provider for one device.

    Provider and registry failures are captured in ``error`` instead of
    raising, so callers such as the background poller can keep running.
    """

    sample: TelemetrySample | None
    events: list[DeviceEvent]
    runtime_hours: float | None
    error: str | None = None
    soc_state: SoCState | None = None
    resolved_profile: ResolvedBatteryProfile | None = None

    @property
    def succeeded(self) -> bool:
        """Return ``True`` when a provider snapshot was ingested successfully."""
        return self.error is None and self.sample is not None


def domain_profile_from_orm(
    orm_profile: BatteryProfileModel | None,
) -> DomainBatteryProfile:
    """Convert an ORM battery profile row to the canonical domain model."""
    if orm_profile is None:
        return DomainBatteryProfile()
    return DomainBatteryProfile(
        chemistry=BatteryChemistry(orm_profile.chemistry),
        nominal_voltage=cast(NominalVoltage | None, orm_profile.nominal_voltage),
        capacity_ah=orm_profile.capacity_ah,
        full_charge_voltage=orm_profile.full_charge_voltage,
        cutoff_voltage=orm_profile.cutoff_voltage,
        charge_efficiency=orm_profile.charge_efficiency,
        tail_current_amps=orm_profile.tail_current_amps,
        internal_resistance_ohms=orm_profile.internal_resistance_ohms,
    )


def estimate_runtime_for_sample(
    sample: TelemetrySample,
    orm_profile: BatteryProfileModel | None,
) -> float | None:
    """Compute runtime hours for a saved sample using its persisted voltage/current."""
    if sample.calc_soc is None:
        return None
    domain_profile = domain_profile_from_orm(orm_profile)
    resolved = SoCEngine.resolve_profile(domain_profile, sample.battery_voltage)
    return SoCEngine.estimate_runtime_hours(
        sample.calc_soc,
        sample.battery_current,
        resolved,
    )


def estimate_charge_for_sample(
    sample: TelemetrySample,
    orm_profile: BatteryProfileModel | None,
) -> float | None:
    """Compute the charge ETA dynamically from a saved sample and battery profile."""
    if sample.calc_soc is None:
        return None
    resolved = SoCEngine.resolve_profile(
        domain_profile_from_orm(orm_profile), sample.battery_voltage
    )
    return SoCEngine.estimate_charge_minutes(sample.calc_soc, sample.battery_current, resolved)


class TelemetryService:
    """Ingest telemetry snapshots and poll configured inverter providers.

    The service uses the caller's ``AsyncSession`` and flushes new rows so ids
    are assigned, but intentionally leaves the transaction boundary (commit or
    rollback) to the API endpoint or background poller that invoked it.
    """

    def __init__(
        self,
        *,
        max_gap_seconds: float = float(DEFAULT_MAX_GAP_SECONDS),
        low_battery_soc_threshold: float = DEFAULT_LOW_BATTERY_SOC_THRESHOLD,
        smartess_credentials: Mapping[str, Any] | None = None,
        notifier: EventNotifier | None = None,
        alert_soc_thresholds: Sequence[float] | None = None,
        alert_soc_hysteresis_pct: float = 5.0,
        alert_high_discharge_amps: float = 0.0,
        alert_high_discharge_seconds: float = 180.0,
        telemetry_stale_seconds: float = 900.0,
        alert_state: AlertState | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if max_gap_seconds <= 0:
            raise ValueError("max_gap_seconds must be positive.")
        if not 0.0 <= low_battery_soc_threshold <= 100.0:
            raise ValueError("low_battery_soc_threshold must be between 0.0 and 100.0.")
        if alert_soc_thresholds is None:
            resolved_thresholds = tuple(
                sorted({*DEFAULT_SOC_THRESHOLDS, float(low_battery_soc_threshold)}, reverse=True)
            )
        else:
            values: list[float] = []
            for raw_threshold in alert_soc_thresholds:
                threshold = float(raw_threshold)
                if not 0.0 <= threshold <= 100.0:
                    raise ValueError("alert_soc_thresholds must be between 0.0 and 100.0.")
                if threshold not in values:
                    values.append(threshold)
            resolved_thresholds = tuple(sorted(values, reverse=True))
        if not 0.0 <= alert_soc_hysteresis_pct <= 100.0:
            raise ValueError("alert_soc_hysteresis_pct must be between 0.0 and 100.0.")
        if alert_high_discharge_amps < 0.0:
            raise ValueError("alert_high_discharge_amps must be non-negative.")
        if alert_high_discharge_seconds < 0.0:
            raise ValueError("alert_high_discharge_seconds must be non-negative.")
        if telemetry_stale_seconds < 0.0:
            raise ValueError("telemetry_stale_seconds must be non-negative.")
        self.max_gap_seconds = float(max_gap_seconds)
        self.low_battery_soc_threshold = float(low_battery_soc_threshold)
        self.alert_soc_thresholds = resolved_thresholds
        self.alert_soc_hysteresis_pct = float(alert_soc_hysteresis_pct)
        self.alert_high_discharge_amps = float(alert_high_discharge_amps)
        self.alert_high_discharge_seconds = float(alert_high_discharge_seconds)
        self.telemetry_stale_seconds = float(telemetry_stale_seconds)
        self._smartess_credentials: dict[str, Any] | None = (
            dict(smartess_credentials) if smartess_credentials is not None else None
        )
        self._notifier: EventNotifier | None = notifier
        self._alert_state = alert_state or AlertState()
        self._clock = clock or (lambda: datetime.now(UTC))

    @property
    def notifier(self) -> EventNotifier | None:
        """Return the configured event notifier, if any."""
        return self._notifier

    @property
    def alert_state(self) -> AlertState:
        """Return the process-local alert state used for edge detection."""
        return self._alert_state

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        notifier: EventNotifier | None = None,
        alert_state: AlertState | None = None,
    ) -> TelemetryService:
        """Build a service configured from application settings."""
        return cls(
            max_gap_seconds=float(settings.max_soc_gap_seconds),
            low_battery_soc_threshold=settings.low_battery_soc_threshold,
            smartess_credentials=settings.smartess_credentials(),
            notifier=notifier if notifier is not None else build_telegram_notifier(settings),
            alert_soc_thresholds=settings.alert_soc_threshold_list(),
            alert_soc_hysteresis_pct=settings.alert_soc_hysteresis_pct,
            alert_high_discharge_amps=settings.alert_high_discharge_amps,
            alert_high_discharge_seconds=float(settings.alert_high_discharge_seconds),
            telemetry_stale_seconds=float(settings.telemetry_stale_seconds),
            alert_state=alert_state,
        )

    async def ingest_snapshot(
        self,
        session: AsyncSession,
        device: Device,
        snapshot: TelemetrySnapshot,
    ) -> IngestionResult:
        """Persist one snapshot, update SoC state, and emit transition events."""
        previous_sample = await self._load_latest_sample(session, device.id)
        previous_state = _soc_state_from_sample(previous_sample)
        domain_profile = domain_profile_from_orm(device.battery_profile)
        if (
            previous_sample is not None
            and previous_state is not None
            and _is_duplicate_smartess_snapshot(previous_sample, snapshot)
        ):
            logger.debug(
                "Skipping duplicate SmartESS telemetry snapshot",
                extra={
                    "event": "telemetry.duplicate_skipped",
                    "device_id": str(device.id),
                    "provider": snapshot.provider,
                },
            )
            return IngestionResult(
                sample=previous_sample,
                events=[],
                runtime_hours=estimate_runtime_for_sample(previous_sample, device.battery_profile),
                soc_state=previous_state,
                resolved_profile=SoCEngine.resolve_profile(
                    domain_profile,
                    previous_sample.battery_voltage,
                ),
            )
        snapshot_timestamp = _normalize_sample_timestamp(snapshot.timestamp)
        previous_timestamp = (
            _normalize_sample_timestamp(previous_sample.timestamp)
            if previous_sample is not None
            else None
        )
        # Providers can return their last cached reading during an outage. Only a
        # newer, sufficiently recent sample ends the watchdog's stale state.
        is_stale = self._alert_state.is_stale(device.id)
        was_stale = (
            is_stale
            and (previous_timestamp is None or snapshot_timestamp > previous_timestamp)
            and (self._now() - snapshot_timestamp).total_seconds() < self.telemetry_stale_seconds
        )
        evaluate_alerts = (
            previous_timestamp is None or snapshot_timestamp > previous_timestamp
        ) and (not is_stale or was_stale)

        soc_state = SoCEngine.update(
            previous_state,
            snapshot,
            domain_profile,
            max_gap_seconds=self.max_gap_seconds,
        )
        resolved_profile = SoCEngine.resolve_profile(
            domain_profile,
            snapshot.battery_voltage,
        )
        runtime_hours = SoCEngine.estimate_runtime_hours(
            soc_state.soc_percent,
            snapshot.battery_current,
            resolved_profile,
        )

        outage_started_at: datetime | None = None
        if previous_sample is not None:
            previous_mode = str(previous_sample.mode).lower()
            if previous_mode == _BATTERY_MODE and snapshot.mode.value in _GRID_MODES:
                outage_started_at = await self._load_grid_lost_timestamp(session, device.id)
                if outage_started_at is None:
                    outage_started_at = _normalize_sample_timestamp(previous_sample.timestamp)

        sample = _build_sample(device, snapshot, soc_state)
        events = self._build_events(
            device,
            previous_sample,
            snapshot,
            soc_state,
            outage_started_at=outage_started_at,
            was_stale=was_stale,
            evaluate_alerts=evaluate_alerts,
        )
        session.add(sample)
        for event in events:
            session.add(event)
        await session.flush()
        if was_stale:
            self._alert_state.clear_stale(device.id)

        await self._dispatch_events(device, events)

        return IngestionResult(
            sample=sample,
            events=events,
            runtime_hours=runtime_hours,
            soc_state=soc_state,
            resolved_profile=resolved_profile,
        )

    async def poll_device(
        self,
        session: AsyncSession,
        device: Device,
        registry: ProviderRegistry,
        provider_credentials: dict[str, Any] | None = None,
    ) -> PollResult:
        """Fetch the latest snapshot from a provider and ingest it.

        Provider lookup, authentication, and fetch failures are wrapped into
        ``PollResult.error``; persistence failures are still raised so callers
        can roll back their database transaction.
        """
        if provider_credentials is not None:
            credentials = dict(provider_credentials)
        elif device.provider.strip().lower() == "smartess" and self._smartess_credentials:
            credentials = dict(self._smartess_credentials)
        else:
            credentials = {}
        try:
            provider = registry.get(device.provider)
            device_info = DeviceInfo(
                device_id=device.external_device_id,
                name=device.name,
                provider=device.provider,
                model=device.model or "unknown",
                serial_number=device.serial_number or "unknown",
            )
            auth_session = await provider.authenticate(credentials)
            try:
                snapshot = await provider.fetch_latest(auth_session, device_info)
            except ProviderAuthenticationError:
                # Cached sessions can expire or be revoked server-side; retry once
                # with a fresh authentication before reporting a failure.
                auth_session = await provider.authenticate(credentials)
                snapshot = await provider.fetch_latest(auth_session, device_info)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            logger.warning(
                "Provider poll failed",
                extra={
                    "event": "telemetry.poll_failed",
                    "device_id": str(device.id),
                    "provider": device.provider,
                    "error": error,
                },
            )
            return PollResult(
                sample=None,
                events=[],
                runtime_hours=None,
                error=error,
            )

        ingestion = await self.ingest_snapshot(session, device, snapshot)
        return PollResult(
            sample=ingestion.sample,
            events=ingestion.events,
            runtime_hours=ingestion.runtime_hours,
            error=None,
            soc_state=ingestion.soc_state,
            resolved_profile=ingestion.resolved_profile,
        )

    async def calibrate_soc(
        self,
        session: AsyncSession,
        device: Device,
        soc_percent: float,
        note: str | None = None,
    ) -> CalibrationResult | None:
        """Anchor the latest sample at ``soc_percent`` and record an event.

        Returns ``None`` when the device has no telemetry samples yet. The
        caller owns the transaction boundary.
        """
        if not 0.0 <= soc_percent <= 100.0:
            raise ValueError("soc_percent must be between 0.0 and 100.0.")
        sample = await self._load_latest_sample(session, device.id)
        if sample is None:
            return None

        sample.calc_soc = float(soc_percent)
        sample.soc_method = "manual_calibration"
        normalized_note = note.strip() if note is not None else ""
        message = f"Battery state of charge manually calibrated to {soc_percent:.1f}%."
        if normalized_note:
            message = f"{message} Note: {normalized_note}"
        event = DeviceEvent(
            device_id=device.id,
            event_type="soc_calibrated",
            severity="info",
            message=message,
            timestamp=datetime.now(UTC),
            metadata_json={
                "soc_percent": float(soc_percent),
                "method": "manual_calibration",
                "source": "manual",
                "note": normalized_note or None,
            },
        )
        session.add(event)
        await session.flush()
        return CalibrationResult(sample=sample, event=event)

    async def recalculate_telemetry(
        self,
        session: AsyncSession,
        device: Device,
        orm_profile: BatteryProfileModel | None,
    ) -> RecalculationResult:
        """Replay stored samples in timestamp order with the current profile.

        Samples marked ``manual_calibration`` are preserved as fixed anchors:
        their stored SoC seeds the engine state for following samples instead
        of being overwritten by OCV or Coulomb counting. Returns the number of
        samples replayed plus the latest resulting SoC and method.
        """
        statement = (
            select(TelemetrySample)
            .where(TelemetrySample.device_id == device.id)
            .order_by(TelemetrySample.timestamp.asc(), TelemetrySample.id.asc())
        )
        result = await session.execute(statement)
        samples = list(result.scalars().all())
        domain_profile = domain_profile_from_orm(orm_profile)

        state: SoCState | None = None
        for sample in samples:
            timestamp = _normalize_sample_timestamp(sample.timestamp)
            if sample.soc_method == "manual_calibration" and sample.calc_soc is not None:
                state = SoCState(
                    soc_percent=float(sample.calc_soc),
                    last_timestamp=timestamp,
                    last_voltage=float(sample.battery_voltage),
                    last_current=float(sample.battery_current),
                    method="manual_calibration",
                )
                continue
            snapshot = _snapshot_from_sample(device, sample, timestamp)
            state = SoCEngine.update(
                state,
                snapshot,
                domain_profile,
                max_gap_seconds=self.max_gap_seconds,
            )
            sample.calc_soc = state.soc_percent
            sample.soc_method = state.method

        await session.flush()
        return RecalculationResult(
            updated_count=len(samples),
            latest_calc_soc=state.soc_percent if state is not None else None,
            latest_soc_method=state.method if state is not None else None,
        )

    async def _dispatch_events(
        self,
        device: Device,
        events: list[DeviceEvent],
    ) -> None:
        """Deliver newly emitted events to the notifier without ever raising."""
        notifier = self._notifier
        if notifier is None or not events:
            return
        for event in events:
            try:
                await notifier.notify_event(device, event)
            except Exception as exc:
                logger.warning(
                    "Event notification failed",
                    extra={
                        "event": "notifications.dispatch_failed",
                        "device_id": str(device.id),
                        "event_type": event.event_type,
                        "error_type": type(exc).__name__,
                    },
                )

    async def check_telemetry_watchdog(
        self,
        session: AsyncSession,
        device: Device,
        *,
        now: datetime | None = None,
    ) -> list[DeviceEvent]:
        """Emit one ``telemetry_stale`` event when a device stops reporting.

        The alert fires at most once until ``ingest_snapshot`` records a new
        sample (which emits ``telemetry_recovered``). State is process-local.
        """
        threshold = self.telemetry_stale_seconds
        if threshold <= 0.0:
            return []
        current = _normalize_sample_timestamp(now) if now is not None else self._now()
        latest = await self._load_latest_sample(session, device.id)
        if latest is not None:
            reference = _normalize_sample_timestamp(latest.timestamp)
            metadata: dict[str, Any] = {
                "last_sample_at": reference.isoformat(),
                "threshold_seconds": threshold,
            }
        else:
            created_at = getattr(device, "created_at", None)
            if created_at is None:
                return []
            reference = _normalize_sample_timestamp(created_at)
            metadata = {
                "last_sample_at": None,
                "threshold_seconds": threshold,
            }
        age_seconds = max((current - reference).total_seconds(), 0.0)
        if age_seconds < threshold:
            return []
        if not self._alert_state.mark_stale(device.id):
            return []
        metadata["age_seconds"] = age_seconds
        minutes = max(round(age_seconds / 60.0), 0)
        event = DeviceEvent(
            device_id=device.id,
            event_type="telemetry_stale",
            severity="warning",
            message=f"No telemetry received from the device for {minutes} min.",
            timestamp=current,
            metadata_json=metadata,
        )
        session.add(event)
        await session.flush()
        await self._dispatch_events(device, [event])
        return [event]

    async def _load_latest_sample(
        self,
        session: AsyncSession,
        device_id: UUID,
    ) -> TelemetrySample | None:
        statement = (
            select(TelemetrySample)
            .where(TelemetrySample.device_id == device_id)
            .order_by(TelemetrySample.timestamp.desc(), TelemetrySample.id.desc())
            .limit(1)
        )
        result = await session.execute(statement)
        return result.scalars().first()

    async def _load_grid_lost_timestamp(
        self,
        session: AsyncSession,
        device_id: UUID,
    ) -> datetime | None:
        statement = (
            select(DeviceEvent)
            .where(
                DeviceEvent.device_id == device_id,
                DeviceEvent.event_type == "grid_lost",
            )
            .order_by(DeviceEvent.timestamp.desc(), DeviceEvent.id.desc())
            .limit(1)
        )
        result = await session.execute(statement)
        event = result.scalars().first()
        if event is None:
            return None
        return _normalize_sample_timestamp(event.timestamp)

    def _now(self) -> datetime:
        value = self._clock()
        return _normalize_sample_timestamp(value)

    def _build_events(
        self,
        device: Device,
        previous: TelemetrySample | None,
        snapshot: TelemetrySnapshot,
        soc_state: SoCState,
        *,
        outage_started_at: datetime | None = None,
        was_stale: bool = False,
        evaluate_alerts: bool = True,
    ) -> list[DeviceEvent]:
        events: list[DeviceEvent] = []
        new_mode = snapshot.mode.value
        snapshot_timestamp = _normalize_sample_timestamp(snapshot.timestamp)

        if previous is not None:
            previous_mode = str(previous.mode).lower()
            if previous_mode in _GRID_MODES and new_mode == _BATTERY_MODE:
                events.append(
                    DeviceEvent(
                        device_id=device.id,
                        event_type="grid_lost",
                        severity="warning",
                        message="Grid power lost; inverter switched to battery mode.",
                        timestamp=snapshot.timestamp,
                        metadata_json={
                            "previous_mode": previous_mode,
                            "mode": new_mode,
                        },
                    )
                )
            elif previous_mode == _BATTERY_MODE and new_mode in _GRID_MODES:
                outage_seconds = 0.0
                if outage_started_at is not None:
                    outage_seconds = max(
                        (
                            snapshot_timestamp - _normalize_sample_timestamp(outage_started_at)
                        ).total_seconds(),
                        0.0,
                    )
                events.append(
                    DeviceEvent(
                        device_id=device.id,
                        event_type="grid_restored",
                        severity="info",
                        message="Grid power restored; inverter left battery mode.",
                        timestamp=snapshot.timestamp,
                        metadata_json={
                            "previous_mode": previous_mode,
                            "mode": new_mode,
                            "outage_seconds": outage_seconds,
                            "calc_soc": soc_state.soc_percent,
                        },
                    )
                )

        if soc_state.method == "full_calibration" and (
            previous is None or previous.soc_method != "full_calibration"
        ):
            events.append(
                DeviceEvent(
                    device_id=device.id,
                    event_type="soc_calibrated",
                    severity="info",
                    message="Battery state of charge calibrated to 100% at full charge.",
                    timestamp=snapshot.timestamp,
                    metadata_json={
                        "soc_percent": soc_state.soc_percent,
                        "method": soc_state.method,
                    },
                )
            )

        previous_soc = previous.calc_soc if previous is not None else None
        if evaluate_alerts and self.alert_soc_thresholds:
            fired_threshold = self._alert_state.evaluate_soc_thresholds(
                device.id,
                soc_state.soc_percent,
                self.alert_soc_thresholds,
                self.alert_soc_hysteresis_pct,
            )
            if fired_threshold is not None:
                lowest_threshold = min(self.alert_soc_thresholds)
                severity = "critical" if fired_threshold <= lowest_threshold + 1e-9 else "warning"
                events.append(
                    DeviceEvent(
                        device_id=device.id,
                        event_type="low_battery",
                        severity=severity,
                        message=(
                            f"Battery state of charge {soc_state.soc_percent:.1f}% is at or "
                            f"below the {fired_threshold:.1f}% threshold."
                        ),
                        timestamp=snapshot.timestamp,
                        metadata_json={
                            "calc_soc": soc_state.soc_percent,
                            "previous_calc_soc": previous_soc,
                            "threshold": fired_threshold,
                        },
                    )
                )

        if evaluate_alerts and self.alert_high_discharge_amps > 0.0:
            high_discharge = self._alert_state.evaluate_high_discharge(
                device.id,
                mode=new_mode,
                current_amps=snapshot.battery_current,
                timestamp=snapshot_timestamp,
                threshold_amps=self.alert_high_discharge_amps,
                duration_seconds=self.alert_high_discharge_seconds,
            )
            if high_discharge:
                discharge_amps = abs(snapshot.battery_current)
                events.append(
                    DeviceEvent(
                        device_id=device.id,
                        event_type="high_discharge",
                        severity="warning",
                        message=(
                            f"High battery discharge: {discharge_amps:.1f} A sustained for "
                            f"{round(self.alert_high_discharge_seconds)} s."
                        ),
                        timestamp=snapshot.timestamp,
                        metadata_json={
                            "battery_current": snapshot.battery_current,
                            "discharge_amps": discharge_amps,
                            "duration_seconds": self.alert_high_discharge_seconds,
                            "threshold_amps": self.alert_high_discharge_amps,
                        },
                    )
                )

        if was_stale:
            events.append(
                DeviceEvent(
                    device_id=device.id,
                    event_type="telemetry_recovered",
                    severity="info",
                    message="Telemetry has resumed.",
                    timestamp=snapshot.timestamp,
                    metadata_json={
                        "previous_sample_at": (
                            _normalize_sample_timestamp(previous.timestamp).isoformat()
                            if previous is not None
                            else None
                        ),
                    },
                )
            )

        return events


def _normalize_sample_timestamp(timestamp: datetime) -> datetime:
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        return timestamp.replace(tzinfo=UTC)
    return timestamp.astimezone(UTC)


_TELEMETRY_COMPARE_FIELDS = (
    "grid_voltage",
    "grid_frequency",
    "load_watts",
    "load_percent",
    "pv_voltage",
    "pv_watts",
    "battery_voltage",
    "battery_current",
    "battery_power",
    "raw_soc",
    "temperature",
)


def _canonical_gts(value: object) -> str | None:
    """Canonicalize a SmartESS ``gts`` marker for equality checks only.

    SmartESS reports ``gts`` with a multi-hour offset from UTC and as either a
    numeric millisecond timestamp or an ISO string depending on the endpoint.
    It is never compared against wall-clock time; canonicalizing numeric forms
    lets equivalent values match across payload variants.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        value = Decimal(str(value))
    elif isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            value = Decimal(stripped)
        except (InvalidOperation, ValueError):
            return stripped
    else:
        return None
    if not value.is_finite():
        return None
    if value == value.to_integral_value():
        return str(int(value))
    return format(value.normalize(), "f")


def _smartess_gts(raw_payload: Mapping[str, Any] | None) -> str | None:
    if not isinstance(raw_payload, Mapping):
        return None
    last_data = raw_payload.get("last_data")
    if not isinstance(last_data, Mapping):
        return None
    value = last_data.get("gts")
    if value is None:
        for key, candidate in last_data.items():
            if isinstance(key, str) and key.lower() == "gts":
                value = candidate
                break
    return _canonical_gts(value)


def _scalar_values_equal(left: object, right: object) -> bool:
    if left is None or right is None:
        return left is right
    if isinstance(left, bool) or isinstance(right, bool):
        return bool(left) == bool(right)
    try:
        return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-9)
    except (TypeError, ValueError):
        return left == right


def _is_duplicate_smartess_snapshot(
    previous_sample: TelemetrySample,
    snapshot: TelemetrySnapshot,
) -> bool:
    """Return whether a SmartESS poll repeats the stored sample unchanged.

    Only an equal ``last_data.gts`` marker combined with unchanged normalized
    telemetry values is suppressed. Missing or malformed markers always ingest
    normally, and the marker's timezone offset is irrelevant to freshness and
    watchdog checks.
    """
    if snapshot.provider.strip().lower() != "smartess":
        return False
    previous_gts = _smartess_gts(previous_sample.raw_payload)
    current_gts = _smartess_gts(snapshot.raw_payload)
    if previous_gts is None or current_gts is None or previous_gts != current_gts:
        return False
    if bool(previous_sample.is_online) != snapshot.is_online:
        return False
    if str(previous_sample.mode).lower() != snapshot.mode.value:
        return False
    return all(
        _scalar_values_equal(getattr(previous_sample, field), getattr(snapshot, field))
        for field in _TELEMETRY_COMPARE_FIELDS
    )


def _snapshot_from_sample(
    device: Device,
    sample: TelemetrySample,
    timestamp: datetime,
) -> TelemetrySnapshot:
    return TelemetrySnapshot(
        device_id=device.external_device_id,
        provider=device.provider,
        timestamp=timestamp,
        is_online=bool(sample.is_online),
        grid_voltage=sample.grid_voltage,
        grid_frequency=sample.grid_frequency,
        load_watts=sample.load_watts,
        load_percent=sample.load_percent,
        pv_voltage=sample.pv_voltage,
        pv_watts=sample.pv_watts,
        battery_voltage=float(sample.battery_voltage),
        battery_current=float(sample.battery_current),
        battery_power=sample.battery_power,
        raw_soc=sample.raw_soc,
        temperature=sample.temperature,
        mode=InverterMode(str(sample.mode)),
        raw_payload=dict(sample.raw_payload) if sample.raw_payload else {},
    )


def _soc_state_from_sample(sample: TelemetrySample | None) -> SoCState | None:
    if sample is None or sample.calc_soc is None or sample.soc_method is None:
        return None
    timestamp = _normalize_sample_timestamp(sample.timestamp)
    try:
        return SoCState(
            soc_percent=float(sample.calc_soc),
            last_timestamp=timestamp,
            last_voltage=float(sample.battery_voltage),
            last_current=float(sample.battery_current),
            method=cast(SoCMethod, sample.soc_method),
        )
    except ValueError:
        logger.warning(
            "Ignoring telemetry sample with invalid stored SoC state",
            extra={
                "event": "telemetry.invalid_soc_state",
                "sample_id": sample.id,
            },
        )
        return None


def _build_sample(
    device: Device,
    snapshot: TelemetrySnapshot,
    soc_state: SoCState,
) -> TelemetrySample:
    return TelemetrySample(
        device_id=device.id,
        timestamp=snapshot.timestamp,
        is_online=snapshot.is_online,
        grid_voltage=snapshot.grid_voltage,
        grid_frequency=snapshot.grid_frequency,
        load_watts=snapshot.load_watts,
        load_percent=snapshot.load_percent,
        pv_voltage=snapshot.pv_voltage,
        pv_watts=snapshot.pv_watts,
        battery_voltage=snapshot.battery_voltage,
        battery_current=snapshot.battery_current,
        battery_power=snapshot.battery_power,
        raw_soc=snapshot.raw_soc,
        temperature=snapshot.temperature,
        mode=snapshot.mode.value,
        calc_soc=soc_state.soc_percent,
        soc_method=soc_state.method,
        raw_payload=dict(snapshot.raw_payload),
    )
