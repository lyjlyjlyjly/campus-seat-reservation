"""LOCAL-026：V5 正式安装 M1 预约、开放时段和维修占用 schema。"""

import shutil
import sqlite3

import pytest

from app.bootstrap import MIGRATIONS_DIR, find_migrations, initialize_database
from app.common.db import connect_database


V5_TABLES = {
    "reservation",
    "reservation_status_history",
    "m1_room_opening_hours",
    "m1_maintenance_hold",
}
V6_TABLES = {"m1_room_block"}
V7_TABLES = {"building", "department", "seat"}
LATEST_SCHEMA_VERSION = len(find_migrations(MIGRATIONS_DIR))


def _rows(database, table):
    with connect_database(database, read_only=True) as connection:
        query = (
            "SELECT id, name, capacity, is_active FROM room ORDER BY id"
            if table == "room"
            else """SELECT id, username, password_hash, display_name,
                          status, created_at FROM app_user ORDER BY id"""
            if table == "app_user"
            else """SELECT id, reporter_id, room_id, fault_type, description, status,
                          assigned_to, assigned_by, assigned_at, started_at,
                          completed_at, accepted_at, rating, created_at, updated_at
                   FROM repair_order ORDER BY id"""
            if table == "repair_order"
            else f"SELECT * FROM {table} ORDER BY rowid"
        )
        return [tuple(row) for row in connection.execute(query)]


def test_m1_r03_v5_empty_database_installs_all_formal_tables(tmp_path):
    database = tmp_path / "empty.sqlite3"

    assert initialize_database(database) == LATEST_SCHEMA_VERSION
    with connect_database(database, read_only=True) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == LATEST_SCHEMA_VERSION
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert (V5_TABLES | V6_TABLES | V7_TABLES) <= tables
        index_sql = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'index' "
            "AND name = 'm1_room_block_active'"
        ).fetchone()[0]
        assert "WHERE status = 'ACTIVE'" in index_sql
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_m1_r03_v5_upgrade_from_v4_preserves_existing_rows_and_replays(tmp_path):
    database = tmp_path / "upgrade.sqlite3"
    old_migrations = tmp_path / "v4_migrations"
    old_migrations.mkdir()
    for version in range(1, 5):
        source = next(MIGRATIONS_DIR.glob(f"V{version}__*.sql"))
        shutil.copyfile(source, old_migrations / source.name)

    assert initialize_database(database, migrations_dir=old_migrations) == 4
    with connect_database(database) as connection:
        connection.execute(
            "INSERT INTO app_user (id, username, password_hash, display_name) "
            "VALUES (1, 'local026-user', 'test-only', '迁移保留用户')"
        )
        connection.execute(
            "INSERT INTO room (id, name, capacity) VALUES (10, 'LOCAL-026 教室', 24)"
        )
        connection.execute(
            """INSERT INTO room_application (
                   id, applicant_id, room_id, start_at, end_at, purpose, attendee_count
               ) VALUES (20, 1, 10, '2026-12-08T01:00:00Z', '2026-12-08T02:00:00Z',
                         '保留既有申请', 8)"""
        )
        connection.execute(
            """INSERT INTO repair_order (
                   id, reporter_id, room_id, fault_type, description, created_at, updated_at
               ) VALUES (30, 1, 10, 'OTHER', '保留既有工单',
                         '2026-12-05T00:00:00Z', '2026-12-05T00:00:00Z')"""
        )

    before = {table: _rows(database, table) for table in (
        "app_user", "room", "room_application", "repair_order"
    )}
    assert initialize_database(database) == LATEST_SCHEMA_VERSION
    assert {table: _rows(database, table) for table in before} == before
    with connect_database(database, read_only=True) as connection:
        assert connection.execute("SELECT seat_id FROM repair_order WHERE id=30").fetchone()[0] is None
    assert all(_rows(database, table) == [] for table in V5_TABLES)

    with connect_database(database) as connection:
        connection.execute(
            "INSERT INTO reservation (user_id, seat_id, start_at, end_at) "
            "VALUES (1, 100, '2026-12-08T01:00:00Z', '2026-12-08T02:00:00Z')"
        )
        reservation_id = connection.execute("SELECT last_insert_rowid()").fetchone()[0]
        connection.execute(
            "INSERT INTO reservation_status_history (reservation_id, status) "
            "VALUES (?, 'BOOKED')", (reservation_id,)
        )
        connection.execute(
            "INSERT INTO m1_room_opening_hours (room_id, weekday, open_hour, close_hour) "
            "VALUES (10, 0, 8, 22)"
        )
        connection.execute(
            "INSERT INTO m1_maintenance_hold (order_id, room_id) VALUES (900, 10)"
        )

    saved_reservations = _rows(database, "reservation")
    saved_history = _rows(database, "reservation_status_history")
    saved_hours = _rows(database, "m1_room_opening_hours")
    saved_holds = _rows(database, "m1_maintenance_hold")
    for _ in range(2):
        assert initialize_database(database) == LATEST_SCHEMA_VERSION
        assert {table: _rows(database, table) for table in before} == before
        assert _rows(database, "reservation") == saved_reservations
        assert _rows(database, "reservation_status_history") == saved_history
        assert _rows(database, "m1_room_opening_hours") == saved_hours
        assert _rows(database, "m1_maintenance_hold") == saved_holds


def test_m1_r03_v5_foreign_keys_and_checks_reject_invalid_rows(tmp_path):
    database = tmp_path / "constraints.sqlite3"
    assert initialize_database(database) == LATEST_SCHEMA_VERSION
    with connect_database(database) as connection:
        connection.execute(
            "INSERT INTO app_user (id, username, password_hash, display_name) "
            "VALUES (1, 'local026-user', 'test-only', '迁移约束用户')"
        )
        connection.execute("INSERT INTO room (id, name, capacity) VALUES (10, '约束教室', 24)")
        connection.execute(
            "INSERT INTO reservation (user_id, seat_id, start_at, end_at) "
            "VALUES (1, 100, '2026-12-08T01:00:00Z', '2026-12-08T02:00:00Z')"
        )
        reservation_id = connection.execute("SELECT last_insert_rowid()").fetchone()[0]

    invalid_reservations = [
        (999, 101, "2026-12-08T01:00:00Z", "2026-12-08T02:00:00Z", "BOOKED"),
        (1, 0, "2026-12-08T01:00:00Z", "2026-12-08T02:00:00Z", "BOOKED"),
        (1, 101, "2026-12-08T02:00:00Z", "2026-12-08T02:00:00Z", "BOOKED"),
        (1, 101, "2026-12-08T01:00:00Z", "2026-12-08T02:00:00Z", "UNKNOWN"),
    ]
    for values in invalid_reservations:
        with pytest.raises(sqlite3.IntegrityError):
            with connect_database(database) as connection:
                connection.execute(
                    """INSERT INTO reservation (user_id, seat_id, start_at, end_at, status)
                       VALUES (?, ?, ?, ?, ?)""",
                    values,
                )

    invalid_history = [(999, "BOOKED"), (reservation_id, "UNKNOWN")]
    for values in invalid_history:
        with pytest.raises(sqlite3.IntegrityError):
            with connect_database(database) as connection:
                connection.execute(
                    "INSERT INTO reservation_status_history (reservation_id, status) "
                    "VALUES (?, ?)", values
                )

    invalid_hours = [(999, 0, 8, 22), (10, 7, 8, 22), (10, 0, 24, 24), (10, 0, 12, 11)]
    for values in invalid_hours:
        with pytest.raises(sqlite3.IntegrityError):
            with connect_database(database) as connection:
                connection.execute(
                    """INSERT INTO m1_room_opening_hours (
                           room_id, weekday, open_hour, close_hour
                       ) VALUES (?, ?, ?, ?)""",
                    values,
                )

    for values in ((0, 10), (900, 999)):
        with pytest.raises(sqlite3.IntegrityError):
            with connect_database(database) as connection:
                connection.execute(
                    "INSERT INTO m1_maintenance_hold (order_id, room_id) VALUES (?, ?)",
                    values,
                )

    with connect_database(database, read_only=True) as connection:
        reservation_fks = {
            row["from"] for row in connection.execute("PRAGMA foreign_key_list(reservation)")
        }
        hold_fks = {
            row["from"]
            for row in connection.execute("PRAGMA foreign_key_list(m1_maintenance_hold)")
        }
        assert reservation_fks == {"user_id"}
        assert hold_fks == {"room_id", "seat_id"}
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("SELECT COUNT(*) FROM reservation").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM reservation_status_history").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM m1_room_opening_hours").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM m1_maintenance_hold").fetchone()[0] == 0
