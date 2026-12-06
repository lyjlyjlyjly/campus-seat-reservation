"""读取共享 V1 中启用的房间。"""

from sqlite3 import Connection

from app.d.audit import record_event
from app.m1.reservations import ReservationError, Spaces, require_room_accessible


def list_rooms(
    db: Connection, spaces: Spaces | None = None, department_code: str | None = None,
) -> list[dict]:
    room_reader = getattr(spaces, "rooms", None)
    if callable(room_reader):
        return [
            {
                "id": room.id,
                "name": room.name,
                "capacity": room.capacity,
            }
            for room in room_reader(db, department_code)
        ]
    return [
        dict(row) for row in db.execute(
            "SELECT id, name, capacity FROM room WHERE is_active = 1 ORDER BY name, id"
        )
    ]


def room_detail(
    db: Connection, room_id: int, spaces: Spaces | None = None,
    department_code: str | None = None,
) -> dict:
    if spaces is not None:
        require_room_accessible(db, spaces, room_id, department_code)
    row = db.execute(
        "SELECT id, name, capacity FROM room WHERE is_active = 1 AND id = ?", (room_id,)
    ).fetchone()
    if row is None:
        raise ReservationError(404, "房间不存在或已停用")
    return dict(row)


def list_opening_hours(db: Connection, room_id: int) -> list[dict]:
    room_detail(db, room_id)
    return [
        dict(row) for row in db.execute(
            "SELECT weekday, open_hour, close_hour FROM m1_room_opening_hours "
            "WHERE room_id = ? ORDER BY weekday", (room_id,),
        )
    ]


def set_opening_hours(
    db: Connection, actor_user_id: int, room_id: int, weekday: int,
    open_hour: int, close_hour: int,
) -> dict:
    if close_hour < open_hour:
        raise ReservationError(422, "结束时间不能早于开始时间")
    db.execute("BEGIN IMMEDIATE")
    room_detail(db, room_id)
    db.execute(
        """INSERT INTO m1_room_opening_hours (room_id, weekday, open_hour, close_hour)
           VALUES (?, ?, ?, ?) ON CONFLICT(room_id, weekday) DO UPDATE
           SET open_hour = excluded.open_hour, close_hour = excluded.close_hour""",
        (room_id, weekday, open_hour, close_hour),
    )
    record_event(db, actor_user_id, "m1.opening_hours.set", "room", room_id)
    return {"weekday": weekday, "open_hour": open_hour, "close_hour": close_hour}


def clear_opening_hours(
    db: Connection, actor_user_id: int, room_id: int, weekday: int,
) -> None:
    db.execute("BEGIN IMMEDIATE")
    room_detail(db, room_id)
    db.execute(
        "DELETE FROM m1_room_opening_hours WHERE room_id = ? AND weekday = ?",
        (room_id, weekday),
    )
    record_event(db, actor_user_id, "m1.opening_hours.cleared", "room", room_id)
