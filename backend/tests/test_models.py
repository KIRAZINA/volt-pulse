"""Unit tests for SQLAlchemy metadata, constraints, and Alembic wiring."""

from __future__ import annotations

import ast
from pathlib import Path
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, Float, Text, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.schema import CreateIndex

from app.db import Base, BatteryProfile, Device, DeviceEvent, TelemetrySample

BACKEND_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TABLES = {"devices", "battery_profiles", "telemetry_samples", "device_events"}


def _unique_column_sets(table_name: str) -> set[tuple[str, ...]]:
    table = Base.metadata.tables[table_name]
    return {
        tuple(column.name for column in constraint.columns)
        for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    }


def _index_names(table_name: str) -> set[str]:
    return {index.name for index in Base.metadata.tables[table_name].indexes if index.name}


def _assert_uuid4_default(table_name: str) -> None:
    column = Base.metadata.tables[table_name].c.id
    assert column.primary_key
    assert column.default is not None
    default_fn = column.default.arg
    assert default_fn.__module__ == "uuid"
    assert default_fn.__name__ == "uuid4"
    generated = default_fn(None)
    assert isinstance(generated, UUID)
    assert generated.version == 4


def _single_foreign_key(table_name: str, column_name: str) -> tuple[str, str | None]:
    table = Base.metadata.tables[table_name]
    foreign_keys = table.c[column_name].foreign_keys
    assert len(foreign_keys) == 1
    foreign_key = next(iter(foreign_keys))
    return foreign_key.target_fullname, foreign_key.ondelete


def test_metadata_contains_all_expected_tables() -> None:
    assert set(Base.metadata.tables) == EXPECTED_TABLES
    assert Device.metadata is Base.metadata
    assert BatteryProfile.metadata is Base.metadata
    assert TelemetrySample.metadata is Base.metadata
    assert DeviceEvent.metadata is Base.metadata


def test_devices_table_columns_constraints_and_indexes() -> None:
    table = Device.__table__

    _assert_uuid4_default("devices")

    assert table.c.external_device_id.nullable is False
    assert table.c.external_device_id.index is True
    assert table.c.provider.nullable is False
    assert table.c.provider.type.length == 64
    assert table.c.provider.index is True
    assert table.c.name.nullable is False
    assert table.c.name.type.length == 128
    assert table.c.model.nullable is True
    assert table.c.model.type.length == 128
    assert table.c.serial_number.nullable is True
    assert table.c.serial_number.type.length == 128

    assert table.c.is_active.nullable is False
    assert table.c.is_active.default is not None
    assert table.c.is_active.default.arg is True

    assert table.c.created_at.nullable is False
    assert table.c.created_at.type.timezone is True
    assert table.c.updated_at.nullable is False
    assert table.c.updated_at.type.timezone is True
    assert table.c.updated_at.onupdate is not None

    assert ("provider", "external_device_id") in _unique_column_sets("devices")
    assert {
        "ix_devices_external_device_id",
        "ix_devices_provider",
    } <= _index_names("devices")


def test_battery_profiles_table_is_one_to_one_with_cascade_delete() -> None:
    table = BatteryProfile.__table__

    _assert_uuid4_default("battery_profiles")

    assert _single_foreign_key("battery_profiles", "device_id") == (
        "devices.id",
        "CASCADE",
    )
    assert table.c.device_id.nullable is False
    assert table.c.device_id.unique is True
    assert ("device_id",) in _unique_column_sets("battery_profiles")

    assert table.c.chemistry.nullable is False
    assert table.c.chemistry.type.length == 32
    assert table.c.chemistry.default is not None
    assert table.c.chemistry.default.arg == "auto"
    assert table.c.nominal_voltage.nullable is True
    for column_name in (
        "nominal_voltage",
        "capacity_ah",
        "full_charge_voltage",
        "cutoff_voltage",
        "charge_efficiency",
        "tail_current_amps",
        "internal_resistance_ohms",
    ):
        assert table.c[column_name].nullable is True

    assert isinstance(table.c.internal_resistance_ohms.type, Float)

    assert table.c.updated_at.nullable is False
    assert table.c.updated_at.type.timezone is True
    assert table.c.updated_at.onupdate is not None

    check_names = {
        constraint.name
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }
    assert {
        "ck_battery_profiles_chemistry_valid",
        "ck_battery_profiles_nominal_voltage_valid",
        "ck_battery_profiles_charge_efficiency_range",
        "ck_battery_profiles_voltage_window_valid",
        "ck_battery_profiles_internal_resistance_range",
    } <= check_names


def test_telemetry_samples_table_columns_jsonb_and_composite_index() -> None:
    table = TelemetrySample.__table__

    assert isinstance(table.c.id.type, BigInteger)
    assert table.c.id.primary_key
    assert table.c.id.autoincrement is True

    assert _single_foreign_key("telemetry_samples", "device_id") == (
        "devices.id",
        "CASCADE",
    )
    assert table.c.device_id.nullable is False
    assert table.c.device_id.index is True
    assert table.c.timestamp.nullable is False
    assert table.c.timestamp.type.timezone is True
    assert table.c.timestamp.index is True
    assert table.c.is_online.nullable is False

    for column_name in (
        "grid_voltage",
        "grid_frequency",
        "load_watts",
        "load_percent",
        "pv_voltage",
        "pv_watts",
        "battery_power",
        "raw_soc",
        "temperature",
        "calc_soc",
        "soc_method",
    ):
        assert table.c[column_name].nullable is True

    assert table.c.battery_voltage.nullable is False
    assert table.c.battery_current.nullable is False
    assert table.c.mode.nullable is False
    assert table.c.mode.type.length == 32
    assert table.c.soc_method.type.length == 32
    assert isinstance(table.c.raw_payload.type, JSONB)
    assert table.c.raw_payload.nullable is False

    composite_index = next(
        index
        for index in table.indexes
        if index.name == "ix_telemetry_samples_device_timestamp_desc"
    )
    assert composite_index.columns.keys() == ["device_id", "timestamp"]
    ddl = str(CreateIndex(composite_index).compile(dialect=postgresql.dialect()))
    assert "ON telemetry_samples (device_id, timestamp DESC)" in ddl

    assert {
        "ix_telemetry_samples_device_id",
        "ix_telemetry_samples_timestamp",
        "ix_telemetry_samples_device_timestamp_desc",
    } <= _index_names("telemetry_samples")

    check_names = {
        constraint.name
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }
    assert {
        "ck_telemetry_samples_calc_soc_range",
        "ck_telemetry_samples_raw_soc_range",
        "ck_telemetry_samples_mode_valid",
    } <= check_names


def test_device_events_table_columns_jsonb_and_cascade_delete() -> None:
    table = DeviceEvent.__table__

    assert isinstance(table.c.id.type, BigInteger)
    assert table.c.id.primary_key
    assert table.c.id.autoincrement is True

    assert _single_foreign_key("device_events", "device_id") == (
        "devices.id",
        "CASCADE",
    )
    assert table.c.device_id.nullable is False
    assert table.c.device_id.index is True
    assert table.c.event_type.nullable is False
    assert table.c.event_type.type.length == 64
    assert table.c.severity.nullable is False
    assert table.c.severity.type.length == 16
    assert table.c.message.nullable is False
    assert isinstance(table.c.message.type, Text)
    assert table.c.timestamp.nullable is False
    assert table.c.timestamp.type.timezone is True
    assert table.c.timestamp.index is True
    assert table.c.metadata_json.nullable is True
    assert isinstance(table.c.metadata_json.type, JSONB)

    check_names = {
        constraint.name
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }
    assert "ck_device_events_severity_valid" in check_names
    assert {"ix_device_events_device_id", "ix_device_events_timestamp"} <= _index_names(
        "device_events"
    )


def test_alembic_env_targets_shared_base_metadata() -> None:
    env_source = (BACKEND_ROOT / "alembic" / "env.py").read_text(encoding="utf-8")
    tree = ast.parse(env_source)
    imports = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        and node.module == "app.db"
        and any(alias.name == "Base" for alias in node.names)
    ]
    target_assignments = [
        node
        for node in tree.body
        if isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.target.id == "target_metadata"
    ]

    assert len(imports) == 1
    assert len(target_assignments) == 1
    assert target_assignments[0].value is not None
    assert ast.unparse(target_assignments[0].value) == "Base.metadata"
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_initial_migration_defines_upgrade_and_downgrade() -> None:
    migration_path = BACKEND_ROOT / "alembic" / "versions" / "0001_initial_schema.py"
    tree = ast.parse(migration_path.read_text(encoding="utf-8"))
    function_names = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}

    assert {"upgrade", "downgrade"} <= function_names
