from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from app.common.config import Settings
from app.common.db import connect_database
from app.main import create_app
from app.m3 import escalation_cli
from app.m3.escalation import scan_overdue_orders, timeout_thresholds
from app.m3.identity import authenticated_reporter


NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
NOW_TEXT = "2026-12-06T12:00:00Z"


def test_m3_r04_thresholds_default_to_confirmed_values_and_accept_overrides():
    assert timeout_thresholds({}) == (24, 72)
    assert timeout_thresholds({
        "M3_ASSIGNMENT_TIMEOUT_HOURS": "6",
        "M3_REPAIR_TIMEOUT_HOURS": "36",
    }) == (6, 36)
    for key, raw in [
        ("M3_ASSIGNMENT_TIMEOUT_HOURS", ""),
        ("M3_ASSIGNMENT_TIMEOUT_HOURS", "0"),
        ("M3_ASSIGNMENT_TIMEOUT_HOURS", "-1"),
        ("M3_REPAIR_TIMEOUT_HOURS", "１２"),
        ("M3_REPAIR_TIMEOUT_HOURS", "1.5"),
    ]:
        with pytest.raises(ValueError):
            timeout_thresholds({key: raw})


def test_m3_r04_records_current_or_late_ended_stages_and_is_idempotent(
    database, insert_order,
):
    with connect_database(database) as connection:
        assignment_before = insert_order(connection, created_at="2026-12-05T11:59:59Z")
        assignment_at = insert_order(connection, created_at="2026-12-05T12:00:00Z")
        assignment_after = insert_order(connection, created_at="2026-12-05T12:00:01Z")
        assigned = insert_order(
            connection, status="ASSIGNED", assigned_to=2, assigned_by=1,
            assigned_at="2026-12-01T00:00:00Z", created_at="2026-12-01T00:00:00Z",
        )
        assignment_ended_late = insert_order(
            connection, status="ASSIGNED", assigned_to=2, assigned_by=1,
            assigned_at="2026-12-05T12:00:01Z", created_at="2026-12-04T12:00:00Z",
        )
        assignment_ended_at_deadline = insert_order(
            connection, status="ASSIGNED", assigned_to=2, assigned_by=1,
            assigned_at="2026-12-05T12:00:00Z", created_at="2026-12-04T12:00:00Z",
        )
        assignment_ended_on_time = insert_order(
            connection, status="ASSIGNED", assigned_to=2, assigned_by=1,
            assigned_at="2026-12-04T23:59:59Z", created_at="2026-12-04T00:00:00Z",
        )
        repair_before = insert_order(
            connection, status="IN_REPAIR", assigned_to=2, assigned_by=1,
            created_at="2026-12-01T00:00:00Z", assigned_at="2026-12-01T00:00:00Z",
            started_at="2026-12-03T11:59:59Z",
        )
        repair_at = insert_order(
            connection, status="IN_REPAIR", assigned_to=2, assigned_by=1,
            created_at="2026-12-01T00:00:00Z", assigned_at="2026-12-01T00:00:00Z",
            started_at="2026-12-03T12:00:00Z",
        )
        repair_after = insert_order(
            connection, status="IN_REPAIR", assigned_to=2, assigned_by=1,
            created_at="2026-12-01T00:00:00Z", assigned_at="2026-12-01T00:00:00Z",
            started_at="2026-12-03T12:00:01Z",
        )
        pending_acceptance = insert_order(
            connection, status="PENDING_ACCEPTANCE", assigned_to=2, assigned_by=1,
            created_at="2026-12-01T00:00:00Z", assigned_at="2026-12-01T00:00:00Z",
            started_at="2026-12-01T00:00:00Z",
            completed_at="2026-12-02T00:00:00Z",
        )
        repair_ended_late = insert_order(
            connection, status="PENDING_ACCEPTANCE", assigned_to=2, assigned_by=1,
            created_at="2026-12-01T00:00:00Z", assigned_at="2026-12-01T00:00:00Z",
            started_at="2026-12-03T11:59:59Z",
            completed_at=NOW_TEXT,
        )
        repair_ended_at_deadline = insert_order(
            connection, status="PENDING_ACCEPTANCE", assigned_to=2, assigned_by=1,
            created_at="2026-12-01T00:00:00Z", assigned_at="2026-12-01T00:00:00Z",
            started_at="2026-12-03T12:00:00Z", completed_at=NOW_TEXT,
        )
        repair_ended_on_time = insert_order(
            connection, status="PENDING_ACCEPTANCE", assigned_to=2, assigned_by=1,
            created_at="2026-12-01T00:00:00Z", assigned_at="2026-12-01T00:00:00Z",
            started_at="2026-12-03T00:00:00Z", completed_at="2026-12-05T23:59:59Z",
        )
        before = [tuple(row) for row in connection.execute(
            "SELECT * FROM repair_order ORDER BY id"
        )]

    result = scan_overdue_orders(database, now=NOW)
    assert result == {"ASSIGNMENT_TIMEOUT": 4, "REPAIR_TIMEOUT": 4}
    with connect_database(database, read_only=True) as connection:
        rows = [dict(row) for row in connection.execute(
            "SELECT * FROM repair_order_escalation ORDER BY repair_order_id, stage"
        )]
        after = [tuple(row) for row in connection.execute(
            "SELECT * FROM repair_order ORDER BY id"
        )]
    assert [(row["repair_order_id"], row["stage"]) for row in rows] == [
        (assignment_before, "ASSIGNMENT_TIMEOUT"),
        (assignment_at, "ASSIGNMENT_TIMEOUT"),
        (assignment_ended_late, "ASSIGNMENT_TIMEOUT"),
        (assignment_ended_at_deadline, "ASSIGNMENT_TIMEOUT"),
        (repair_before, "REPAIR_TIMEOUT"),
        (repair_at, "REPAIR_TIMEOUT"),
        (repair_ended_late, "REPAIR_TIMEOUT"),
        (repair_ended_at_deadline, "REPAIR_TIMEOUT"),
    ]
    by_id = {row["repair_order_id"]: row for row in rows}
    assert (by_id[assignment_at]["threshold_hours"], by_id[assignment_at]["stage_started_at"],
            by_id[assignment_at]["deadline_at"], by_id[assignment_at]["escalated_at"]) == (
        24, "2026-12-05T12:00:00Z", "2026-12-06T12:00:00Z", NOW_TEXT,
    )
    assert (by_id[repair_at]["threshold_hours"], by_id[repair_at]["stage_started_at"],
            by_id[repair_at]["deadline_at"], by_id[repair_at]["escalated_at"]) == (
        72, "2026-12-03T12:00:00Z", "2026-12-06T12:00:00Z", NOW_TEXT,
    )
    assert after == before  # scanner never changes status, assignee or work-order timestamps
    assert all(order_id not in by_id for order_id in (
        assignment_after, assigned, assignment_ended_on_time, repair_after,
        pending_acceptance, repair_ended_on_time,
    ))
    assert scan_overdue_orders(database, now=NOW) == {"ASSIGNMENT_TIMEOUT": 0, "REPAIR_TIMEOUT": 0}
    with connect_database(database, read_only=True) as connection:
        assert connection.execute("SELECT COUNT(*) FROM repair_order_escalation").fetchone()[0] == 8


def test_m3_r04_custom_threshold_is_saved_as_the_actual_deadline(database, insert_order):
    with connect_database(database) as connection:
        assignment_id = insert_order(connection, created_at="2026-12-06T06:00:00Z")
        repair_id = insert_order(
            connection, status="IN_REPAIR", assigned_to=2, assigned_by=1,
            created_at="2026-12-06T06:00:00Z", assigned_at="2026-12-06T06:00:00Z",
            started_at="2026-12-06T04:00:00Z",
        )
    assert scan_overdue_orders(
        database, assignment_timeout_hours=6, repair_timeout_hours=8, now=NOW,
    ) == {"ASSIGNMENT_TIMEOUT": 1, "REPAIR_TIMEOUT": 1}
    with connect_database(database, read_only=True) as connection:
        records = {
            row["repair_order_id"]: dict(row) for row in connection.execute(
                "SELECT * FROM repair_order_escalation"
            )
        }
    assert (records[assignment_id]["threshold_hours"], records[assignment_id]["deadline_at"]) == (
        6, "2026-12-06T12:00:00Z",
    )
    assert (records[repair_id]["threshold_hours"], records[repair_id]["deadline_at"]) == (
        8, "2026-12-06T12:00:00Z",
    )


def test_m3_r04_concurrent_scans_record_one_event(database, insert_order):
    with connect_database(database) as connection:
        insert_order(connection, created_at="2026-12-01T00:00:00Z")
    barrier = Barrier(2)

    def run_scan():
        barrier.wait(timeout=5)
        return scan_overdue_orders(database, now=NOW)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run_scan(), range(2)))
    assert sum(result["ASSIGNMENT_TIMEOUT"] for result in results) == 1
    assert sum(result["REPAIR_TIMEOUT"] for result in results) == 0
    with connect_database(database, read_only=True) as connection:
        assert connection.execute("SELECT COUNT(*) FROM repair_order_escalation").fetchone()[0] == 1


@pytest.fixture
def escalation_app(database, insert_order):
    with connect_database(database) as connection:
        connection.execute(
            "INSERT INTO app_user(id, username, password_hash, display_name) VALUES (3, 'm3_admin', 'not-a-login-fixture', '管理测试账号')"
        )
        connection.execute(
            "INSERT INTO user_role(user_id, role_id) SELECT 3, id FROM role WHERE code='admin'"
        )
        insert_order(connection, created_at="2026-12-01T00:00:00Z")
        insert_order(connection, created_at="2026-12-02T00:00:00Z")
    scan_overdue_orders(database, now=NOW)
    identity = {"id": 3}
    app = create_app(Settings(database_path=database, version="m3-escalation-test"))
    app.dependency_overrides[authenticated_reporter] = lambda: identity["id"]
    return app, database, identity


def test_m3_r04_management_query_is_permission_checked_and_keyset_paginated(escalation_app):
    app, database, identity = escalation_app
    with TestClient(app) as client:
        first = client.get("/m3/work-orders/escalations?limit=1")
        assert first.status_code == 200
        page_one = first.json()
        assert len(page_one["items"]) == 1
        assert page_one["next_before_id"] is not None
        assert set(page_one["items"][0]) == {
            "id", "repair_order_id", "stage", "threshold_hours", "stage_started_at",
            "deadline_at", "escalated_at", "status",
        }

        second = client.get(
            "/m3/work-orders/escalations",
            params={"limit": 1, "before_id": page_one["next_before_id"]},
        )
        assert second.status_code == 200
        assert second.json()["items"][0]["id"] < page_one["items"][0]["id"]
        assert second.json()["next_before_id"] is None

        filtered = client.get(
            "/m3/work-orders/escalations", params={"stage": "ASSIGNMENT_TIMEOUT"},
        )
        assert filtered.status_code == 200
        assert all(item["stage"] == "ASSIGNMENT_TIMEOUT" for item in filtered.json()["items"])
        for query in ("limit=201", "before_id=0", "stage=unknown", "limit=1&limit=2", "extra=1"):
            assert client.get(f"/m3/work-orders/escalations?{query}").status_code == 422
        assert client.get("/m3/escalations").status_code == 200
        assert client.get("/m3/escalations").text.find("超时升级记录") >= 0
        assert client.get("/assets/m3/escalations.js").status_code == 200

        identity["id"] = 1  # 有效登录身份，但没有 repair:assign。
        denied = client.get("/m3/work-orders/escalations")
        assert denied.status_code == 403 and denied.json()["error"] == "forbidden"
        identity["id"] = 3
        with connect_database(database) as connection:
            connection.execute("UPDATE app_user SET status='DISABLED' WHERE id=3")
        disabled = client.get("/m3/work-orders/escalations")
        assert disabled.status_code == 401 and disabled.json()["error"] == "unauthenticated"


def test_m3_r04_cli_uses_defaults_is_repeatable_and_rejects_invalid_config(
    database, insert_order, monkeypatch, capsys,
):
    with connect_database(database) as connection:
        insert_order(connection, created_at="2026-12-01T00:00:00Z")
    from app.common.config import Settings

    monkeypatch.setattr(escalation_cli, "get_settings", lambda: Settings(database_path=database))
    monkeypatch.delenv("M3_ASSIGNMENT_TIMEOUT_HOURS", raising=False)
    monkeypatch.delenv("M3_REPAIR_TIMEOUT_HOURS", raising=False)
    assert escalation_cli.main([]) == 0
    assert "已记录超时升级 1 条" in capsys.readouterr().out
    assert escalation_cli.main([]) == 0
    assert "已记录超时升级 0 条" in capsys.readouterr().out

    monkeypatch.setenv("M3_ASSIGNMENT_TIMEOUT_HOURS", "0")
    with pytest.raises(SystemExit) as error:
        escalation_cli.main([])
    assert error.value.code == 2
    assert "M3_ASSIGNMENT_TIMEOUT_HOURS" in capsys.readouterr().err


def test_m3_r04_scanner_fails_clearly_without_v11(database, migrations_dir, tmp_path, insert_order):
    from app.bootstrap import initialize_database
    from app.m3.errors import ReportError

    v10_dir = tmp_path / "migrations-v10"
    v10_dir.mkdir()
    for migration in migrations_dir.glob("V*.sql"):
        version = int(migration.name.split("__", 1)[0][1:])
        if version <= 10:
            (v10_dir / migration.name).write_bytes(migration.read_bytes())
    old_database = tmp_path / "v10.sqlite3"
    assert initialize_database(old_database, migrations_dir=v10_dir) == 10
    with connect_database(old_database) as connection:
        connection.execute(
            "INSERT INTO app_user(id, username, password_hash, display_name) VALUES (1, 'legacy', 'hash', '旧账号')"
        )
        connection.execute("INSERT INTO room(id, name, capacity) VALUES (10, '旧房间', 30)")
        insert_order(connection, created_at="2026-12-01T00:00:00Z")
    with pytest.raises(ValueError, match="V11"):
        scan_overdue_orders(old_database, now=NOW)
