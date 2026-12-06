"""D-R01/D-R03：管理员配置账号院系并即时更新会话身份。"""

from app.common.db import connect_database
from app.main import create_app
from fastapi.testclient import TestClient


def _username(items, username: str) -> dict:
    return next(item for item in items if item["username"] == username)


def test_d_r01_user_directory_requires_admin(seeded_client, login):
    assert seeded_client.get("/m2/auth/users").status_code == 401
    assert (
        seeded_client.put(
            "/m2/auth/users/1/department", json={"department_code": "SCIENCE"}
        ).status_code
        == 401
    )

    student = login("student01", "Student#2026")
    assert student.get("/m2/auth/users").status_code == 403
    assert (
        student.put(
            "/m2/auth/users/1/department", json={"department_code": "SCIENCE"}
        ).status_code
        == 403
    )


def test_d_r01_admin_lists_only_public_account_fields(seeded_client, login):
    admin = login("admin01", "Admin#2026")
    response = admin.get("/m2/auth/users")

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == len(payload["items"])
    teacher = _username(payload["items"], "teacher01")
    assert teacher == {
        "id": teacher["id"],
        "username": "teacher01",
        "display_name": "演示教师",
        "department_code": "SCIENCE",
    }
    assert all(
        set(item) == {"id", "username", "display_name", "department_code"}
        for item in payload["items"]
    )


def test_d_r01_department_change_is_visible_to_existing_session(
    seeded_settings,
):
    with TestClient(create_app(seeded_settings)) as teacher, TestClient(
        create_app(seeded_settings)
    ) as admin:
        teacher_login = teacher.post(
            "/m2/auth/login",
            json={"username": "teacher01", "password": "Teacher#2026"},
        )
        assert teacher_login.status_code == 200
        assert teacher_login.json()["department_code"] == "SCIENCE"
        assert teacher.get("/m2/auth/me").json()["department_code"] == "SCIENCE"

        admin_login = admin.post(
            "/m2/auth/login",
            json={"username": "admin01", "password": "Admin#2026"},
        )
        assert admin_login.status_code == 200
        user = _username(admin.get("/m2/auth/users").json()["items"], "teacher01")
        changed = admin.put(
            f"/m2/auth/users/{user['id']}/department",
            json={"department_code": "HUMANITIES"},
        )
        assert changed.status_code == 200
        assert changed.json()["department_code"] == "HUMANITIES"
        assert teacher.get("/m2/auth/me").json()["department_code"] == "HUMANITIES"

        cleared = admin.put(
            f"/m2/auth/users/{user['id']}/department", json={"department_code": None}
        )
        assert cleared.status_code == 200
        assert cleared.json()["department_code"] is None
        assert teacher.get("/m2/auth/me").json()["department_code"] is None


def test_d_r01_department_assignment_rejects_missing_user_and_inactive_or_unknown_department(
    seeded_client, seeded_settings, login
):
    admin = login("admin01", "Admin#2026")
    teacher = _username(admin.get("/m2/auth/users").json()["items"], "teacher01")
    missing_user = admin.put(
        "/m2/auth/users/999999/department", json={"department_code": "SCIENCE"}
    )
    unknown_department = admin.put(
        f"/m2/auth/users/{teacher['id']}/department",
        json={"department_code": "NO_SUCH_DEPARTMENT"},
    )
    assert missing_user.status_code == 404
    assert unknown_department.status_code == 422

    with connect_database(seeded_settings.database_path) as connection:
        connection.execute("UPDATE department SET is_active = 0 WHERE code = 'HUMANITIES'")
    inactive_department = admin.put(
        f"/m2/auth/users/{teacher['id']}/department",
        json={"department_code": "HUMANITIES"},
    )
    assert inactive_department.status_code == 422

    unchanged = _username(admin.get("/m2/auth/users").json()["items"], "teacher01")
    assert unchanged["department_code"] == "SCIENCE"


def test_d_r01_department_assignment_requires_explicit_field(seeded_client, login):
    admin = login("admin01", "Admin#2026")
    user = _username(admin.get("/m2/auth/users").json()["items"], "teacher01")

    response = admin.put(f"/m2/auth/users/{user['id']}/department", json={})

    assert response.status_code == 422
