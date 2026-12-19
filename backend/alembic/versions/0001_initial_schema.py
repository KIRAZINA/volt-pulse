"""Initial schema: devices, battery profiles, telemetry samples, and events.

Revision ID: 0001
Revises:
Create Date: 2026-12-19 20:09:39.877594
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the initial volt-pulse tables, indexes, and constraints."""
    op.create_table(
        "devices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("external_device_id", sa.String(length=128), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("serial_number", sa.String(length=128), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_devices")),
        sa.UniqueConstraint(
            "provider",
            "external_device_id",
            name="uq_devices_provider_external_device_id",
        ),
    )
    op.create_index(
        op.f("ix_devices_external_device_id"),
        "devices",
        ["external_device_id"],
        unique=False,
    )
    op.create_index(op.f("ix_devices_provider"), "devices", ["provider"], unique=False)

    op.create_table(
        "battery_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column(
            "chemistry",
            sa.String(length=32),
            server_default=sa.text("'auto'"),
            nullable=False,
        ),
        sa.Column("nominal_voltage", sa.Integer(), nullable=True),
        sa.Column("capacity_ah", sa.Float(), nullable=True),
        sa.Column("full_charge_voltage", sa.Float(), nullable=True),
        sa.Column("cutoff_voltage", sa.Float(), nullable=True),
        sa.Column("charge_efficiency", sa.Float(), nullable=True),
        sa.Column("tail_current_amps", sa.Float(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "chemistry IN ('lifepo4', 'agm', 'gel', 'li_ion', 'auto')",
            name=op.f("ck_battery_profiles_chemistry_valid"),
        ),
        sa.CheckConstraint(
            "nominal_voltage IS NULL OR nominal_voltage IN (12, 24, 48)",
            name=op.f("ck_battery_profiles_nominal_voltage_valid"),
        ),
        sa.CheckConstraint(
            "capacity_ah IS NULL OR capacity_ah > 0",
            name=op.f("ck_battery_profiles_capacity_ah_positive"),
        ),
        sa.CheckConstraint(
            "full_charge_voltage IS NULL OR full_charge_voltage > 0",
            name=op.f("ck_battery_profiles_full_charge_voltage_positive"),
        ),
        sa.CheckConstraint(
            "cutoff_voltage IS NULL OR cutoff_voltage > 0",
            name=op.f("ck_battery_profiles_cutoff_voltage_positive"),
        ),
        sa.CheckConstraint(
            "full_charge_voltage IS NULL OR cutoff_voltage IS NULL "
            "OR full_charge_voltage > cutoff_voltage",
            name=op.f("ck_battery_profiles_voltage_window_valid"),
        ),
        sa.CheckConstraint(
            "charge_efficiency IS NULL OR (charge_efficiency >= 0.5 AND charge_efficiency <= 1.0)",
            name=op.f("ck_battery_profiles_charge_efficiency_range"),
        ),
        sa.CheckConstraint(
            "tail_current_amps IS NULL OR tail_current_amps >= 0",
            name=op.f("ck_battery_profiles_tail_current_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_battery_profiles_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_battery_profiles")),
        sa.UniqueConstraint("device_id", name=op.f("uq_battery_profiles_device_id")),
    )

    op.create_table(
        "device_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
            nullable=True,
        ),
        sa.CheckConstraint(
            "severity IN ('info', 'warning', 'critical')",
            name=op.f("ck_device_events_severity_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_device_events_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_device_events")),
    )
    op.create_index(
        op.f("ix_device_events_device_id"),
        "device_events",
        ["device_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_device_events_timestamp"),
        "device_events",
        ["timestamp"],
        unique=False,
    )

    op.create_table(
        "telemetry_samples",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_online", sa.Boolean(), nullable=False),
        sa.Column("grid_voltage", sa.Float(), nullable=True),
        sa.Column("grid_frequency", sa.Float(), nullable=True),
        sa.Column("load_watts", sa.Float(), nullable=True),
        sa.Column("load_percent", sa.Float(), nullable=True),
        sa.Column("pv_voltage", sa.Float(), nullable=True),
        sa.Column("pv_watts", sa.Float(), nullable=True),
        sa.Column("battery_voltage", sa.Float(), nullable=False),
        sa.Column("battery_current", sa.Float(), nullable=False),
        sa.Column("battery_power", sa.Float(), nullable=True),
        sa.Column("raw_soc", sa.Float(), nullable=True),
        sa.Column("temperature", sa.Float(), nullable=True),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("calc_soc", sa.Float(), nullable=True),
        sa.Column("soc_method", sa.String(length=32), nullable=True),
        sa.Column(
            "raw_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "mode IN ('grid', 'battery', 'bypass', 'fault', 'unknown')",
            name=op.f("ck_telemetry_samples_mode_valid"),
        ),
        sa.CheckConstraint(
            "raw_soc IS NULL OR (raw_soc >= 0 AND raw_soc <= 100)",
            name=op.f("ck_telemetry_samples_raw_soc_range"),
        ),
        sa.CheckConstraint(
            "calc_soc IS NULL OR (calc_soc >= 0 AND calc_soc <= 100)",
            name=op.f("ck_telemetry_samples_calc_soc_range"),
        ),
        sa.CheckConstraint(
            "load_percent IS NULL OR (load_percent >= 0 AND load_percent <= 100)",
            name=op.f("ck_telemetry_samples_load_percent_range"),
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_telemetry_samples_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_telemetry_samples")),
    )
    op.create_index(
        op.f("ix_telemetry_samples_device_id"),
        "telemetry_samples",
        ["device_id"],
        unique=False,
    )
    op.create_index(
        "ix_telemetry_samples_device_timestamp_desc",
        "telemetry_samples",
        ["device_id", sa.literal_column("timestamp DESC")],
        unique=False,
    )
    op.create_index(
        op.f("ix_telemetry_samples_timestamp"),
        "telemetry_samples",
        ["timestamp"],
        unique=False,
    )


def downgrade() -> None:
    """Drop all initial volt-pulse tables and their indexes."""
    op.drop_index(op.f("ix_telemetry_samples_timestamp"), table_name="telemetry_samples")
    op.drop_index(
        "ix_telemetry_samples_device_timestamp_desc",
        table_name="telemetry_samples",
    )
    op.drop_index(op.f("ix_telemetry_samples_device_id"), table_name="telemetry_samples")
    op.drop_table("telemetry_samples")

    op.drop_index(op.f("ix_device_events_timestamp"), table_name="device_events")
    op.drop_index(op.f("ix_device_events_device_id"), table_name="device_events")
    op.drop_table("device_events")

    op.drop_table("battery_profiles")

    op.drop_index(op.f("ix_devices_provider"), table_name="devices")
    op.drop_index(op.f("ix_devices_external_device_id"), table_name="devices")
    op.drop_table("devices")
