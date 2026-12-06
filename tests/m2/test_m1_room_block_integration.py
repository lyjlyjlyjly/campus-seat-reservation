"""M2→M1 教室占用真实 loopback HTTP 集成测试。"""

from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
import json
from threading import Thread
import time
from urllib.parse import urlsplit

import pytest
from fastapi import HTTPException, Request

from app.common.db import connect_database
from app.m1.router import require_internal_token
from app.m2.expiration_cli import main as expire_cli
from app.m2.times import LOCAL_ZONE


TOKEN = "m2-test-internal-token-with-32-bytes-minimum"


@pytest.fixture
def m1_http_server(seeded_settings, monkeypatch):
    import uvicorn

    from app.main import create_app

    monkeypatch.setenv("CAMPUS_M1_INTERNAL_TOKEN", TOKEN)
    application = create_app(seeded_settings)

    def fixed_test_token(request: Request):
        if request.headers.get("Authorization") != f"Bearer {TOKEN}":
            raise HTTPException(status_code=401, detail="internal token rejected")
        return "M2"

    application.dependency_overrides[require_internal_token] = fixed_test_token
    server = uvicorn.Server(uvicorn.Config(
        application,
        host="127.0.0.1",
        port=0,
        log_level="critical",
        access_log=False,
    ))
    thread = Thread(target=server.run, name="m2-m1-http-test", daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    try:
        while not server.started and time.monotonic() < deadline:
            if not thread.is_alive():
                raise RuntimeError("测试用 M1 Uvicorn 未能启动")
            time.sleep(0.01)
        if not server.started or not server.servers:
            raise RuntimeError("测试用 M1 Uvicorn 启动超时")
        port = server.servers[0].sockets[0].getsockname()[1]
        base_url = f"http://127.0.0.1:{port}"
        monkeypatch.setenv("CAMPUS_M1_BASE_URL", base_url)
        yield {"base_url": base_url, "database": seeded_settings.database_path}
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        if thread.is_alive():
            raise RuntimeError("测试用 M1 Uvicorn 未能停止")


def _slot():
    start = (datetime.now(LOCAL_ZONE) + timedelta(days=1)).replace(
        hour=9, minute=0, second=0, microsecond=0,
    )
    return start.isoformat(), (start + timedelta(hours=2)).isoformat()


def _start_application(login):
    applicant = login("teacher01", "Teacher#2026")
    room_id = applicant.get("/m2/rooms").json()["items"][0]["id"]
    start_at, end_at = _slot()
    created = applicant.post("/m2/applications", json={
        "room_id": room_id,
        "start_at": start_at,
        "end_at": end_at,
        "purpose": "M2-M1 整室占用联调",
        "attendee_count": 8,
    })
    assert created.status_code == 201, created.text
    application_id = created.json()["id"]

    approver = login("approver01", "Approver#2026")
    first_level = approver.post(
        f"/m2/applications/{application_id}/approve", json={"note": "一级核验"},
    )
    assert first_level.status_code == 200, first_level.text
    assert first_level.json()["status"] == "PENDING_L2"
    return login("admin01", "Admin#2026"), application_id, room_id


def _block(database, application_id):
    with connect_database(database, read_only=True) as connection:
        row = connection.execute(
            """SELECT id, room_id, start_at, end_at, source_module, source_type,
                      source_id, status, created_at, released_at
               FROM m1_room_block
               WHERE source_module = 'M2' AND source_type = 'ROOM_APPLICATION' AND source_id = ?""",
            (application_id,),
        ).fetchone()
    return None if row is None else dict(row)


def _post_m1_block(base_url, payload):
    target = urlsplit(base_url)
    connection = HTTPConnection(target.hostname, target.port, timeout=8)
    body = json.dumps(payload).encode("utf-8")
    connection.request(
        "POST",
        "/m1/internal/room-blocks",
        body=body,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
        },
    )
    response = connection.getresponse()
    content = response.read()
    connection.close()
    return response.status, json.loads(content) if content else None


def test_m2_r06_final_approval_and_revoke_retry_over_real_http(
    seeded_client, seeded_settings, login, m1_http_server, monkeypatch,
):
    # This proves the M2 loopback client ignores process-wide proxy settings.
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("NO_PROXY", "")
    monkeypatch.setenv("no_proxy", "")
    admin, application_id, room_id = _start_application(login)

    with connect_database(seeded_settings.database_path, read_only=True) as connection:
        pending_block = connection.execute(
            "SELECT COUNT(*) FROM m1_room_block WHERE source_id = ?", (application_id,),
        ).fetchone()[0]
    assert pending_block == 0

    # A misconfigured M1 token fails closed and leaves the application at PENDING_L2.
    monkeypatch.setenv("CAMPUS_M1_INTERNAL_TOKEN", "too-short")
    unavailable = admin.post(f"/m2/applications/{application_id}/approve", json={})
    assert unavailable.status_code == 503
    assert seeded_client.get(f"/m2/applications/{application_id}").json()["status"] == "PENDING_L2"
    assert _block(seeded_settings.database_path, application_id) is None

    monkeypatch.setenv("CAMPUS_M1_INTERNAL_TOKEN", TOKEN)
    approved = admin.post(f"/m2/applications/{application_id}/approve", json={})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"
    active = _block(seeded_settings.database_path, application_id)
    assert active is not None
    assert active["room_id"] == room_id
    assert active["source_module"] == "M2"
    assert active["source_type"] == "ROOM_APPLICATION"
    assert active["status"] == "ACTIVE"
    assert active["released_at"] is None
    final_approver_id = approved.json()["decided_by"]

    teacher = login("teacher01", "Teacher#2026")
    forbidden = teacher.post(f"/m2/applications/{application_id}/revoke")
    assert forbidden.status_code == 403
    assert seeded_client.get(f"/m2/applications/{application_id}").json()["status"] == "APPROVED"
    admin = login("admin01", "Admin#2026")

    # The application is revoked first; an M1 authentication failure is retriable.
    wrong_token = "wrong-internal-token-with-enough-bytes"
    monkeypatch.setenv("CAMPUS_M1_INTERNAL_TOKEN", wrong_token)
    failed_release = admin.post(f"/m2/applications/{application_id}/revoke")
    assert failed_release.status_code == 503
    revoked = seeded_client.get(f"/m2/applications/{application_id}").json()
    assert revoked["status"] == "REVOKED"
    assert revoked["decided_by"] == final_approver_id
    still_active = _block(seeded_settings.database_path, application_id)
    assert still_active["status"] == "ACTIVE"

    monkeypatch.setenv("CAMPUS_M1_INTERNAL_TOKEN", TOKEN)
    released = admin.post(f"/m2/applications/{application_id}/revoke")
    assert released.status_code == 200, released.text
    assert released.json()["status"] == "REVOKED"
    first_release = _block(seeded_settings.database_path, application_id)
    assert first_release["status"] == "RELEASED"
    assert first_release["released_at"]

    repeated = admin.post(f"/m2/applications/{application_id}/revoke")
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["updated_at"] == released.json()["updated_at"]
    assert _block(seeded_settings.database_path, application_id)["released_at"] == first_release[
        "released_at"
    ]


def test_m2_r06_m1_overlap_keeps_final_approval_pending(
    seeded_client, seeded_settings, login, m1_http_server,
):
    admin, application_id, room_id = _start_application(login)
    application = seeded_client.get(f"/m2/applications/{application_id}").json()
    status, record = _post_m1_block(m1_http_server["base_url"], {
        "room_id": room_id,
        "start_at": application["start_at"],
        "end_at": application["end_at"],
        "source_id": application_id + 100000,
    })
    assert status == 201, record

    conflict = admin.post(f"/m2/applications/{application_id}/approve", json={})
    assert conflict.status_code == 409
    assert conflict.json()["error"] == "conflict"
    current = seeded_client.get(f"/m2/applications/{application_id}").json()
    assert current["status"] == "PENDING_L2"
    assert _block(seeded_settings.database_path, application_id) is None


@pytest.mark.parametrize(
    ("action", "expected_status"),
    (("cancel", "CANCELLED"), ("reject", "REJECTED")),
)
def test_m2_r06_cancel_or_reject_releases_existing_source_hold(
    action, expected_status, seeded_client, seeded_settings, login, m1_http_server,
):
    admin, application_id, room_id = _start_application(login)
    application = seeded_client.get(f"/m2/applications/{application_id}").json()
    status, record = _post_m1_block(m1_http_server["base_url"], {
        "room_id": room_id,
        "start_at": application["start_at"],
        "end_at": application["end_at"],
        "source_id": application_id,
    })
    assert status == 201, record

    if action == "cancel":
        actor = login("teacher01", "Teacher#2026")
        result = actor.post(f"/m2/applications/{application_id}/cancel")
    else:
        result = admin.post(
            f"/m2/applications/{application_id}/reject", json={"note": "资源安排调整"},
        )

    assert result.status_code == 200, result.text
    assert result.json()["status"] == expected_status
    assert _block(seeded_settings.database_path, application_id)["status"] == "RELEASED"


def test_m2_r06_expiration_cli_releases_terminal_source_holds(
    seeded_client, seeded_settings, login, m1_http_server, monkeypatch, capsys,
):
    _admin, application_id, room_id = _start_application(login)
    application = seeded_client.get(f"/m2/applications/{application_id}").json()
    status, record = _post_m1_block(m1_http_server["base_url"], {
        "room_id": room_id,
        "start_at": application["start_at"],
        "end_at": application["end_at"],
        "source_id": application_id,
    })
    assert status == 201, record

    aged = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with connect_database(seeded_settings.database_path) as connection:
        connection.execute(
            "UPDATE room_application SET updated_at = ? WHERE id = ?", (aged, application_id),
        )
    monkeypatch.setenv("CAMPUS_DATABASE_PATH", str(seeded_settings.database_path))
    monkeypatch.setenv("M2_APPROVAL_TIMEOUT_HOURS", "1")

    assert expire_cli([]) == 0
    assert capsys.readouterr().out == "已撤销 1 条超时申请\n"
    assert seeded_client.get(f"/m2/applications/{application_id}").json()["status"] == "REVOKED"
    assert _block(seeded_settings.database_path, application_id)["status"] == "RELEASED"


def test_m2_r06_legacy_approved_application_without_m1_hold_can_be_revoked(
    seeded_client, seeded_settings, login, m1_http_server,
):
    admin, application_id, _room_id = _start_application(login)
    with connect_database(seeded_settings.database_path) as connection:
        connection.execute(
            "UPDATE room_application SET status = 'APPROVED' WHERE id = ?", (application_id,),
        )

    revoked = admin.post(f"/m2/applications/{application_id}/revoke")
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["status"] == "REVOKED"
    assert _block(seeded_settings.database_path, application_id) is None
