from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException

from app.common.db import connect_database
from app.m3.identity import authenticated_reporter


def _seats(database):
    with connect_database(database) as connection:
        connection.execute("UPDATE room SET is_active=1 WHERE id=20")
        connection.executemany(
            """INSERT INTO seat (id, room_id, label, location, has_power, is_active)
               VALUES (?, ?, ?, ?, ?, ?)""",
            [
                (101, 10, "A-01", "北侧第一排", 1, 1),
                (102, 10, "A-02", "<img src=x onerror=alert(1)>", 0, 0),
                (201, 20, "B-01", "南侧第二排", 0, 1),
            ],
        )


def _order_count(database):
    with connect_database(database, read_only=True) as connection:
        return connection.execute("SELECT COUNT(*) FROM repair_order").fetchone()[0]


def test_m3_r01_active_seat_lookup_uses_authenticated_report_permission(report_client, report_database):
    _seats(report_database)
    response = report_client.get("/m3/rooms/10/seats")
    assert response.status_code == 200
    assert response.json() == {
        "items": [{"id": 101, "label": "A-01", "location": "北侧第一排", "has_power": True}]
    }
    assert report_client.get("/m3/rooms/20/seats").json() == {
        "items": [{"id": 201, "label": "B-01", "location": "南侧第二排", "has_power": False}]
    }


def test_m3_r01_seat_lookup_and_creation_reject_missing_identity_or_permission(
    report_app, report_client, report_database
):
    _seats(report_database)

    def unauthenticated():
        raise HTTPException(401, "private authentication detail")

    report_app.dependency_overrides[authenticated_reporter] = unauthenticated
    response = report_client.get("/m3/rooms/10/seats")
    assert response.status_code == 401
    assert "private authentication detail" not in response.text
    report_app.dependency_overrides[authenticated_reporter] = lambda: 1

    with connect_database(report_database) as connection:
        connection.execute(
            """DELETE FROM role_permission
               WHERE role_id=(SELECT id FROM role WHERE code='student')
                 AND permission_id=(SELECT id FROM permission WHERE code='repair:report')"""
        )
    assert report_client.get("/m3/rooms/10/seats").status_code == 403
    response = report_client.post("/m3/work-orders", json={
        "room_id": 10, "seat_id": 101, "fault_type": "OTHER", "description": "座位灯损坏",
    })
    assert response.status_code == 403
    assert _order_count(report_database) == 0


def test_m3_r01_seat_report_persists_location_and_returns_it_to_readers(
    report_client, report_database
):
    _seats(report_database)
    response = report_client.post("/m3/work-orders", json={
        "room_id": 10, "seat_id": 101, "fault_type": "ELECTRICAL", "description": "灯管闪烁",
    })
    assert response.status_code == 201
    created = response.json()
    assert created["status"] == "REPORTED"
    assert created["seat_id"] == 101
    assert created["seat_label"] == "A-01"
    assert created["seat_location"] == "北侧第一排"

    listed = report_client.get("/m3/work-orders").json()["items"][0]
    assert (listed["seat_id"], listed["seat_label"], listed["seat_location"]) == (
        101, "A-01", "北侧第一排",
    )
    detail = report_client.get(f"/m3/work-orders/{created['id']}").json()
    assert (detail["seat_id"], detail["seat_label"], detail["seat_location"]) == (
        101, "A-01", "北侧第一排",
    )


def test_m3_r01_room_level_report_remains_compatible_and_has_null_seat(report_client):
    response = report_client.post("/m3/work-orders", json={
        "room_id": 10, "fault_type": "OTHER", "description": "整间教室照明异常",
    })
    assert response.status_code == 201
    assert response.json()["seat_id"] is None
    assert response.json()["seat_label"] is None
    assert response.json()["seat_location"] is None


def test_m3_r01_unknown_disabled_or_other_room_seats_are_rejected_without_insert(
    report_client, report_database
):
    _seats(report_database)
    before = _order_count(report_database)
    for seat_id in (9999, 102, 201, 2**80):
        response = report_client.post("/m3/work-orders", json={
            "room_id": 10, "seat_id": seat_id, "fault_type": "OTHER", "description": "座位故障",
        })
        assert response.status_code == 422
        assert response.json()["error"] == "unknown_seat"
        assert _order_count(report_database) == before

