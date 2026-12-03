from datetime import datetime, timedelta, timezone

from app.common.db import connect_database
from app.m1 import attendance, reminders, reservations
from app.m1.router import current_user_id


def insert_reservation(db, user_id, start, status="BOOKED"):
    return db.execute(
        """INSERT INTO reservation (user_id, seat_id, start_at, end_at, status)
           VALUES (?, 17, ?, ?, ?)""",
        (user_id, reservations.utc_text(start),
         reservations.utc_text(start + timedelta(hours=1)), status),
    ).lastrowid


def test_m1_r05_reminder_boundaries_and_owner(booking_database):
    now = datetime(2035, 1, 2, 16, 2, tzinfo=timezone.utc)
    with connect_database(booking_database) as db:
        db.execute(
            """INSERT INTO app_user (id, username, password_hash, display_name)
               VALUES (2, 'other', 'test-only', '另一位用户')"""
        )
        upcoming = insert_reservation(db, 1, now + timedelta(minutes=15))
        due = insert_reservation(db, 1, now - timedelta(minutes=10))
        expired = insert_reservation(db, 1, now - timedelta(minutes=15))
        insert_reservation(db, 1, now + timedelta(minutes=16))
        insert_reservation(db, 1, now - timedelta(minutes=9))
        insert_reservation(db, 1, now - timedelta(minutes=10), "CHECKED_IN")
        insert_reservation(db, 1, now + timedelta(minutes=1), "CANCELLED")
        other = insert_reservation(db, 2, now + timedelta(minutes=1))
    with connect_database(booking_database) as db:
        assert attendance.expire_unattended(db, now) == 1
        mine = reminders.current_reminders(db, 1, now)
        theirs = reminders.current_reminders(db, 2, now)
        assert [(entry["reservation_id"], entry["kind"]) for entry in mine] == [
            (expired, "NO_SHOW"), (due, "CHECK_IN_DUE"), (upcoming, "UPCOMING"),
        ]
        assert [entry["reservation_id"] for entry in theirs] == [other]
        tomorrow = reminders.current_reminders(db, 1, now + timedelta(days=1))
        assert all(entry["reservation_id"] != expired for entry in tomorrow)


def test_m1_r10_history_reports_source_to_owner_only(client, booking_database):
    identity = 1
    client.app.dependency_overrides[current_user_id] = lambda: identity
    start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        minute=0, second=0, microsecond=0,
    )
    with connect_database(booking_database) as db:
        identifier = insert_reservation(db, 1, start)
        db.execute(
            "INSERT INTO reservation_status_history (reservation_id, status) VALUES (?, 'BOOKED')",
            (identifier,),
        )

    url = f"/m1/reservations/{identifier}"
    assert client.post(f"{url}/cancel").status_code == 200
    history = client.get(f"{url}/history")
    assert history.status_code == 200
    events = history.json()
    assert [event["status"] for event in events] == ["BOOKED", "CANCELLED"]
    assert all(event["source_module"] == "M1" and event["source_id"] == identifier for event in events)
    assert all(event["changed_at"].endswith("Z") for event in events)
    assert client.get("/m1/reservation-reminders").json() == []

    identity = 2
    assert client.get(f"{url}/history").status_code == 404
