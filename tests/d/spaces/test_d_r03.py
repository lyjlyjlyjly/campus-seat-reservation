from datetime import datetime, timezone
import shutil
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.bootstrap import (
    MIGRATIONS_DIR,
    SEED_PATH,
    find_migrations,
    initialize_database,
)
from app.common.config import Settings
from app.common.db import connect_database
from app.d.spaces.adapter import SpacesAdapter
from app.d.spaces.router import router
from app.main import create_app


LATEST_SCHEMA_VERSION = len(find_migrations(MIGRATIONS_DIR))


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


def test_m1_r01_department_adapter_limits_rooms_and_seats(seeded_settings):
    adapter = SpacesAdapter()
    with connect_database(seeded_settings.database_path) as db:
        room_by_name = {
            row["name"]: row["id"]
            for row in db.execute("SELECT id, name FROM room")
        }
        seat_by_room = {
            name: db.execute(
                "SELECT id FROM seat WHERE room_id = ? ORDER BY id LIMIT 1",
                (room_id,),
            ).fetchone()["id"]
            for name, room_id in room_by_name.items()
        }

        assert [room.name for room in adapter.rooms(db, None)] == ["B201"]
        assert [room.name for room in adapter.rooms(db, "SCIENCE")] == [
            "A101", "B201"
        ]
        assert [room.name for room in adapter.rooms(db, "HUMANITIES")] == [
            "A102", "B201"
        ]
        assert [room.name for room in adapter.rooms(db, "UNKNOWN")] == ["B201"]
        assert adapter.room_accessible(db, room_by_name["A101"], "SCIENCE")
        assert not adapter.room_accessible(db, room_by_name["A101"], "HUMANITIES")
        assert adapter.room_accessible(db, room_by_name["B201"], None)
        assert adapter.seat_accessible(db, seat_by_room["A101"], "SCIENCE")
        assert not adapter.seat_accessible(
            db, seat_by_room["A101"], "HUMANITIES"
        )
        assert adapter.seat_accessible(db, seat_by_room["B201"], None)

        db.execute("UPDATE department SET is_active = 0 WHERE code = 'SCIENCE'")
        assert [room.name for room in adapter.rooms(db, "SCIENCE")] == ["B201"]
        assert not adapter.room_accessible(db, room_by_name["A101"], "SCIENCE")
        assert not adapter.seat_accessible(db, seat_by_room["A101"], "SCIENCE")
        db.execute("UPDATE department SET is_active = 1 WHERE code = 'SCIENCE'")

        building_id = db.execute(
            "SELECT building_id FROM room WHERE id = ?", (room_by_name["A101"],)
        ).fetchone()["building_id"]
        db.execute("UPDATE building SET is_active = 0 WHERE id = ?", (building_id,))
        assert [room.name for room in adapter.rooms(db, "SCIENCE")] == ["B201"]
        assert not adapter.room_accessible(db, room_by_name["A101"], "SCIENCE")
        assert not adapter.seat_accessible(db, seat_by_room["A101"], "SCIENCE")
        db.execute("UPDATE building SET is_active = 1 WHERE id = ?", (building_id,))

        db.execute("UPDATE seat SET is_active = 0 WHERE id = ?", (seat_by_room["A101"],))
        assert not adapter.seat_accessible(db, seat_by_room["A101"], "SCIENCE")


def test_d_r03_v9_preserves_v8_users_and_reservations_and_adds_optional_scope(
    tmp_path,
):
    database = tmp_path / "v8-upgrade.sqlite3"
    v8_migrations = tmp_path / "v8-migrations"
    v8_migrations.mkdir()
    for version in range(1, 9):
        source = next(MIGRATIONS_DIR.glob(f"V{version}__*.sql"))
        shutil.copyfile(source, v8_migrations / source.name)

    assert initialize_database(database, migrations_dir=v8_migrations) == 8
    with connect_database(database) as db:
        db.execute(
            "INSERT INTO app_user (id, username, password_hash, display_name) "
            "VALUES (81, 'legacy-user', 'test-only', '旧账号')"
        )
        db.execute("INSERT INTO room (id, name, capacity) VALUES (82, '旧教室', 20)")
        db.execute(
            "INSERT INTO reservation (id, user_id, seat_id, start_at, end_at) "
            "VALUES (83, 81, 9001, '2026-12-07T01:00:00Z', '2026-12-07T02:00:00Z')"
        )

    assert initialize_database(database) == LATEST_SCHEMA_VERSION
    with connect_database(database) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == LATEST_SCHEMA_VERSION
        user = db.execute(
            "SELECT username, department_code FROM app_user WHERE id = 81"
        ).fetchone()
        reservation = db.execute(
            "SELECT id, user_id, seat_id, status FROM reservation WHERE id = 83"
        ).fetchone()
        assert tuple(user) == ("legacy-user", None)
        assert tuple(reservation) == (83, 81, 9001, "BOOKED")
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []

        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO app_user (username, password_hash, display_name, department_code) "
                "VALUES ('unknown-department', 'test-only', '无效院系', 'NO_SUCH_DEPARTMENT')"
            )


def test_d_r03_schema_and_seed_are_idempotent(seeded_settings):
    assert (
        initialize_database(seeded_settings.database_path, seed_path=SEED_PATH)
        == LATEST_SCHEMA_VERSION
    )
    assert (
        initialize_database(seeded_settings.database_path, seed_path=SEED_PATH)
        == LATEST_SCHEMA_VERSION
    )
    with connect_database(seeded_settings.database_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == LATEST_SCHEMA_VERSION
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT COUNT(*) FROM building").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM department").fetchone()[0] == 3
        assert db.execute("SELECT COUNT(*) FROM seat").fetchone()[0] == 36
        assert [tuple(row) for row in db.execute(
            "SELECT username, department_code FROM app_user ORDER BY username"
        )] == [
            ("admin01", None),
            ("approver01", None),
            ("leader01", "HUMANITIES"),
            ("maint01", None),
            ("student01", "SCIENCE"),
            ("teacher01", "SCIENCE"),
        ]
