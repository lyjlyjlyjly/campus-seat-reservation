from datetime import datetime, timedelta, timezone
import pytest

from app.common.db import connect_database
from app.m1.router import current_user_id
from app.m1.seats import Seat

TOKEN = "m1-internal-test-token-at-least-32-bytes"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class RoomBlockCatalog:
    def seat_ids(self, db, room_id):
        return {11: (31, 32), 12: (41,)}.get(room_id, ())

    def seats(self, db, room_id):
        return [Seat(seat_id, str(seat_id), "靠窗", True) for seat_id in self.seat_ids(db, room_id)]

    def available(self, db, seat_id, start, end):
        return seat_id in (31, 32, 41)


@pytest.fixture
def room_block_env(client, booking_database, monkeypatch, m1_permission_user):
    with connect_database(booking_database) as db:
        db.executemany(
            "INSERT INTO room (id, name, capacity) VALUES (?, ?, 20)",
            [(11, "整借教室A"), (12, "其他教室B")],
        )
    client.app.state.m1_spaces = RoomBlockCatalog()
    client.app.dependency_overrides[current_user_id] = lambda: 1
    permissions = m1_permission_user
    monkeypatch.setenv("CAMPUS_M1_INTERNAL_TOKEN", TOKEN)
    return client, booking_database, permissions


def _future_day_start():
    return (datetime.now(timezone.utc) + timedelta(days=3)).replace(
        hour=1, minute=0, second=0, microsecond=0,
    )


def test_internal_room_block_auth_requirements(room_block_env, monkeypatch):
    client, _, _ = room_block_env
    start = _future_day_start()
    payload = {
        "room_id": 11,
        "start_at": start.isoformat(),
        "end_at": (start + timedelta(hours=2)).isoformat(),
        "source_id": 5001,
    }

    assert client.post("/m1/internal/room-blocks", json=payload).status_code == 401
    assert client.post(
        "/m1/internal/room-blocks",
        json=payload,
        headers={"Authorization": "Bearer wrong-token"},
    ).status_code == 401
    assert client.get("/m1/internal/room-blocks/1").status_code == 401
    assert client.delete("/m1/internal/room-blocks/1").status_code == 401
    assert client.get("/m1/internal/room-blocks/by-source/1").status_code == 401
    assert client.get(
        "/m1/internal/room-blocks/by-source/1",
        headers={"Authorization": "Bearer wrong-token"},
    ).status_code == 401

    monkeypatch.setenv("CAMPUS_M1_INTERNAL_TOKEN", "too-short")
    assert client.post("/m1/internal/room-blocks", json=payload, headers=AUTH).status_code == 503
    monkeypatch.delenv("CAMPUS_M1_INTERNAL_TOKEN")
    assert client.get("/m1/internal/room-blocks/1", headers=AUTH).status_code == 503
    assert client.get(
        "/m1/internal/room-blocks/by-source/1", headers=AUTH,
    ).status_code == 503


def test_room_block_lifecycle_idempotency_interception_and_history(room_block_env):
    client, _, permissions = room_block_env
    start = _future_day_start()
    end = start + timedelta(hours=2)
    payload = {
        "room_id": 11,
        "start_at": start.isoformat(),
        "end_at": end.isoformat(),
        "source_id": 7001,
    }

    created = client.post("/m1/internal/room-blocks", json=payload, headers=AUTH)
    assert created.status_code == 201
    record = created.json()
    block_id = record["id"]
    assert record["room_id"] == 11
    assert record["source_module"] == "M2"
    assert record["source_type"] == "ROOM_APPLICATION"
    assert record["source_id"] == 7001
    assert record["status"] == "ACTIVE"
    assert record["released_at"] is None

    by_source = client.get("/m1/internal/room-blocks/by-source/7001", headers=AUTH)
    assert by_source.status_code == 200
    assert by_source.json() == record

    fetched = client.get(f"/m1/internal/room-blocks/{block_id}", headers=AUTH)
    assert fetched.status_code == 200
    assert fetched.json() == record

    replay = client.post(
        "/m1/internal/room-blocks",
        json={
            "room_id": 11,
            "start_at": start.astimezone(timezone(timedelta(hours=8))).isoformat(),
            "end_at": end.astimezone(timezone(timedelta(hours=8))).isoformat(),
            "source_id": 7001,
        },
        headers=AUTH,
    )
    assert replay.status_code == 200
    assert replay.json() == record

    mismatch = client.post(
        "/m1/internal/room-blocks",
        json={**payload, "room_id": 12},
        headers=AUTH,
    )
    assert mismatch.status_code == 409

    overlap_params = {
        "start_at": (start + timedelta(hours=1)).isoformat(),
        "end_at": (end + timedelta(hours=1)).isoformat(),
    }
    assert client.get("/m1/rooms/11/available-seats", params=overlap_params).json() == []
    assert [
        seat["status"]
        for seat in client.get("/m1/rooms/11/seats", params=overlap_params).json()
    ] == ["UNAVAILABLE", "UNAVAILABLE"]
    assert client.post("/m1/reservations", json={"seat_id": 31, **overlap_params}).status_code == 409

    # Half-open adjacent interval and other room stay available.
    adjacent_params = {
        "start_at": end.isoformat(),
        "end_at": (end + timedelta(hours=1)).isoformat(),
    }
    assert client.get("/m1/rooms/11/available-seats", params=adjacent_params).json() == [31, 32]
    assert client.get("/m1/rooms/12/available-seats", params=overlap_params).json() == [41]

    # A different M1 permission does not expose operational history.
    permissions.add("m1:manage_opening_hours")
    assert client.get("/m1/operations/rooms/11/room-blocks").status_code == 403

    released = client.delete(f"/m1/internal/room-blocks/{block_id}", headers=AUTH)
    assert released.status_code == 200
    released_record = released.json()
    assert released_record["status"] == "RELEASED"
    assert released_record["released_at"].endswith("Z")
    assert client.get(
        "/m1/internal/room-blocks/by-source/7001", headers=AUTH,
    ).json() == released_record

    # Idempotent delete and delayed create retry preserve released state without re-locking.
    assert client.delete(f"/m1/internal/room-blocks/{block_id}", headers=AUTH).json() == released_record
    delayed_retry = client.post("/m1/internal/room-blocks", json=payload, headers=AUTH)
    assert delayed_retry.status_code == 200
    assert delayed_retry.json() == released_record

    assert client.get("/m1/rooms/11/available-seats", params=overlap_params).json() == [31, 32]
    assert client.post("/m1/reservations", json={"seat_id": 31, **overlap_params}).status_code == 201

    permissions.add("m1:operate")
    history = client.get("/m1/operations/rooms/11/room-blocks")
    assert history.status_code == 200
    assert history.json() == [released_record]


def test_room_block_conflicts_with_existing_reservations_and_other_blocks(room_block_env):
    client, _, _ = room_block_env
    start = _future_day_start()
    end = start + timedelta(hours=2)

    booking = client.post(
        "/m1/reservations",
        json={
            "seat_id": 31,
            "start_at": start.isoformat(),
            "end_at": (start + timedelta(hours=1)).isoformat(),
        },
    )
    assert booking.status_code == 201
    reservation_id = booking.json()["id"]

    conflict = client.post(
        "/m1/internal/room-blocks",
        json={
            "room_id": 11,
            "start_at": start.isoformat(),
            "end_at": end.isoformat(),
            "source_id": 8001,
        },
        headers=AUTH,
    )
    assert conflict.status_code == 409
    assert client.get(f"/m1/reservations/{reservation_id}").json()["status"] == "BOOKED"

    # Cancelling the reservation allows creating the room block.
    assert client.post(f"/m1/reservations/{reservation_id}/cancel").status_code == 200
    created = client.post(
        "/m1/internal/room-blocks",
        json={
            "room_id": 11,
            "start_at": start.isoformat(),
            "end_at": end.isoformat(),
            "source_id": 8001,
        },
        headers=AUTH,
    )
    assert created.status_code == 201

    # Another active block with overlapping time is rejected.
    second_block = client.post(
        "/m1/internal/room-blocks",
        json={
            "room_id": 11,
            "start_at": (start + timedelta(minutes=30)).isoformat(),
            "end_at": (end + timedelta(minutes=30)).isoformat(),
            "source_id": 8002,
        },
        headers=AUTH,
    )
    assert second_block.status_code == 409


def test_room_block_validation_and_missing_resources(room_block_env):
    client, _, _ = room_block_env
    start = _future_day_start()
    end = start + timedelta(hours=1)

    assert client.post(
        "/m1/internal/room-blocks",
        json={
            "room_id": 999,
            "start_at": start.isoformat(),
            "end_at": end.isoformat(),
            "source_id": 9001,
        },
        headers=AUTH,
    ).status_code == 404

    assert client.get(
        "/m1/internal/room-blocks/by-source/9001", headers=AUTH,
    ).status_code == 404
    assert client.get(
        "/m1/internal/room-blocks/by-source/0", headers=AUTH,
    ).status_code == 422

    assert client.get("/m1/internal/room-blocks/999", headers=AUTH).status_code == 404
    assert client.delete("/m1/internal/room-blocks/999", headers=AUTH).status_code == 404

    # Naive datetime and end <= start are rejected with 422.
    assert client.post(
        "/m1/internal/room-blocks",
        json={
            "room_id": 11,
            "start_at": "2035-01-01T08:00:00",
            "end_at": "2035-01-01T10:00:00",
            "source_id": 9002,
        },
        headers=AUTH,
    ).status_code == 422

    assert client.post(
        "/m1/internal/room-blocks",
        json={
            "room_id": 11,
            "start_at": end.isoformat(),
            "end_at": start.isoformat(),
            "source_id": 9003,
        },
        headers=AUTH,
    ).status_code == 422

    # Extra fields rejected by Pydantic extra="forbid".
    assert client.post(
        "/m1/internal/room-blocks",
        json={
            "room_id": 11,
            "start_at": start.isoformat(),
            "end_at": end.isoformat(),
            "source_id": 9004,
            "extra": "nope",
        },
        headers=AUTH,
    ).status_code == 422
