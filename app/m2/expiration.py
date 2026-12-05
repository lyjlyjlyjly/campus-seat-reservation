"""M2 待审申请的可重复超时撤销处理。"""

from datetime import datetime, timedelta, timezone

from app.common.db import connect_database


PENDING_STATUSES = ("PENDING_L1", "PENDING_L2")
STATUS_REVOKED = "REVOKED"
UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def parse_timeout_hours(raw: str | None) -> int:
    """读取任务书要求的 N 小时配置，缺失或非正整数时拒绝运行。"""
    if raw is None:
        raise ValueError("请配置 M2_APPROVAL_TIMEOUT_HOURS")
    try:
        hours = int(raw)
    except (TypeError, ValueError) as error:
        raise ValueError("M2_APPROVAL_TIMEOUT_HOURS 必须为正整数") from error
    if hours <= 0:
        raise ValueError("M2_APPROVAL_TIMEOUT_HOURS 必须为正整数")
    return hours


def expire_pending_applications(
    database_path,
    *,
    timeout_hours: int,
    now: datetime | None = None,
) -> int:
    """将处理时限已过或开始时刻已到的待审申请原子地转为 REVOKED。

    `updated_at` 表示当前审批阶段进入时刻；比较采用迁移中统一的 UTC ISO 文本。
    """
    if isinstance(timeout_hours, bool) or not isinstance(timeout_hours, int) or timeout_hours <= 0:
        raise ValueError("timeout_hours 必须为正整数")

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now 必须带时区")
    current = current.astimezone(timezone.utc)
    try:
        cutoff = current - timedelta(hours=timeout_hours)
    except OverflowError as error:
        raise ValueError("timeout_hours 超出可处理范围") from error

    now_text = current.strftime(UTC_FORMAT)
    cutoff_text = cutoff.strftime(UTC_FORMAT)
    placeholders = ", ".join("?" for _ in PENDING_STATUSES)
    with connect_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        cursor = connection.execute(
            f"""
            UPDATE room_application
            SET status = ?, updated_at = ?
            WHERE status IN ({placeholders})
              AND (start_at <= ? OR updated_at <= ?)
            """,
            (STATUS_REVOKED, now_text, *PENDING_STATUSES, now_text, cutoff_text),
        )
        return cursor.rowcount
