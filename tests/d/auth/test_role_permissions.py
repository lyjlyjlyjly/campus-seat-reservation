"""D-R02 动态角色权限映射的 HTTP 行为。"""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.common.db import connect_database


LOCAL_ZONE = ZoneInfo("Asia/Shanghai")


def _login(client: TestClient, username: str, password: str) -> TestClient:
    response = client.post(
        "/m2/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return client


def _application(room_id: int) -> dict:
    day = (datetime.now(LOCAL_ZONE) + timedelta(days=1)).date()
    start = datetime.combine(day, time(9), tzinfo=LOCAL_ZONE)
    end = start + timedelta(hours=1)
    return {
        "room_id": room_id,
        "start_at": start.isoformat(),
        "end_at": end.isoformat(),
        "purpose": "权限更新行为验证",
        "attendee_count": 2,
    }


def test_d_r02_role_management_requires_admin_for_api_and_page(seeded_client: TestClient):
    assert seeded_client.get("/m2/auth/roles").status_code == 401
    assert seeded_client.get("/m2/auth/roles/page").status_code == 401
    assert seeded_client.put(
        "/m2/auth/roles/teacher/permissions", json={"permission_codes": []}
    ).status_code == 401

    teacher = _login(seeded_client, "teacher01", "Teacher#2026")
    assert teacher.get("/m2/auth/roles").status_code == 403
    assert teacher.get("/m2/auth/roles/page").status_code == 403
    assert teacher.put(
        "/m2/auth/roles/teacher/permissions", json={"permission_codes": []}
    ).status_code == 403


def test_d_r02_admin_reads_role_and_permission_catalog_without_user_secrets(
    seeded_client: TestClient,
):
    admin = _login(seeded_client, "admin01", "Admin#2026")
    response = admin.get("/m2/auth/roles")
    assert response.status_code == 200
    payload = response.json()
    teacher = next(item for item in payload["items"] if item["code"] == "teacher")
    assert "room:apply" in teacher["permission_codes"]
    assert any(item["code"] == "room:apply" for item in payload["permissions"])
    assert all("username" not in item and "password_hash" not in item for item in payload["items"])

    page = admin.get("/m2/auth/roles/page")
    assert page.status_code == 200
    assert page.headers["cache-control"] == "no-store"
    assert "角色权限设置" in page.text


def test_d_r02_permission_mapping_changes_effective_authorization_immediately(
    seeded_client: TestClient,
):
    admin = _login(seeded_client, "admin01", "Admin#2026")
    rooms = admin.get("/m2/rooms").json()["items"]
    room_id = rooms[0]["id"]

    removed = admin.put(
        "/m2/auth/roles/teacher/permissions", json={"permission_codes": []}
    )
    assert removed.status_code == 200
    assert removed.json()["permission_codes"] == []

    teacher = _login(seeded_client, "teacher01", "Teacher#2026")
    assert teacher.post("/m2/applications", json=_application(room_id)).status_code == 403

    admin = _login(seeded_client, "admin01", "Admin#2026")
    restored = admin.put(
        "/m2/auth/roles/teacher/permissions",
        json={"permission_codes": ["room:apply"]},
    )
    assert restored.status_code == 200

    teacher = _login(seeded_client, "teacher01", "Teacher#2026")
    created = teacher.post("/m2/applications", json=_application(room_id))
    assert created.status_code == 201, created.text


def test_d_r02_invalid_role_or_permission_update_preserves_existing_mapping(
    seeded_client: TestClient,
):
    admin = _login(seeded_client, "admin01", "Admin#2026")
    roles_url = "/m2/auth/roles"
    initial = admin.get(roles_url).json()
    initial_teacher = next(item for item in initial["items"] if item["code"] == "teacher")
    initial_admin = next(item for item in initial["items"] if item["code"] == "admin")

    missing_role = admin.put(
        "/m2/auth/roles/no-such-role/permissions",
        json={"permission_codes": ["room:apply"]},
    )
    assert missing_role.status_code == 404

    unknown_permission = admin.put(
        "/m2/auth/roles/teacher/permissions",
        json={"permission_codes": ["unknown:permission"]},
    )
    assert unknown_permission.status_code == 422

    duplicate_permission = admin.put(
        "/m2/auth/roles/teacher/permissions",
        json={"permission_codes": ["room:apply", "room:apply"]},
    )
    assert duplicate_permission.status_code == 422

    protected_admin = admin.put(
        "/m2/auth/roles/admin/permissions",
        json={"permission_codes": ["room:apply"]},
    )
    assert protected_admin.status_code == 409

    payload = admin.get(roles_url).json()
    teacher = next(item for item in payload["items"] if item["code"] == "teacher")
    admin_role = next(item for item in payload["items"] if item["code"] == "admin")
    assert teacher["permission_codes"] == initial_teacher["permission_codes"]
    assert admin_role["permission_codes"] == initial_admin["permission_codes"]


def test_d_r02_replacing_same_permissions_is_idempotent(seeded_client, seeded_settings):
    admin = _login(seeded_client, "admin01", "Admin#2026")
    endpoint = "/m2/auth/roles/teacher/permissions"
    payload = {"permission_codes": ["room:apply"]}
    assert admin.put(endpoint, json=payload).status_code == 200
    assert admin.put(endpoint, json=payload).status_code == 200

    with connect_database(seeded_settings.database_path, read_only=True) as connection:
        count = connection.execute(
            """SELECT COUNT(*) FROM role_permission AS rp
               JOIN role AS r ON r.id = rp.role_id
               JOIN permission AS p ON p.id = rp.permission_id
               WHERE r.code = 'teacher' AND p.code = 'room:apply'"""
        ).fetchone()[0]
    assert count == 1
