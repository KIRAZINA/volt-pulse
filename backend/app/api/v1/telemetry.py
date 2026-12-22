"""Telemetry and device-event endpoints for API v1."""

from __future__ import annotations

import csv
import io
import re
from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import select

from app.api.v1.deps import (
    DbSession,
    RegistryDep,
    TelemetryServiceDep,
    get_device_or_404,
    get_device_with_profile_or_404,
    load_battery_profile,
    load_latest_sample,
)
from app.db.models import DeviceEvent, TelemetrySample
from app.domain.daily import DailyReport, parse_timezone, today_in
from app.domain.diagnostics import DiagnosticsEngine, DiagnosticsSample
from app.schemas.diagnostics import DiagnosticsReportRead
from app.schemas.telemetry import (
    DeviceEventRead,
    PollResponse,
    SoCCalibrationRequest,
    TelemetryLatestResponse,
    TelemetryRecalculationResponse,
    TelemetrySampleRead,
)
from app.services.daily_delivery import load_daily_report
from app.services.telemetry import (
    domain_profile_from_orm,
    estimate_charge_for_sample,
    estimate_runtime_for_sample,
)

router = APIRouter(tags=["telemetry"])

_CSV_COLUMNS: tuple[str, ...] = (
    "timestamp",
    "is_online",
    "mode",
    "battery_voltage",
    "battery_current",
    "battery_power",
    "raw_soc",
    "calc_soc",
    "soc_method",
    "grid_voltage",
    "grid_frequency",
    "load_watts",
    "load_percent",
    "pv_voltage",
    "pv_watts",
    "temperature",
)

_FILENAME_UNSAFE = re.compile(r"[^A-Za-z0-9_-]+")


def _safe_filename_part(value: str, fallback: str) -> str:
    """Reduce a value to filename-safe characters, falling back when empty."""
    cleaned = _FILENAME_UNSAFE.sub("-", value).strip("-")
    return cleaned or fallback


def _range_tag(from_utc: datetime | None, to_utc: datetime | None) -> str:
    """Name the exported window from its span, e.g. ``24h`` or ``all``."""
    if from_utc is None:
        return "all"
    end = to_utc if to_utc is not None else datetime.now(UTC)
    span_hours = max((end - from_utc).total_seconds(), 0.0) / 3600.0
    for label, hours in (("1h", 1.0), ("6h", 6.0), ("24h", 24.0), ("7d", 168.0)):
        if span_hours <= hours + 1e-6:
            return label
    return "custom"


def _csv_cell(value: object) -> str:
    """Render a sample field for CSV, keeping blanks empty rather than ``None``."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        normalized = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        return normalized.astimezone(UTC).isoformat()
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _normalize_query_timestamp(value: datetime | None, name: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{name} must include a timezone offset (ISO 8601 UTC).",
        )
    return value.astimezone(UTC)


@router.get(
    "/devices/{device_id}/diagnostics",
    response_model=DiagnosticsReportRead,
    summary="Analyze battery diagnostics",
)
async def get_device_diagnostics(
    device_id: UUID,
    db: DbSession,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    limit: Annotated[int, Query(ge=10, le=20000)] = 5000,
) -> DiagnosticsReportRead:
    """Derive SoC confidence and battery health from stored telemetry only."""
    await get_device_or_404(db, device_id)
    now = datetime.now(UTC)
    profile = await load_battery_profile(db, device_id)
    statement = (
        select(TelemetrySample)
        .where(
            TelemetrySample.device_id == device_id,
            TelemetrySample.timestamp >= now - timedelta(days=days),
        )
        .order_by(TelemetrySample.timestamp.asc(), TelemetrySample.id.asc())
        .limit(limit)
    )
    result = await db.execute(statement)
    samples = [DiagnosticsSample.model_validate(sample) for sample in result.scalars().all()]
    report = DiagnosticsEngine.analyze(
        str(device_id),
        samples,
        domain_profile_from_orm(profile),
        as_of=now,
    )
    return DiagnosticsReportRead.model_validate(report)


@router.get(
    "/devices/{device_id}/telemetry/latest",
    response_model=TelemetryLatestResponse,
    summary="Get latest telemetry sample",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "Device not found or has no telemetry samples yet.",
        }
    },
)
async def get_latest_telemetry(
    device_id: UUID,
    db: DbSession,
) -> TelemetryLatestResponse:
    """Return the newest sample and estimated runtime.

    Returns ``404`` when the device does not exist or when it has no telemetry
    samples yet.
    """
    await get_device_or_404(db, device_id)
    sample = await load_latest_sample(db, device_id)
    if sample is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No telemetry samples found for device {device_id}.",
        )
    profile = await load_battery_profile(db, device_id)
    runtime_hours = estimate_runtime_for_sample(sample, profile)
    return TelemetryLatestResponse(
        sample=TelemetrySampleRead.model_validate(sample),
        runtime_hours=runtime_hours,
        estimated_charge_minutes=estimate_charge_for_sample(sample, profile),
    )


@router.get(
    "/devices/{device_id}/telemetry",
    response_model=list[TelemetrySampleRead],
    summary="List telemetry history",
)
async def list_telemetry_history(
    device_id: UUID,
    db: DbSession,
    from_ts: Annotated[
        datetime | None,
        Query(description="Inclusive lower timestamp bound (ISO 8601 UTC)."),
    ] = None,
    to_ts: Annotated[
        datetime | None,
        Query(description="Inclusive upper timestamp bound (ISO 8601 UTC)."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> list[TelemetrySampleRead]:
    """Return samples ordered newest-first with optional time filtering."""
    await get_device_or_404(db, device_id)
    from_utc = _normalize_query_timestamp(from_ts, "from_ts")
    to_utc = _normalize_query_timestamp(to_ts, "to_ts")

    statement = select(TelemetrySample).where(TelemetrySample.device_id == device_id)
    if from_utc is not None:
        statement = statement.where(TelemetrySample.timestamp >= from_utc)
    if to_utc is not None:
        statement = statement.where(TelemetrySample.timestamp <= to_utc)
    statement = statement.order_by(
        TelemetrySample.timestamp.desc(),
        TelemetrySample.id.desc(),
    ).limit(limit)

    result = await db.execute(statement)
    return [TelemetrySampleRead.model_validate(sample) for sample in result.scalars().all()]


@router.get(
    "/devices/{device_id}/telemetry/daily",
    response_model=DailyReport,
    summary="Daily consumption and grid-availability series",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "Device not found.",
        }
    },
)
async def get_daily_telemetry(
    device_id: UUID,
    db: DbSession,
    day: Annotated[
        date | None,
        Query(alias="date", description="Local calendar day (YYYY-MM-DD). Defaults to today."),
    ] = None,
    tz: Annotated[str, Query(description="IANA timezone for the day window.")] = "Europe/Kyiv",
) -> DailyReport:
    """Return one local day of consumption and grid-voltage data plus summary."""
    await get_device_or_404(db, device_id)
    try:
        resolved_tz = parse_timezone(tz)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None
    target_day = day if day is not None else today_in(resolved_tz)
    return await load_daily_report(db, device_id, target_day, tz)


@router.get(
    "/devices/{device_id}/telemetry/export",
    summary="Export telemetry history as CSV",
    responses={
        status.HTTP_200_OK: {
            "content": {"text/csv": {}},
            "description": "Telemetry samples ordered oldest-first as a CSV attachment.",
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Device not found.",
        },
    },
)
async def export_telemetry_csv(
    device_id: UUID,
    db: DbSession,
    from_ts: Annotated[
        datetime | None,
        Query(description="Inclusive lower timestamp bound (ISO 8601 UTC)."),
    ] = None,
    to_ts: Annotated[
        datetime | None,
        Query(description="Inclusive upper timestamp bound (ISO 8601 UTC)."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=10000)] = 5000,
) -> Response:
    """Return stored samples as a downloadable CSV, oldest sample first."""
    device = await get_device_or_404(db, device_id)
    from_utc = _normalize_query_timestamp(from_ts, "from_ts")
    to_utc = _normalize_query_timestamp(to_ts, "to_ts")

    statement = select(TelemetrySample).where(TelemetrySample.device_id == device_id)
    if from_utc is not None:
        statement = statement.where(TelemetrySample.timestamp >= from_utc)
    if to_utc is not None:
        statement = statement.where(TelemetrySample.timestamp <= to_utc)
    statement = statement.order_by(
        TelemetrySample.timestamp.asc(),
        TelemetrySample.id.asc(),
    ).limit(limit)

    result = await db.execute(statement)
    samples = result.scalars().all()

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(_CSV_COLUMNS)
    for sample in samples:
        writer.writerow(
            [
                _csv_cell(sample.timestamp),
                _csv_cell(sample.is_online),
                _csv_cell(sample.mode),
                _csv_cell(sample.battery_voltage),
                _csv_cell(sample.battery_current),
                _csv_cell(sample.battery_power),
                _csv_cell(sample.raw_soc),
                _csv_cell(sample.calc_soc),
                _csv_cell(sample.soc_method),
                _csv_cell(sample.grid_voltage),
                _csv_cell(sample.grid_frequency),
                _csv_cell(sample.load_watts),
                _csv_cell(sample.load_percent),
                _csv_cell(sample.pv_voltage),
                _csv_cell(sample.pv_watts),
                _csv_cell(sample.temperature),
            ]
        )

    external_id = _safe_filename_part(str(device.external_device_id), "device")
    tag = _range_tag(from_utc, to_utc)
    filename = f"volt-pulse-{external_id}-{tag}.csv"
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/devices/{device_id}/soc/calibrate",
    response_model=TelemetryLatestResponse,
    summary="Manually calibrate battery state of charge",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "Device not found or has no telemetry samples yet.",
        }
    },
)
async def calibrate_device_soc(
    device_id: UUID,
    payload: SoCCalibrationRequest,
    db: DbSession,
    telemetry_service: TelemetryServiceDep,
) -> TelemetryLatestResponse:
    """Anchor the latest telemetry sample at a user-provided SoC percentage.

    Marks the sample with ``manual_calibration`` and records a
    ``soc_calibrated`` info event. Returns the updated latest telemetry.
    """
    device = await get_device_or_404(db, device_id)
    calibration = await telemetry_service.calibrate_soc(
        db,
        device,
        payload.soc_percent,
        payload.note,
    )
    if calibration is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No telemetry samples found for device {device_id}.",
        )
    await db.commit()
    profile = await load_battery_profile(db, device_id)
    runtime_hours = estimate_runtime_for_sample(calibration.sample, profile)
    return TelemetryLatestResponse(
        sample=TelemetrySampleRead.model_validate(calibration.sample),
        runtime_hours=runtime_hours,
        estimated_charge_minutes=estimate_charge_for_sample(calibration.sample, profile),
    )


@router.post(
    "/devices/{device_id}/telemetry/recalculate",
    response_model=TelemetryRecalculationResponse,
    summary="Recalculate historical SoC samples with the current battery profile",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "Device not found.",
        }
    },
)
async def recalculate_device_telemetry(
    device_id: UUID,
    db: DbSession,
    telemetry_service: TelemetryServiceDep,
) -> TelemetryRecalculationResponse:
    """Replay all stored samples through the SoC engine.

    Manual calibration samples are preserved as fixed anchors. The response
    reports how many samples were replayed and the latest resulting SoC.
    """
    device = await get_device_or_404(db, device_id)
    profile = await load_battery_profile(db, device_id)
    result = await telemetry_service.recalculate_telemetry(db, device, profile)
    await db.commit()
    return TelemetryRecalculationResponse(
        updated_count=result.updated_count,
        latest_calc_soc=result.latest_calc_soc,
        latest_soc_method=result.latest_soc_method,
    )


@router.post(
    "/devices/{device_id}/poll",
    response_model=PollResponse,
    summary="Trigger an immediate device poll",
    responses={
        status.HTTP_502_BAD_GATEWAY: {
            "description": "The registered provider failed to return telemetry.",
        }
    },
)
async def poll_device_now(
    device_id: UUID,
    db: DbSession,
    registry: RegistryDep,
    telemetry_service: TelemetryServiceDep,
) -> PollResponse:
    """Fetch one live snapshot from the device's provider and ingest it."""
    device = await get_device_with_profile_or_404(db, device_id)
    poll_result = await telemetry_service.poll_device(db, device, registry)
    if poll_result.error is not None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Provider poll failed: {poll_result.error}",
        )
    sample = poll_result.sample
    if sample is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Provider poll failed: no sample was returned.",
        )
    await db.commit()
    return PollResponse(
        sample=TelemetrySampleRead.model_validate(sample),
        runtime_hours=poll_result.runtime_hours,
        estimated_charge_minutes=estimate_charge_for_sample(sample, device.battery_profile),
        events=[DeviceEventRead.model_validate(event) for event in poll_result.events],
    )


@router.get(
    "/devices/{device_id}/events",
    response_model=list[DeviceEventRead],
    summary="List device events",
)
async def list_device_events(
    device_id: UUID,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
) -> list[DeviceEventRead]:
    """Return device events ordered newest-first."""
    await get_device_or_404(db, device_id)
    statement = (
        select(DeviceEvent)
        .where(DeviceEvent.device_id == device_id)
        .order_by(DeviceEvent.timestamp.desc(), DeviceEvent.id.desc())
        .limit(limit)
    )
    result = await db.execute(statement)
    return [DeviceEventRead.model_validate(event) for event in result.scalars().all()]
