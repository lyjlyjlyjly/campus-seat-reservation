from datetime import datetime, timedelta, timezone

from app.common.db import connect_database
from app.m1 import reservations
from app.m1.router import current_user_id


class RebookSpaces:
    def seat_ids(self, db, room_id):
        return (17,) if room_id == 4 else ()

    def available(self, db, seat_id, start, end):
        return seat_id == 17


def insert_reservation(db, user_id, start, status):
    return db.execute(
        """INSERT INTO reservation (user_id, seat_id, start_at, end_at, status)
           VALUES (?, 17, ?, ?, ?)""",
        (
            user_id,
            reservations.utc_text(start),
            reservations.utc_text(start + timedelta(hours=1)),
            status,
        ),
    ).lastrowid


def test_m1_r08_rebook_creates_same_seat_and_keeps_history(client, booking_database):
    client.app.dependency_overrides[current_user_id] = lambda: 1
    client.app.state.m1_spaces = RebookSpaces()
    with connect_database(booking_database) as db:
        original_id = insert_reservation(
            db, 1, datetime(2020, 1, 1, 1, tzinfo=timezone.utc), "CHECKED_IN",
        )
        db.execute(
            "INSERT INTO reservation_status_history (reservation_id, status) VALUES (?, 'CHECKED_IN')",
            (original_id,),
        )

    start = datetime(2035, 1, 2, 2, tzinfo=timezone.utc)
    response = client.post(
        f"/m1/reservations/{original_id}/rebook",
        json={"start_at": start.isoformat(), "end_at": (start + timedelta(hours=2)).isoformat()},
    )

    assert response.status_code == 201
    created = response.json()
    assert created["id"] != original_id
    assert created["seat_id"] == 17
    assert created["status"] == "BOOKED"
    assert created["start_at"] == reservations.utc_text(start)
    with connect_database(booking_database, read_only=True) as db:
        source = dict(db.execute(
            "SELECT * FROM reservation WHERE id = ?", (original_id,),
        ).fetchone())
        events = [row["status"] for row in db.execute(
            "SELECT status FROM reservation_status_history WHERE reservation_id = ? ORDER BY id",
            (created["id"],),
        )]
    assert source["status"] == "CHECKED_IN"
    assert events == ["BOOKED"]


def test_m1_r08_rebook_hides_other_users_and_rejects_active_future_source(
    client, booking_database,
):
    client.app.dependency_overrides[current_user_id] = lambda: 1
    client.app.state.m1_spaces = RebookSpaces()
    start = datetime(2035, 1, 2, 2, tzinfo=timezone.utc)
    with connect_database(booking_database) as db:
        db.execute(
            "INSERT INTO app_user (id, username, password_hash, display_name) VALUES (2, 'other', 'test-only', '另一位用户')"
        )
        other_id = insert_reservation(
            db, 2, datetime(2020, 1, 1, 1, tzinfo=timezone.utc), "CHECKED_IN",
        )
        future_id = insert_reservation(db, 1, start, "BOOKED")

    payload = {"start_at": start.isoformat(), "end_at": (start + timedelta(hours=1)).isoformat()}
    other_response = client.post(f"/m1/reservations/{other_id}/rebook", json=payload)
    active_response = client.post(f"/m1/reservations/{future_id}/rebook", json=payload)
    extra_seat_response = client.post(
        f"/m1/reservations/{other_id}/rebook",
        json={**payload, "seat_id": 99},
    )

    assert other_response.status_code == 404
    assert active_response.status_code == 409
    assert extra_seat_response.status_code == 422
    with connect_database(booking_database, read_only=True) as db:
        assert db.execute("SELECT COUNT(*) FROM reservation").fetchone()[0] == 2


def test_m1_r08_rebook_rechecks_time_conflicts_without_partial_insert(client, booking_database):
    client.app.dependency_overrides[current_user_id] = lambda: 1
    client.app.state.m1_spaces = RebookSpaces()
    start = datetime(2035, 1, 2, 2, tzinfo=timezone.utc)
    with connect_database(booking_database) as db:
        original_id = insert_reservation(
            db, 1, datetime(2020, 1, 1, 1, tzinfo=timezone.utc), "CANCELLED",
        )
        db.execute(
            "INSERT INTO app_user (id, username, password_hash, display_name) VALUES (2, 'other', 'test-only', '另一位用户')"
        )
        insert_reservation(db, 2, start, "BOOKED")

    response = client.post(
        f"/m1/reservations/{original_id}/rebook",
        json={"start_at": start.isoformat(), "end_at": (start + timedelta(hours=1)).isoformat()},
    )

    assert response.status_code == 409
    with connect_database(booking_database, read_only=True) as db:
        assert db.execute("SELECT COUNT(*) FROM reservation").fetchone()[0] == 2
