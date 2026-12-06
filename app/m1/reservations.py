"""自习座位预约规则及 M1 持久化。"""

import os
from datetime import datetime, timedelta, timezone
from sqlite3 import Connection
from typing import Iterable, Protocol

from app.m1 import maintenance, opening_hours, room_blocks
from app.m1.errors import ReservationError


class Spaces(Protocol):
    """M1 内部读取边界，由 D 适配器提供房间、座位和开放时段。"""

    def seat_ids(self, db: Connection, room_id: int) -> Iterable[int]: ...

    def available(
        self, db: Connection, seat_id: int, start: datetime, end: datetime
    ) -> bool: ...

    def room_accessible(
        self, db: Connection, room_id: int, department_code: str | None
    ) -> bool: ...

    def seat_accessible(
        self, db: Connection, seat_id: int, department_code: str | None
    ) -> bool: ...


def room_accessible(
    db: Connection, spaces: Spaces, room_id: int, department_code: str | None,
) -> bool:
    """通过 D adapter 检查房间范围；旧版测试 adapter 仅可用于无院系范围。"""
    checker = getattr(spaces, "room_accessible", None)
    if callable(checker):
        return bool(checker(db, room_id, department_code))
    return department_code is None


def seat_accessible(
    db: Connection, spaces: Spaces, seat_id: int, department_code: str | None,
) -> bool:
    """通过 D adapter 检查座位范围；有院系身份时缺少检查器则拒绝。"""
    checker = getattr(spaces, "seat_accessible", None)
    if callable(checker):
        return bool(checker(db, seat_id, department_code))
    return department_code is None


def require_room_accessible(
    db: Connection, spaces: Spaces, room_id: int, department_code: str | None,
) -> None:
    if not room_accessible(db, spaces, room_id, department_code):
        raise ReservationError(404, "房间不存在或已停用")


def interval(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    if start.utcoffset() is None or end.utcoffset() is None:
        raise ReservationError(422, "时间必须含时区")
    start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    if any(value.minute or value.second or value.microsecond for value in (start, end)):
        raise ReservationError(422, "请选择整点")
    configured_limit = os.environ.get("CAMPUS_M1_MAX_HOURS", "4")
    if configured_limit not in ("1", "2", "3", "4"):
        raise ReservationError(503, "预约时长配置无效，请联系管理员")
    max_hours = int(configured_limit)
    if not timedelta(hours=1) <= end - start <= timedelta(hours=max_hours):
        raise ReservationError(422, f"预约时长须为 1 至 {max_hours} 小时")
    if start <= datetime.now(timezone.utc):
        raise ReservationError(422, "预约开始时间必须在未来")
    return start, end


def utc_text(value: datetime) -> str:
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def occupied(db: Connection, seat_id: int, start: datetime, end: datetime) -> bool:
    return db.execute(
        """SELECT 1 FROM reservation
           WHERE seat_id = ? AND status IN ('BOOKED', 'CHECKED_IN')
             AND start_at < ? AND end_at > ? LIMIT 1""",
        (seat_id, utc_text(end), utc_text(start)),
    ).fetchone() is not None


def search(db: Connection, spaces: Spaces, room_id: int,
           start: datetime, end: datetime,
           department_code: str | None = None) -> list[int]:
    require_room_accessible(db, spaces, room_id, department_code)
    start, end = interval(start, end)
    db.execute("BEGIN")
    if (
        maintenance.active_rooms(db, room_id)
        or opening_hours.closed_rooms(db, start, end, room_id)
        or room_blocks.active_rooms(db, start, end, room_id)
    ):
        return []
    held_seats = maintenance.active_seat_ids(db, room_id)
    return [
        seat_id for seat_id in spaces.seat_ids(db, room_id)
        if seat_accessible(db, spaces, seat_id, department_code)
        if spaces.available(db, seat_id, start, end)
        and seat_id not in held_seats
        and not occupied(db, seat_id, start, end)
    ]


def _create_booking(
    db: Connection, spaces: Spaces, user_id: int, seat_id: int,
    start: datetime, end: datetime, department_code: str | None,
) -> dict:
    start, end = interval(start, end)
    if (
        not seat_accessible(db, spaces, seat_id, department_code)
        or not spaces.available(db, seat_id, start, end)
    ):
        raise ReservationError(409, "座位不可预约或时段超出开放时间")
    if any(seat_id in spaces.seat_ids(db, room_id) for room_id in maintenance.active_rooms(db)):
        raise ReservationError(409, "座位所在教室正在维修")
    if maintenance.seat_is_held(db, seat_id):
        raise ReservationError(409, "座位正在维修")
    if any(seat_id in spaces.seat_ids(db, room_id) for room_id in room_blocks.active_rooms(db, start, end)):
        raise ReservationError(409, "座位所在教室已被整借占用")
    if not opening_hours.seat_allowed(db, spaces, seat_id, start, end):
        raise ReservationError(409, "预约时段超出管理员设置的开放时间")
    if occupied(db, seat_id, start, end):
        raise ReservationError(409, "座位时段冲突")
    cursor = db.execute(
        "INSERT INTO reservation (user_id, seat_id, start_at, end_at) VALUES (?, ?, ?, ?)",
        (user_id, seat_id, utc_text(start), utc_text(end)),
    )
    reservation_id = cursor.lastrowid
    db.execute(
        "INSERT INTO reservation_status_history (reservation_id, status) VALUES (?, 'BOOKED')",
        (reservation_id,),
    )
    return detail(db, user_id, reservation_id)


def book(db: Connection, spaces: Spaces, user_id: int, seat_id: int,
         start: datetime, end: datetime,
         department_code: str | None = None) -> dict:
    db.execute("BEGIN IMMEDIATE")
    return _create_booking(db, spaces, user_id, seat_id, start, end, department_code)


def rebook(
    db: Connection, spaces: Spaces, user_id: int, reservation_id: int,
    start: datetime, end: datetime, department_code: str | None = None,
) -> dict:
    """从本人已开始或已结束的预约重新预约同一座位。"""
    db.execute("BEGIN IMMEDIATE")
    original = detail(db, user_id, reservation_id)
    if (
        original["status"] == "BOOKED"
        and original["start_at"] > utc_text(datetime.now(timezone.utc))
    ):
        raise ReservationError(409, "尚未开始的预约不能作为历史记录再约")
    return _create_booking(
        db, spaces, user_id, original["seat_id"], start, end, department_code,
    )


def list_owned(db: Connection, user_id: int) -> list[dict]:
    rows = db.execute(
        "SELECT * FROM reservation WHERE user_id = ? ORDER BY start_at DESC, id DESC",
        (user_id,),
    )
    return [dict(row) for row in rows]


def detail(db: Connection, user_id: int, reservation_id: int) -> dict:
    row = db.execute(
        "SELECT * FROM reservation WHERE id = ? AND user_id = ?", (reservation_id, user_id)
    ).fetchone()
    if row is None:
        raise ReservationError(404, "预约不存在")
    return dict(row)


def status_history(db: Connection, user_id: int, reservation_id: int) -> list[dict]:
    db.execute("BEGIN")
    detail(db, user_id, reservation_id)
    rows = db.execute(
        """SELECT status, changed_at FROM reservation_status_history
           WHERE reservation_id = ? ORDER BY id""",
        (reservation_id,),
    )
    return [
        {**dict(row), "source_module": "M1", "source_id": reservation_id}
        for row in rows
    ]


def cancel(db: Connection, user_id: int, reservation_id: int) -> dict:
    db.execute("BEGIN IMMEDIATE")
    reservation = detail(db, user_id, reservation_id)
    if reservation["status"] != "BOOKED":
        raise ReservationError(409, "当前状态不可取消")
    if reservation["start_at"] <= utc_text(datetime.now(timezone.utc)):
        raise ReservationError(409, "预约已开始")
    db.execute("UPDATE reservation SET status = 'CANCELLED' WHERE id = ?", (reservation_id,))
    db.execute(
        "INSERT INTO reservation_status_history (reservation_id, status) VALUES (?, 'CANCELLED')",
        (reservation_id,),
    )
    return detail(db, user_id, reservation_id)
