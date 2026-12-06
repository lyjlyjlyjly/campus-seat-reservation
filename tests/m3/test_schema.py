from itertools import product
import shutil
import sqlite3

import pytest

from app.bootstrap import MIGRATIONS_DIR, MigrationError, find_migrations, initialize_database
from app.common.config import PROJECT_ROOT
from app.common.db import connect_database
from app.m3.repository import create_repair_order, get_repair_order


LATEST_SCHEMA_VERSION = len(find_migrations(MIGRATIONS_DIR))


def shared_rows(database):
    tables = ("app_user", "room", "room_application", "role", "permission",
              "user_role", "role_permission", "session")
    with connect_database(database, read_only=True) as connection:
        return {
            table: [
                tuple(row)
                for row in connection.execute(
                    "SELECT id, name, capacity, is_active FROM room ORDER BY id"
                    if table == "room"
                    else """SELECT id, username, password_hash, display_name,
                                  status, created_at FROM app_user ORDER BY id"""
                    if table == "app_user"
                    else f"SELECT * FROM {table} ORDER BY rowid"
                )
            ]
            for table in tables
        }


def order_rows(database):
    with connect_database(database, read_only=True) as connection:
        return [tuple(row) for row in connection.execute("SELECT * FROM repair_order ORDER BY id")]


def test_m3_r04_v11_escalation_migration_preserves_orders_and_deduplicates_events(
    tmp_path, migrations_dir, insert_order
):
    v10_migrations = tmp_path / "v10_migrations"
    v10_migrations.mkdir()
    for migration in migrations_dir.glob("V*.sql"):
        version = int(migration.name.split("__", 1)[0][1:])
        if version <= 10:
            shutil.copyfile(migration, v10_migrations / migration.name)

    database = tmp_path / "v10_upgrade.sqlite3"
    assert initialize_database(database, migrations_dir=v10_migrations) == 10
    with connect_database(database) as connection:
        connection.executemany(
            """INSERT INTO app_user (id, username, password_hash, display_name)
               VALUES (?, ?, ?, ?)""",
            [(1, "m3_v11_reporter", "test-only", "测试报修人"),
             (2, "m3_v11_repairer", "test-only", "测试维修员")],
        )
        connection.execute(
            "INSERT INTO room (id, name, capacity) VALUES (10, '迁移测试教室', 30)"
        )
        order_id = insert_order(
            connection,
            status="ASSIGNED",
            assigned_to=2,
            assigned_by=1,
            assigned_at="2026-12-01T00:00:00Z",
        )
    order_before = get_repair_order(database, order_id)

    assert initialize_database(database, migrations_dir=migrations_dir) == LATEST_SCHEMA_VERSION
    with connect_database(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == LATEST_SCHEMA_VERSION
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute(
            "SELECT COUNT(*) FROM repair_order_escalation"
        ).fetchone()[0] == 0
        assert connection.execute(
            """SELECT 1 FROM sqlite_master
               WHERE type = 'index' AND name = 'repair_order_escalation_recorded'"""
        ).fetchone() is not None
        events = [
            ("ASSIGNMENT_TIMEOUT", 24, "2026-12-01T00:00:00Z",
             "2026-12-02T00:00:00Z", "2026-12-02T00:01:00Z"),
            ("REPAIR_TIMEOUT", 72, "2026-12-03T00:00:00Z",
             "2026-12-06T00:00:00Z", "2026-12-06T00:01:00Z"),
        ]
        for stage, threshold, started, deadline, escalated in events:
            connection.execute(
                """INSERT INTO repair_order_escalation (
                       repair_order_id, stage, threshold_hours, stage_started_at,
                       deadline_at, escalated_at
                   ) VALUES (?, ?, ?, ?, ?, ?)""",
                (order_id, stage, threshold, started, deadline, escalated),
            )

        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """INSERT INTO repair_order_escalation (
                       repair_order_id, stage, threshold_hours, stage_started_at,
                       deadline_at, escalated_at
                   ) VALUES (?, 'ASSIGNMENT_TIMEOUT', 24, 'a', 'b', 'c')""",
                (order_id,),
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """INSERT INTO repair_order_escalation (
                       repair_order_id, stage, threshold_hours, stage_started_at,
                       deadline_at, escalated_at
                   ) VALUES (?, 'UNKNOWN_TIMEOUT', 24, 'a', 'b', 'c')""",
                (order_id,),
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """INSERT INTO repair_order_escalation (
                       repair_order_id, stage, threshold_hours, stage_started_at,
                       deadline_at, escalated_at
                   ) VALUES (?, 'ASSIGNMENT_TIMEOUT', 0, 'a', 'b', 'c')""",
                (order_id,),
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """INSERT INTO repair_order_escalation (
                       repair_order_id, stage, threshold_hours, stage_started_at,
                       deadline_at, escalated_at
                   ) VALUES (999999, 'ASSIGNMENT_TIMEOUT', 24, 'a', 'b', 'c')"""
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM repair_order WHERE id = ?", (order_id,))

    assert initialize_database(database, migrations_dir=migrations_dir) == LATEST_SCHEMA_VERSION
    with connect_database(database) as connection:
        saved_events = connection.execute(
            """SELECT stage, threshold_hours, stage_started_at, deadline_at, escalated_at
               FROM repair_order_escalation WHERE repair_order_id = ? ORDER BY stage""",
            (order_id,),
        ).fetchall()
        assert [tuple(row) for row in saved_events] == sorted(events)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert get_repair_order(database, order_id) == order_before


def test_m3_r01_empty_database_applies_real_shared_and_module_sql(tmp_path, migrations_dir):
    path = tmp_path / "empty.sqlite3"
    assert initialize_database(path, migrations_dir=migrations_dir) == LATEST_SCHEMA_VERSION
    with connect_database(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == LATEST_SCHEMA_VERSION
        assert connection.execute("SELECT COUNT(*) FROM app_user").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM room").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM repair_order").fetchone()[0] == 0
        # V1 的授权配置是真实迁移产物，不是手写的简化依赖表。
        assert connection.execute("SELECT code FROM role WHERE code = 'repairer'").fetchone()[0] == "repairer"
        assert connection.execute("SELECT COUNT(*) FROM permission").fetchone()[0] == 9


def test_m3_r01_upgrade_and_repeat_preserve_shared_and_order_data(v1_database, migrations_dir):
    before = shared_rows(v1_database)
    assert initialize_database(v1_database, migrations_dir=migrations_dir) == LATEST_SCHEMA_VERSION
    after = shared_rows(v1_database)
    # V3 和 V10 只追加权限及映射；升级前已有的共享数据必须仍是各自表的前缀。
    for table, rows in before.items():
        assert after[table][:len(rows)] == rows
    assert len(after["permission"]) == len(before["permission"]) + 7
    assert len(after["role_permission"]) == len(before["role_permission"]) + 17
    order_id = create_repair_order(
        v1_database, reporter_id=1, room_id=10, fault_type="OTHER", description="升级后报修"
    )
    saved = get_repair_order(v1_database, order_id)
    for _ in range(2):
        assert initialize_database(v1_database, migrations_dir=migrations_dir) == LATEST_SCHEMA_VERSION
        assert shared_rows(v1_database) == after
        assert get_repair_order(v1_database, order_id) == saved
        assert len(order_rows(v1_database)) == 1


def test_m3_r01_formal_repair_permissions_map_to_fixed_roles(database):
    with connect_database(database, read_only=True) as connection:
        rows = connection.execute(
            """SELECT r.code, p.code FROM role AS r
               JOIN role_permission AS rp ON rp.role_id = r.id
               JOIN permission AS p ON p.id = rp.permission_id
               WHERE p.code LIKE 'repair:%' ORDER BY r.code, p.code"""
        ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("admin", "repair:assign"),
        ("admin", "repair:read_own"),
        ("admin", "repair:report"),
        ("approver", "repair:read_own"),
        ("approver", "repair:report"),
        ("org_leader", "repair:read_own"),
        ("org_leader", "repair:report"),
        ("repairer", "repair:read_assigned"),
        ("repairer", "repair:read_own"),
        ("repairer", "repair:report"),
        ("repairer", "repair:start"),
        ("student", "repair:read_own"),
        ("student", "repair:report"),
        ("teacher", "repair:read_own"),
        ("teacher", "repair:report"),
    ]


def _completion_row(status, **overrides):
    base = {}
    if status != "REPORTED":
        base.update(assigned_to=2, assigned_by=1, assigned_at="2026-11-12T04:00:00Z")
    if status in ("IN_REPAIR", "PENDING_ACCEPTANCE", "DONE"):
        base["started_at"] = "2026-11-12T05:00:00Z"
    if status in ("PENDING_ACCEPTANCE", "DONE"):
        base["completed_at"] = "2026-11-12T06:00:00Z"
    if status == "DONE":
        base["accepted_at"] = "2026-11-12T07:00:00Z"
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    "status,extra",
    [
        pytest.param("PENDING_ACCEPTANCE", {}, id="M3-R03-completion"),
        pytest.param("DONE", {}, id="M3-R05-accepted-without-rating"),
        pytest.param("DONE", {"rating": 5}, id="M3-R05-accepted-with-rating"),
    ],
)
def test_m3_r03_r05_completion_and_acceptance_columns_accept_valid_combinations(
    database, insert_order, status, extra
):
    values = _completion_row(status, **extra)
    with connect_database(database) as connection:
        order_id = insert_order(connection, status=status, **values)
    saved = get_repair_order(database, order_id)
    assert saved["status"] == status
    for field, value in values.items():
        assert saved[field] == value
    assert saved["rating"] == extra.get("rating")


@pytest.mark.parametrize(
    "status,overrides",
    [
        pytest.param("PENDING_ACCEPTANCE", {"completed_at": None}, id="completion-without-time"),
        pytest.param("PENDING_ACCEPTANCE", {"accepted_at": "2026-11-12T07:00:00Z"}, id="completion-accepted-early"),
        pytest.param("PENDING_ACCEPTANCE", {"rating": 5}, id="completion-rated-early"),
        pytest.param("DONE", {"accepted_at": None}, id="done-without-acceptance"),
        pytest.param("DONE", {"rating": 0}, id="rating-zero"),
        pytest.param("DONE", {"rating": 6}, id="rating-six"),
        # 整数列的类型亲和会把 '5' 存为 5，数据库无法区分；API 由严格模型拦截。
        pytest.param("DONE", {"rating": 2.5}, id="rating-fraction"),
        pytest.param("IN_REPAIR", {"completed_at": "2026-11-12T06:00:00Z"}, id="repair-completed-early"),
        pytest.param("REPORTED", {"accepted_at": "2026-11-12T07:00:00Z"}, id="reported-accepted"),
    ],
)
def test_m3_r03_r05_invalid_completion_combinations_rejected(database, insert_order, status, overrides):
    values = _completion_row(status, **overrides)
    with pytest.raises(sqlite3.IntegrityError):
        with connect_database(database) as connection:
            insert_order(connection, status=status, **values)
    assert order_rows(database) == []


def test_m3_r03_v4_upgrade_preserves_existing_orders_and_adds_nullable_completion_fields(
    tmp_path, migrations_dir
):
    old = tmp_path / "v3_only"
    old.mkdir()
    source = PROJECT_ROOT / "database" / "migrations"
    for name in (
        "V1__init.sql", "V2__m3_repair_order.sql", "V3__m3_repair_permissions.sql",
    ):
        shutil.copyfile(source / name, old / name)
    database = tmp_path / "upgrade.sqlite3"
    assert initialize_database(database, migrations_dir=old) == 3
    with connect_database(database) as connection:
        connection.execute(
            "INSERT INTO app_user (id, username, password_hash, display_name)"
            " VALUES (1, 'legacy_user', 'not-a-login-fixture', '旧报修人')"
        )
        connection.execute(
            "INSERT INTO room (id, name, capacity, is_active) VALUES (10, '旧教室', 30, 1)"
        )
        connection.execute(
            """INSERT INTO repair_order (
                id, reporter_id, room_id, fault_type, description, status,
                assigned_to, assigned_by, assigned_at, started_at, created_at, updated_at
            ) VALUES (1, 1, 10, 'WATER', '既有工单', 'IN_REPAIR',
                      1, 1, '2026-11-12T04:00:00Z', '2026-11-12T05:00:00Z',
                      '2026-11-12T03:00:00Z', '2026-11-12T05:00:00Z')"""
        )
    assert initialize_database(database, migrations_dir=migrations_dir) == LATEST_SCHEMA_VERSION
    saved = get_repair_order(database, 1)
    assert saved == {
        "id": 1, "reporter_id": 1, "room_id": 10, "seat_id": None, "fault_type": "WATER",
        "description": "既有工单", "status": "IN_REPAIR", "assigned_to": 1,
        "assigned_by": 1, "assigned_at": "2026-11-12T04:00:00Z",
        "started_at": "2026-11-12T05:00:00Z", "completed_at": None,
        "accepted_at": None, "rating": None,
        "created_at": "2026-11-12T03:00:00Z", "updated_at": "2026-11-12T05:00:00Z",
    }
    with connect_database(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == LATEST_SCHEMA_VERSION
        indexes = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='repair_order'"
            " ORDER BY name"
        ).fetchall()
    assert [row[0] for row in indexes] == [
        "repair_order_assignee_status", "repair_order_reporter_created", "repair_order_seat_id",
        "repair_order_status_created",
    ]
    assert initialize_database(database, migrations_dir=migrations_dir) == LATEST_SCHEMA_VERSION
    assert get_repair_order(database, 1) == saved


def test_m3_r01_v8_upgrade_preserves_v7_orders_as_room_level_reports(tmp_path, migrations_dir):
    v7_migrations = tmp_path / "v7_migrations"
    v7_migrations.mkdir()
    for migration in migrations_dir.glob("V*.sql"):
        version = int(migration.name.split("__", 1)[0][1:])
        if version <= 7:
            shutil.copyfile(migration, v7_migrations / migration.name)
    database = tmp_path / "v7-upgrade.sqlite3"
    assert initialize_database(database, migrations_dir=v7_migrations) == 7
    with connect_database(database) as connection:
        connection.execute(
            "INSERT INTO app_user (id, username, password_hash, display_name)"
            " VALUES (1, 'v7_reporter', 'not-a-login-fixture', 'V7 报修人')"
        )
        connection.execute(
            "INSERT INTO room (id, name, capacity, is_active) VALUES (10, 'V7 教室', 30, 1)"
        )
        connection.execute(
            "INSERT INTO seat (id, room_id, label, location) VALUES (101, 10, 'A-01', '靠窗')"
        )
        connection.execute(
            """INSERT INTO repair_order (
                id, reporter_id, room_id, fault_type, description, status,
                created_at, updated_at
            ) VALUES (7, 1, 10, 'OTHER', 'V7 既有工单', 'REPORTED',
                      '2026-12-05T01:00:00Z', '2026-12-05T01:00:00Z')"""
        )
        before = dict(connection.execute("SELECT * FROM repair_order WHERE id=7").fetchone())

    assert initialize_database(database, migrations_dir=migrations_dir) == LATEST_SCHEMA_VERSION
    with connect_database(database) as connection:
        after = dict(connection.execute("SELECT * FROM repair_order WHERE id=7").fetchone())
        assert {key: after[key] for key in before} == before
        assert after["seat_id"] is None
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("PRAGMA user_version").fetchone()[0] == LATEST_SCHEMA_VERSION
    assert initialize_database(database, migrations_dir=migrations_dir) == LATEST_SCHEMA_VERSION
    with connect_database(database, read_only=True) as connection:
        assert dict(connection.execute("SELECT * FROM repair_order WHERE id=7").fetchone()) == after


@pytest.mark.parametrize("field", ["reporter_id", "room_id", "seat_id", "assigned_to", "assigned_by"])
def test_m3_r01_all_user_and_room_foreign_keys_are_enforced(database, insert_order, field):
    values = {"status": "IN_REPAIR", "assigned_to": 2, "assigned_by": 1,
              "assigned_at": "2026-11-12T04:00:00Z", "started_at": "2026-11-12T05:00:00Z"}
    values[field] = 9999
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        with connect_database(database) as connection:
            insert_order(connection, **values)
    assert order_rows(database) == []


@pytest.mark.parametrize(
    "field,value",
    [
        ("fault_type", "UNKNOWN"), ("fault_type", ""), ("fault_type", None),
        ("description", ""), ("description", " \t\n\u3000"),
        ("description", "中" * 1001), ("description", "a\x00" + "中" * 1001),
        ("description", " 未规范化 "), ("description", b"bytes"), ("description", None),
        ("status", "PENDING_ACCEPT"), ("status", None),
        ("reporter_id", None), ("room_id", None),
        ("created_at", None), ("updated_at", None),
    ],
)
def test_m3_r01_invalid_insert_leaves_existing_order_unchanged(database, insert_order, field, value):
    with connect_database(database) as connection:
        insert_order(connection)
    before = order_rows(database)
    with pytest.raises(sqlite3.IntegrityError):
        with connect_database(database) as connection:
            insert_order(connection, **{field: value})
    assert order_rows(database) == before


@pytest.mark.parametrize("status", ["REPORTED", "ASSIGNED", "IN_REPAIR"])
@pytest.mark.parametrize("present", list(product((False, True), repeat=4)))
def test_m3_r02_r03_null_combinations_on_insert_and_update(database, insert_order, status, present):
    # 预期来自需求表；每个状态仅一个合法组合，实际执行 INSERT 和 UPDATE。
    allowed = {"REPORTED": (False, False, False, False),
               "ASSIGNED": (True, True, True, False),
               "IN_REPAIR": (True, True, True, True)}
    fields = ("assigned_to", "assigned_by", "assigned_at", "started_at")
    non_null = (2, 1, "2026-11-12T04:00:00Z", "2026-11-12T05:00:00Z")
    values = {field: value if exists else None for field, value, exists in zip(fields, non_null, present)}
    values["status"] = status
    with connect_database(database) as connection:
        original_id = insert_order(connection)
    before = order_rows(database)

    def insert():
        with connect_database(database) as connection:
            return insert_order(connection, **values)

    def update():
        with connect_database(database) as connection:
            connection.execute(
                """UPDATE repair_order SET status = ?, assigned_to = ?, assigned_by = ?,
                   assigned_at = ?, started_at = ? WHERE id = ?""",
                (status, *(values[field] for field in fields), original_id),
            )

    if present == allowed[status]:
        inserted_id = insert()
        update()
        for order_id in (original_id, inserted_id):
            saved = get_repair_order(database, order_id)
            assert {key: saved[key] for key in values} == values
    else:
        with pytest.raises(sqlite3.IntegrityError):
            insert()
        assert order_rows(database) == before
        with pytest.raises(sqlite3.IntegrityError):
            update()
        assert order_rows(database) == before


@pytest.mark.parametrize("status", [None, "UNKNOWN"])
def test_m3_r03_invalid_update_rolls_back_the_entire_transaction(database, insert_order, status):
    with connect_database(database) as connection:
        original_id = insert_order(connection)
    before = order_rows(database)
    with pytest.raises(sqlite3.IntegrityError):
        with connect_database(database) as connection:
            insert_order(connection, description="事务中的第二条工单")
            connection.execute("UPDATE repair_order SET description = ? WHERE id = ?", ("临时修改", original_id))
            connection.execute("UPDATE repair_order SET status = ? WHERE id = ?", (status, original_id))
    assert order_rows(database) == before


def test_m3_r01_failed_module_migration_keeps_v1_and_removes_partial_schema(v1_database, migrations_dir):
    before = shared_rows(v1_database)
    migration = migrations_dir / "V2__m3_repair_order.sql"
    with migration.open("a", encoding="utf-8") as stream:
        stream.write("\nINSERT INTO intentionally_missing_table VALUES (1);\n")
    with pytest.raises(MigrationError):
        initialize_database(v1_database, migrations_dir=migrations_dir)
    with connect_database(v1_database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        assert connection.execute("SELECT name FROM sqlite_master WHERE name LIKE 'repair_order%'").fetchall() == []
    assert shared_rows(v1_database) == before
