import re
import sqlite3
from shutil import copyfile

import pytest

from app.bootstrap import find_migrations, initialize_database
from app.common.db import connect_database


RESERVATION_TABLE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?reservation\s*\(",
    re.IGNORECASE,
)


def test_m1_r03_migration_upgrades_pre_m1_schema_and_preserves_records(
    settings, booking_migrations
):
    database = settings.database_path
    migrations = find_migrations(booking_migrations)
    reservation_version = next(
        version
        for version, path in migrations
        if RESERVATION_TABLE.search(path.read_text(encoding="utf-8-sig"))
    )
    assert reservation_version > 1

    # Recreate the schema immediately before M1's migration so this exercises
    # the upgrade even when the formal M1 migration is already in main.
    legacy_migrations = settings.database_path.parent / "legacy_migrations"
    legacy_migrations.mkdir()
    for version, path in migrations:
        if version < reservation_version:
            copyfile(path, legacy_migrations / path.name)
    base_version = initialize_database(database, migrations_dir=legacy_migrations)
    assert base_version == reservation_version - 1
    with connect_database(database) as db:
        db.execute(
            "INSERT INTO app_user (id, username, password_hash, display_name) "
            "VALUES (81, 'existing', 'test-only', '已有用户')"
        )
        db.execute("INSERT INTO room (id, name, capacity) VALUES (21, '已有房间', 12)")

    final_version = len(migrations)
    assert initialize_database(database, migrations_dir=booking_migrations) == final_version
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

    assert initialize_database(database, migrations_dir=booking_migrations) == final_version
    with connect_database(database, read_only=True) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == final_version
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
