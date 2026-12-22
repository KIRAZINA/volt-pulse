"""In-memory fake AsyncSession used by fast unit and API tests.

This deliberately supports only the small subset of SQLAlchemy operations used
by the application's services and REST endpoints: basic ``select`` filters,
ordering/limits, ``get``, ``add``, ``flush``, ``commit``, ``rollback``,
``delete``, and ``refresh``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.sql.elements import (
    BinaryExpression,
    BindParameter,
    BooleanClauseList,
    ColumnElement,
    UnaryExpression,
)

from app.db.models import BatteryProfile, Device, DeviceEvent, TelemetrySample


@dataclass
class FakeState:
    """Persisted rows shared by all sessions created from one fake database."""

    devices: list[Device] = field(default_factory=list)
    battery_profiles: list[BatteryProfile] = field(default_factory=list)
    telemetry_samples: list[TelemetrySample] = field(default_factory=list)
    device_events: list[DeviceEvent] = field(default_factory=list)
    next_telemetry_id: int = 1
    next_event_id: int = 1


class FakeScalarResult[ModelT]:
    """Minimal ``ScalarResult`` wrapper."""

    def __init__(self, rows: list[ModelT]) -> None:
        self._rows = rows

    def all(self) -> list[ModelT]:
        return list(self._rows)

    def first(self) -> ModelT | None:
        return self._rows[0] if self._rows else None

    def one_or_none(self) -> ModelT | None:
        if len(self._rows) > 1:
            raise AssertionError("Expected at most one row.")
        return self.first()

    def one(self) -> ModelT:
        if len(self._rows) != 1:
            raise AssertionError(f"Expected one row, got {len(self._rows)}.")
        return self._rows[0]


class FakeResult[ModelT]:
    """Minimal ``Result`` wrapper exposing ``scalars()``."""

    def __init__(self, rows: list[ModelT]) -> None:
        self._rows = rows

    def scalars(self) -> FakeScalarResult[ModelT]:
        return FakeScalarResult(self._rows)

    def all(self) -> list[ModelT]:
        return list(self._rows)

    def scalar_one_or_none(self) -> ModelT | None:
        return self.scalars().one_or_none()

    def scalar(self) -> ModelT | None:
        return self.scalars().first()


def _model_table_name(model: type[object]) -> str:
    mapping: dict[type[object], str] = {
        Device: "devices",
        BatteryProfile: "battery_profiles",
        TelemetrySample: "telemetry_samples",
        DeviceEvent: "device_events",
    }
    return mapping[model]


def _rows_for_table(state: FakeState, table_name: str) -> list[object]:
    if table_name == "devices":
        return list(state.devices)
    if table_name == "battery_profiles":
        return list(state.battery_profiles)
    if table_name == "telemetry_samples":
        return list(state.telemetry_samples)
    if table_name == "device_events":
        return list(state.device_events)
    raise AssertionError(f"Unsupported table: {table_name}")


def _operand_value(operand: object, row: object) -> object:
    if isinstance(operand, BindParameter):
        return operand.value
    if hasattr(operand, "key") and hasattr(operand, "table"):
        return getattr(row, str(operand.key))
    return operand


def _evaluate_expression(expression: object, row: object) -> bool:
    if isinstance(expression, BooleanClauseList):
        operator_name = getattr(expression.operator, "__name__", "")
        values = [_evaluate_expression(clause, row) for clause in expression.clauses]
        if operator_name == "and_":
            return all(values)
        if operator_name == "or_":
            return any(values)
        raise AssertionError(f"Unsupported boolean operator: {operator_name}")
    if isinstance(expression, BinaryExpression):
        left = _operand_value(expression.left, row)
        right = _operand_value(expression.right, row)
        operator_name = getattr(expression.operator, "__name__", "")
        if operator_name == "eq":
            return bool(left == right)
        if operator_name == "ne":
            return bool(left != right)
        if operator_name == "gt":
            return bool(left > right)  # type: ignore[operator]
        if operator_name == "ge":
            return bool(left >= right)  # type: ignore[operator]
        if operator_name == "lt":
            return bool(left < right)  # type: ignore[operator]
        if operator_name == "le":
            return bool(left <= right)  # type: ignore[operator]
        if operator_name == "is_":
            if right is True or right is False or right is None:
                return left is right
            return bool(left == right)
        raise AssertionError(f"Unsupported binary operator: {operator_name}")
    if isinstance(expression, ColumnElement):
        return bool(_operand_value(expression, row))
    raise AssertionError(f"Unsupported expression: {expression!r}")


def _sort_rows(rows: list[object], order_clauses: list[object]) -> list[object]:
    sorted_rows = list(rows)
    for clause in reversed(order_clauses):
        descending = False
        expression = clause
        if isinstance(expression, UnaryExpression):
            modifier_name = getattr(expression.modifier, "__name__", "")
            descending = modifier_name == "desc_op"
            expression = expression.element
        key = str(expression.key)
        sorted_rows.sort(key=lambda row: getattr(row, key), reverse=descending)
    return sorted_rows


def _limit_value(limit_clause: object) -> int | None:
    if limit_clause is None:
        return None
    value = getattr(limit_clause, "value", None)
    return int(value) if value is not None else None


class FakeAsyncSession:
    """In-memory AsyncSession stand-in bound to a shared ``FakeState``."""

    def __init__(self, state: FakeState) -> None:
        self.state = state
        self.pending: list[object] = []
        self.commit_count = 0
        self.rollback_count = 0
        self.flush_count = 0
        self.closed = False

    async def __aenter__(self) -> FakeAsyncSession:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: object,
    ) -> None:
        self.closed = True

    def add(self, obj: object) -> None:
        if obj not in self.pending:
            self.pending.append(obj)

    async def flush(self) -> None:
        self.flush_count += 1
        staged_devices: list[Device] = []
        staged_profiles: list[BatteryProfile] = []
        staged_samples: list[TelemetrySample] = []
        staged_events: list[DeviceEvent] = []

        pending = list(self.pending)
        pending_profiles = [obj for obj in pending if isinstance(obj, BatteryProfile)]
        pending_devices = [obj for obj in pending if isinstance(obj, Device)]

        for device in pending_devices:
            if device in self.state.devices or device in staged_devices:
                continue
            for other in [*self.state.devices, *staged_devices]:
                if (
                    other.provider == device.provider
                    and other.external_device_id == device.external_device_id
                ):
                    raise IntegrityError("duplicate device", {}, Exception("duplicate device"))
            if device.id is None:
                device.id = uuid4()
            now = datetime.now(UTC)
            if device.created_at is None:
                device.created_at = now
            if device.updated_at is None:
                device.updated_at = now
            if device.is_active is None:
                device.is_active = True
            staged_devices.append(device)
            attached_profile = device.battery_profile
            if attached_profile is not None and attached_profile not in pending_profiles:
                pending_profiles.append(attached_profile)

        for profile in pending_profiles:
            if profile in self.state.battery_profiles or profile in staged_profiles:
                continue
            if profile.device_id is None and profile.device is not None:
                profile.device_id = profile.device.id
            if profile.device_id is None:
                matching_device = next(
                    (
                        device
                        for device in [*self.state.devices, *staged_devices]
                        if device.battery_profile is profile
                    ),
                    None,
                )
                if matching_device is not None:
                    profile.device_id = matching_device.id
            if profile.id is None:
                profile.id = uuid4()
            if profile.chemistry is None:
                profile.chemistry = "auto"
            if profile.updated_at is None:
                profile.updated_at = datetime.now(UTC)
            for other in [*self.state.battery_profiles, *staged_profiles]:
                if other.device_id == profile.device_id:
                    raise IntegrityError(
                        "duplicate battery profile",
                        {},
                        Exception("duplicate battery profile"),
                    )
            staged_profiles.append(profile)
            linked_device = next(
                (
                    device
                    for device in [*self.state.devices, *staged_devices]
                    if device.id == profile.device_id
                ),
                None,
            )
            if linked_device is not None:
                linked_device.battery_profile = profile

        for obj in pending:
            if isinstance(obj, TelemetrySample):
                if obj in self.state.telemetry_samples or obj in staged_samples:
                    continue
                if obj.id is None:
                    obj.id = self.state.next_telemetry_id
                    self.state.next_telemetry_id += 1
                if obj.raw_payload is None:
                    obj.raw_payload = {}
                staged_samples.append(obj)
            elif isinstance(obj, DeviceEvent):
                if obj in self.state.device_events or obj in staged_events:
                    continue
                if obj.id is None:
                    obj.id = self.state.next_event_id
                    self.state.next_event_id += 1
                staged_events.append(obj)

        # Ensure every attached profile is staged even if only the device was added.
        for device in staged_devices:
            attached = device.battery_profile
            if (
                attached is not None
                and attached not in self.state.battery_profiles
                and attached not in staged_profiles
            ):
                if attached.id is None:
                    attached.id = uuid4()
                if attached.device_id is None:
                    attached.device_id = device.id
                if attached.chemistry is None:
                    attached.chemistry = "auto"
                if attached.updated_at is None:
                    attached.updated_at = datetime.now(UTC)
                staged_profiles.append(attached)

        self.state.devices.extend(staged_devices)
        self.state.battery_profiles.extend(staged_profiles)
        self.state.telemetry_samples.extend(staged_samples)
        self.state.device_events.extend(staged_events)
        self.pending.clear()

    async def commit(self) -> None:
        await self.flush()
        self.commit_count += 1

    async def rollback(self) -> None:
        self.pending.clear()
        self.rollback_count += 1

    async def refresh(self, obj: object) -> None:
        return None

    async def get[RowT](self, model: type[RowT], primary_key: object) -> RowT | None:
        table_name = _model_table_name(model)
        for row in _rows_for_table(self.state, table_name):
            if row.id == primary_key:
                return row  # type: ignore[return-value]
        return None

    async def delete(self, obj: object) -> None:
        if obj in self.pending:
            self.pending.remove(obj)
            return
        if isinstance(obj, Device):
            device_id: UUID | None = obj.id
            self.state.devices = [d for d in self.state.devices if d.id != device_id]
            self.state.battery_profiles = [
                p for p in self.state.battery_profiles if p.device_id != device_id
            ]
            self.state.telemetry_samples = [
                s for s in self.state.telemetry_samples if s.device_id != device_id
            ]
            self.state.device_events = [
                e for e in self.state.device_events if e.device_id != device_id
            ]
            obj.battery_profile = None
        elif isinstance(obj, BatteryProfile):
            self.state.battery_profiles = [p for p in self.state.battery_profiles if p is not obj]
            for device in self.state.devices:
                if device.battery_profile is obj:
                    device.battery_profile = None
        elif isinstance(obj, TelemetrySample):
            self.state.telemetry_samples = [s for s in self.state.telemetry_samples if s is not obj]
        elif isinstance(obj, DeviceEvent):
            self.state.device_events = [e for e in self.state.device_events if e is not obj]

    async def execute(self, statement: object) -> FakeResult[object]:
        selected_columns = list(statement.selected_columns)  # type: ignore[attr-defined]
        first_column = selected_columns[0]
        table_name = first_column.table.name
        rows = _rows_for_table(self.state, table_name)
        where_clause = getattr(statement, "whereclause", None)
        if where_clause is not None:
            rows = [row for row in rows if _evaluate_expression(where_clause, row)]
        order_clauses = list(getattr(statement, "_order_by_clauses", ()))
        if order_clauses:
            rows = _sort_rows(rows, order_clauses)
        limit = _limit_value(getattr(statement, "_limit_clause", None))
        if limit is not None:
            rows = rows[:limit]
        if len(selected_columns) == 1:
            key = str(first_column.key)
            rows = [getattr(row, key) for row in rows]
        return FakeResult(rows)


class FakeDatabase:
    """Container with a shared fake state and session factory."""

    def __init__(self) -> None:
        self.state = FakeState()
        self.sessions: list[FakeAsyncSession] = []

    def new_session(self) -> FakeAsyncSession:
        session = FakeAsyncSession(self.state)
        self.sessions.append(session)
        return session

    def session_factory(self) -> FakeAsyncSession:
        return self.new_session()

    def device_by_external_id(self, external_device_id: str) -> Device:
        for device in self.state.devices:
            if device.external_device_id == external_device_id:
                return device
        raise AssertionError(f"Device not found: {external_device_id}")
