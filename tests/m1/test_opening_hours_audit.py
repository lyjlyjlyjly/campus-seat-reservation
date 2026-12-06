import sqlite3

import pytest

from app.common.db import connect_database
from app.m1.router import current_user_id


def audit_events(database):
    with connect_database(database, read_only=True) as db:
        rows = db.execute(
            """SELECT actor_user_id, action_code, object_type, object_id
               FROM operation_audit_event ORDER BY id"""
        ).fetchall()
    return [tuple(row) for row in rows]


def test_d_r05_m1_opening_hours_set_and_clear_record_fixed_events(
    client, booking_database, m1_permission_user,
):
    with connect_database(booking_database) as db:
        db.execute("INSERT INTO room (id, name, capacity) VALUES (11, '审计测试教室', 20)")

    client.app.dependency_overrides[current_user_id] = lambda: 1
    m1_permission_user.add("m1:manage_opening_hours")
    path = "/m1/operations/rooms/11/opening-hours/2"

    saved = client.put(path, json={"open_hour": 9, "close_hour": 18})
    assert saved.status_code == 200
    assert saved.json() == {"weekday": 2, "open_hour": 9, "close_hour": 18}
    cleared = client.delete(path)
    assert cleared.status_code == 204

    assert audit_events(booking_database) == [
        (1, "m1.opening_hours.set", "room", 11),
        (1, "m1.opening_hours.cleared", "room", 11),
    ]
    with connect_database(booking_database, read_only=True) as db:
        assert db.execute(
            "SELECT 1 FROM m1_room_opening_hours WHERE room_id = 11 AND weekday = 2"
        ).fetchone() is None


def test_d_r05_m1_opening_hours_rejections_write_no_event(
    client, booking_database, m1_permission_user,
):
    with connect_database(booking_database) as db:
        db.execute("INSERT INTO room (id, name, capacity) VALUES (11, '审计测试教室', 20)")
        db.execute(
            "INSERT INTO m1_room_opening_hours VALUES (11, 2, 8, 17)"
        )

    client.app.dependency_overrides[current_user_id] = lambda: 1
    permissions = m1_permission_user
    path = "/m1/operations/rooms/11/opening-hours/2"

    denied = client.put(path, json={"open_hour": 9, "close_hour": 18})
    permissions.add("m1:manage_opening_hours")
    invalid = client.put(path, json={"open_hour": 18, "close_hour": 9})
    missing_room = client.delete("/m1/operations/rooms/99/opening-hours/2")

    assert denied.status_code == 403
    assert invalid.status_code == 422
    assert missing_room.status_code == 404
    assert audit_events(booking_database) == []
    with connect_database(booking_database, read_only=True) as db:
        assert tuple(db.execute(
            "SELECT open_hour, close_hour FROM m1_room_opening_hours "
            "WHERE room_id = 11 AND weekday = 2"
        ).fetchone()) == (8, 17)


@pytest.mark.parametrize(
    ("method", "action_code"),
    [
        ("put", "m1.opening_hours.set"),
        ("delete", "m1.opening_hours.cleared"),
    ],
)
def test_d_r05_m1_opening_hours_audit_failure_rolls_back_business_change(
    client, booking_database, m1_permission_user, method, action_code,
):
    with connect_database(booking_database) as db:
        db.execute("INSERT INTO room (id, name, capacity) VALUES (11, '审计测试教室', 20)")
        db.execute("INSERT INTO m1_room_opening_hours VALUES (11, 2, 8, 17)")
        db.execute(
            f"""CREATE TRIGGER reject_m1_audit BEFORE INSERT ON operation_audit_event
                WHEN NEW.action_code = '{action_code}'
                BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END"""
        )

    client.app.dependency_overrides[current_user_id] = lambda: 1
    m1_permission_user.add("m1:manage_opening_hours")
    path = "/m1/operations/rooms/11/opening-hours/2"
    with pytest.raises(sqlite3.IntegrityError, match="audit unavailable"):
        if method == "put":
            client.put(path, json={"open_hour": 9, "close_hour": 18})
        else:
            client.delete(path)

    with connect_database(booking_database, read_only=True) as db:
        assert tuple(db.execute(
            "SELECT open_hour, close_hour FROM m1_room_opening_hours "
            "WHERE room_id = 11 AND weekday = 2"
        ).fetchone()) == (8, 17)
        assert db.execute("SELECT COUNT(*) FROM operation_audit_event").fetchone()[0] == 0
