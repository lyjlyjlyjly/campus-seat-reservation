from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.bootstrap import SEED_PATH, initialize_database
from app.common.config import Settings
from app.common.db import connect_database
from app.d.spaces.adapter import SpacesAdapter
from app.d.spaces.router import router
from app.main import create_app


@pytest.fixture
def spaces_client(seeded_settings: Settings):
    application = create_app(seeded_settings)
    application.include_router(router, prefix="/d/spaces")
    with TestClient(application) as client:
        yield client


def _login(client: TestClient, username: str, password: str) -> None:
    response = client.post(
        "/m2/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text


def test_d_r03_requires_login_and_admin_for_space_management(spaces_client):
    assert spaces_client.get("/d/spaces/buildings").status_code == 401
    assert spaces_client.get("/d/spaces/admin").status_code == 401

    _login(spaces_client, "student01", "Student#2026")
    denied = spaces_client.post(
        "/d/spaces/buildings", json={"code": "LIBRARY", "name": "图书馆"}
    )
    assert denied.status_code == 403
    assert spaces_client.get("/d/spaces/admin").status_code == 403
    assert spaces_client.get("/d/spaces/buildings").status_code == 200
    assert all(item["code"] != "LIBRARY" for item in spaces_client.get(
        "/d/spaces/buildings"
    ).json()["items"])


def test_d_r03_building_department_room_and_seat_crud_preserves_records(spaces_client):
    _login(spaces_client, "admin01", "Admin#2026")
    admin_page = spaces_client.get("/d/spaces/admin")
    assert admin_page.status_code == 200
    assert "/assets/d/spaces/spaces.css" in admin_page.text
    assert "/assets/d/spaces/spaces.js" in admin_page.text

    building = spaces_client.post(
        "/d/spaces/buildings", json={"code": "WEST", "name": "西区楼"}
    )
    assert building.status_code == 201, building.text
    building = building.json()
    assert spaces_client.get(f"/d/spaces/buildings/{building['id']}").json() == building
    renamed_building = spaces_client.put(
        f"/d/spaces/buildings/{building['id']}", json={"name": "西区综合楼"}
    )
    assert renamed_building.status_code == 200
    assert renamed_building.json()["name"] == "西区综合楼"

    department = spaces_client.post(
        "/d/spaces/departments", json={"code": "WEST_DEPT", "name": "西区院系"}
    )
    assert department.status_code == 201, department.text
    department = department.json()

    room = spaces_client.post(
        "/d/spaces/rooms",
        json={
            "name": "W101",
            "capacity": 36,
            "building_id": building["id"],
            "room_type": "STUDY_ROOM",
            "department_code": department["code"],
        },
    )
    assert room.status_code == 201, room.text
    room = room.json()
    assert room["building_name"] == "西区综合楼"
    assert room["department_name"] == "西区院系"
    assert spaces_client.get(f"/d/spaces/rooms/{room['id']}").json() == room
    changed_room = spaces_client.put(
        f"/d/spaces/rooms/{room['id']}", json={"capacity": 40}
    )
    assert changed_room.status_code == 200
    assert changed_room.json()["capacity"] == 40

    seat = spaces_client.post(
        "/d/spaces/seats",
        json={
            "room_id": room["id"],
            "label": "S-01",
            "location": "第1排左侧",
            "has_power": False,
        },
    )
    assert seat.status_code == 201, seat.text
    seat = seat.json()
    assert spaces_client.get(f"/d/spaces/seats/{seat['id']}").json() == seat
    changed_seat = spaces_client.put(
        f"/d/spaces/seats/{seat['id']}",
        json={"location": "第1排靠窗", "has_power": True},
    )
    assert changed_seat.status_code == 200
    assert changed_seat.json()["has_power"] is True

    assert spaces_client.delete(f"/d/spaces/buildings/{building['id']}").status_code == 409
    assert spaces_client.delete(f"/d/spaces/departments/{department['code']}").status_code == 409
    assert spaces_client.delete(f"/d/spaces/seats/{seat['id']}").status_code == 204
    inactive_seat = spaces_client.get(f"/d/spaces/seats/{seat['id']}").json()
    assert inactive_seat["is_active"] == 0
    assert spaces_client.delete(f"/d/spaces/rooms/{room['id']}").status_code == 204
    assert spaces_client.delete(f"/d/spaces/departments/{department['code']}").status_code == 204
    assert spaces_client.delete(f"/d/spaces/buildings/{building['id']}").status_code == 204
    preserved_room = spaces_client.put(
        f"/d/spaces/rooms/{room['id']}", json={"capacity": 42}
    )
    assert preserved_room.status_code == 200, preserved_room.text
    assert preserved_room.json()["building_id"] == building["id"]
    assert preserved_room.json()["department_code"] == department["code"]
    assert preserved_room.json()["capacity"] == 42

    with connect_database(spaces_client.app.state.settings.database_path, read_only=True) as db:
        assert db.execute("SELECT id FROM room WHERE id = ?", (room["id"],)).fetchone()
        assert db.execute("SELECT id FROM seat WHERE id = ?", (seat["id"],)).fetchone()


def test_d_r03_validates_parents_duplicates_and_empty_updates(spaces_client):
    _login(spaces_client, "admin01", "Admin#2026")
    building = spaces_client.get("/d/spaces/buildings?include_inactive=false").json()["items"][0]
    created = spaces_client.post(
        "/d/spaces/rooms",
        json={
            "name": "CHECK-ROOM",
            "capacity": 24,
            "building_id": building["id"],
            "room_type": "STUDY_ROOM",
        },
    )
    assert created.status_code == 201, created.text
    room = created.json()
    assert spaces_client.post(
        "/d/spaces/rooms",
        json={
            "name": "CHECK-ROOM",
            "capacity": 24,
            "building_id": building["id"],
            "room_type": "STUDY_ROOM",
        },
    ).status_code == 409
    assert spaces_client.post(
        "/d/spaces/rooms",
        json={
            "name": "MISSING-PARENT",
            "capacity": 24,
            "building_id": 987654,
            "room_type": "STUDY_ROOM",
        },
    ).status_code == 404
    assert spaces_client.put(f"/d/spaces/rooms/{room['id']}", json={}).status_code == 422
    assert spaces_client.put(
        f"/d/spaces/rooms/{room['id']}", json={"capacity": None}
    ).status_code == 422


def test_d_r03_adapter_reads_real_master_data_and_fails_closed_for_inactive_seat(
    seeded_settings,
):
    adapter = SpacesAdapter()
    with connect_database(seeded_settings.database_path) as db:
        room_id = db.execute("SELECT id FROM room WHERE name = 'A101'").fetchone()[0]
        seats = adapter.seats(db, room_id)
        assert len(seats) == 12
        assert [seat.label for seat in seats] == [f"{number:02d}" for number in range(1, 13)]
        selected = seats[0]
        assert adapter.seat_ids(db, room_id)[0] == selected.id
        assert adapter.available(
            db,
            selected.id,
            datetime(2035, 1, 1, tzinfo=timezone.utc),
            datetime(2035, 1, 1, 1, tzinfo=timezone.utc),
        )
        building_id = db.execute(
            "SELECT building_id FROM room WHERE id = ?", (room_id,)
        ).fetchone()[0]
        db.execute("UPDATE building SET is_active = 0 WHERE id = ?", (building_id,))
        assert adapter.seat_ids(db, room_id) == []
        assert not adapter.available(
            db,
            selected.id,
            datetime(2035, 1, 1, tzinfo=timezone.utc),
            datetime(2035, 1, 1, 1, tzinfo=timezone.utc),
        )
        db.execute("UPDATE building SET is_active = 1 WHERE id = ?", (building_id,))

        department_code = db.execute(
            "SELECT department_code FROM room WHERE id = ?", (room_id,)
        ).fetchone()[0]
        db.execute(
            "UPDATE department SET is_active = 0 WHERE code = ?", (department_code,)
        )
        assert not adapter.available(
            db,
            selected.id,
            datetime(2035, 1, 1, tzinfo=timezone.utc),
            datetime(2035, 1, 1, 1, tzinfo=timezone.utc),
        )
        db.execute(
            "UPDATE department SET is_active = 1 WHERE code = ?", (department_code,)
        )
        db.execute("UPDATE seat SET is_active = 0 WHERE id = ?", (selected.id,))
        assert selected.id not in adapter.seat_ids(db, room_id)
        assert not adapter.available(
            db,
            selected.id,
            datetime(2035, 1, 1, tzinfo=timezone.utc),
            datetime(2035, 1, 1, 1, tzinfo=timezone.utc),
        )


def test_d_r03_schema_and_seed_are_idempotent(seeded_settings):
    assert initialize_database(seeded_settings.database_path, seed_path=SEED_PATH) == 8
    assert initialize_database(seeded_settings.database_path, seed_path=SEED_PATH) == 8
    with connect_database(seeded_settings.database_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 8
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT COUNT(*) FROM building").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM department").fetchone()[0] == 3
        assert db.execute("SELECT COUNT(*) FROM seat").fetchone()[0] == 36
