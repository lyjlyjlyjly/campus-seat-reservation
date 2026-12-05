"""M1 报修入口到真实 M3 API、服务与 SQLite 的集成测试。"""

from html.parser import HTMLParser

import pytest
from starlette.exceptions import HTTPException

from app.bootstrap import initialize_database
from app.common.db import connect_database
from app.m3.identity import authenticated_reporter


class RepairForm(HTMLParser):
    attributes = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "form" and attributes.get("id") == "repair-form":
            self.attributes = attributes


@pytest.fixture
def report_endpoints(client):
    page = client.get("/m1/repair?room_id=10")
    assert page.status_code == 200
    assert client.get("/assets/m1/repair.js").status_code == 200
    assert 'href="/m3/my-orders"' in page.text
    form = RepairForm()
    form.feed(page.text)
    assert form.attributes["method"] == "post"
    return form.attributes["data-rooms"], form.attributes["action"]


@pytest.fixture
def repair_database(settings):
    initialize_database(settings.database_path)
    with connect_database(settings.database_path) as db:
        db.executemany(
            "INSERT INTO app_user (id, username, password_hash, display_name) VALUES (?, ?, ?, ?)",
            [(identifier, name, "not-a-login-fixture", name) for identifier, name in
             [(1, "报修人"), (2, "另一位报修人"), (3, "派单员"), (4, "维修员")]],
        )
        db.execute("INSERT INTO room (id, name, capacity) VALUES (10, '自习室', 24)")
        for role, code in (
            ("student", "repair:report"), ("student", "repair:read_own"),
            ("admin", "repair:assign"), ("repairer", "repair:start"),
        ):
            db.execute(
                "INSERT OR IGNORE INTO permission (code, description) VALUES (?, ?)", (code, code)
            )
            permission = db.execute(
                "SELECT id FROM permission WHERE code = ?", (code,)
            ).fetchone()[0]
            db.execute(
                "INSERT OR IGNORE INTO role_permission SELECT id, ? FROM role WHERE code = ?",
                (permission, role),
            )
        db.executemany(
            "INSERT INTO user_role SELECT ?, id FROM role WHERE code = ?",
            [(1, "student"), (2, "student"), (3, "admin"), (4, "repairer")],
        )
    return settings.database_path


def report_payload(room_id=10):
    return {"room_id": room_id, "fault_type": "FURNITURE", "description": "A-17 座椅松动"}


def test_m1_m3_r01_report_visibility_and_repair_status(
    client, repair_database, report_endpoints,
):
    rooms_url, create_url = report_endpoints
    identity = 1
    client.app.dependency_overrides[authenticated_reporter] = lambda: identity

    rooms = client.get(rooms_url)
    assert rooms.status_code == 200
    assert rooms.json()["items"] == [{"id": 10, "name": "自习室", "is_active": 1}]

    rejected = client.post(create_url, json=report_payload(100))
    assert rejected.status_code == 422
    assert rejected.json()["error"] == "unknown_room"
    assert client.get(create_url).json()["items"] == []

    created = client.post(create_url, json=report_payload())
    assert created.status_code == 201
    identifier = created.json()["id"]
    detail_url = f"{create_url}/{identifier}"
    assert [order["id"] for order in client.get(create_url).json()["items"]] == [identifier]
    detail = client.get(detail_url).json()
    assert detail["status"] == "REPORTED"
    assert detail["room_id"] == 10
    assert detail["description"] == "A-17 座椅松动"

    identity = 2
    assert client.get(create_url).json()["items"] == []
    assert client.get(detail_url).status_code == 404

    identity = 3
    assigned = client.post(f"{detail_url}/assign", json={"assigned_to": 4})
    assert assigned.status_code == 200
    assert assigned.json()["status"] == "ASSIGNED"
    identity = 4
    started = client.post(f"{detail_url}/start", json={})
    assert started.status_code == 200
    assert started.json()["status"] == "IN_REPAIR"
    assert client.post(f"{detail_url}/start", json={}).status_code == 409

    identity = 1
    assert client.get(detail_url).json()["status"] == "IN_REPAIR"
    with connect_database(repair_database, read_only=True) as db:
        saved = db.execute("SELECT reporter_id, status FROM repair_order").fetchall()
    assert [tuple(row) for row in saved] == [(1, "IN_REPAIR")]


def test_m1_m3_r01_report_rejects_missing_session(client, repair_database, report_endpoints):
    def unauthenticated():
        raise HTTPException(401, "测试会话未登录")

    client.app.dependency_overrides[authenticated_reporter] = unauthenticated
    rooms_url, create_url = report_endpoints
    assert client.get(rooms_url).status_code == 401
    assert client.post(create_url, json=report_payload()).status_code == 401
    with connect_database(repair_database, read_only=True) as db:
        assert db.execute("SELECT count(*) FROM repair_order").fetchone()[0] == 0


def test_m1_m3_r01_reports_m3_schema_unavailable(client, settings, report_endpoints, tmp_path):
    from shutil import copyfile
    from app.common.config import PROJECT_ROOT

    v1_only = tmp_path / "v1_only_migrations"
    v1_only.mkdir()
    copyfile(PROJECT_ROOT / "database/migrations/V1__init.sql", v1_only / "V1__init.sql")
    initialize_database(settings.database_path, migrations_dir=v1_only)
    client.app.dependency_overrides[authenticated_reporter] = lambda: 1
    rooms_url, create_url = report_endpoints
    for response in (client.get(rooms_url), client.post(create_url, json=report_payload())):
        assert response.status_code == 503
        assert response.json()["error"] == "schema_unavailable"
