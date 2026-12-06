"""LOCAL-052：审计事件写入和分页读取使用真实 SQLite。"""

import sqlite3

import pytest

from app.common.db import connect_database
from app.d.audit import ACTION_CODES, list_events, record_event


def test_d_r05_record_event_uses_caller_transaction_and_utc_timestamp(seeded_settings):
    database = seeded_settings.database_path
    with connect_database(database) as connection:
        connection.execute("BEGIN IMMEDIATE")
        record_event(
            connection,
            999999,
            "auth.role.permissions_replaced",
            "role",
            999999,
        )
        connection.rollback()

    with connect_database(database, read_only=True) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM operation_audit_event"
        ).fetchone()[0] == 0

    with connect_database(database) as connection:
        event_id = record_event(
            connection,
            999999,
            "auth.role.permissions_replaced",
            "role",
            999999,
        )
    with connect_database(database, read_only=True) as connection:
        row = connection.execute(
            """SELECT id, occurred_at, actor_user_id, action_code, object_type, object_id
               FROM operation_audit_event WHERE id = ?""",
            (event_id,),
        ).fetchone()
    assert tuple(row)[0] == event_id
    assert tuple(row)[2:] == (
        999999,
        "auth.role.permissions_replaced",
        "role",
        999999,
    )
    assert row["occurred_at"].endswith("Z")


def test_d_r05_action_catalog_and_cursor_pagination_are_bounded(seeded_settings):
    with connect_database(seeded_settings.database_path) as connection:
        inserted = [
            record_event(connection, 999999, code, "sample", index)
            for index, code in enumerate(sorted(ACTION_CODES), start=1)
        ]
        first_page = list_events(connection, limit=3)
        second_page = list_events(connection, limit=3, before_id=first_page[-1]["id"])
        assert [item["id"] for item in first_page] == sorted(inserted, reverse=True)[:3]
        assert [item["id"] for item in second_page] == sorted(inserted, reverse=True)[3:6]
        assert all(
            set(item)
            == {"id", "occurred_at", "actor_user_id", "action_code", "object_type", "object_id"}
            for item in first_page + second_page
        )

        with pytest.raises(ValueError):
            list_events(connection, limit=0)
        with pytest.raises(ValueError):
            list_events(connection, limit=101)
        with pytest.raises(ValueError):
            list_events(connection, limit=10, before_id=0)
        with pytest.raises(ValueError):
            record_event(connection, 1, "unknown.action", "sample", 1)
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """INSERT INTO operation_audit_event (
                       occurred_at, actor_user_id, action_code, object_type, object_id
                   ) VALUES ('2026-12-06T00:00:00Z', 1, 'unknown.action', 'sample', 1)"""
            )
