"""内部维修占用及历史。调用方负责验证工单及事件来源。"""

from sqlite3 import Connection

from app.m1.errors import ReservationError


def active_rooms(db: Connection, room_id: int | None = None) -> set[int]:
    """Return rooms with a room-wide active hold (seat_id is NULL)."""
    query = """SELECT DISTINCT room_id FROM m1_maintenance_hold
               WHERE released_at IS NULL AND seat_id IS NULL"""
    rows = db.execute(query) if room_id is None else db.execute(
        query + " AND room_id = ?", (room_id,),
    )
    return {row["room_id"] for row in rows}


def active_seat_ids(db: Connection, room_id: int | None = None) -> set[int]:
    """Return seats with an active seat-specific maintenance hold."""
    query = """SELECT seat_id FROM m1_maintenance_hold
               WHERE released_at IS NULL AND seat_id IS NOT NULL"""
    rows = db.execute(query) if room_id is None else db.execute(
        query + " AND room_id = ?", (room_id,),
    )
    return {row["seat_id"] for row in rows}


def seat_is_held(db: Connection, seat_id: int) -> bool:
    return db.execute(
        """SELECT 1 FROM m1_maintenance_hold
           WHERE seat_id = ? AND released_at IS NULL LIMIT 1""",
        (seat_id,),
    ).fetchone() is not None


def _hold(db: Connection, order_id: int):
    return db.execute(
        "SELECT * FROM m1_maintenance_hold WHERE order_id = ?", (order_id,)
    ).fetchone()


def _record(row) -> dict:
    return {
        "room_id": row["room_id"],
        "seat_id": row["seat_id"],
        "source_module": "M3",
        "source_id": row["order_id"],
        "held_at": row["held_at"],
        "released_at": row["released_at"],
    }


def create_hold(
    db: Connection, order_id: int, room_id: int, seat_id: int | None = None,
) -> tuple[dict, bool]:
    """幂等创建房间或座位维修占用，并保留每个工单来源记录。"""
    if not 0 < order_id <= 9223372036854775807:
        raise ReservationError(422, "工单编号无效")
    if not 0 < room_id <= 9223372036854775807:
        raise ReservationError(422, "房间编号无效")
    if seat_id is not None and not 0 < seat_id <= 9223372036854775807:
        raise ReservationError(422, "座位编号无效")
    db.execute("BEGIN IMMEDIATE")
    existing = _hold(db, order_id)
    if existing is not None:
        if (existing["room_id"], existing["seat_id"]) != (room_id, seat_id):
            raise ReservationError(409, "工单已关联其他维修位置")
        return _record(existing), False
    if db.execute("SELECT 1 FROM room WHERE id = ?", (room_id,)).fetchone() is None:
        raise ReservationError(404, "房间不存在")
    if seat_id is not None and db.execute(
        "SELECT 1 FROM seat WHERE id = ? AND room_id = ?", (seat_id, room_id),
    ).fetchone() is None:
        raise ReservationError(404, "座位不存在或不属于该房间")

    db.execute(
        "INSERT INTO m1_maintenance_hold (order_id, room_id, seat_id) VALUES (?, ?, ?)",
        (order_id, room_id, seat_id),
    )
    return _record(_hold(db, order_id)), True


def hold_room(db: Connection, order_id: int, room_id: int) -> dict:
    """兼容 M1 旧房间级调用；重放已释放工单不会重新下架。"""
    record, _created = create_hold(db, order_id, room_id)
    return record


def release_room(db: Connection, order_id: int) -> dict:
    """释放单个工单的锁，保留来源及首次恢复时间。"""
    if not 0 < order_id <= 9223372036854775807:
        raise ReservationError(422, "工单编号无效")
    db.execute("BEGIN IMMEDIATE")
    db.execute(
        """UPDATE m1_maintenance_hold SET released_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
           WHERE order_id = ? AND released_at IS NULL""",
        (order_id,),
    )
    row = _hold(db, order_id)
    if row is None:
        raise ReservationError(404, "未找到工单对应的下架记录")
    return _record(row)


def room_history(db: Connection, room_id: int) -> list[dict]:
    rows = db.execute(
        """SELECT * FROM m1_maintenance_hold WHERE room_id = ?
           ORDER BY held_at, order_id""",
        (room_id,),
    )
    return [_record(row) for row in rows]
