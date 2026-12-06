"""LOCAL-055：验证维修占用座位级 V13 schema 与升级行为。"""

import shutil
import sqlite3

import pytest

from app.bootstrap import initialize_database
from app.common.db import connect_database


def test_m3_r06_v13_upgrade_preserves_v12_blocks_and_audit_events(
    tmp_path, v1_database, migrations_dir,
):
    v12_migrations = tmp_path / "v12_migrations"
    v12_migrations.mkdir()
    for migration in migrations_dir.glob("V*.sql"):
        version = int(migration.name.split("__", 1)[0][1:])
        if version <= 12:
            shutil.copyfile(migration, v12_migrations / migration.name)

    assert initialize_database(v1_database, migrations_dir=v12_migrations) == 12
    with connect_database(v1_database) as connection:
        connection.executemany(
            "INSERT INTO seat (id, room_id, label, location) VALUES (?, ?, ?, ?)",
            [(100, 10, "A-01", "东侧"), (200, 20, "B-01", "西侧")],
        )
        connection.execute(
            """INSERT INTO m1_room_block (
                   id, room_id, start_at, end_at, source_module, source_type, source_id
               ) VALUES (60, 10, '2026-12-10T01:00:00Z', '2026-12-10T02:00:00Z',
                         'M2', 'ROOM_APPLICATION', 600)"""
        )
        connection.execute(
            """INSERT INTO operation_audit_event (
                   occurred_at, actor_user_id, action_code, object_type, object_id
               ) VALUES ('2026-12-06T00:00:00Z', 1, 'm2.application.approved', 'room_application', 600)"""
        )
        saved_block = tuple(connection.execute(
            "SELECT * FROM m1_room_block WHERE id = 60"
        ).fetchone())
        saved_audit = tuple(connection.execute(
            "SELECT * FROM operation_audit_event"
        ).fetchone())

    v13_migrations = tmp_path / "v13_migrations"
    v13_migrations.mkdir()
    for migration in migrations_dir.glob("V*.sql"):
        version = int(migration.name.split("__", 1)[0][1:])
        if version <= 13:
            shutil.copyfile(migration, v13_migrations / migration.name)

    assert initialize_database(v1_database, migrations_dir=v13_migrations) == 13
    with connect_database(v1_database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 13
        migrated_block = connection.execute(
            "SELECT * FROM m1_room_block WHERE id = 60"
        ).fetchone()
        assert tuple(migrated_block) == (*saved_block[:2], None, *saved_block[2:])
        assert tuple(connection.execute(
            "SELECT * FROM operation_audit_event"
        ).fetchone()) == saved_audit
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute(
            """SELECT 1 FROM sqlite_master WHERE type = 'index'
               AND name = 'm1_room_block_active_seat'"""
        ).fetchone() is not None

        connection.execute(
            """INSERT INTO m1_room_block (
                   room_id, seat_id, start_at, end_at, source_module, source_type, source_id
               ) VALUES (10, 100, '2026-12-11T01:00:00Z', '2026-12-11T02:00:00Z',
                         'M3', 'REPAIR_ORDER', 700)"""
        )
        connection.execute(
            """INSERT INTO m1_room_block (
                   room_id, start_at, end_at, source_module, source_type, source_id
               ) VALUES (10, '2026-12-12T01:00:00Z', '2026-12-12T02:00:00Z',
                         'M3', 'REPAIR_ORDER', 701)"""
        )
        with pytest.raises(sqlite3.IntegrityError, match="belong to its room"):
            connection.execute(
                """INSERT INTO m1_room_block (
                       room_id, seat_id, start_at, end_at, source_module, source_type, source_id
                   ) VALUES (20, 100, '2026-12-13T01:00:00Z', '2026-12-13T02:00:00Z',
                             'M3', 'REPAIR_ORDER', 702)"""
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """INSERT INTO m1_room_block (
                       room_id, seat_id, start_at, end_at, source_module, source_type, source_id
                   ) VALUES (10, 100, '2026-12-13T01:00:00Z', '2026-12-13T02:00:00Z',
                             'M2', 'ROOM_APPLICATION', 703)"""
            )
        with pytest.raises(sqlite3.IntegrityError, match="belong to its room"):
            connection.execute(
                "UPDATE m1_room_block SET room_id = 20 WHERE source_id = 700"
            )

        block_count = connection.execute(
            "SELECT COUNT(*) FROM m1_room_block"
        ).fetchone()[0]

    assert initialize_database(v1_database, migrations_dir=v13_migrations) == 13
    with connect_database(v1_database, read_only=True) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM m1_room_block"
        ).fetchone()[0] == block_count
        assert connection.execute(
            "SELECT COUNT(*) FROM operation_audit_event"
        ).fetchone()[0] == 1


def test_m3_r06_v13_empty_database_creates_seat_hold_constraints(tmp_path, migrations_dir):
    database = tmp_path / "empty.sqlite3"
    v13_migrations = tmp_path / "v13_migrations"
    v13_migrations.mkdir()
    for migration in migrations_dir.glob("V*.sql"):
        version = int(migration.name.split("__", 1)[0][1:])
        if version <= 13:
            shutil.copyfile(migration, v13_migrations / migration.name)

    assert initialize_database(database, migrations_dir=v13_migrations) == 13
    with connect_database(database, read_only=True) as connection:
        columns = {
            row[1]: row for row in connection.execute("PRAGMA table_info(m1_room_block)")
        }
        assert "seat_id" in columns
        assert columns["seat_id"][3] == 0  # nullable: room-level holds remain supported
        assert connection.execute(
            "SELECT COUNT(*) FROM m1_room_block"
        ).fetchone()[0] == 0
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []

    assert initialize_database(database, migrations_dir=v13_migrations) == 13
