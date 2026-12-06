from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.common.db import connect_database
from app.d.auth.session import COOKIE_NAME
from app.d.spaces import adapter as spaces_adapter
from app.m1.router import current_user_id, optional_current_user


def add_department_rooms(database_path):
    with connect_database(database_path) as db:
        db.executemany(
            "INSERT INTO department (code, name) VALUES (?, ?)",
            [("SCIENCE", "理学院"), ("HUMANITIES", "文学院")],
        )
        db.execute(
            "INSERT INTO building (id, code, name) VALUES (1, 'MAIN', '主楼')"
        )
        db.executemany(
            """INSERT INTO room
               (id, name, capacity, is_active, building_id, room_type, department_code)
               VALUES (?, ?, 20, 1, 1, 'CLASSROOM', ?)""",
            [(101, "公共阅览室", None), (102, "理学院阅览室", "SCIENCE"),
             (103, "文学院阅览室", "HUMANITIES")],
        )
        db.executemany(
            """INSERT INTO seat (id, room_id, label, location, has_power)
               VALUES (?, ?, ?, '靠窗', 1)""",
            [(201, 101, "P-01"), (202, 102, "S-01"), (203, 103, "H-01")],
        )


def test_m1_r01_public_and_scoped_room_reads_hide_other_departments(
    client, booking_database,
):
    add_department_rooms(booking_database)
    client.app.state.m1_spaces = spaces_adapter
    client.cookies.set(COOKIE_NAME, "invalid-session-token")

    public_rooms = client.get("/m1/rooms", params={"department_code": "HUMANITIES"})
    assert public_rooms.status_code == 200
    assert [room["id"] for room in public_rooms.json()] == [101]
    assert client.get("/m1/rooms/102").status_code == 404

    start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        minute=0, second=0, microsecond=0
    )
    interval = {
        "start_at": start.isoformat(),
        "end_at": (start + timedelta(hours=1)).isoformat(),
    }
    assert client.get("/m1/rooms/102/seats", params=interval).status_code == 404
    assert client.get(
        "/m1/rooms/102/available-seats",
        params={**interval, "department_code": "SCIENCE"},
        headers={"X-Department-Code": "SCIENCE"},
    ).status_code == 404

    client.app.dependency_overrides[optional_current_user] = lambda: SimpleNamespace(
        department_code="SCIENCE"
    )
    rooms = client.get(
        "/m1/rooms", params={"department_code": "HUMANITIES"},
        headers={"X-Department-Code": "HUMANITIES"},
    )
    assert [room["id"] for room in rooms.json()] == [101, 102]
    assert client.get("/m1/rooms/102").status_code == 200
    assert client.get("/m1/rooms/103").status_code == 404
    assert [
        seat["id"] for seat in client.get(
            "/m1/rooms/102/seats", params=interval
        ).json()
    ] == [202]
    assert client.get(
        "/m1/rooms/103/available-seats", params=interval
    ).status_code == 404


def test_m1_r01_booking_rechecks_department_inside_write_and_keeps_owner_history(
    client, booking_database,
):
    add_department_rooms(booking_database)
    client.app.state.m1_spaces = spaces_adapter
    client.app.dependency_overrides[current_user_id] = lambda: 1
    identity = {"department_code": "SCIENCE"}
    client.app.dependency_overrides[optional_current_user] = lambda: SimpleNamespace(
        **identity
    )
    start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        minute=0, second=0, microsecond=0
    )
    payload = {
        "seat_id": 203,
        "department_code": "HUMANITIES",
        "start_at": start.isoformat(),
        "end_at": (start + timedelta(hours=1)).isoformat(),
    }

    rejected = client.post("/m1/reservations", json=payload)
    assert rejected.status_code == 409
    with connect_database(booking_database, read_only=True) as db:
        assert db.execute("SELECT COUNT(*) FROM reservation").fetchone()[0] == 0
        assert db.execute(
            "SELECT COUNT(*) FROM reservation_status_history"
        ).fetchone()[0] == 0

    payload["seat_id"] = 202
    created = client.post("/m1/reservations", json=payload)
    assert created.status_code == 201, created.text
    reservation_id = created.json()["id"]

    identity["department_code"] = "HUMANITIES"
    assert client.get("/m1/reservations").json() == [created.json()]
    assert client.get(f"/m1/reservations/{reservation_id}").json() == created.json()
    assert client.get(f"/m1/reservations/{reservation_id}/history").status_code == 200
    assert client.post(f"/m1/reservations/{reservation_id}/cancel").status_code == 200

    client.app.dependency_overrides[current_user_id] = lambda: 2
    assert client.get(f"/m1/reservations/{reservation_id}").status_code == 404
