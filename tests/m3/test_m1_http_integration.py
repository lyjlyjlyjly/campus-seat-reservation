"""经真实 Uvicorn loopback 验证 M3 工单状态与 M1 座位维修占用。"""

from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
import json
from urllib.parse import urlencode

from app.common.db import connect_database
from app.m3.identity import authenticated_reporter
from app.m3.repository import get_repair_order


def _request(base_url, method, path, payload=None):
    from urllib.parse import urlsplit

    target = urlsplit(base_url)
    connection = HTTPConnection(target.hostname, target.port, timeout=8)
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    connection.request(method, path, body=body, headers=headers)
    response = connection.getresponse()
    content = response.read()
    connection.close()
    return response.status, json.loads(content) if content else None


def test_m3_r06_real_localhost_http_holds_then_releases_seat(
    database, insert_order, m1_uvicorn_server, monkeypatch,
):
    identity = {"id": 3}
    application = m1_uvicorn_server["app"]
    application.dependency_overrides[authenticated_reporter] = lambda: identity["id"]
    base_url = m1_uvicorn_server["base_url"]
    token = m1_uvicorn_server["token"]

    with connect_database(database) as db:
        db.executemany(
            "INSERT INTO app_user (id, username, password_hash, display_name) "
            "VALUES (?, ?, 'test-only', ?)",
            [(3, "http_repairer", "维修员"), (4, "http_dispatcher", "派单员")],
        )
        db.execute("INSERT INTO user_role SELECT 1, id FROM role WHERE code = 'student'")
        db.execute("INSERT INTO user_role SELECT 3, id FROM role WHERE code = 'repairer'")
        db.execute("INSERT INTO user_role SELECT 4, id FROM role WHERE code = 'admin'")
        db.execute(
            "INSERT INTO seat (id, room_id, label, location, has_power) "
            "VALUES (101, 10, 'A-01', '窗边', 1)"
        )
        order_id = insert_order(
            db, reporter_id=1, room_id=10, seat_id=101, status="ASSIGNED",
            assigned_to=3, assigned_by=4, assigned_at="2026-12-06T01:00:00Z",
        )
        legacy_order_id = insert_order(
            db, reporter_id=1, room_id=10, status="PENDING_ACCEPTANCE",
            assigned_to=3, assigned_by=4, assigned_at="2026-12-05T01:00:00Z",
            started_at="2026-12-05T02:00:00Z", completed_at="2026-12-05T03:00:00Z",
        )

    order_path = f"/m3/work-orders/{order_id}"
    start_path = f"{order_path}/start"
    complete_path = f"{order_path}/complete"
    accept_path = f"{order_path}/accept"

    # A missing/invalid integration secret fails closed before M3 starts the repair.
    monkeypatch.setenv("CAMPUS_M1_MAINTENANCE_TOKEN", "too-short")
    failed_start = _request(base_url, "POST", start_path, {})
    assert failed_start[0] == 503
    assert get_repair_order(database, order_id)["status"] == "ASSIGNED"
    with connect_database(database, read_only=True) as db:
        assert db.execute(
            "SELECT COUNT(*) FROM m1_maintenance_hold WHERE order_id = ?", (order_id,),
        ).fetchone()[0] == 0

    # A deliberately unusable global proxy proves loopback calls bypass it.
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("NO_PROXY", "")
    monkeypatch.setenv("no_proxy", "")
    monkeypatch.setenv("CAMPUS_M1_MAINTENANCE_TOKEN", token)
    started = _request(base_url, "POST", start_path, {})
    assert started[0] == 200 and started[1]["status"] == "IN_REPAIR"
    assert get_repair_order(database, order_id)["status"] == "IN_REPAIR"
    with connect_database(database, read_only=True) as db:
        hold = db.execute(
            "SELECT room_id, seat_id, released_at FROM m1_maintenance_hold WHERE order_id = ?",
            (order_id,),
        ).fetchone()
        assert tuple(hold) == (10, 101, None)
        held_at = db.execute(
            "SELECT held_at FROM m1_maintenance_hold WHERE order_id = ?", (order_id,),
        ).fetchone()[0]

    # M3 重放开始请求时，M1 复用同一工单记录和首次占用时间。
    retried_start = _request(base_url, "POST", start_path, {})
    assert retried_start == started
    with connect_database(database, read_only=True) as db:
        assert db.execute(
            "SELECT COUNT(*) FROM m1_maintenance_hold WHERE order_id = ?", (order_id,),
        ).fetchone()[0] == 1
        assert db.execute(
            "SELECT held_at FROM m1_maintenance_hold WHERE order_id = ?", (order_id,),
        ).fetchone()[0] == held_at

    start_at = (datetime.now(timezone.utc) + timedelta(days=10)).replace(
        minute=0, second=0, microsecond=0,
    )
    query = "/m1/rooms/10/available-seats?" + urlencode({
        "start_at": start_at.isoformat(),
        "end_at": (start_at + timedelta(hours=1)).isoformat(),
    })
    assert _request(base_url, "GET", query)[1] == []

    # Completion and reporter rejection leave the M1 hold in place.
    complete = _request(base_url, "POST", complete_path, {})
    assert complete[0] == 200 and complete[1]["status"] == "PENDING_ACCEPTANCE"
    identity["id"] = 1
    rejected = _request(base_url, "POST", f"{order_path}/reject", {})
    assert rejected[0] == 200 and rejected[1]["status"] == "IN_REPAIR"
    with connect_database(database, read_only=True) as db:
        assert db.execute(
            "SELECT released_at FROM m1_maintenance_hold WHERE order_id = ?", (order_id,),
        ).fetchone()[0] is None

    identity["id"] = 3
    assert _request(base_url, "POST", complete_path, {})[1]["status"] == "PENDING_ACCEPTANCE"

    # DONE commits first; if release cannot be authorized, an identical retry releases it.
    identity["id"] = 1
    monkeypatch.setenv("CAMPUS_M1_MAINTENANCE_TOKEN", "too-short")
    failed_release = _request(base_url, "POST", accept_path, {"rating": 5})
    assert failed_release[0] == 503
    saved_done = get_repair_order(database, order_id)
    assert saved_done["status"] == "DONE" and saved_done["rating"] == 5
    with connect_database(database, read_only=True) as db:
        assert db.execute(
            "SELECT released_at FROM m1_maintenance_hold WHERE order_id = ?", (order_id,),
        ).fetchone()[0] is None

    monkeypatch.setenv("CAMPUS_M1_MAINTENANCE_TOKEN", token)
    accepted = _request(base_url, "POST", accept_path, {"rating": 5})
    assert accepted[0] == 200 and accepted[1]["status"] == "DONE"
    assert accepted[1]["accepted_at"] == saved_done["accepted_at"]
    with connect_database(database, read_only=True) as db:
        released_at = db.execute(
            "SELECT released_at FROM m1_maintenance_hold WHERE order_id = ?", (order_id,),
        ).fetchone()[0]
        assert released_at is not None
    assert _request(base_url, "GET", query)[1] == [101]

    # A repeated successful acceptance is idempotent and preserves first release time.
    repeated = _request(base_url, "POST", accept_path, {"rating": 5})
    assert repeated[0] == 200 and repeated[1] == accepted[1]
    with connect_database(database, read_only=True) as db:
        assert db.execute(
            "SELECT released_at FROM m1_maintenance_hold WHERE order_id = ?", (order_id,),
        ).fetchone()[0] == released_at

    # Upgrade-era DONE transitions have no M1 hold; DELETE 404 is an idempotent release.
    legacy_accepted = _request(
        base_url, "POST", f"/m3/work-orders/{legacy_order_id}/accept", {"rating": None},
    )
    assert legacy_accepted[0] == 200 and legacy_accepted[1]["status"] == "DONE"


def test_m3_r06_room_level_repair_unlists_whole_room_through_acceptance_cycle(
    database, insert_order, m1_uvicorn_server,
):
    """整室维修在维修中、待验收、驳回返修期间一直下架，验收 DONE 后恢复。"""
    application = m1_uvicorn_server["app"]
    base_url = m1_uvicorn_server["base_url"]
    token = m1_uvicorn_server["token"]
    identity = {"id": 3}
    application.dependency_overrides[authenticated_reporter] = lambda: identity["id"]

    with connect_database(database) as db:
        db.executemany(
            "INSERT INTO app_user (id, username, password_hash, display_name) "
            "VALUES (?, ?, 'test-only', ?)",
            [(3, "room_repairer", "维修员"), (4, "room_dispatcher", "派单员")],
        )
        db.execute("INSERT INTO user_role SELECT 1, id FROM role WHERE code = 'student'")
        db.execute("INSERT INTO user_role SELECT 3, id FROM role WHERE code = 'repairer'")
        db.execute("INSERT INTO user_role SELECT 4, id FROM role WHERE code = 'admin'")
        db.executemany(
            "INSERT INTO seat (id, room_id, label, location, has_power) "
            "VALUES (?, 10, ?, '窗边', 1)",
            [(101, "01"), (102, "02")],
        )
        order_id = insert_order(
            db, reporter_id=1, room_id=10, seat_id=None, status="ASSIGNED",
            assigned_to=3, assigned_by=4, assigned_at="2026-12-06T01:00:00Z",
        )

    order_path = f"/m3/work-orders/{order_id}"
    start_at = (datetime.now(timezone.utc) + timedelta(days=10)).replace(
        minute=0, second=0, microsecond=0,
    )
    query = "/m1/rooms/10/available-seats?" + urlencode({
        "start_at": start_at.isoformat(),
        "end_at": (start_at + timedelta(hours=1)).isoformat(),
    })
    assert _request(base_url, "GET", query)[1] == [101, 102]

    started = _request(base_url, "POST", f"{order_path}/start", {})
    assert started[0] == 200 and started[1]["status"] == "IN_REPAIR"
    assert _request(base_url, "GET", query)[1] == []

    completed = _request(base_url, "POST", f"{order_path}/complete", {})
    assert completed[0] == 200 and completed[1]["status"] == "PENDING_ACCEPTANCE"
    assert _request(base_url, "GET", query)[1] == []

    identity["id"] = 1
    rejected = _request(base_url, "POST", f"{order_path}/reject", {})
    assert rejected[0] == 200 and rejected[1]["status"] == "IN_REPAIR"
    assert _request(base_url, "GET", query)[1] == []

    identity["id"] = 3
    assert _request(base_url, "POST", f"{order_path}/complete", {})[1]["status"] == "PENDING_ACCEPTANCE"
    assert _request(base_url, "GET", query)[1] == []

    identity["id"] = 1
    accepted = _request(base_url, "POST", f"{order_path}/accept", {"rating": None})
    assert accepted[0] == 200 and accepted[1]["status"] == "DONE"
    assert _request(base_url, "GET", query)[1] == [101, 102]
    with connect_database(database, read_only=True) as db:
        assert db.execute("SELECT room_id, seat_id, released_at FROM m1_maintenance_hold").fetchall()[-1][2] is not None
        assert db.execute("SELECT seat_id FROM m1_maintenance_hold").fetchall()[-1][0] is None

    # 单座报修只下架指定座位，同室其他座位仍可预约。
    with connect_database(database) as db:
        seat_order_id = insert_order(
            db, reporter_id=1, room_id=10, seat_id=101, status="ASSIGNED",
            assigned_to=3, assigned_by=4, assigned_at="2026-12-07T01:00:00Z",
        )
    identity["id"] = 3
    seat_started = _request(base_url, "POST", f"/m3/work-orders/{seat_order_id}/start", {})
    assert seat_started[0] == 200 and seat_started[1]["status"] == "IN_REPAIR"
    assert _request(base_url, "GET", query)[1] == [102]
