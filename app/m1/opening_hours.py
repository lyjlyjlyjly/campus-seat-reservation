"""M1 自有预约开放时段，以北京时间解释每周规则。"""

from datetime import datetime, timedelta, timezone
from sqlite3 import Connection
from typing import Iterable, Protocol


BEIJING = timezone(timedelta(hours=8))


class SeatMembership(Protocol):
    def seat_ids(self, db: Connection, room_id: int) -> Iterable[int]: ...


def closed_rooms(
    db: Connection, start: datetime, end: datetime, room_id: int | None = None,
) -> set[int]:
    """返回因开放时段规则而拒绝该区间的房间 ID。"""
    local_start, local_end = start.astimezone(BEIJING), end.astimezone(BEIJING)
    query = "SELECT room_id, weekday, open_hour, close_hour FROM m1_room_opening_hours"
    rows = db.execute(query) if room_id is None else db.execute(
        query + " WHERE room_id = ?", (room_id,)
    )
    dates = {}
    segment_start = local_start
    while segment_start < local_end:
        midnight = segment_start.replace(hour=0, minute=0, second=0, microsecond=0)
        segment_end = min(midnight + timedelta(days=1), local_end)
        dates[segment_start.weekday()] = (segment_start - midnight, segment_end - midnight)
        segment_start = segment_end

    closed = set()
    for row in rows:
        if row["weekday"] in dates:
            begin, finish = dates[row["weekday"]]
            if begin < timedelta(hours=row["open_hour"]) or finish > timedelta(hours=row["close_hour"]):
                closed.add(row["room_id"])
    return closed


def seat_allowed(
    db: Connection, spaces: SeatMembership, seat_id: int, start: datetime, end: datetime,
) -> bool:
    return not any(
        seat_id in spaces.seat_ids(db, room_id) for room_id in closed_rooms(db, start, end)
    )
