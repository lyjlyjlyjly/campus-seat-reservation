import sqlite3

import pytest

from app.bootstrap import initialize_database
from app.common.db import connect_database


def test_m1_r03_candidate_migration_upgrades_v1_and_preserves_records(settings, booking_migrations):
    database = settings.database_path
    base_version = initialize_database(database)
    assert base_version >= 1
    with connect_database(database) as db:
        db.execute(
            "INSERT INTO app_user (id, username, password_hash, display_name) "
            "VALUES (81, 'existing', 'test-only', '已有用户')"
        )
        db.execute("INSERT INTO room (id, name, capacity) VALUES (21, '已有房间', 12)")

    assert initialize_database(database, migrations_dir=booking_migrations) == base_version + 1
    start, end = "2035-01-01T01:00:00Z", "2035-01-01T02:00:00Z"
    with connect_database(database) as db:
        cursor = db.execute(
            "INSERT INTO reservation (user_id, seat_id, start_at, end_at) VALUES (?, ?, ?, ?)",
            (81, 13, start, end),
        )
        db.execute(
            "INSERT INTO reservation_status_history (reservation_id, status) VALUES (?, 'BOOKED')",
            (cursor.lastrowid,),
        )

    assert initialize_database(database, migrations_dir=booking_migrations) == base_version + 1
    with connect_database(database, read_only=True) as db:
        assert db.execute("SELECT username FROM app_user WHERE id=81").fetchone()[0] == "existing"
        assert db.execute("SELECT name FROM room WHERE id=21").fetchone()[0] == "已有房间"
        rows = db.execute(
            """SELECT r.user_id, r.seat_id, r.start_at, r.end_at, h.status
               FROM reservation AS r JOIN reservation_status_history AS h
               ON h.reservation_id = r.id"""
        ).fetchall()
        assert [tuple(row) for row in rows] == [(81, 13, start, end, "BOOKED")]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("user_id,seat_id", [(999, 10), (1, 0), (1, -1)])
def test_m1_r03_candidate_migration_rejects_invalid_references(booking_database, user_id, seat_id):
    with pytest.raises(sqlite3.IntegrityError):
        with connect_database(booking_database) as db:
            db.execute(
                """INSERT INTO reservation (user_id, seat_id, start_at, end_at)
                   VALUES (?, ?, '2035-01-01T01:00:00Z', '2035-01-01T02:00:00Z')""",
                (user_id, seat_id),
            )
    with connect_database(booking_database, read_only=True) as db:
        assert db.execute("SELECT COUNT(*) FROM reservation").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM reservation_status_history").fetchone()[0] == 0
