from datetime import datetime, timedelta, timezone

import pytest

from app.common.db import connect_database
from app.m1 import maintenance
from app.m1.errors import ReservationError
from app.m1.router import current_user_id
from app.m1.seats import Seat


class MaintenanceCatalog:
    def seat_ids(self, db, room_id):
        return {11: (31, 32), 12: (41,)}.get(room_id, ())

    def seats(self, db, room_id):
        return [Seat(seat_id, str(seat_id), "靠窗", True) for seat_id in self.seat_ids(db, room_id)]

    def available(self, db, seat_id, start, end):
        return seat_id in (31, 32, 41)


def test_m1_r10_maintenance_blocks_booking_and_retries_preserve_source(client, booking_database, m1_permission_user):
    with connect_database(booking_database) as db:
        db.executemany(
            "INSERT INTO room (id, name, capacity) VALUES (?, ?, 20)",
            [(11, "测试教室"), (12, "其他教室")],
        )
    client.app.state.m1_spaces = MaintenanceCatalog()
    client.app.dependency_overrides[current_user_id] = lambda: 1
    permissions = m1_permission_user
    start = (datetime.now(timezone.utc) + timedelta(days=2)).replace(
        minute=0, second=0, microsecond=0,
    )
    interval = {"start_at": start.isoformat(), "end_at": (start + timedelta(hours=1)).isoformat()}
    search = "/m1/rooms/11/available-seats"
    history_url = "/m1/operations/rooms/11/maintenance-history"

    def book(seat_id):
        return client.post("/m1/reservations", json={"seat_id": seat_id, **interval})

    assert book(31).status_code == 201
    with connect_database(booking_database) as db:
        first = maintenance.hold_room(db, 100, 11)
    with connect_database(booking_database) as db:
        assert maintenance.hold_room(db, 100, 11) == first
    with pytest.raises(ReservationError) as conflict:
        with connect_database(booking_database) as db:
            maintenance.hold_room(db, 100, 12)
    assert conflict.value.status == 409
    with connect_database(booking_database) as db:
        maintenance.hold_room(db, 101, 11)

    assert client.get(search, params=interval).json() == []
    assert [seat["status"] for seat in client.get("/m1/rooms/11/seats", params=interval).json()] == [
        "MAINTENANCE", "MAINTENANCE",
    ]
    assert book(32).status_code == 409
    assert client.get("/m1/reservations").json()[0]["status"] == "BOOKED"
    assert client.get("/m1/rooms/12/available-seats", params=interval).json() == [41]
    permissions.add("m1:manage_opening_hours")
    assert client.get(history_url).status_code == 403

    with connect_database(booking_database) as db:
        released = maintenance.release_room(db, 100)
    assert released["released_at"].endswith("Z")
    assert client.get(search, params=interval).json() == []
    with connect_database(booking_database) as db:
        assert maintenance.release_room(db, 100) == released
    with connect_database(booking_database) as db:
        assert maintenance.hold_room(db, 100, 11) == released
    with connect_database(booking_database) as db:
        maintenance.release_room(db, 101)
    assert client.get(search, params=interval).json() == [32]
    assert book(32).status_code == 201

    permissions.add("m1:operate")
    history = client.get(history_url).json()
    assert {entry["source_id"] for entry in history} == {100, 101}
    assert all(entry["source_module"] == "M3" and entry["released_at"] for entry in history)


def test_m1_r10_seat_maintenance_internal_api_is_scoped_and_idempotent(
    client, booking_database, monkeypatch, m1_permission_user,
):
    m2_token = "m2-room-block-token-at-least-32-bytes"
    m3_token = "m3-seat-maintenance-token-at-least-32-bytes"
    monkeypatch.setenv("CAMPUS_M1_INTERNAL_TOKEN", m2_token)
    monkeypatch.delenv("CAMPUS_M1_MAINTENANCE_TOKEN", raising=False)
    payload = {"order_id": 8001, "room_id": 11, "seat_id": 31}
    endpoint = "/m1/internal/maintenance-holds"

    assert client.post(endpoint, json=payload).status_code == 503
    monkeypatch.setenv("CAMPUS_M1_MAINTENANCE_TOKEN", m2_token)
    assert client.post(endpoint, json=payload, headers={
        "Authorization": f"Bearer {m2_token}",
    }).status_code == 503

    monkeypatch.setenv("CAMPUS_M1_MAINTENANCE_TOKEN", m3_token)
    assert client.post(endpoint, json=payload).status_code == 401
    assert client.post(endpoint, json=payload, headers={
        "Authorization": f"Bearer {m2_token}",
    }).status_code == 401
    auth = {"Authorization": f"Bearer {m3_token}"}

    with connect_database(booking_database) as db:
        db.executemany(
            "INSERT INTO room (id, name, capacity) VALUES (?, ?, 20)",
            [(11, "维修教室"), (12, "其他教室")],
        )
        db.executemany(
            """INSERT INTO seat (id, room_id, label, location, has_power)
               VALUES (?, ?, ?, '窗边', 1)""",
            [(31, 11, "A-31"), (32, 11, "A-32"), (41, 12, "B-41")],
        )
    client.app.state.m1_spaces = MaintenanceCatalog()
    client.app.dependency_overrides[current_user_id] = lambda: 1
    permissions = m1_permission_user
    start = (datetime.now(timezone.utc) + timedelta(days=3)).replace(
        minute=0, second=0, microsecond=0,
    )
    interval = {"start_at": start.isoformat(), "end_at": (start + timedelta(hours=1)).isoformat()}

    wrong_room = client.post(endpoint, json={**payload, "seat_id": 41}, headers=auth)
    assert wrong_room.status_code == 404

    created = client.post(endpoint, json=payload, headers=auth)
    assert created.status_code == 201
    record = created.json()
    assert record == {
        "room_id": 11, "seat_id": 31, "source_module": "M3", "source_id": 8001,
        "held_at": record["held_at"], "released_at": None,
    }
    assert client.post(endpoint, json=payload, headers=auth).status_code == 200
    assert client.post(endpoint, json={**payload, "seat_id": 32}, headers=auth).status_code == 409

    available = client.get("/m1/rooms/11/available-seats", params=interval)
    assert available.status_code == 200 and available.json() == [32]
    statuses = client.get("/m1/rooms/11/seats", params=interval).json()
    assert [seat["status"] for seat in statuses] == ["MAINTENANCE", "AVAILABLE"]
    assert client.post("/m1/reservations", json={"seat_id": 31, **interval}).status_code == 409
    assert client.post("/m1/reservations", json={"seat_id": 32, **interval}).status_code == 201
    assert client.get("/m1/rooms/12/available-seats", params=interval).json() == [41]

    released = client.delete(f"{endpoint}/8001", headers=auth)
    assert released.status_code == 200
    released_record = released.json()
    assert released_record["seat_id"] == 31 and released_record["released_at"].endswith("Z")
    assert client.delete(f"{endpoint}/8001", headers=auth).json() == released_record
    delayed_retry = client.post(endpoint, json=payload, headers=auth)
    assert delayed_retry.status_code == 200 and delayed_retry.json() == released_record
    assert client.get("/m1/rooms/11/available-seats", params=interval).json() == [31]

    room_hold = client.post(
        endpoint, json={"order_id": 8002, "room_id": 11, "seat_id": None}, headers=auth,
    )
    assert room_hold.status_code == 201 and room_hold.json()["seat_id"] is None
    assert client.get("/m1/rooms/11/available-seats", params=interval).json() == []
    m2_block = client.post(
        "/m1/internal/room-blocks",
        json={
            "room_id": 11, "start_at": start.isoformat(),
            "end_at": (start + timedelta(hours=1)).isoformat(), "source_id": 8003,
        },
        headers={"Authorization": f"Bearer {m2_token}"},
    )
    assert m2_block.status_code == 409
    permissions.add("m1:operate")
    history = client.get("/m1/operations/rooms/11/maintenance-history")
    assert history.status_code == 200
    assert {(item["source_id"], item["seat_id"]) for item in history.json()} == {
        (8001, 31), (8002, None),
    }
    assert client.delete(f"{endpoint}/99999", headers=auth).status_code == 404
