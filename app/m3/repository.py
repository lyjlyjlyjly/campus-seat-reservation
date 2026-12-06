"""M3 工单存储边界；调用方负责真实身份和业务授权，不在此初始化数据库。"""

from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from app.common.db import connect_database


def _positive_id(value: int, field: str) -> None:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{field} 必须为正整数")


def create_repair_order(
    database_path: Path,
    *,
    reporter_id: int,
    room_id: int,
    seat_id: int | None = None,
    fault_type: str,
    description: str,
) -> int:
    """写入 REPORTED 并返回 ID；约束失败抛出 sqlite3.IntegrityError。

    参数必须由上层提供，reporter_id 不等于已通过认证。这里只做存储输入
    类型检查和 strip；分类、长度及外键由真实表约束兜底，不强制转换文本。
    使用独立连接和单个事务，异常回滚并关闭连接，不写其他模块表。
    """
    with connect_database(database_path) as connection:
        return insert_repair_order(
            connection, reporter_id=reporter_id, room_id=room_id, seat_id=seat_id,
            fault_type=fault_type, description=description,
        )


def insert_repair_order(
    connection: sqlite3.Connection,
    *,
    reporter_id: int,
    room_id: int,
    seat_id: int | None = None,
    fault_type: str,
    description: str,
) -> int:
    """在调用方连接中写入；不提交/关闭，事务与权限由调用方管理。"""
    _positive_id(reporter_id, "reporter_id")
    _positive_id(room_id, "room_id")
    if seat_id is not None:
        _positive_id(seat_id, "seat_id")
    if not isinstance(fault_type, str):
        raise ValueError("fault_type 必须为字符串")
    if not isinstance(description, str):
        raise ValueError("description 必须为字符串")
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    cursor = connection.execute(
        """INSERT INTO repair_order (
            reporter_id, room_id, seat_id, fault_type, description, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'REPORTED', ?, ?)""",
        (reporter_id, room_id, seat_id, fault_type.strip(), description.strip(), timestamp, timestamp),
    )
    return cursor.lastrowid


def get_repair_order(database_path: Path, order_id: int) -> dict[str, object] | None:
    """通过新的只读连接读取，未知 ID 返回 None；本函数不执行对象级授权。"""
    _positive_id(order_id, "order_id")
    with connect_database(database_path, read_only=True) as connection:
        row = connection.execute(
            """SELECT id, reporter_id, room_id, seat_id, fault_type, description, status,
                      assigned_to, assigned_by, assigned_at, started_at,
                      completed_at, accepted_at, rating, created_at, updated_at
               FROM repair_order WHERE id = ?""",
            (order_id,),
        ).fetchone()
        return dict(row) if row is not None else None


def list_owned_orders(connection: sqlite3.Connection, user_id: int) -> list[dict]:
    """服务层先授权；SQL 仅查本人，响应不带正文或共享用户资料。"""
    rows = connection.execute(
        """SELECT o.id, o.room_id, r.name AS room_name, o.seat_id,
                  s.label AS seat_label, s.location AS seat_location,
                  o.fault_type, o.status,
                  o.created_at
           FROM repair_order AS o JOIN room AS r ON r.id = o.room_id
           LEFT JOIN seat AS s ON s.id = o.seat_id
           WHERE o.reporter_id = ? ORDER BY o.created_at DESC, o.id DESC""",
        (user_id,),
    )
    return [dict(row) for row in rows]


def find_visible_order(
    connection: sqlite3.Connection, order_id: int, *, user_id: int,
    allow_management: bool, allow_own: bool, allow_assigned: bool,
) -> dict | None:
    """按已核实权限限定 SQL 对象范围；不存在/不可见均返回 None。"""
    row = connection.execute(
        """SELECT o.id, o.reporter_id, o.room_id, r.name AS room_name,
                  o.seat_id, s.label AS seat_label, s.location AS seat_location,
                  o.fault_type, o.description, o.status, o.assigned_to, o.assigned_by,
                  o.assigned_at, o.started_at, o.completed_at, o.accepted_at, o.rating,
                  o.created_at, o.updated_at
           FROM repair_order AS o JOIN room AS r ON r.id = o.room_id
           LEFT JOIN seat AS s ON s.id = o.seat_id
           WHERE o.id = ? AND (
               ? OR (? AND o.reporter_id = ?) OR (? AND o.assigned_to = ?)
           )""",
        (order_id, allow_management, allow_own, user_id, allow_assigned, user_id),
    ).fetchone()
    return dict(row) if row is not None else None


def list_dispatch_orders(connection: sqlite3.Connection, status: str) -> list[dict]:
    rows = connection.execute(
        """SELECT o.id, o.room_id, r.name AS room_name, o.seat_id,
                  s.label AS seat_label, s.location AS seat_location,
                  o.fault_type, o.status,
                  o.created_at, o.assigned_to, o.assigned_at
           FROM repair_order AS o JOIN room AS r ON r.id = o.room_id
           LEFT JOIN seat AS s ON s.id = o.seat_id
           WHERE o.status = ? ORDER BY o.created_at DESC, o.id DESC""", (status,),
    )
    return [dict(row) | {"detail_url": f"/m3/orders/{row['id']}"} for row in rows]


def list_assigned_orders(connection: sqlite3.Connection, user_id: int, status: str | None) -> list[dict]:
    """固定 SQL 本人范围；状态过滤不改变受理人条件。"""
    sql = """SELECT o.id, o.room_id, r.name AS room_name, o.seat_id,
                    s.label AS seat_label, s.location AS seat_location,
                    o.fault_type, o.status,
                    o.created_at, o.assigned_at, o.started_at, o.completed_at, o.updated_at
             FROM repair_order AS o JOIN room AS r ON r.id = o.room_id
             LEFT JOIN seat AS s ON s.id = o.seat_id
             WHERE o.assigned_to = ?"""
    parameters = (user_id,)
    if status is not None:
        sql += " AND o.status = ?"
        parameters += (status,)
    return [dict(row) for row in connection.execute(sql + " ORDER BY o.created_at DESC, o.id DESC", parameters)]


def find_start_target(connection: sqlite3.Connection, order_id: int) -> dict | None:
    """只供已通过动作授权的服务做对象/状态判断，不授予正文读取权。"""
    row = connection.execute(
        "SELECT id, status, assigned_to FROM repair_order WHERE id = ?", (order_id,),
    ).fetchone()
    return dict(row) if row is not None else None


def find_maintenance_target(connection: sqlite3.Connection, order_id: int) -> dict | None:
    """提供开始维修前同步 M1 所需的位置字段，不读取工单正文。"""
    row = connection.execute(
        """SELECT id, status, assigned_to, room_id, seat_id, started_at
           FROM repair_order WHERE id = ?""",
        (order_id,),
    ).fetchone()
    return dict(row) if row is not None else None


def find_reporter_target(connection: sqlite3.Connection, order_id: int) -> dict | None:
    """只供已通过动作授权的报修人做对象/状态判断，不授予正文读取权。"""
    row = connection.execute(
        "SELECT id, status, reporter_id FROM repair_order WHERE id = ?", (order_id,),
    ).fetchone()
    return dict(row) if row is not None else None


def start_assigned_order(connection: sqlite3.Connection, order_id: int, user_id: int) -> int:
    """由调用者管理事务；本人、ASSIGNED 条件防止重复覆盖首次开始时间。"""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return connection.execute(
        """UPDATE repair_order SET status='IN_REPAIR', started_at=?, updated_at=?
           WHERE id=? AND status='ASSIGNED' AND assigned_to=?""",
        (timestamp, timestamp, order_id, user_id),
    ).rowcount


def complete_in_repair_order(connection: sqlite3.Connection, order_id: int, user_id: int) -> int:
    """由调用者管理事务；本人、IN_REPAIR 条件防止重复覆盖首次完工时间。"""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return connection.execute(
        """UPDATE repair_order SET status='PENDING_ACCEPTANCE', completed_at=?, updated_at=?
           WHERE id=? AND status='IN_REPAIR' AND assigned_to=?""",
        (timestamp, timestamp, order_id, user_id),
    ).rowcount


def accept_pending_order(
    connection: sqlite3.Connection, order_id: int, reporter_id: int, rating: int | None,
) -> int:
    """由调用者管理事务；报修人、PENDING_ACCEPTANCE 条件防止越权或重复验收。"""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return connection.execute(
        """UPDATE repair_order SET status='DONE', accepted_at=?, rating=?, updated_at=?
           WHERE id=? AND status='PENDING_ACCEPTANCE' AND reporter_id=?""",
        (timestamp, rating, timestamp, order_id, reporter_id),
    ).rowcount


def reject_pending_order(connection: sqlite3.Connection, order_id: int, reporter_id: int) -> int:
    """驳回退回维修中；清除完工与验收字段，保留派单和开始维修时间。"""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return connection.execute(
        """UPDATE repair_order SET status='IN_REPAIR', completed_at=NULL,
                  accepted_at=NULL, rating=NULL, updated_at=?
           WHERE id=? AND status='PENDING_ACCEPTANCE' AND reporter_id=?""",
        (timestamp, order_id, reporter_id),
    ).rowcount


def eligible_repairers(connection: sqlite3.Connection, user_id: int | None = None) -> list[dict]:
    """候选/写事务共用资格条件；角色与权限分别检查，允许合法多角色组合。"""
    if user_id is not None and user_id > 9223372036854775807:
        return []
    sql = """SELECT u.id, u.display_name FROM app_user AS u
             WHERE u.status = 'ACTIVE'
             AND EXISTS (SELECT 1 FROM user_role AS ur JOIN role AS r ON r.id = ur.role_id
                         WHERE ur.user_id = u.id AND r.code = 'repairer')
             AND EXISTS (SELECT 1 FROM user_role AS ur
                         JOIN role_permission AS rp ON rp.role_id = ur.role_id
                         JOIN permission AS p ON p.id = rp.permission_id
                         WHERE ur.user_id = u.id AND p.code = 'repair:start')"""
    parameters = ()
    if user_id is not None:
        sql += " AND u.id = ?"
        parameters = (user_id,)
    return [dict(row) for row in connection.execute(sql + " ORDER BY u.display_name, u.id", parameters)]


def assign_reported_order(connection: sqlite3.Connection, order_id: int, assigned_to: int, assigned_by: int) -> int:
    """调用者负责事务/授权；条件更新防止覆盖，时间由服务端统一生成。"""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return connection.execute(
        """UPDATE repair_order SET status='ASSIGNED', assigned_to=?, assigned_by=?,
                  assigned_at=?, updated_at=?, started_at=NULL
           WHERE id=? AND status='REPORTED'""",
        (assigned_to, assigned_by, timestamp, timestamp, order_id),
    ).rowcount


def reassign_assigned_order(
    connection: sqlite3.Connection,
    order_id: int,
    current_assignee_id: int,
    assigned_to: int,
    assigned_by: int,
) -> int:
    """重新指派未开始的工单；调用者负责事务、授权和目标资格复核。"""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return connection.execute(
        """UPDATE repair_order SET assigned_to=?, assigned_by=?, assigned_at=?, updated_at=?
           WHERE id=? AND status='ASSIGNED' AND assigned_to=? AND assigned_to<>?""",
        (assigned_to, assigned_by, timestamp, timestamp, order_id, current_assignee_id, assigned_to),
    ).rowcount


def find_escalation_candidates(
    connection: sqlite3.Connection, *, stage: str, cutoff_at: str, now_at: str,
) -> list[dict]:
    """读取尚无事件、且当前仍超时或在阶段结束前已超时的工单。"""
    if stage == "ASSIGNMENT_TIMEOUT":
        query = """SELECT o.id, o.created_at AS stage_started_at,
                          CASE WHEN o.status = 'REPORTED' THEN NULL ELSE o.assigned_at END AS stage_ended_at
                   FROM repair_order AS o
                   WHERE o.created_at <= ?
                     AND (
                         o.status = 'REPORTED'
                         OR (o.status IN ('ASSIGNED', 'IN_REPAIR', 'PENDING_ACCEPTANCE', 'DONE')
                             AND o.assigned_at <= ?)
                     )
                     AND NOT EXISTS (
                         SELECT 1 FROM repair_order_escalation AS e
                         WHERE e.repair_order_id = o.id AND e.stage = ?
                     )
                   ORDER BY o.id"""
        parameters = (cutoff_at, now_at, stage)
    elif stage == "REPAIR_TIMEOUT":
        query = """SELECT o.id, o.started_at AS stage_started_at,
                          CASE WHEN o.status = 'IN_REPAIR' THEN NULL ELSE o.completed_at END AS stage_ended_at
                   FROM repair_order AS o
                   WHERE o.started_at <= ?
                     AND (
                         o.status = 'IN_REPAIR'
                         OR (o.status IN ('PENDING_ACCEPTANCE', 'DONE')
                             AND o.completed_at <= ?)
                     )
                     AND NOT EXISTS (
                         SELECT 1 FROM repair_order_escalation AS e
                         WHERE e.repair_order_id = o.id AND e.stage = ?
                     )
                   ORDER BY o.id"""
        parameters = (cutoff_at, now_at, stage)
    else:
        raise ValueError("未知 M3 超时阶段")
    rows = connection.execute(query, parameters)
    return [dict(row) for row in rows]


def insert_escalation_event(
    connection: sqlite3.Connection, *, order_id: int, stage: str, threshold_hours: int,
    stage_started_at: str, deadline_at: str, escalated_at: str,
) -> int:
    """唯一约束兜底去重；不触碰 repair_order。"""
    return connection.execute(
        """INSERT INTO repair_order_escalation (
               repair_order_id, stage, threshold_hours, stage_started_at, deadline_at, escalated_at
           ) VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT (repair_order_id, stage) DO NOTHING""",
        (order_id, stage, threshold_hours, stage_started_at, deadline_at, escalated_at),
    ).rowcount


def list_escalation_events(
    connection: sqlite3.Connection, *, stage: str | None, before_id: int | None, limit: int,
) -> list[dict]:
    """管理列表仅返回事件摘要，不包含报修描述或个人信息。"""
    conditions = []
    parameters: list[object] = []
    if stage is not None:
        conditions.append("e.stage = ?")
        parameters.append(stage)
    if before_id is not None:
        conditions.append("e.id < ?")
        parameters.append(before_id)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    parameters.append(limit)
    rows = connection.execute(
        """SELECT e.id, e.repair_order_id, e.stage, e.threshold_hours,
                  e.stage_started_at, e.deadline_at, e.escalated_at, o.status
           FROM repair_order_escalation AS e
           JOIN repair_order AS o ON o.id = e.repair_order_id"""
        + where + " ORDER BY e.id DESC LIMIT ?",
        parameters,
    )
    return [dict(row) for row in rows]
