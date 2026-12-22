"""Daily consumption and grid-availability aggregation.

Pure domain logic: callers pass stored telemetry samples for one local calendar
day and receive a structured series plus summary statistics. No I/O, no clock
reads, no database access.

Consumption is deliberately honest about its source. A measured ``load_watts``
is preferred; when it is missing during a battery-mode sample the inverter's
battery power is used and clearly flagged as an estimate; when neither exists
the load percentage is carried through so a grid period is never plotted as a
fake ``0 W``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict

ConsumptionSource = Literal["measured", "estimated_battery_power", "load_percent", "none"]
GridState = Literal["on", "off", "unknown"]

# A central grid connection reads well above this; below it the grid is absent.
GRID_VOLTAGE_PRESENT_THRESHOLD = 50.0
# Samples further apart than this are not treated as a continuous segment.
# One hour tolerates slow or hourly polling while still discarding real outages
# in the telemetry record; durations are therefore approximate for sparse data.
MAX_SEGMENT_GAP_SECONDS = 3600.0
# Below this the load percentage is considered noise rather than real load.
MIN_LOAD_PERCENT = 0.0


@dataclass(frozen=True, slots=True)
class DailySample:
    """One stored telemetry sample reduced to the fields the daily view needs."""

    timestamp: datetime
    battery_voltage: float
    battery_current: float
    mode: str
    grid_voltage: float | None = None
    load_watts: float | None = None
    load_percent: float | None = None

    def __post_init__(self) -> None:
        if self.timestamp.tzinfo is None or self.timestamp.utcoffset() is None:
            raise ValueError("timestamp must be timezone-aware.")
        object.__setattr__(self, "timestamp", self.timestamp.astimezone(UTC))


class DailyPoint(BaseModel):
    """One point on the daily series."""

    model_config = ConfigDict(frozen=True)

    timestamp: datetime
    grid_voltage: float | None
    grid_present: bool | None
    grid_state: GridState
    consumption_watts: float | None
    consumption_source: ConsumptionSource
    load_percent: float | None
    mode: str


class DailySummary(BaseModel):
    """Aggregate statistics for the day."""

    model_config = ConfigDict(frozen=True)

    uptime_minutes: float
    outage_minutes: float
    outage_count: int
    grid_voltage_min: float | None
    grid_voltage_avg: float | None
    grid_voltage_max: float | None
    peak_consumption_watts: float | None
    avg_consumption_watts: float | None
    peak_load_percent: float | None
    avg_load_percent: float | None
    measured_sample_count: int
    estimated_sample_count: int
    load_percent_sample_count: int


class DailyReport(BaseModel):
    """Structured daily series plus summary for one device and one local day."""

    model_config = ConfigDict(frozen=True)

    device_id: str
    day: str
    timezone: str
    window_start: datetime
    window_end: datetime
    sample_count: int
    points: list[DailyPoint]
    summary: DailySummary


def parse_timezone(tz_name: str | None) -> ZoneInfo:
    """Resolve an IANA timezone name, rejecting blank or unknown values."""
    if not tz_name or not tz_name.strip():
        raise ValueError("Timezone must be a non-empty IANA name.")
    cleaned = tz_name.strip()
    try:
        return ZoneInfo(cleaned)
    except Exception as exc:
        raise ValueError(f"Unknown timezone: {cleaned!r}.") from exc


def resolve_timezone(tz_name: str | None) -> ZoneInfo:
    """Resolve a timezone name, falling back to UTC for internal callers."""
    try:
        return parse_timezone(tz_name)
    except ValueError:
        return ZoneInfo("UTC")


def local_day_bounds(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """Return the UTC window ``[start, end)`` covering one local calendar day."""
    start_local = datetime.combine(day, time.min, tzinfo=tz)
    end_local = start_local + timedelta(days=1)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


def today_in(tz: ZoneInfo) -> date:
    """Return the current local date in ``tz``."""
    return datetime.now(UTC).astimezone(tz).date()


def _grid_state(sample: DailySample) -> GridState:
    """Resolve grid presence without turning missing telemetry into an outage.

    Measured voltage wins when present (``0 V`` therefore means OFF even if the
    inverter mode field lags). Mode is only a fallback for samples with no
    voltage reading, and anything other than explicit grid/battery modes is
    reported as unknown so it is excluded from outage and voltage statistics.
    """
    if sample.grid_voltage is not None:
        return "on" if sample.grid_voltage > GRID_VOLTAGE_PRESENT_THRESHOLD else "off"
    mode = sample.mode.strip().lower()
    if mode == "grid":
        return "on"
    if mode == "battery":
        return "off"
    return "unknown"


def _consumption(sample: DailySample) -> tuple[float | None, ConsumptionSource]:
    """Resolve one sample's consumption and label where the number came from."""
    if sample.load_watts is not None and sample.load_watts >= 0.0:
        return float(sample.load_watts), "measured"
    if sample.mode.strip().lower() == "battery":
        estimated = abs(sample.battery_current) * sample.battery_voltage
        if estimated > 0.0:
            return estimated, "estimated_battery_power"
    if sample.load_percent is not None and sample.load_percent >= MIN_LOAD_PERCENT:
        return None, "load_percent"
    return None, "none"


class DailyAggregator:
    """Build a ``DailyReport`` from ordered samples for one local day."""

    @staticmethod
    def build(
        device_id: str,
        day: date,
        tz: ZoneInfo,
        samples: Sequence[DailySample],
    ) -> DailyReport:
        window_start, window_end = local_day_bounds(day, tz)
        ordered = sorted(samples, key=lambda sample: sample.timestamp)

        points: list[DailyPoint] = []
        for sample in ordered:
            consumption, source = _consumption(sample)
            grid_state = _grid_state(sample)
            points.append(
                DailyPoint(
                    timestamp=sample.timestamp,
                    grid_voltage=sample.grid_voltage,
                    grid_present=None if grid_state == "unknown" else grid_state == "on",
                    grid_state=grid_state,
                    consumption_watts=consumption,
                    consumption_source=source,
                    load_percent=sample.load_percent,
                    mode=sample.mode,
                )
            )

        summary = DailyAggregator._summary(ordered, points)
        return DailyReport(
            device_id=device_id,
            day=day.isoformat(),
            timezone=str(tz),
            window_start=window_start,
            window_end=window_end,
            sample_count=len(ordered),
            points=points,
            summary=summary,
        )

    @staticmethod
    def _summary(
        samples: Sequence[DailySample],
        points: Sequence[DailyPoint],
    ) -> DailySummary:
        uptime_seconds = 0.0
        outage_seconds = 0.0
        outage_count = 0
        in_outage = False
        previous_timestamp: datetime | None = None
        previous_state: GridState | None = None

        for sample, point in zip(samples, points, strict=True):
            state = point.grid_state
            if previous_timestamp is not None:
                elapsed = (sample.timestamp - previous_timestamp).total_seconds()
                if 0.0 < elapsed <= MAX_SEGMENT_GAP_SECONDS:
                    # Only attribute an interval when both ends have a known
                    # grid state; an UNKNOWN sample cannot prove an outage.
                    if previous_state in ("on", "off"):
                        if state == "on":
                            uptime_seconds += elapsed
                        elif state == "off":
                            outage_seconds += elapsed
                elif elapsed > MAX_SEGMENT_GAP_SECONDS:
                    # Telemetry was missing for too long to infer continuity;
                    # an OFF observation after the gap starts a fresh segment.
                    in_outage = False

            if state == "on":
                in_outage = False
            elif state == "off" and not in_outage:
                outage_count += 1
                in_outage = True
            # Unknown grid state neither starts nor ends an outage.
            previous_timestamp = sample.timestamp
            previous_state = state

        # Only count voltage while the grid is actually present: inverters
        # report 0 V during an outage, which would otherwise skew min/avg.
        grid_voltages = [
            point.grid_voltage
            for point in points
            if point.grid_state == "on" and point.grid_voltage is not None
        ]
        measured = [
            point.consumption_watts
            for point in points
            if point.consumption_watts is not None
            and point.consumption_source in ("measured", "estimated_battery_power")
        ]
        load_percents = [point.load_percent for point in points if point.load_percent is not None]

        return DailySummary(
            uptime_minutes=uptime_seconds / 60.0,
            outage_minutes=outage_seconds / 60.0,
            outage_count=outage_count,
            grid_voltage_min=min(grid_voltages) if grid_voltages else None,
            grid_voltage_avg=(sum(grid_voltages) / len(grid_voltages) if grid_voltages else None),
            grid_voltage_max=max(grid_voltages) if grid_voltages else None,
            peak_consumption_watts=max(measured) if measured else None,
            avg_consumption_watts=(sum(measured) / len(measured) if measured else None),
            peak_load_percent=max(load_percents) if load_percents else None,
            avg_load_percent=(sum(load_percents) / len(load_percents) if load_percents else None),
            measured_sample_count=sum(
                1 for point in points if point.consumption_source == "measured"
            ),
            estimated_sample_count=sum(
                1 for point in points if point.consumption_source == "estimated_battery_power"
            ),
            load_percent_sample_count=sum(
                1 for point in points if point.consumption_source == "load_percent"
            ),
        )
