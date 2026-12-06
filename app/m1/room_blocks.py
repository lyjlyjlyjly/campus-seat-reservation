"""M1 整教室占用（由 M2 审批链路经内部接口写入并保留追溯）。"""

from datetime import datetime, timezone
from sqlite3 import Connection

from app.m1 import maintenance
from app.m1.errors import ReservationError

_MAX_ID = 9223372036854775807


def _utc_text(value: datetime) -> str:
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def _validate_interval(start: datetime, end: datetime) -> tuple[str, str]:
    if start.utcoffset() is None or end.utcoffset() is None:
        raise ReservationError(422, "时间必须含时区")
    start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    if start.microsecond or end.microsecond:
        raise ReservationError(422, "时间精确到秒")
    if end <= start:
        raise ReservationError(422, "结束时间必须晚于开始时间")
    return _utc_text(start), _utc_text(end)


def _validate_id(value: int, label: str) -> None:
    if not 0 < value <= _MAX_ID:
        raise ReservationError(422, f"{label}无效")


def _record(row) -> dict:
    return {
        "id": row["id"],
        "room_id": row["room_id"],
        "start_at": row["start_at"],
        "end_at": row["end_at"],
        "source_module": row["source_module"],
        "source_type": row["source_type"],
        "source_id": row["source_id"],
        "status": row["status"],
        "created_at": row["created_at"],
        "released_at": row["released_at"],
    }


def _by_source(db: Connection, source_module: str, source_type: str, source_id: int):
    return db.execute(
        """SELECT * FROM m1_room_block
           WHERE source_module = ? AND source_type = ? AND source_id = ?""",
        (source_module, source_type, source_id),
    ).fetchone()


def active_rooms(
    db: Connection, start: datetime, end: datetime, room_id: int | None = None,
) -> set[int]:
    """返回指定半开区间内存在有效整教室占用的房间 ID 集合。"""
    start_text = _utc_text(start.astimezone(timezone.utc))
    end_text = _utc_text(end.astimezone(timezone.utc))
    query = """SELECT DISTINCT room_id FROM m1_room_block
               WHERE status = 'ACTIVE' AND start_at < ? AND end_at > ?"""
    params: tuple = (end_text, start_text)
    if room_id is not None:
        query += " AND room_id = ?"
        params = (end_text, start_text, room_id)
    rows = db.execute(query, params)
    return {row["room_id"] for row in rows}


def create_block(
    db: Connection,
    spaces,
    room_id: int,
    start: datetime,
    end: datetime,
    source_id: int,
    source_module: str = "M2",
    source_type: str = "ROOM_APPLICATION",
) -> tuple[dict, bool]:
    """在同一写事务边界内幂等创建整教室占用，遇预约或占用冲突返回 409。"""
    _validate_id(room_id, "房间编号")
    _validate_id(source_id, "来源编号")
    start_text, end_text = _validate_interval(start, end)
    db.execute("BEGIN IMMEDIATE")

    existing = _by_source(db, source_module, source_type, source_id)
    if existing is not None:
        if (existing["room_id"], existing["start_at"], existing["end_at"]) == (
            room_id, start_text, end_text,
        ):
            return _record(existing), False
        raise ReservationError(409, "来源引用已关联不同占用内容")

    if db.execute("SELECT 1 FROM room WHERE id = ?", (room_id,)).fetchone() is None:
        raise ReservationError(404, "房间不存在")

    if maintenance.active_rooms(db, room_id) or maintenance.active_seat_ids(db, room_id):
        raise ReservationError(409, "教室或座位正在维修，无法创建整教室占用")

    seat_ids = tuple(spaces.seat_ids(db, room_id))
    if seat_ids:
        placeholders = ", ".join("?" for _ in seat_ids)
        has_reservation = db.execute(
            f"""SELECT 1 FROM reservation
                WHERE seat_id IN ({placeholders})
                  AND status IN ('BOOKED', 'CHECKED_IN')
                  AND start_at < ? AND end_at > ?
                LIMIT 1""",
            (*seat_ids, end_text, start_text),
        ).fetchone()
        if has_reservation is not None:
            raise ReservationError(409, "该时段已有座位预约，无法创建整教室占用")

    has_block = db.execute(
        """SELECT 1 FROM m1_room_block
           WHERE room_id = ? AND status = 'ACTIVE'
             AND start_at < ? AND end_at > ?
           LIMIT 1""",
        (room_id, end_text, start_text),
    ).fetchone()
    if has_block is not None:
        raise ReservationError(409, "该时段已有其他整教室占用")

    cursor = db.execute(
        """INSERT INTO m1_room_block
               (room_id, start_at, end_at, source_module, source_type, source_id)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (room_id, start_text, end_text, source_module, source_type, source_id),
    )
    row = db.execute("SELECT * FROM m1_room_block WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return _record(row), True


def get_block(db: Connection, block_id: int) -> dict:
    """按占用 ID 查询整教室占用记录。"""
    _validate_id(block_id, "占用编号")
    row = db.execute("SELECT * FROM m1_room_block WHERE id = ?", (block_id,)).fetchone()
    if row is None:
        raise ReservationError(404, "教室占用记录不存在")
    return _record(row)


def get_block_by_source(db: Connection, source_id: int) -> dict:
    """按唯一的 M2 教室申请来源查询整教室占用记录。"""
    _validate_id(source_id, "来源编号")
    row = _by_source(db, "M2", "ROOM_APPLICATION", source_id)
    if row is None:
        raise ReservationError(404, "教室占用来源不存在")
    return _record(row)


def release_block(db: Connection, block_id: int) -> dict:
    """幂等释放整教室占用并保留来源与首次释放时间。"""
    _validate_id(block_id, "占用编号")
    db.execute("BEGIN IMMEDIATE")
    db.execute(
        """UPDATE m1_room_block
           SET status = 'RELEASED',
               released_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
           WHERE id = ? AND status = 'ACTIVE'""",
        (block_id,),
    )
    row = db.execute("SELECT * FROM m1_room_block WHERE id = ?", (block_id,)).fetchone()
    if row is None:
        raise ReservationError(404, "教室占用记录不存在")
    return _record(row)


def room_history(db: Connection, room_id: int) -> list[dict]:
    """查询指定教室的所有整教室占用历史（含已释放记录）。"""
    rows = db.execute(
        """SELECT * FROM m1_room_block WHERE room_id = ?
           ORDER BY created_at, id""",
        (room_id,),
    )
    return [_record(row) for row in rows]
