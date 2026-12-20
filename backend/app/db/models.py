"""SQLAlchemy 2.0 ORM models for devices, battery profiles, telemetry, and events."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _utc_now() -> datetime:
    """Return the current timezone-aware UTC time for ORM column defaults."""
    return datetime.now(UTC)


class Device(Base):
    """A physical inverter registered with the platform."""

    __tablename__ = "devices"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "external_device_id",
            name="uq_devices_provider_external_device_id",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    external_device_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    serial_number: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=true(),
    )
    preferred_locale: Mapped[str | None] = mapped_column(String(8), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
        server_default=func.now(),
    )

    battery_profile: Mapped[BatteryProfile | None] = relationship(
        back_populates="device",
        cascade="all, delete-orphan",
        single_parent=True,
        uselist=False,
    )
    telemetry_samples: Mapped[list[TelemetrySample]] = relationship(
        back_populates="device",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    events: Mapped[list[DeviceEvent]] = relationship(
        back_populates="device",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class BatteryProfile(Base):
    """User-supplied battery configuration overrides for one device."""

    __tablename__ = "battery_profiles"
    __table_args__ = (
        CheckConstraint(
            "chemistry IN ('lifepo4', 'agm', 'gel', 'li_ion', 'auto')",
            name="chemistry_valid",
        ),
        CheckConstraint(
            "nominal_voltage IS NULL OR nominal_voltage IN (12, 24, 48)",
            name="nominal_voltage_valid",
        ),
        CheckConstraint(
            "capacity_ah IS NULL OR capacity_ah > 0",
            name="capacity_ah_positive",
        ),
        CheckConstraint(
            "full_charge_voltage IS NULL OR full_charge_voltage > 0",
            name="full_charge_voltage_positive",
        ),
        CheckConstraint(
            "cutoff_voltage IS NULL OR cutoff_voltage > 0",
            name="cutoff_voltage_positive",
        ),
        CheckConstraint(
            "full_charge_voltage IS NULL OR cutoff_voltage IS NULL "
            "OR full_charge_voltage > cutoff_voltage",
            name="voltage_window_valid",
        ),
        CheckConstraint(
            "charge_efficiency IS NULL OR (charge_efficiency >= 0.5 AND charge_efficiency <= 1.0)",
            name="charge_efficiency_range",
        ),
        CheckConstraint(
            "tail_current_amps IS NULL OR tail_current_amps >= 0",
            name="tail_current_non_negative",
        ),
        CheckConstraint(
            "internal_resistance_ohms IS NULL OR "
            "(internal_resistance_ohms >= 0 AND internal_resistance_ohms <= 10)",
            name="internal_resistance_range",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    device_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("devices.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    chemistry: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="auto",
        server_default=text("'auto'"),
    )
    nominal_voltage: Mapped[int | None] = mapped_column(Integer, nullable=True)
    capacity_ah: Mapped[float | None] = mapped_column(Float, nullable=True)
    full_charge_voltage: Mapped[float | None] = mapped_column(Float, nullable=True)
    cutoff_voltage: Mapped[float | None] = mapped_column(Float, nullable=True)
    charge_efficiency: Mapped[float | None] = mapped_column(Float, nullable=True)
    tail_current_amps: Mapped[float | None] = mapped_column(Float, nullable=True)
    internal_resistance_ohms: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
        server_default=func.now(),
    )

    device: Mapped[Device] = relationship(back_populates="battery_profile")


class TelemetrySample(Base):
    """One normalized telemetry reading, with optional calculated SoC metadata."""

    __tablename__ = "telemetry_samples"
    __table_args__ = (
        CheckConstraint(
            "raw_soc IS NULL OR (raw_soc >= 0 AND raw_soc <= 100)",
            name="raw_soc_range",
        ),
        CheckConstraint(
            "calc_soc IS NULL OR (calc_soc >= 0 AND calc_soc <= 100)",
            name="calc_soc_range",
        ),
        CheckConstraint(
            "load_percent IS NULL OR (load_percent >= 0 AND load_percent <= 100)",
            name="load_percent_range",
        ),
        CheckConstraint(
            "mode IN ('grid', 'battery', 'bypass', 'fault', 'unknown')",
            name="mode_valid",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    device_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("devices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    is_online: Mapped[bool] = mapped_column(Boolean, nullable=False)
    grid_voltage: Mapped[float | None] = mapped_column(Float, nullable=True)
    grid_frequency: Mapped[float | None] = mapped_column(Float, nullable=True)
    load_watts: Mapped[float | None] = mapped_column(Float, nullable=True)
    load_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    pv_voltage: Mapped[float | None] = mapped_column(Float, nullable=True)
    pv_watts: Mapped[float | None] = mapped_column(Float, nullable=True)
    battery_voltage: Mapped[float] = mapped_column(Float, nullable=False)
    battery_current: Mapped[float] = mapped_column(Float, nullable=False)
    battery_power: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_soc: Mapped[float | None] = mapped_column(Float, nullable=True)
    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    calc_soc: Mapped[float | None] = mapped_column(Float, nullable=True)
    soc_method: Mapped[str | None] = mapped_column(String(32), nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    device: Mapped[Device] = relationship(back_populates="telemetry_samples")


class DeviceEvent(Base):
    """A notable event associated with a device."""

    __tablename__ = "device_events"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('info', 'warning', 'critical')",
            name="severity_valid",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    device_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("devices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True),
        nullable=True,
    )

    device: Mapped[Device] = relationship(back_populates="events")


Index(
    "ix_telemetry_samples_device_timestamp_desc",
    TelemetrySample.device_id,
    TelemetrySample.timestamp.desc(),
)
