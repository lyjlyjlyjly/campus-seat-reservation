"""D-R03 楼宇、院系、房间和座位主数据读写。"""

import sqlite3
from typing import Any


class SpaceError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def _dict(row: sqlite3.Row | None, message: str) -> dict[str, Any]:
    if row is None:
        raise SpaceError(404, message)
    return dict(row)


def _seat_dict(row: sqlite3.Row | None) -> dict[str, Any]:
    data = _dict(row, "座位不存在")
    data["has_power"] = bool(data["has_power"])
    return data


def list_buildings(db: sqlite3.Connection, include_inactive: bool = True) -> list[dict]:
    where = "" if include_inactive else "WHERE is_active = 1"
    return [
        dict(row)
        for row in db.execute(
            f"SELECT id, code, name, is_active FROM building {where} ORDER BY code, id"
        )
    ]


def get_building(db: sqlite3.Connection, building_id: int) -> dict:
    row = db.execute(
        "SELECT id, code, name, is_active FROM building WHERE id = ?", (building_id,)
    ).fetchone()
    return _dict(row, "楼宇不存在")


def create_building(db: sqlite3.Connection, code: str, name: str) -> dict:
    cursor = db.execute("INSERT INTO building (code, name) VALUES (?, ?)", (code, name))
    return get_building(db, cursor.lastrowid)


def update_building(db: sqlite3.Connection, building_id: int, values: dict) -> dict:
    current = get_building(db, building_id)
    name = values.get("name", current["name"])
    is_active = values.get("is_active", bool(current["is_active"]))
    if is_active:
        db.execute(
            "UPDATE building SET name = ?, is_active = 1 WHERE id = ?",
            (name, building_id),
        )
    else:
        active_rooms = db.execute(
            "SELECT 1 FROM room WHERE building_id = ? AND is_active = 1 LIMIT 1",
            (building_id,),
        ).fetchone()
        if active_rooms:
            raise SpaceError(409, "楼宇仍有启用房间，请先停用或迁移房间")
        db.execute(
            "UPDATE building SET name = ?, is_active = 0 WHERE id = ?",
            (name, building_id),
        )
    return get_building(db, building_id)


def deactivate_building(db: sqlite3.Connection, building_id: int) -> None:
    update_building(db, building_id, {"is_active": False})


def list_departments(db: sqlite3.Connection, include_inactive: bool = True) -> list[dict]:
    where = "" if include_inactive else "WHERE is_active = 1"
    return [
        dict(row)
        for row in db.execute(
            f"SELECT code, name, is_active FROM department {where} ORDER BY code"
        )
    ]


def get_department(db: sqlite3.Connection, code: str) -> dict:
    row = db.execute(
        "SELECT code, name, is_active FROM department WHERE code = ?", (code,)
    ).fetchone()
    return _dict(row, "院系不存在")


def create_department(db: sqlite3.Connection, code: str, name: str) -> dict:
    db.execute("INSERT INTO department (code, name) VALUES (?, ?)", (code, name))
    return get_department(db, code)


def update_department(db: sqlite3.Connection, code: str, values: dict) -> dict:
    current = get_department(db, code)
    name = values.get("name", current["name"])
    is_active = values.get("is_active", bool(current["is_active"]))
    if is_active:
        db.execute("UPDATE department SET name = ?, is_active = 1 WHERE code = ?", (name, code))
    else:
        active_rooms = db.execute(
            """SELECT 1 FROM room
               WHERE department_code = ? AND is_active = 1 LIMIT 1""",
            (code,),
        ).fetchone()
        if active_rooms:
            raise SpaceError(409, "院系仍有启用房间，请先停用或迁移房间")
        db.execute("UPDATE department SET name = ?, is_active = 0 WHERE code = ?", (name, code))
    return get_department(db, code)


def deactivate_department(db: sqlite3.Connection, code: str) -> None:
    update_department(db, code, {"is_active": False})


def _check_room_parents(
    db: sqlite3.Connection,
    building_id: int | None,
    department_code: str | None,
    *,
    require_building: bool,
    existing_building_id: int | None = None,
    existing_department_code: str | None = None,
) -> None:
    if building_id is None and require_building:
        raise SpaceError(422, "新房间必须选择楼宇")
    if building_id is not None:
        building = db.execute(
            "SELECT is_active FROM building WHERE id = ?", (building_id,)
        ).fetchone()
        if building is None:
            raise SpaceError(404, "楼宇不存在")
        if not building["is_active"] and building_id != existing_building_id:
            raise SpaceError(409, "不能把房间归属到已停用楼宇")
    if department_code is not None:
        department = db.execute(
            "SELECT is_active FROM department WHERE code = ?", (department_code,)
        ).fetchone()
        if department is None:
            raise SpaceError(404, "院系不存在")
        if not department["is_active"] and department_code != existing_department_code:
            raise SpaceError(409, "不能把房间归属到已停用院系")


def list_rooms(db: sqlite3.Connection, include_inactive: bool = True) -> list[dict]:
    where = "" if include_inactive else "WHERE room.is_active = 1"
    return [
        dict(row)
        for row in db.execute(
            f"""SELECT room.id, room.name, room.capacity, room.is_active,
                       room.building_id, building.code AS building_code,
                       building.name AS building_name, room.room_type,
                       room.department_code, department.name AS department_name
                FROM room
                LEFT JOIN building ON building.id = room.building_id
                LEFT JOIN department ON department.code = room.department_code
                {where}
                ORDER BY room.name COLLATE NOCASE, room.id"""
        )
    ]


def get_room(db: sqlite3.Connection, room_id: int) -> dict:
    row = db.execute(
        """SELECT room.id, room.name, room.capacity, room.is_active,
                  room.building_id, building.code AS building_code,
                  building.name AS building_name, room.room_type,
                  room.department_code, department.name AS department_name
           FROM room
           LEFT JOIN building ON building.id = room.building_id
           LEFT JOIN department ON department.code = room.department_code
           WHERE room.id = ?""",
        (room_id,),
    ).fetchone()
    return _dict(row, "房间不存在")


def create_room(
    db: sqlite3.Connection,
    *,
    name: str,
    capacity: int,
    building_id: int,
    room_type: str,
    department_code: str | None,
) -> dict:
    _check_room_parents(db, building_id, department_code, require_building=True)
    cursor = db.execute(
        """INSERT INTO room (name, capacity, building_id, room_type, department_code)
           VALUES (?, ?, ?, ?, ?)""",
        (name, capacity, building_id, room_type, department_code),
    )
    return get_room(db, cursor.lastrowid)


def update_room(db: sqlite3.Connection, room_id: int, values: dict) -> dict:
    current = get_room(db, room_id)
    name = values.get("name", current["name"])
    capacity = values.get("capacity", current["capacity"])
    building_id = values.get("building_id", current["building_id"])
    room_type = values.get("room_type", current["room_type"])
    department_code = values.get("department_code", current["department_code"])
    is_active = values.get("is_active", bool(current["is_active"]))
    _check_room_parents(
        db,
        building_id,
        department_code,
        require_building=False,
        existing_building_id=current["building_id"],
        existing_department_code=current["department_code"],
    )
    db.execute(
        """UPDATE room SET name = ?, capacity = ?, building_id = ?, room_type = ?,
                  department_code = ?, is_active = ? WHERE id = ?""",
        (name, capacity, building_id, room_type, department_code, int(is_active), room_id),
    )
    return get_room(db, room_id)


def deactivate_room(db: sqlite3.Connection, room_id: int) -> None:
    get_room(db, room_id)
    db.execute("UPDATE room SET is_active = 0 WHERE id = ?", (room_id,))


def list_seats(db: sqlite3.Connection, include_inactive: bool = True) -> list[dict]:
    where = "" if include_inactive else "WHERE seat.is_active = 1"
    return [
        _seat_dict(row)
        for row in db.execute(
            f"""SELECT seat.id, seat.room_id, room.name AS room_name,
                       seat.label, seat.location, seat.has_power, seat.is_active
                FROM seat JOIN room ON room.id = seat.room_id
                {where}
                ORDER BY room.name COLLATE NOCASE, seat.label COLLATE NOCASE, seat.id"""
        )
    ]


def get_seat(db: sqlite3.Connection, seat_id: int) -> dict:
    row = db.execute(
        """SELECT seat.id, seat.room_id, room.name AS room_name,
                  seat.label, seat.location, seat.has_power, seat.is_active
           FROM seat JOIN room ON room.id = seat.room_id
           WHERE seat.id = ?""",
        (seat_id,),
    ).fetchone()
    return _seat_dict(row)


def create_seat(
    db: sqlite3.Connection, *, room_id: int, label: str, location: str, has_power: bool
) -> dict:
    room = db.execute("SELECT is_active FROM room WHERE id = ?", (room_id,)).fetchone()
    if room is None:
        raise SpaceError(404, "房间不存在")
    if not room["is_active"]:
        raise SpaceError(409, "不能在已停用房间中新增座位")
    cursor = db.execute(
        "INSERT INTO seat (room_id, label, location, has_power) VALUES (?, ?, ?, ?)",
        (room_id, label, location, int(has_power)),
    )
    return get_seat(db, cursor.lastrowid)


def update_seat(db: sqlite3.Connection, seat_id: int, values: dict) -> dict:
    current = get_seat(db, seat_id)
    label = values.get("label", current["label"])
    location = values.get("location", current["location"])
    has_power = values.get("has_power", bool(current["has_power"]))
    is_active = values.get("is_active", bool(current["is_active"]))
    if is_active:
        room = db.execute(
            "SELECT is_active FROM room WHERE id = ?", (current["room_id"],)
        ).fetchone()
        if room is None or not room["is_active"]:
            raise SpaceError(409, "不能在已停用房间中启用座位")
    db.execute(
        """UPDATE seat SET label = ?, location = ?, has_power = ?, is_active = ?
           WHERE id = ?""",
        (label, location, int(has_power), int(is_active), seat_id),
    )
    return get_seat(db, seat_id)


def deactivate_seat(db: sqlite3.Connection, seat_id: int) -> None:
    get_seat(db, seat_id)
    db.execute("UPDATE seat SET is_active = 0 WHERE id = ?", (seat_id,))
