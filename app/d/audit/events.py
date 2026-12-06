"""D-R05：在调用方事务中追加和分页读取管理操作事件。"""

from datetime import datetime, timezone
import sqlite3


ACTION_CODES = frozenset(
    {
        "auth.role.permissions_replaced",
        "auth.user.department_assigned",
        "m2.application.approved",
        "m2.application.rejected",
        "m1.opening_hours.set",
        "m1.opening_hours.cleared",
        "m3.work_order.assigned",
        "m3.work_order.reassigned",
    }
)
EVENT_COLUMNS = (
    "id",
    "occurred_at",
    "actor_user_id",
    "action_code",
    "object_type",
    "object_id",
)


def record_event(
    connection: sqlite3.Connection,
    actor_user_id: int,
    action_code: str,
    object_type: str,
    object_id: int,
) -> int:
    """追加一条事件；不开始、提交或回滚事务。"""
    if (
        type(actor_user_id) is not int
        or actor_user_id <= 0
        or type(object_id) is not int
        or object_id <= 0
    ):
        raise ValueError("审计事件的操作者和对象 ID 必须为正整数")
    if (
        not isinstance(action_code, str)
        or action_code not in ACTION_CODES
        or not isinstance(object_type, str)
        or not object_type.strip()
        or object_type.strip() != object_type
    ):
        raise ValueError("审计事件动作码或对象类型无效")

    occurred_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    occurred_at = occurred_at.replace("+00:00", "Z")
    cursor = connection.execute(
        """INSERT INTO operation_audit_event (
               occurred_at, actor_user_id, action_code, object_type, object_id
           ) VALUES (?, ?, ?, ?, ?)""",
        (occurred_at, actor_user_id, action_code, object_type, object_id),
    )
    return cursor.lastrowid


def list_events(
    connection: sqlite3.Connection, *, limit: int = 50, before_id: int | None = None
) -> list[dict]:
    """返回有限、稳定排序的事件页；每行仅暴露共享契约字段。"""
    if not 1 <= limit <= 100:
        raise ValueError("审计事件分页大小必须在 1 到 100 之间")
    if before_id is not None and before_id <= 0:
        raise ValueError("审计事件分页游标必须为正整数")

    columns = ", ".join(EVENT_COLUMNS)
    if before_id is None:
        rows = connection.execute(
            f"SELECT {columns} FROM operation_audit_event ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    else:
        rows = connection.execute(
            f"""SELECT {columns} FROM operation_audit_event
                WHERE id < ? ORDER BY id DESC LIMIT ?""",
            (before_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]
