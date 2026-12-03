"""从本人预约状态生成站内提示。"""

from datetime import datetime, time, timedelta, timezone
from sqlite3 import Connection

from app.m1.attendance import BEIJING, CHECK_IN_WINDOW
from app.m1.reservations import utc_text


def current_reminders(db: Connection, user_id: int, now: datetime) -> list[dict]:
    now = now.astimezone(timezone.utc)
    local_day = now.astimezone(BEIJING).date()
    day_start = datetime.combine(local_day, time.min, BEIJING).astimezone(timezone.utc)
    rows = db.execute(
        """SELECT r.id, r.seat_id, r.start_at, r.status FROM reservation AS r WHERE r.user_id = ?
           AND ((r.status = 'BOOKED' AND r.start_at > ? AND r.start_at <= ?)
                OR (r.status = 'NO_SHOW' AND EXISTS (
                    SELECT 1 FROM reservation_status_history AS h
                    WHERE h.reservation_id = r.id AND h.status = 'NO_SHOW'
                          AND h.changed_at >= ? AND h.changed_at <= ?)))
           ORDER BY r.start_at, r.id""",
        (
            user_id,
            utc_text(now - CHECK_IN_WINDOW),
            utc_text(now + timedelta(minutes=15)),
            utc_text(day_start),
            utc_text(now),
        ),
    )
    result = []
    for row in rows:
        start = datetime.fromisoformat(row["start_at"].replace("Z", "+00:00"))
        if row["status"] == "NO_SHOW":
            kind = "NO_SHOW"
        elif now < start:
            kind = "UPCOMING"
        elif now >= start + timedelta(minutes=10):
            kind = "CHECK_IN_DUE"
        else:
            continue
        result.append({
            "reservation_id": row["id"],
            "seat_id": row["seat_id"],
            "start_at": row["start_at"],
            "kind": kind,
        })
    return result
