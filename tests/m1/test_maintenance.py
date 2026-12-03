from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.common.db import connect_database
from app.m1 import maintenance
from app.m1.errors import ReservationError
from app.m1.router import current_user, current_user_id
from app.m1.seats import Seat


class MaintenanceCatalog:
    def seat_ids(self, db, room_id):
        return {11: (31, 32), 12: (41,)}.get(room_id, ())

    def seats(self, db, room_id):
        return [Seat(seat_id, str(seat_id), "靠窗", True) for seat_id in self.seat_ids(db, room_id)]

    def available(self, db, seat_id, start, end):
        return seat_id in (31, 32, 41)


def test_m1_r10_maintenance_blocks_booking_and_retries_preserve_source(client, booking_database):
    with connect_database(booking_database) as db:
        db.executemany(
            "INSERT INTO room (id, name, capacity) VALUES (?, ?, 20)",
            [(11, "测试教室"), (12, "其他教室")],
        )
    client.app.state.m1_spaces = MaintenanceCatalog()
    client.app.dependency_overrides[current_user_id] = lambda: 1
    role = "student"
    client.app.dependency_overrides[current_user] = lambda: SimpleNamespace(id=1, roles=(role,))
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

    role = "admin"
    history = client.get(history_url).json()
    assert {entry["source_id"] for entry in history} == {100, 101}
    assert all(entry["source_module"] == "M3" and entry["released_at"] for entry in history)
