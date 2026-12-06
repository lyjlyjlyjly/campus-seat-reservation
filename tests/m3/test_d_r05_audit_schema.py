"""LOCAL-051：验证 D-R05 V12 审计 schema 与升级行为。"""

import shutil
import sqlite3

import pytest

from app.bootstrap import initialize_database
from app.common.db import connect_database


def test_m3_d_r05_v12_upgrade_preserves_v11_data_without_synthetic_events(
    tmp_path, v1_database, migrations_dir, insert_order
):
    v11_migrations = tmp_path / "v11_migrations"
    v11_migrations.mkdir()
    for migration in migrations_dir.glob("V*.sql"):
        version = int(migration.name.split("__", 1)[0][1:])
        if version <= 11:
            shutil.copyfile(migration, v11_migrations / migration.name)

    v12_migrations = tmp_path / "v12_migrations"
    v12_migrations.mkdir()
    for migration in migrations_dir.glob("V*.sql"):
        version = int(migration.name.split("__", 1)[0][1:])
        if version <= 12:
            shutil.copyfile(migration, v12_migrations / migration.name)

    assert initialize_database(v1_database, migrations_dir=v11_migrations) == 11
    with connect_database(v1_database) as connection:
        order_id = insert_order(connection)
        connection.execute(
            """INSERT INTO repair_order_escalation (
                   repair_order_id, stage, threshold_hours, stage_started_at,
                   deadline_at, escalated_at
               ) VALUES (?, 'ASSIGNMENT_TIMEOUT', 24, '2026-12-01T00:00:00Z',
                         '2026-12-02T00:00:00Z', '2026-12-02T00:01:00Z')""",
            (order_id,),
        )
        orders_before = [
            tuple(row) for row in connection.execute("SELECT * FROM repair_order ORDER BY id")
        ]
        escalations_before = [
            tuple(row)
            for row in connection.execute(
                "SELECT * FROM repair_order_escalation ORDER BY id"
            )
        ]

    assert initialize_database(v1_database, migrations_dir=v12_migrations) == 12
    with connect_database(v1_database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 12
        assert [
            tuple(row) for row in connection.execute("SELECT * FROM repair_order ORDER BY id")
        ] == orders_before
        assert [
            tuple(row)
            for row in connection.execute(
                "SELECT * FROM repair_order_escalation ORDER BY id"
            )
        ] == escalations_before
        assert connection.execute(
            "SELECT COUNT(*) FROM operation_audit_event"
        ).fetchone()[0] == 0
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute(
            """SELECT 1 FROM sqlite_master WHERE type='index'
               AND name='operation_audit_event_object'"""
        ).fetchone() is not None

    assert initialize_database(v1_database, migrations_dir=v12_migrations) == 12
    with connect_database(v1_database, read_only=True) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM operation_audit_event"
        ).fetchone()[0] == 0


def test_m3_d_r05_v12_records_only_catalogued_immutable_events(database):
    action_codes = (
        "auth.role.permissions_replaced",
        "auth.user.department_assigned",
        "m2.application.approved",
        "m2.application.rejected",
        "m1.opening_hours.set",
        "m1.opening_hours.cleared",
        "m3.work_order.assigned",
        "m3.work_order.reassigned",
    )
    with connect_database(database) as connection:
        assert connection.execute(
            "PRAGMA foreign_key_list(operation_audit_event)"
        ).fetchall() == []
        for object_id, action_code in enumerate(action_codes, start=1):
            connection.execute(
                """INSERT INTO operation_audit_event (
                       occurred_at, actor_user_id, action_code, object_type, object_id
                   ) VALUES (?, ?, ?, ?, ?)""",
                (
                    "2026-12-06T12:00:00Z",
                    999999,
                    action_code,
                    "test_object",
                    object_id,
                ),
            )

        event_id = connection.execute(
            "SELECT id FROM operation_audit_event ORDER BY id LIMIT 1"
        ).fetchone()[0]
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """INSERT INTO operation_audit_event (
                       occurred_at, actor_user_id, action_code, object_type, object_id
                   ) VALUES ('2026-12-06T12:00:00Z', 1, 'unknown.action', 'room', 1)"""
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """INSERT INTO operation_audit_event (
                       occurred_at, actor_user_id, action_code, object_type, object_id
                   ) VALUES ('2026-12-06T12:00:00Z', 0,
                             'm3.work_order.assigned', 'work_order', 1)"""
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """INSERT INTO operation_audit_event (
                       occurred_at, actor_user_id, action_code, object_type, object_id
                   ) VALUES ('2026-12-06T12:00:00Z', 1,
                             'm3.work_order.assigned', 'work_order', 0)"""
            )
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            connection.execute(
                "UPDATE operation_audit_event SET object_id = 900 WHERE id = ?",
                (event_id,),
            )
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            connection.execute(
                "DELETE FROM operation_audit_event WHERE id = ?", (event_id,)
            )
        assert connection.execute(
            "SELECT COUNT(*) FROM operation_audit_event"
        ).fetchone()[0] == len(action_codes)
