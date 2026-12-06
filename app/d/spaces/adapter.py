"""D-R03 的只读空间目录适配器；不读取 M1/M2/M3 业务状态。"""

from dataclasses import dataclass
from datetime import datetime
from sqlite3 import Connection


@dataclass(frozen=True)
class SpaceSeat:
    id: int
    label: str
    location: str
    has_power: bool


@dataclass(frozen=True)
class SpaceRoom:
    id: int
    name: str
    capacity: int


class SpacesAdapter:
    """与 M1 当前 Spaces / SeatCatalog 协议相容的 D 只读实现。"""

    _VISIBLE_ROOM = """
        room.is_active = 1
        AND (room.building_id IS NULL OR building.is_active = 1)
        AND (
            room.department_code IS NULL
            OR (
                department.is_active = 1
                AND ? IS NOT NULL
                AND room.department_code = ?
            )
        )
    """

    @staticmethod
    def rooms(db: Connection, department_code: str | None) -> list[SpaceRoom]:
        """返回公共及指定启用院系可见的房间；院系值须来自服务端身份。"""
        rows = db.execute(
            f"""SELECT room.id, room.name, room.capacity
                FROM room
                LEFT JOIN building ON building.id = room.building_id
                LEFT JOIN department ON department.code = room.department_code
                WHERE {SpacesAdapter._VISIBLE_ROOM}
                ORDER BY room.name COLLATE NOCASE, room.id""",
            (department_code, department_code),
        )
        return [
            SpaceRoom(id=row["id"], name=row["name"], capacity=row["capacity"])
            for row in rows
        ]

    @staticmethod
    def room_accessible(
        db: Connection, room_id: int, department_code: str | None
    ) -> bool:
        """验证房间和其楼宇/院系启用状态及请求身份院系范围。"""
        return db.execute(
            f"""SELECT 1
                FROM room
                LEFT JOIN building ON building.id = room.building_id
                LEFT JOIN department ON department.code = room.department_code
                WHERE room.id = ? AND {SpacesAdapter._VISIBLE_ROOM}
                LIMIT 1""",
            (room_id, department_code, department_code),
        ).fetchone() is not None

    @staticmethod
    def seat_accessible(
        db: Connection, seat_id: int, department_code: str | None
    ) -> bool:
        """验证座位启用且隶属当前身份可访问的房间。"""
        return db.execute(
            f"""SELECT 1
                FROM seat
                JOIN room ON room.id = seat.room_id
                LEFT JOIN building ON building.id = room.building_id
                LEFT JOIN department ON department.code = room.department_code
                WHERE seat.id = ? AND seat.is_active = 1
                  AND {SpacesAdapter._VISIBLE_ROOM}
                LIMIT 1""",
            (seat_id, department_code, department_code),
        ).fetchone() is not None

    @staticmethod
    def seat_ids(db: Connection, room_id: int) -> list[int]:
        rows = db.execute(
            """SELECT seat.id
               FROM seat
               JOIN room ON room.id = seat.room_id
               LEFT JOIN building ON building.id = room.building_id
               LEFT JOIN department ON department.code = room.department_code
               WHERE room.id = ? AND seat.is_active = 1 AND room.is_active = 1
                 AND (room.building_id IS NULL OR building.is_active = 1)
                 AND (room.department_code IS NULL OR department.is_active = 1)
               ORDER BY seat.label COLLATE NOCASE, seat.id""",
            (room_id,),
        )
        return [row["id"] for row in rows]

    @staticmethod
    def seats(db: Connection, room_id: int) -> list[SpaceSeat]:
        rows = db.execute(
            """SELECT seat.id, seat.label, seat.location, seat.has_power
               FROM seat
               JOIN room ON room.id = seat.room_id
               LEFT JOIN building ON building.id = room.building_id
               LEFT JOIN department ON department.code = room.department_code
               WHERE room.id = ? AND seat.is_active = 1
                 AND room.is_active = 1
                 AND (room.building_id IS NULL OR building.is_active = 1)
                 AND (room.department_code IS NULL OR department.is_active = 1)
               ORDER BY seat.label COLLATE NOCASE, seat.id""",
            (room_id,),
        )
        return [
            SpaceSeat(
                id=row["id"],
                label=row["label"],
                location=row["location"],
                has_power=bool(row["has_power"]),
            )
            for row in rows
        ]

    @staticmethod
    def available(
        db: Connection, seat_id: int, _start: datetime, _end: datetime
    ) -> bool:
        """只判断 D 主数据启用状态；时间段由 M1 的业务规则判定。"""
        return db.execute(
            """SELECT 1
               FROM seat
               JOIN room ON room.id = seat.room_id
               LEFT JOIN building ON building.id = room.building_id
               LEFT JOIN department ON department.code = room.department_code
               WHERE seat.id = ? AND seat.is_active = 1 AND room.is_active = 1
                 AND (room.building_id IS NULL OR building.is_active = 1)
                 AND (room.department_code IS NULL OR department.is_active = 1)
               LIMIT 1""",
            (seat_id,),
        ).fetchone() is not None


adapter = SpacesAdapter()
