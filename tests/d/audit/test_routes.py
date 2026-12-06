"""LOCAL-052：审计查询和页面遵守管理员边界并仅返回目录字段。"""

from app.common.db import connect_database
from app.d.audit import record_event


def _login(client, username: str, password: str):
    response = client.post(
        "/m2/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return client


def test_d_r05_audit_api_and_page_require_admin(seeded_client, login):
    assert seeded_client.get("/m2/audit/events").status_code == 401
    assert seeded_client.get("/m2/audit").status_code == 401

    student = login("student01", "Student#2026")
    assert student.get("/m2/audit/events").status_code == 403
    assert student.get("/m2/audit").status_code == 403

    admin = login("admin01", "Admin#2026")
    page = admin.get("/m2/audit")
    assert page.status_code == 200
    assert page.headers["cache-control"] == "no-store"
    assert "操作审计" in page.text
    assert "/assets/d/audit/events.js" in page.text
    assert "Teacher#2026" not in page.text


def test_d_r05_audit_api_limits_and_paginates_without_private_fields(
    seeded_client, seeded_settings, login
):
    admin = login("admin01", "Admin#2026")
    with connect_database(seeded_settings.database_path) as connection:
        for object_id in range(1, 4):
            record_event(
                connection,
                999999,
                "auth.role.permissions_replaced",
                "role",
                object_id,
            )

    first = admin.get("/m2/audit/events", params={"limit": 2})
    assert first.status_code == 200
    items = first.json()["items"]
    assert len(items) == 2
    assert items[0]["id"] > items[1]["id"]
    assert set(items[0]) == {
        "id", "occurred_at", "actor_user_id", "action_code", "object_type", "object_id"
    }
    assert items[0]["actor_user_id"] == 999999
    assert "username" not in items[0] and "password_hash" not in items[0]

    older = admin.get(
        "/m2/audit/events",
        params={"limit": 2, "before_id": items[-1]["id"]},
    )
    assert older.status_code == 200
    assert len(older.json()["items"]) == 1
    assert older.json()["items"][0]["id"] < items[-1]["id"]
    assert admin.get("/m2/audit/events", params={"limit": 0}).status_code == 422
    assert admin.get("/m2/audit/events", params={"limit": 101}).status_code == 422
    assert admin.get("/m2/audit/events", params={"before_id": 0}).status_code == 422

    with connect_database(seeded_settings.database_path, read_only=True) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM operation_audit_event"
        ).fetchone()[0] == 3
