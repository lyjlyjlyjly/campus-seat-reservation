"""自习座位预约规则及 M1 持久化。"""

from datetime import datetime, timedelta, timezone
from sqlite3 import Connection
from typing import Iterable, Protocol


class ReservationError(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class Spaces(Protocol):
    """M1 内部读取边界，由 D 适配器提供房间、座位和开放时段。"""

    def seat_ids(self, db: Connection, room_id: int) -> Iterable[int]: ...

    def available(
        self, db: Connection, seat_id: int, start: datetime, end: datetime
    ) -> bool: ...


def interval(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    if start.utcoffset() is None or end.utcoffset() is None:
        raise ReservationError(422, "时间必须含时区")
    start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    if any(value.minute or value.second or value.microsecond for value in (start, end)):
        raise ReservationError(422, "请选择整点")
    if not timedelta(hours=1) <= end - start <= timedelta(hours=4):
        raise ReservationError(422, "预约时长须为 1 至 4 小时")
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
           start: datetime, end: datetime) -> list[int]:
    start, end = interval(start, end)
    db.execute("BEGIN")
    return [
        seat_id for seat_id in spaces.seat_ids(db, room_id)
        if spaces.available(db, seat_id, start, end)
        and not occupied(db, seat_id, start, end)
    ]


def book(db: Connection, spaces: Spaces, user_id: int, seat_id: int,
         start: datetime, end: datetime) -> dict:
    start, end = interval(start, end)
    db.execute("BEGIN IMMEDIATE")
    if not spaces.available(db, seat_id, start, end):
        raise ReservationError(409, "座位不可预约或时段超出开放时间")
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
