"""LOCAL-052：G2 管理写路径与操作审计保持同事务。"""

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.common.db import connect_database
from app.main import create_app
from app.m2 import m1_room_blocks
from app.m2.times import LOCAL_ZONE


def _login(client, username: str, password: str):
    response = client.post(
        "/m2/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return client


def _application_payload(room_id: int, hour: int) -> dict:
    start = (datetime.now(LOCAL_ZONE) + timedelta(days=1)).replace(
        hour=hour, minute=0, second=0, microsecond=0
    )
    return {
        "room_id": room_id,
        "start_at": start.isoformat(),
        "end_at": (start + timedelta(hours=1)).isoformat(),
        "purpose": "审计行为验证",
        "attendee_count": 2,
    }


def _event_rows(database_path):
    with connect_database(database_path, read_only=True) as connection:
        return [
            tuple(row)
            for row in connection.execute(
                """SELECT actor_user_id, action_code, object_type, object_id, occurred_at
                   FROM operation_audit_event ORDER BY id"""
            )
        ]


def test_d_r05_g2_successful_management_actions_are_audited_and_rejections_are_not(
    seeded_client, seeded_settings, login, monkeypatch
):
    # 本用例验证 M2 审计事务；M1 HTTP 边界由 M2-R06 集成测试独立覆盖。
    monkeypatch.setattr(m1_room_blocks, "create_application_hold", lambda *args: {})
    client = login("admin01", "Admin#2026")
    admin_id = next(
        row[0]
        for row in _event_rows_user_ids(seeded_settings.database_path)
        if row[1] == "admin01"
    )
    approver_id = next(
        row[0]
        for row in _event_rows_user_ids(seeded_settings.database_path)
        if row[1] == "approver01"
    )

    teacher_role_id = next(
        item["id"]
        for item in _role_ids(seeded_settings.database_path)
        if item["code"] == "teacher"
    )
    replaced = client.put(
        "/m2/auth/roles/teacher/permissions", json={"permission_codes": []}
    )
    assert replaced.status_code == 200
    assert client.put(
        "/m2/auth/roles/no-such-role/permissions", json={"permission_codes": []}
    ).status_code == 404
    assert client.put(
        "/m2/auth/roles/teacher/permissions",
        json={"permission_codes": ["unknown:permission"]},
    ).status_code == 422

    users = client.get("/m2/auth/users").json()["items"]
    target_user_id = next(item["id"] for item in users if item["username"] == "teacher01")
    assigned = client.put(
        f"/m2/auth/users/{target_user_id}/department",
        json={"department_code": "HUMANITIES"},
    )
    assert assigned.status_code == 200
    invalid_department = client.put(
        f"/m2/auth/users/{target_user_id}/department",
        json={"department_code": "NO_SUCH_DEPARTMENT"},
    )
    assert invalid_department.status_code == 422

    restored = _login(seeded_client, "admin01", "Admin#2026").put(
        "/m2/auth/roles/teacher/permissions",
        json={"permission_codes": ["room:apply"]},
    )
    assert restored.status_code == 200

    client = _login(seeded_client, "teacher01", "Teacher#2026")
    rooms = client.get("/m2/rooms").json()["items"]
    first = client.post("/m2/applications", json=_application_payload(rooms[0]["id"], 9))
    second = client.post("/m2/applications", json=_application_payload(rooms[1]["id"], 14))
    assert first.status_code == second.status_code == 201
    first_id = first.json()["id"]
    second_id = second.json()["id"]

    approver = _login(seeded_client, "approver01", "Approver#2026")
    assert approver.post(
        f"/m2/applications/{first_id}/approve", json={"note": "一级通过"}
    ).json()["status"] == "PENDING_L2"
    assert approver.post(
        f"/m2/applications/{first_id}/approve", json={"note": "重复审批"}
    ).status_code == 409
    admin = _login(seeded_client, "admin01", "Admin#2026")
    assert admin.post(
        f"/m2/applications/{first_id}/approve", json={"note": "二级通过"}
    ).json()["status"] == "APPROVED"
    approver = _login(seeded_client, "approver01", "Approver#2026")
    assert approver.post(
        f"/m2/applications/{second_id}/reject", json={"note": "教室冲突"}
    ).json()["status"] == "REJECTED"
    assert approver.post(
        f"/m2/applications/{second_id}/reject", json={}
    ).status_code == 422

    role_id = teacher_role_id
    rows = _event_rows(seeded_settings.database_path)
    assert [(row[0], row[1], row[2], row[3]) for row in rows] == [
        (admin_id, "auth.role.permissions_replaced", "role", role_id),
        (admin_id, "auth.user.department_assigned", "app_user", target_user_id),
        (admin_id, "auth.role.permissions_replaced", "role", role_id),
        (approver_id, "m2.application.approved", "room_application", first_id),
        (admin_id, "m2.application.approved", "room_application", first_id),
        (approver_id, "m2.application.rejected", "room_application", second_id),
    ]
    assert all(row[4].endswith("Z") for row in rows)


def _event_rows_user_ids(database_path):
    with connect_database(database_path, read_only=True) as connection:
        return [tuple(row) for row in connection.execute(
            "SELECT id, username FROM app_user ORDER BY id"
        )]


def _role_ids(database_path):
    with connect_database(database_path, read_only=True) as connection:
        return [dict(row) for row in connection.execute("SELECT id, code FROM role")]


@pytest.mark.parametrize("operation", ("role", "department", "approval"))
def test_d_r05_g2_audit_insert_failure_rolls_back_business_write(
    seeded_settings, operation
):
    client = TestClient(
        create_app(seeded_settings), raise_server_exceptions=False
    )
    with client:
        if operation == "approval":
            applicant = _login(client, "teacher01", "Teacher#2026")
            room_id = applicant.get("/m2/rooms").json()["items"][0]["id"]
            created = applicant.post(
                "/m2/applications", json=_application_payload(room_id, 9)
            )
            assert created.status_code == 201
            application_id = created.json()["id"]

        with connect_database(seeded_settings.database_path) as connection:
            connection.execute(
                """CREATE TRIGGER fail_audit_insert
                   BEFORE INSERT ON operation_audit_event
                   BEGIN SELECT RAISE(ABORT, 'audit insert blocked'); END"""
            )

        if operation == "role":
            admin = _login(client, "admin01", "Admin#2026")
            with connect_database(seeded_settings.database_path, read_only=True) as connection:
                original_codes = [row[0] for row in connection.execute(
                    """SELECT p.code FROM role_permission rp
                       JOIN role r ON r.id=rp.role_id JOIN permission p ON p.id=rp.permission_id
                       WHERE r.code='teacher' ORDER BY p.code"""
                )]
            response = admin.put(
                "/m2/auth/roles/teacher/permissions", json={"permission_codes": []}
            )
            assert response.status_code == 500
            with connect_database(seeded_settings.database_path, read_only=True) as connection:
                codes = [row[0] for row in connection.execute(
                    """SELECT p.code FROM role_permission rp
                       JOIN role r ON r.id=rp.role_id JOIN permission p ON p.id=rp.permission_id
                       WHERE r.code='teacher' ORDER BY p.code"""
                )]
            assert codes == original_codes
        elif operation == "department":
            admin = _login(client, "admin01", "Admin#2026")
            user_id = next(
                row[0] for row in _event_rows_user_ids(seeded_settings.database_path)
                if row[1] == "teacher01"
            )
            response = admin.put(
                f"/m2/auth/users/{user_id}/department",
                json={"department_code": "HUMANITIES"},
            )
            assert response.status_code == 500
            with connect_database(seeded_settings.database_path, read_only=True) as connection:
                department_code = connection.execute(
                    "SELECT department_code FROM app_user WHERE id=?", (user_id,)
                ).fetchone()[0]
            assert department_code == "SCIENCE"
        else:
            approver = _login(client, "approver01", "Approver#2026")
            response = approver.post(
                f"/m2/applications/{application_id}/approve", json={"note": "通过"}
            )
            assert response.status_code == 500
            with connect_database(seeded_settings.database_path, read_only=True) as connection:
                row = connection.execute(
                    "SELECT status, decided_by, decision_note FROM room_application WHERE id=?",
                    (application_id,),
                ).fetchone()
            assert tuple(row) == ("PENDING_L1", None, None)

        with connect_database(seeded_settings.database_path, read_only=True) as connection:
            assert connection.execute(
                "SELECT COUNT(*) FROM operation_audit_event"
            ).fetchone()[0] == 0
