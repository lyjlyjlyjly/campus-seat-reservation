"""通过 D 适配器读取座位详情并计算目标时段的预约状态。"""

from dataclasses import dataclass
from datetime import datetime
from sqlite3 import Connection
from typing import Iterable, Protocol

from app.m1 import maintenance, opening_hours, room_blocks
from app.m1.reservations import (
    Spaces,
    interval,
    occupied,
    require_room_accessible,
    seat_accessible,
)


@dataclass(frozen=True)
class Seat:
    id: int
    label: str
    location: str
    has_power: bool


class SeatCatalog(Spaces, Protocol):
    def seats(self, db: Connection, room_id: int) -> Iterable[Seat]: ...


def list_seats(
    db: Connection, catalog: SeatCatalog, room_id: int,
    start: datetime, end: datetime, power_only: bool,
    department_code: str | None = None,
) -> list[dict]:
    require_room_accessible(db, catalog, room_id, department_code)
    start, end = interval(start, end)
    db.execute("BEGIN")
    room_in_repair = bool(maintenance.active_rooms(db, room_id))
    held_seats = maintenance.active_seat_ids(db, room_id)
    is_blocked = bool(room_blocks.active_rooms(db, start, end, room_id))
    is_closed = bool(opening_hours.closed_rooms(db, start, end, room_id))
    result = []
    for seat in catalog.seats(db, room_id):
        if not seat_accessible(db, catalog, seat.id, department_code):
            continue
        if power_only and not seat.has_power:
            continue
        if room_in_repair or seat.id in held_seats:
            status = "MAINTENANCE"
        elif is_blocked or is_closed or not catalog.available(db, seat.id, start, end):
            status = "UNAVAILABLE"
        elif occupied(db, seat.id, start, end):
            status = "RESERVED"
        else:
            status = "AVAILABLE"
        result.append({
            "id": seat.id,
            "label": seat.label,
            "location": seat.location,
            "has_power": seat.has_power,
            "status": status,
        })
    return result
