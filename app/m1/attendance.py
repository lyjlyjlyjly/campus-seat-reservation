"""M1 内部签到、违约处理及按房间和日统计。"""

from datetime import date, datetime, time, timedelta, timezone
import hmac
from sqlite3 import Connection

from app.m1 import maintenance
from app.m1.reservations import ReservationError, Spaces, detail, utc_text


BEIJING = timezone(timedelta(hours=8))
CHECK_IN_WINDOW = timedelta(minutes=15)


def daily_code(room_id: int, local_date: date, secret: bytes) -> str:
    """由受信调用方生成每日教室码，部署密钥至少 32 字节。"""
    if len(secret) < 32:
        raise ValueError("签到密钥至少需要 32 字节")
    message = f"m1:check-in:{room_id}:{local_date.isoformat()}".encode("ascii")
    digest = hmac.digest(secret, message, "sha256")
    return f"{int.from_bytes(digest, 'big') % 100_000_000:08d}"


def check_in(
    db: Connection, spaces: Spaces, user_id: int, reservation_id: int,
    room_id: int, code: str, secret: bytes, now: datetime,
) -> dict:
    db.execute("BEGIN IMMEDIATE")
    reservation = detail(db, user_id, reservation_id)
    if reservation["status"] != "BOOKED":
        raise ReservationError(409, "当前状态不可签到")
    start = datetime.fromisoformat(reservation["start_at"].replace("Z", "+00:00"))
    if not start <= now < start + CHECK_IN_WINDOW:
        raise ReservationError(409, "当前不在签到时间内")
    if reservation["seat_id"] not in spaces.seat_ids(db, room_id):
        raise ReservationError(422, "签到教室与预约不符")
    if room_id in maintenance.active_rooms(db) or maintenance.seat_is_held(
        db, reservation["seat_id"],
    ):
        raise ReservationError(409, "座位正在维修，不能签到")
    expected = daily_code(room_id, now.astimezone(BEIJING).date(), secret)
    if len(code) != 8 or not code.isascii() or not hmac.compare_digest(code, expected):
        raise ReservationError(422, "签到码无效")

    db.execute("UPDATE reservation SET status = 'CHECKED_IN' WHERE id = ?", (reservation_id,))
    db.execute(
        """INSERT INTO reservation_status_history (reservation_id, status, changed_at)
           VALUES (?, 'CHECKED_IN', ?)""",
        (reservation_id, utc_text(now.astimezone(timezone.utc))),
    )
    return detail(db, user_id, reservation_id)


def expire_unattended(db: Connection, now: datetime) -> int:
    """供可信调度入口调用；批内更新与状态事件在同一写事务。"""
    now = now.astimezone(timezone.utc)
    cutoff = utc_text(now - CHECK_IN_WINDOW)
    db.execute("BEGIN IMMEDIATE")
    db.execute(
        """INSERT INTO reservation_status_history (reservation_id, status, changed_at)
           SELECT id, 'NO_SHOW', ? FROM reservation WHERE status = 'BOOKED' AND start_at <= ?""",
        (utc_text(now), cutoff),
    )
    return db.execute(
        "UPDATE reservation SET status = 'NO_SHOW' WHERE status = 'BOOKED' AND start_at <= ?",
        (cutoff,),
    ).rowcount


def room_statistics(db: Connection, spaces: Spaces, room_id: int, day: date) -> dict[str, int]:
    start = datetime.combine(day, time.min, BEIJING).astimezone(timezone.utc)
    end = start + timedelta(days=1)
    db.execute("BEGIN")
    seat_ids = set(spaces.seat_ids(db, room_id))
    rows = db.execute(
        """SELECT seat_id, status, count(*) AS total FROM reservation
           WHERE start_at >= ? AND start_at < ? GROUP BY seat_id, status""",
        (utc_text(start), utc_text(end)),
    )
    counts = {"BOOKED": 0, "CHECKED_IN": 0, "NO_SHOW": 0, "CANCELLED": 0}
    for row in rows:
        if row["seat_id"] in seat_ids:
            counts[row["status"]] += row["total"]
    return {
        "reservations": sum(counts.values()),
        "checked_in": counts["CHECKED_IN"],
        "no_show": counts["NO_SHOW"],
        "cancelled": counts["CANCELLED"],
    }
