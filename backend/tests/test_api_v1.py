"""Fast API tests using dependency-overridden in-memory fake sessions."""

from __future__ import annotations

import csv
import io
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.core.db import get_db
from app.db.models import DeviceEvent, TelemetrySample
from app.providers.registry import ProviderRegistry
from tests.fakes import FakeAsyncSession, FakeDatabase

BASE_TIME = datetime(2025, 3, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def fake_db(app: FastAPI) -> Iterator[FakeDatabase]:
    """Override ``get_db`` with a fresh in-memory fake session per request."""
    database = FakeDatabase()

    async def _override_get_db() -> AsyncIterator[FakeAsyncSession]:
        session = database.new_session()
        try:
            yield session
        finally:
            session.closed = True

    app.dependency_overrides[get_db] = _override_get_db
    yield database
    app.dependency_overrides.clear()


async def _create_device(
    client: AsyncClient,
    *,
    provider: str = "mock",
    external_device_id: str = "dev-001",
    name: str = "Test Inverter",
    model: str | None = "VP-TEST",
    serial_number: str | None = "SN-001",
) -> dict[str, object]:
    response = await client.post(
        "/api/v1/devices",
        json={
            "provider": provider,
            "external_device_id": external_device_id,
            "name": name,
            "model": model,
            "serial_number": serial_number,
        },
    )
    assert response.status_code == 201, response.text
    payload: dict[str, object] = response.json()
    return payload


def _seed_sample(
    database: FakeDatabase,
    *,
    sample_id: int,
    device_id: UUID,
    timestamp: datetime,
    voltage: float = 12.0,
    current: float = -5.0,
    calc_soc: float = 50.0,
    soc_method: str = "ocv_init",
) -> TelemetrySample:
    sample = TelemetrySample(
        id=sample_id,
        device_id=device_id,
        timestamp=timestamp,
        is_online=True,
        grid_voltage=None,
        grid_frequency=None,
        load_watts=None,
        load_percent=None,
        pv_voltage=None,
        pv_watts=None,
        battery_voltage=voltage,
        battery_current=current,
        battery_power=voltage * current,
        raw_soc=50.0,
        temperature=25.0,
        mode="battery",
        calc_soc=calc_soc,
        soc_method=soc_method,
        raw_payload={"seed": sample_id},
    )
    database.state.telemetry_samples.append(sample)
    database.state.next_telemetry_id = max(database.state.next_telemetry_id, sample_id + 1)
    return sample


def _seed_event(
    database: FakeDatabase,
    *,
    event_id: int,
    device_id: UUID,
    timestamp: datetime,
    event_type: str = "grid_lost",
    severity: str = "warning",
) -> DeviceEvent:
    event = DeviceEvent(
        id=event_id,
        device_id=device_id,
        event_type=event_type,
        severity=severity,
        message=f"Seeded {event_type}",
        timestamp=timestamp,
        metadata_json={"seed": event_id},
    )
    database.state.device_events.append(event)
    database.state.next_event_id = max(database.state.next_event_id, event_id + 1)
    return event


async def test_device_crud_happy_paths(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    created = await _create_device(
        client,
        provider="MOCK",
        external_device_id="dev-crud",
        name="Original Name",
    )
    device_id = UUID(str(created["id"]))
    assert created["provider"] == "mock"
    assert created["external_device_id"] == "dev-crud"
    assert created["name"] == "Original Name"
    assert created["model"] == "VP-TEST"
    assert created["serial_number"] == "SN-001"
    assert created["is_active"] is True
    assert created["created_at"] is not None
    assert created["updated_at"] is not None
    assert len(fake_db.state.devices) == 1
    assert len(fake_db.state.battery_profiles) == 1
    profile = fake_db.state.battery_profiles[0]
    assert profile.device_id == device_id
    assert profile.chemistry == "auto"

    listed = await client.get("/api/v1/devices")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [str(device_id)]

    fetched = await client.get(f"/api/v1/devices/{device_id}")
    assert fetched.status_code == 200
    assert fetched.json()["external_device_id"] == "dev-crud"

    patched = await client.patch(
        f"/api/v1/devices/{device_id}",
        json={
            "name": "Renamed Inverter",
            "model": None,
            "serial_number": "SN-002",
            "is_active": False,
        },
    )
    assert patched.status_code == 200
    patched_body = patched.json()
    assert patched_body["name"] == "Renamed Inverter"
    assert patched_body["model"] is None
    assert patched_body["serial_number"] == "SN-002"
    assert patched_body["is_active"] is False

    # Bind a sample/event so cascade deletion is exercised too.
    _seed_sample(
        fake_db,
        sample_id=1,
        device_id=device_id,
        timestamp=BASE_TIME,
    )
    _seed_event(
        fake_db,
        event_id=1,
        device_id=device_id,
        timestamp=BASE_TIME,
    )

    deleted = await client.delete(f"/api/v1/devices/{device_id}")
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert fake_db.state.devices == []
    assert fake_db.state.battery_profiles == []
    assert fake_db.state.telemetry_samples == []
    assert fake_db.state.device_events == []

    missing_after_delete = await client.get(f"/api/v1/devices/{device_id}")
    assert missing_after_delete.status_code == 404
    assert missing_after_delete.json()["detail"] == "Device not found."


async def test_device_create_duplicate_returns_409(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    await _create_device(client, external_device_id="duplicate-001")

    duplicate = await client.post(
        "/api/v1/devices",
        json={
            "provider": "mock",
            "external_device_id": "duplicate-001",
            "name": "Another Inverter",
        },
    )

    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == (
        "A device with this provider and external_device_id already exists."
    )
    assert len(fake_db.state.devices) == 1
    assert len(fake_db.state.battery_profiles) == 1


async def test_device_create_unknown_provider_returns_400(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    response = await client.post(
        "/api/v1/devices",
        json={
            "provider": "does-not-exist",
            "external_device_id": "dev-unknown",
            "name": "Unknown Provider Inverter",
        },
    )

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert "Unknown provider 'does-not-exist'" in detail
    assert "mock" in detail
    assert fake_db.state.devices == []


async def test_device_missing_returns_404_for_get_patch_and_delete(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    missing_id = "00000000-0000-0000-0000-000000000123"

    get_response = await client.get(f"/api/v1/devices/{missing_id}")
    patch_response = await client.patch(
        f"/api/v1/devices/{missing_id}",
        json={"name": "Nope"},
    )
    delete_response = await client.delete(f"/api/v1/devices/{missing_id}")

    assert get_response.status_code == 404
    assert patch_response.status_code == 404
    assert delete_response.status_code == 404


async def test_device_update_persists_normalized_alert_locale(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    created = await _create_device(client, external_device_id="dev-locale")
    assert created["preferred_locale"] is None
    device_id = UUID(str(created["id"]))

    patched = await client.patch(
        f"/api/v1/devices/{device_id}",
        json={"preferred_locale": "uk-UA"},
    )

    assert patched.status_code == 200
    assert patched.json()["preferred_locale"] == "uk"
    assert fake_db.state.devices[0].preferred_locale == "uk"

    unsupported = await client.patch(
        f"/api/v1/devices/{device_id}",
        json={"preferred_locale": "de-DE"},
    )
    assert unsupported.status_code == 200
    assert unsupported.json()["preferred_locale"] == "en"


async def test_device_update_validation_rejects_null_name(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client)
    device_id = device["id"]

    response = await client.patch(
        f"/api/v1/devices/{device_id}",
        json={"name": None},
    )

    assert response.status_code == 422


async def test_profile_get_defaults_and_put_persistence(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="profile-001")
    assert isinstance(device["id"], str)
    device_id = device["id"]

    initial = await client.get(f"/api/v1/devices/{device_id}/profile")
    assert initial.status_code == 200
    initial_body = initial.json()
    assert initial_body["device_id"] == device_id
    assert initial_body["chemistry"] == "auto"
    assert initial_body["nominal_voltage"] is None
    assert initial_body["capacity_ah"] is None
    assert initial_body["internal_resistance_ohms"] is None
    assert initial_body["resolved"] == {
        "chemistry": "agm",
        "nominal_voltage": 12,
        "capacity_ah": 100.0,
        "full_charge_voltage": 14.4,
        "cutoff_voltage": 10.8,
        "charge_efficiency": 0.85,
        "tail_current_amps": 2.5,
        "internal_resistance_ohms": 0.02,
    }
    assert initial_body["observed_voltage_used"] == 12.0
    assert initial_body["observed_voltage_source"] == "placeholder"

    updated = await client.put(
        f"/api/v1/devices/{device_id}/profile",
        json={
            "chemistry": "lifepo4",
            "nominal_voltage": 24,
            "capacity_ah": 200.0,
            "charge_efficiency": 0.96,
            "tail_current_amps": 4.0,
        },
    )
    assert updated.status_code == 200
    updated_body = updated.json()
    assert updated_body["chemistry"] == "lifepo4"
    assert updated_body["nominal_voltage"] == 24
    assert updated_body["capacity_ah"] == pytest.approx(200.0)
    assert updated_body["full_charge_voltage"] is None
    assert updated_body["cutoff_voltage"] is None
    assert updated_body["charge_efficiency"] == pytest.approx(0.96)
    assert updated_body["tail_current_amps"] == pytest.approx(4.0)
    assert updated_body["internal_resistance_ohms"] is None
    assert updated_body["resolved"] == {
        "chemistry": "lifepo4",
        "nominal_voltage": 24,
        "capacity_ah": 200.0,
        "full_charge_voltage": 28.8,
        "cutoff_voltage": 22.4,
        "charge_efficiency": 0.96,
        "tail_current_amps": 4.0,
        "internal_resistance_ohms": 0.01,
    }
    assert updated_body["observed_voltage_used"] == 24.0
    assert updated_body["observed_voltage_source"] == "placeholder"

    persisted = await client.get(f"/api/v1/devices/{device_id}/profile")
    assert persisted.status_code == 200
    assert persisted.json()["chemistry"] == "lifepo4"
    assert persisted.json()["nominal_voltage"] == 24

    cleared = await client.put(
        f"/api/v1/devices/{device_id}/profile",
        json={"nominal_voltage": None, "tail_current_amps": None},
    )
    assert cleared.status_code == 200
    cleared_body = cleared.json()
    assert cleared_body["chemistry"] == "lifepo4"
    assert cleared_body["nominal_voltage"] is None
    assert cleared_body["capacity_ah"] == pytest.approx(200.0)
    assert cleared_body["tail_current_amps"] is None
    assert cleared_body["resolved"]["nominal_voltage"] == 12
    assert cleared_body["resolved"]["tail_current_amps"] == pytest.approx(2.0)


async def test_profile_get_uses_latest_telemetry_voltage_when_available(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="profile-telemetry")
    device_id = UUID(str(device["id"]))
    _seed_sample(
        fake_db,
        sample_id=1,
        device_id=device_id,
        timestamp=BASE_TIME,
        voltage=51.2,
    )

    response = await client.get(f"/api/v1/devices/{device_id}/profile")

    assert response.status_code == 200
    body = response.json()
    assert body["resolved"]["nominal_voltage"] == 48
    assert body["resolved"]["full_charge_voltage"] == pytest.approx(57.6)
    assert body["observed_voltage_used"] == pytest.approx(51.2)
    assert body["observed_voltage_source"] == "latest_telemetry"


@pytest.mark.parametrize(
    "payload",
    [
        {"chemistry": "nickel"},
        {"chemistry": None},
        {"nominal_voltage": 36},
        {"nominal_voltage": 0},
        {"capacity_ah": 0},
        {"capacity_ah": -10.0},
        {"charge_efficiency": 0.49},
        {"charge_efficiency": 1.01},
        {"tail_current_amps": -0.1},
        {"internal_resistance_ohms": -0.001},
        {"internal_resistance_ohms": 10.01},
        {"full_charge_voltage": 14.0, "cutoff_voltage": 14.0},
        {"full_charge_voltage": 0},
        {"cutoff_voltage": -1},
        {"unexpected": "field"},
    ],
)
async def test_profile_put_validation_errors(
    client: AsyncClient,
    fake_db: FakeDatabase,
    payload: dict[str, object],
) -> None:
    device = await _create_device(client, external_device_id="profile-invalid")

    response = await client.put(
        f"/api/v1/devices/{device['id']}/profile",
        json=payload,
    )

    assert response.status_code == 422


async def test_profile_missing_device_returns_404(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    missing_id = "00000000-0000-0000-0000-000000000404"

    get_response = await client.get(f"/api/v1/devices/{missing_id}/profile")
    put_response = await client.put(
        f"/api/v1/devices/{missing_id}/profile",
        json={"chemistry": "agm"},
    )

    assert get_response.status_code == 404
    assert put_response.status_code == 404


async def test_latest_telemetry_returns_404_before_first_sample(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="latest-empty")

    response = await client.get(f"/api/v1/devices/{device['id']}/telemetry/latest")

    assert response.status_code == 404
    assert "No telemetry samples found" in response.json()["detail"]


async def test_latest_telemetry_returns_sample_and_runtime_hours(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="latest-populated")
    device_id = UUID(str(device["id"]))
    _seed_sample(
        fake_db,
        sample_id=1,
        device_id=device_id,
        timestamp=BASE_TIME,
        voltage=12.05,
        current=-10.0,
        calc_soc=50.0,
    )

    response = await client.get(f"/api/v1/devices/{device_id}/telemetry/latest")

    assert response.status_code == 200
    body = response.json()
    assert body["sample"]["id"] == 1
    assert body["sample"]["calc_soc"] == pytest.approx(50.0)
    # raw_payload is intentionally omitted from the API response to keep
    # history payloads small; the column itself stays in the database.
    assert "raw_payload" not in body["sample"]
    # Default AGM 12 V, 100 Ah, 50% at -10 A -> 5 hours.
    assert body["runtime_hours"] == pytest.approx(5.0)
    assert body["estimated_charge_minutes"] is None


async def test_latest_telemetry_returns_charge_eta(
    client: AsyncClient, fake_db: FakeDatabase
) -> None:
    device = await _create_device(client, external_device_id="latest-charging")
    device_id = UUID(str(device["id"]))
    _seed_sample(
        fake_db, sample_id=1, device_id=device_id, timestamp=BASE_TIME, current=10.0, calc_soc=50.0
    )
    response = await client.get(f"/api/v1/devices/{device_id}/telemetry/latest")
    assert response.status_code == 200
    body = response.json()
    assert body["runtime_hours"] is None
    # The default AGM profile is 100 Ah with 85% charge efficiency.
    assert body["estimated_charge_minutes"] == pytest.approx(50.0 / 8.5 * 60.0)


async def test_telemetry_history_filtering_ordering_and_limits(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="history-001")
    device_id = UUID(str(device["id"]))
    timestamps = [BASE_TIME + timedelta(minutes=10 * index) for index in range(4)]
    for index, timestamp in enumerate(timestamps, start=1):
        _seed_sample(
            fake_db,
            sample_id=index,
            device_id=device_id,
            timestamp=timestamp,
        )

    default_response = await client.get(f"/api/v1/devices/{device_id}/telemetry")
    assert default_response.status_code == 200
    assert [row["id"] for row in default_response.json()] == [4, 3, 2, 1]

    limited = await client.get(
        f"/api/v1/devices/{device_id}/telemetry",
        params={"limit": 2},
    )
    assert limited.status_code == 200
    assert [row["id"] for row in limited.json()] == [4, 3]

    from_filter = await client.get(
        f"/api/v1/devices/{device_id}/telemetry",
        params={"from_ts": timestamps[1].isoformat()},
    )
    assert from_filter.status_code == 200
    assert [row["id"] for row in from_filter.json()] == [4, 3, 2]

    to_filter = await client.get(
        f"/api/v1/devices/{device_id}/telemetry",
        params={"to_ts": timestamps[2].isoformat()},
    )
    assert to_filter.status_code == 200
    assert [row["id"] for row in to_filter.json()] == [3, 2, 1]

    window = await client.get(
        f"/api/v1/devices/{device_id}/telemetry",
        params={
            "from_ts": timestamps[1].isoformat(),
            "to_ts": timestamps[2].isoformat(),
        },
    )
    assert window.status_code == 200
    assert [row["id"] for row in window.json()] == [3, 2]

    assert (
        await client.get(
            f"/api/v1/devices/{device_id}/telemetry",
            params={"limit": 1001},
        )
    ).status_code == 422
    assert (
        await client.get(
            f"/api/v1/devices/{device_id}/telemetry",
            params={"limit": 0},
        )
    ).status_code == 422
    assert (
        await client.get(
            f"/api/v1/devices/{device_id}/telemetry",
            params={"from_ts": "2025-03-01T12:00:00"},
        )
    ).status_code == 422


async def test_manual_poll_persists_and_returns_sample(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="poll-001")
    device_id = UUID(str(device["id"]))

    response = await client.post(f"/api/v1/devices/{device_id}/poll")

    assert response.status_code == 200
    body = response.json()
    assert body["sample"]["device_id"] == str(device_id)
    assert body["sample"]["mode"] == "grid"
    assert body["sample"]["soc_method"] == "ocv_init"
    assert body["sample"]["calc_soc"] is not None
    assert "raw_payload" not in body["sample"]
    assert body["runtime_hours"] is None
    assert body["events"] == []
    assert len(fake_db.state.telemetry_samples) == 1

    latest = await client.get(f"/api/v1/devices/{device_id}/telemetry/latest")
    assert latest.status_code == 200
    assert latest.json()["sample"]["id"] == body["sample"]["id"]


async def test_manual_poll_provider_failure_returns_502(
    client: AsyncClient,
    fake_db: FakeDatabase,
    app: FastAPI,
) -> None:
    device = await _create_device(client, external_device_id="poll-failure")
    app.state.registry = ProviderRegistry()

    response = await client.post(f"/api/v1/devices/{device['id']}/poll")

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert "Provider poll failed" in detail
    assert "UnknownProviderError" in detail


async def test_events_listing_ordering_and_limit(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="events-001")
    device_id = UUID(str(device["id"]))
    _seed_event(
        fake_db,
        event_id=1,
        device_id=device_id,
        timestamp=BASE_TIME,
        event_type="grid_lost",
        severity="warning",
    )
    _seed_event(
        fake_db,
        event_id=2,
        device_id=device_id,
        timestamp=BASE_TIME + timedelta(minutes=1),
        event_type="low_battery",
        severity="critical",
    )
    _seed_event(
        fake_db,
        event_id=3,
        device_id=device_id,
        timestamp=BASE_TIME + timedelta(minutes=2),
        event_type="grid_restored",
        severity="info",
    )

    response = await client.get(f"/api/v1/devices/{device_id}/events")
    assert response.status_code == 200
    body = response.json()
    assert [row["id"] for row in body] == [3, 2, 1]
    assert body[1]["severity"] == "critical"
    assert body[1]["metadata_json"] == {"seed": 2}

    limited = await client.get(
        f"/api/v1/devices/{device_id}/events",
        params={"limit": 1},
    )
    assert limited.status_code == 200
    assert [row["id"] for row in limited.json()] == [3]

    assert (
        await client.get(
            f"/api/v1/devices/{device_id}/events",
            params={"limit": 501},
        )
    ).status_code == 422


async def test_telemetry_and_events_missing_device_return_404(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    missing_id = "00000000-0000-0000-0000-000000000999"

    assert (await client.get(f"/api/v1/devices/{missing_id}/telemetry")).status_code == 404
    assert (await client.get(f"/api/v1/devices/{missing_id}/telemetry/latest")).status_code == 404
    assert (await client.get(f"/api/v1/devices/{missing_id}/events")).status_code == 404
    assert (await client.post(f"/api/v1/devices/{missing_id}/poll")).status_code == 404


async def test_soc_calibrate_updates_latest_sample_and_emits_event(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="calibrate-001")
    device_id = UUID(str(device["id"]))
    _seed_sample(
        fake_db,
        sample_id=1,
        device_id=device_id,
        timestamp=BASE_TIME,
        voltage=12.05,
        current=-10.0,
        calc_soc=50.0,
    )
    _seed_sample(
        fake_db,
        sample_id=2,
        device_id=device_id,
        timestamp=BASE_TIME + timedelta(minutes=5),
        voltage=12.0,
        current=-10.0,
        calc_soc=48.0,
        soc_method="coulomb",
    )

    response = await client.post(
        f"/api/v1/devices/{device_id}/soc/calibrate",
        json={"soc_percent": 62.5, "note": "Synced with BMS shunt"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["sample"]["id"] == 2
    assert body["sample"]["calc_soc"] == pytest.approx(62.5)
    assert body["sample"]["soc_method"] == "manual_calibration"
    # Default AGM 12 V 100 Ah profile: 62.5 % at -10 A -> 6.25 hours.
    assert body["runtime_hours"] == pytest.approx(6.25)

    # Only the newest sample is anchored; older history is untouched.
    samples = {sample.id: sample for sample in fake_db.state.telemetry_samples}
    assert samples[1].calc_soc == pytest.approx(50.0)
    assert samples[1].soc_method == "ocv_init"
    assert samples[2].calc_soc == pytest.approx(62.5)
    assert samples[2].soc_method == "manual_calibration"

    latest = await client.get(f"/api/v1/devices/{device_id}/telemetry/latest")
    assert latest.status_code == 200
    assert latest.json()["sample"]["calc_soc"] == pytest.approx(62.5)
    assert latest.json()["sample"]["soc_method"] == "manual_calibration"

    assert len(fake_db.state.device_events) == 1
    event = fake_db.state.device_events[0]
    assert event.device_id == device_id
    assert event.event_type == "soc_calibrated"
    assert event.severity == "info"
    assert "62.5%" in event.message
    assert "Synced with BMS shunt" in event.message
    assert event.metadata_json == {
        "soc_percent": 62.5,
        "method": "manual_calibration",
        "source": "manual",
        "note": "Synced with BMS shunt",
    }

    listed = await client.get(f"/api/v1/devices/{device_id}/events")
    assert listed.status_code == 200
    assert [item["event_type"] for item in listed.json()] == ["soc_calibrated"]


async def test_soc_calibrate_without_note_emits_plain_message(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="calibrate-no-note")
    device_id = UUID(str(device["id"]))
    _seed_sample(fake_db, sample_id=1, device_id=device_id, timestamp=BASE_TIME)

    response = await client.post(
        f"/api/v1/devices/{device_id}/soc/calibrate",
        json={"soc_percent": 80},
    )

    assert response.status_code == 200
    assert response.json()["sample"]["calc_soc"] == pytest.approx(80.0)
    event = fake_db.state.device_events[0]
    assert event.event_type == "soc_calibrated"
    assert event.severity == "info"
    assert "80.0%" in event.message
    assert "Note:" not in event.message
    assert event.metadata_json is not None
    assert event.metadata_json["note"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {"soc_percent": -0.01},
        {"soc_percent": 100.01},
        {"soc_percent": "not-a-number"},
        {"soc_percent": None},
        {},
        {"soc_percent": 50.0, "unexpected": True},
    ],
)
async def test_soc_calibrate_validates_payload(
    client: AsyncClient,
    fake_db: FakeDatabase,
    payload: dict[str, object],
) -> None:
    device = await _create_device(client, external_device_id="calibrate-invalid")
    device_id = UUID(str(device["id"]))
    _seed_sample(fake_db, sample_id=1, device_id=device_id, timestamp=BASE_TIME, calc_soc=50.0)

    response = await client.post(
        f"/api/v1/devices/{device_id}/soc/calibrate",
        json=payload,
    )

    assert response.status_code == 422
    assert fake_db.state.telemetry_samples[0].calc_soc == pytest.approx(50.0)
    assert fake_db.state.telemetry_samples[0].soc_method == "ocv_init"
    assert fake_db.state.device_events == []


async def test_soc_calibrate_missing_device_and_no_samples_return_404(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    missing_id = "00000000-0000-0000-0000-000000000777"
    missing_response = await client.post(
        f"/api/v1/devices/{missing_id}/soc/calibrate",
        json={"soc_percent": 50.0},
    )
    assert missing_response.status_code == 404

    device = await _create_device(client, external_device_id="calibrate-empty")
    empty_response = await client.post(
        f"/api/v1/devices/{device['id']}/soc/calibrate",
        json={"soc_percent": 50.0},
    )
    assert empty_response.status_code == 404
    assert "No telemetry samples found" in empty_response.json()["detail"]
    assert fake_db.state.device_events == []


async def test_telemetry_recalculate_replays_history_and_preserves_manual_anchor(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="recalculate-001")
    device_id = UUID(str(device["id"]))
    profile_response = await client.put(
        f"/api/v1/devices/{device_id}/profile",
        json={
            "chemistry": "lifepo4",
            "nominal_voltage": 12,
            "capacity_ah": 100.0,
        },
    )
    assert profile_response.status_code == 200

    # Stale stored SoC values; replay must recompute with the LiFePO4 profile.
    _seed_sample(
        fake_db,
        sample_id=1,
        device_id=device_id,
        timestamp=BASE_TIME,
        voltage=13.0,
        current=0.0,
        calc_soc=10.0,
        soc_method="ocv_init",
    )
    _seed_sample(
        fake_db,
        sample_id=2,
        device_id=device_id,
        timestamp=BASE_TIME + timedelta(minutes=30),
        voltage=12.9,
        current=-10.0,
        calc_soc=10.0,
    )
    # Manual anchor mid-history must keep its value and seed following samples.
    _seed_sample(
        fake_db,
        sample_id=3,
        device_id=device_id,
        timestamp=BASE_TIME + timedelta(minutes=45),
        voltage=12.85,
        current=-10.0,
        calc_soc=20.0,
        soc_method="manual_calibration",
    )
    _seed_sample(
        fake_db,
        sample_id=4,
        device_id=device_id,
        timestamp=BASE_TIME + timedelta(minutes=60),
        voltage=12.8,
        current=-10.0,
        calc_soc=10.0,
    )

    response = await client.post(f"/api/v1/devices/{device_id}/telemetry/recalculate")

    assert response.status_code == 200
    body = response.json()
    assert body["updated_count"] == 4
    assert body["latest_calc_soc"] == pytest.approx(17.5)
    assert body["latest_soc_method"] == "coulomb"

    samples = {sample.id: sample for sample in fake_db.state.telemetry_samples}
    # T0: 13.0 V at 0 A on LiFePO4 12 V -> 50 %.
    assert samples[1].calc_soc == pytest.approx(50.0)
    assert samples[1].soc_method == "ocv_init"
    # T0+30m: average -5 A for 0.5 h removes 2.5 Ah from 100 Ah -> 47.5 %.
    assert samples[2].calc_soc == pytest.approx(47.5)
    assert samples[2].soc_method == "coulomb"
    # Manual anchor is preserved verbatim.
    assert samples[3].calc_soc == pytest.approx(20.0)
    assert samples[3].soc_method == "manual_calibration"
    # T0+60m: -10 A for 15 min from the 20 % anchor removes 2.5 Ah -> 17.5 %.
    assert samples[4].calc_soc == pytest.approx(17.5)
    assert samples[4].soc_method == "coulomb"

    latest = await client.get(f"/api/v1/devices/{device_id}/telemetry/latest")
    assert latest.status_code == 200
    assert latest.json()["sample"]["id"] == 4
    assert latest.json()["sample"]["calc_soc"] == pytest.approx(17.5)
    assert latest.json()["sample"]["soc_method"] == "coulomb"


async def test_telemetry_recalculate_no_samples_and_missing_device(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    missing_id = "00000000-0000-0000-0000-000000000888"
    missing_response = await client.post(f"/api/v1/devices/{missing_id}/telemetry/recalculate")
    assert missing_response.status_code == 404

    device = await _create_device(client, external_device_id="recalculate-empty")
    empty_response = await client.post(
        f"/api/v1/devices/{device['id']}/telemetry/recalculate",
    )
    assert empty_response.status_code == 200
    assert empty_response.json() == {
        "updated_count": 0,
        "latest_calc_soc": None,
        "latest_soc_method": None,
    }


async def test_profile_internal_resistance_override_persists_and_resolves(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="profile-ir-001")
    device_id = device["id"]

    updated = await client.put(
        f"/api/v1/devices/{device_id}/profile",
        json={
            "chemistry": "lifepo4",
            "nominal_voltage": 24,
            "capacity_ah": 200.0,
            "internal_resistance_ohms": 0.035,
        },
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["internal_resistance_ohms"] == pytest.approx(0.035)
    # Explicit override is used verbatim instead of the 0.01 ohm default.
    assert body["resolved"]["internal_resistance_ohms"] == pytest.approx(0.035)

    persisted = await client.get(f"/api/v1/devices/{device_id}/profile")
    assert persisted.status_code == 200
    persisted_body = persisted.json()
    assert persisted_body["internal_resistance_ohms"] == pytest.approx(0.035)
    assert persisted_body["resolved"]["internal_resistance_ohms"] == pytest.approx(0.035)

    # Clearing the override falls back to the scaled chemistry default.
    cleared = await client.put(
        f"/api/v1/devices/{device_id}/profile",
        json={"internal_resistance_ohms": None},
    )
    assert cleared.status_code == 200
    cleared_body = cleared.json()
    assert cleared_body["internal_resistance_ohms"] is None
    assert cleared_body["resolved"]["internal_resistance_ohms"] == pytest.approx(0.01)


async def test_profile_internal_resistance_override_used_by_recalculate(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="profile-ir-recalc")
    device_id = UUID(str(device["id"]))
    profile_response = await client.put(
        f"/api/v1/devices/{device_id}/profile",
        json={
            "chemistry": "lifepo4",
            "nominal_voltage": 24,
            "capacity_ah": 200.0,
            "internal_resistance_ohms": 0.05,
        },
    )
    assert profile_response.status_code == 200

    # 27.3 V at +20 A on the 24 V LiFePO4 curve reads 100 % uncompensated.
    # With the 0.05 ohm override the compensated voltage is 26.3 V -> 65 %.
    _seed_sample(
        fake_db,
        sample_id=1,
        device_id=device_id,
        timestamp=BASE_TIME,
        voltage=27.3,
        current=20.0,
        calc_soc=100.0,
        soc_method="ocv_init",
    )

    response = await client.post(f"/api/v1/devices/{device_id}/telemetry/recalculate")

    assert response.status_code == 200
    assert response.json()["latest_calc_soc"] == pytest.approx(65.0)
    assert response.json()["latest_soc_method"] == "ocv_init"


async def test_telemetry_export_returns_csv_with_ascending_rows(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="export-001")
    device_id = UUID(str(device["id"]))
    _seed_sample(
        fake_db,
        sample_id=1,
        device_id=device_id,
        timestamp=BASE_TIME,
        voltage=12.5,
        current=-4.0,
        calc_soc=55.0,
        soc_method="coulomb",
    )
    _seed_sample(
        fake_db,
        sample_id=2,
        device_id=device_id,
        timestamp=BASE_TIME + timedelta(minutes=5),
        voltage=12.4,
        current=-5.0,
        calc_soc=54.0,
        soc_method="coulomb",
    )

    response = await client.get(f"/api/v1/devices/{device_id}/telemetry/export")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "charset=utf-8" in response.headers["content-type"]
    assert response.headers["content-disposition"] == (
        'attachment; filename="volt-pulse-export-001-all.csv"'
    )

    rows = list(csv.reader(io.StringIO(response.text)))
    assert rows[0] == [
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
    ]
    assert len(rows) == 3
    # Oldest sample first, even though history endpoints return newest-first.
    assert rows[1][0] == BASE_TIME.isoformat()
    assert rows[2][0] == (BASE_TIME + timedelta(minutes=5)).isoformat()
    assert rows[1][3] == "12.5"
    assert rows[1][7] == "55.0"
    assert rows[1][8] == "coulomb"
    assert rows[1][9] == ""


async def test_telemetry_export_respects_time_range_and_limit(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="export-range")
    device_id = UUID(str(device["id"]))
    for index in range(3):
        _seed_sample(
            fake_db,
            sample_id=index + 1,
            device_id=device_id,
            timestamp=BASE_TIME + timedelta(hours=index),
            voltage=12.0 + index * 0.1,
        )

    from_ts = (BASE_TIME + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    to_ts = (BASE_TIME + timedelta(hours=2)).isoformat().replace("+00:00", "Z")
    response = await client.get(
        f"/api/v1/devices/{device_id}/telemetry/export",
        params={"from_ts": from_ts, "to_ts": to_ts},
    )

    assert response.status_code == 200
    assert response.headers["content-disposition"] == (
        'attachment; filename="volt-pulse-export-range-1h.csv"'
    )
    rows = list(csv.reader(io.StringIO(response.text)))
    assert len(rows) == 3
    assert rows[1][0] == (BASE_TIME + timedelta(hours=1)).isoformat()
    assert rows[2][0] == (BASE_TIME + timedelta(hours=2)).isoformat()

    limited = await client.get(
        f"/api/v1/devices/{device_id}/telemetry/export",
        params={"limit": 1},
    )
    assert limited.status_code == 200
    limited_rows = list(csv.reader(io.StringIO(limited.text)))
    assert len(limited_rows) == 2
    assert limited_rows[1][0] == BASE_TIME.isoformat()


async def test_telemetry_export_missing_device_and_bad_timestamps(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    missing_id = "00000000-0000-0000-0000-000000000999"
    missing_response = await client.get(f"/api/v1/devices/{missing_id}/telemetry/export")
    assert missing_response.status_code == 404

    device = await _create_device(client, external_device_id="export-bad-ts")
    naive_response = await client.get(
        f"/api/v1/devices/{device['id']}/telemetry/export",
        params={"from_ts": "2025-03-01T12:00:00"},
    )
    assert naive_response.status_code == 422


async def test_device_diagnostics_returns_404_for_unknown_device(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    missing_id = "00000000-0000-0000-0000-000000000999"

    response = await client.get(f"/api/v1/devices/{missing_id}/diagnostics")

    assert response.status_code == 404


async def test_device_diagnostics_returns_empty_report_without_samples(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="diagnostics-empty")

    response = await client.get(f"/api/v1/devices/{device['id']}/diagnostics")
    body = response.json()

    assert response.status_code == 200
    assert body["device_id"] == device["id"]
    assert body["sample_count"] == 0
    assert body["window_start"] is None
    assert body["window_end"] is None
    assert body["soc_comparison"]["confidence"] == "low"
    assert body["health"]["soh_status"] == "insufficient_discharge_data"


async def test_device_diagnostics_returns_schema_for_multiple_samples(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="diagnostics-history")
    device_id = UUID(str(device["id"]))
    now = datetime.now(UTC)
    _seed_sample(
        fake_db,
        sample_id=1,
        device_id=device_id,
        timestamp=now - timedelta(minutes=2),
        voltage=13.2,
        current=-4.0,
        calc_soc=70.0,
        soc_method="manual_calibration",
    )
    _seed_sample(
        fake_db,
        sample_id=2,
        device_id=device_id,
        timestamp=now - timedelta(minutes=1),
        voltage=13.1,
        current=-4.0,
        calc_soc=69.9,
        soc_method="coulomb",
    )

    response = await client.get(f"/api/v1/devices/{device_id}/diagnostics")
    body = response.json()

    assert response.status_code == 200
    assert body["sample_count"] == 2
    assert body["window_start"] is not None
    assert body["window_end"] is not None
    assert set(body["soc_comparison"]) == {
        "coulomb_soc",
        "energy_wh_soc",
        "ocv_compensated_soc",
        "raw_inverter_soc",
        "spread_percent",
        "confidence",
        "hours_since_calibration",
    }
    assert body["soc_comparison"]["coulomb_soc"] == pytest.approx(69.9)
    assert body["health"]["soh_percent"] is None
    assert body["health"]["soh_status"] == "insufficient_discharge_data"


async def test_daily_telemetry_returns_series_and_summary(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="daily-series")
    device_id = UUID(str(device["id"]))
    # 2026-12-20 local Kyiv day starts at 22:00 UTC on the 19th.
    day_start = datetime(2026, 12, 19, 22, 0, tzinfo=UTC)
    _seed_sample(
        fake_db,
        sample_id=1,
        device_id=device_id,
        timestamp=day_start,
        voltage=25.0,
        current=-8.0,
        calc_soc=80.0,
    )
    _seed_sample(
        fake_db,
        sample_id=2,
        device_id=device_id,
        timestamp=day_start + timedelta(hours=1),
        voltage=25.0,
        current=-8.0,
        calc_soc=79.0,
    )

    response = await client.get(
        f"/api/v1/devices/{device_id}/telemetry/daily",
        params={"date": "2026-12-20", "tz": "Europe/Kyiv"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["day"] == "2026-12-20"
    assert body["timezone"] == "Europe/Kyiv"
    assert body["sample_count"] == 2
    assert len(body["points"]) == 2
    assert body["points"][0]["consumption_source"] == "estimated_battery_power"
    # Seeded samples are battery-mode with no grid voltage, so the grid is off.
    assert body["points"][0]["grid_present"] is False
    assert body["summary"]["outage_count"] == 1


async def test_daily_telemetry_returns_404_for_unknown_device(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    missing_id = "00000000-0000-0000-0000-000000000bbb"
    response = await client.get(f"/api/v1/devices/{missing_id}/telemetry/daily")

    assert response.status_code == 404


@pytest.mark.parametrize("tz", ["", "   ", "Mars/Phobos"])
async def test_daily_endpoints_reject_invalid_timezone(
    client: AsyncClient,
    fake_db: FakeDatabase,
    tz: str,
) -> None:
    device = await _create_device(client, external_device_id="daily-invalid-tz")
    device_id = UUID(str(device["id"]))

    for path in (
        f"/api/v1/devices/{device_id}/telemetry/daily",
        f"/api/v1/devices/{device_id}/charts/daily.png",
    ):
        response = await client.get(path, params={"date": "2026-12-20", "tz": tz})
        assert response.status_code == 422
        assert "timezone" in response.json()["detail"].lower()


async def test_daily_telemetry_estimates_battery_power_when_load_watts_missing(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="daily-estimated")
    device_id = UUID(str(device["id"]))
    day_start = datetime(2026, 12, 19, 22, 0, tzinfo=UTC)
    _seed_sample(
        fake_db,
        sample_id=1,
        device_id=device_id,
        timestamp=day_start,
        voltage=25.0,
        current=-8.0,
        calc_soc=80.0,
    )

    response = await client.get(
        f"/api/v1/devices/{device_id}/telemetry/daily",
        params={"date": "2026-12-20", "tz": "Europe/Kyiv"},
    )

    assert response.status_code == 200
    point = response.json()["points"][0]
    assert point["consumption_source"] == "estimated_battery_power"
    assert point["consumption_watts"] == pytest.approx(200.0)


async def test_daily_chart_png_returns_png_bytes(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    device = await _create_device(client, external_device_id="daily-chart")
    device_id = UUID(str(device["id"]))
    day_start = datetime(2026, 12, 19, 22, 0, tzinfo=UTC)
    _seed_sample(
        fake_db,
        sample_id=1,
        device_id=device_id,
        timestamp=day_start,
        voltage=25.0,
        current=-8.0,
        calc_soc=80.0,
    )

    response = await client.get(
        f"/api/v1/devices/{device_id}/charts/daily.png",
        params={"date": "2026-12-20", "tz": "Europe/Kyiv", "locale": "uk"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"


async def test_daily_chart_png_returns_404_for_unknown_device(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    missing_id = "00000000-0000-0000-0000-000000000ccc"
    response = await client.get(f"/api/v1/devices/{missing_id}/charts/daily.png")

    assert response.status_code == 404


async def test_large_json_response_is_gzip_compressed(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    """Responses over the 1 KB threshold are gzip-encoded when the client asks."""
    device = await _create_device(client, external_device_id="gzip-001")
    device_id = UUID(str(device["id"]))
    base = datetime(2025, 3, 1, 12, 0, tzinfo=UTC)
    for index in range(40):
        _seed_sample(
            fake_db,
            sample_id=index + 1,
            device_id=device_id,
            timestamp=base + timedelta(minutes=index),
            voltage=12.0 + index * 0.01,
        )

    response = await client.get(
        f"/api/v1/devices/{device_id}/telemetry",
        params={"limit": 40},
        headers={"Accept-Encoding": "gzip"},
    )

    assert response.status_code == 200
    assert response.headers.get("content-encoding") == "gzip"
    # httpx transparently decompresses; the payload is still valid JSON.
    assert len(response.json()) == 40
    assert response.headers.get("vary", "").lower().find("accept-encoding") >= 0


async def test_small_json_response_is_not_gzip_compressed(
    client: AsyncClient,
    fake_db: FakeDatabase,
) -> None:
    """Responses under the 1 KB threshold skip compression."""
    device = await _create_device(client, external_device_id="gzip-small")
    response = await client.get(
        f"/api/v1/devices/{device['id']}/profile",
        headers={"Accept-Encoding": "gzip"},
    )

    assert response.status_code == 200
    assert response.headers.get("content-encoding") is None
