"""房间报修事务：共享数据只读，业务写入仅涉及 repair_order。"""

from pathlib import Path
import sqlite3

from app.common.db import connect_database
from app.d.audit import record_event
from app.d.spaces.adapter import adapter as spaces_adapter
from app.m3.errors import ReportError
from app.m3 import m1_maintenance
from app.m3.models import (
    AcceptanceCreate, AssignmentCreate, ORDER_STATES, ReportCreate, parse_order_id,
)
from app.m3.state_rules import InvalidStateTransition, validate_transition
from app.m3.repository import (
    accept_pending_order, assign_reported_order, complete_in_repair_order,
    eligible_repairers, find_reporter_target, find_visible_order, insert_repair_order,
    list_dispatch_orders, list_owned_orders, list_assigned_orders, find_start_target,
    list_escalation_events,
    find_maintenance_target, reassign_assigned_order, reject_pending_order, start_assigned_order,
)


def _database_ready(database_path: Path) -> None:
    if not database_path.is_file():
        raise ReportError(503, "storage_unavailable", "报修数据库尚未准备完成，当前暂不可提交")


def _schema_ready(
    connection: sqlite3.Connection, *, assignment: bool = False, escalation: bool = False,
) -> None:
    required = {"app_user", "user_role", "role_permission", "permission", "room", "repair_order", "seat"}
    if assignment:
        required.add("role")
    if escalation:
        required.add("repair_order_escalation")
    tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if not required <= tables:
        message = "超时升级所需迁移尚未接入，当前暂不可查询" if escalation else "报修所需迁移尚未接入，当前暂不可提交"
        raise ReportError(503, "schema_unavailable", message)
    if escalation and connection.execute("PRAGMA user_version").fetchone()[0] < 11:
        raise ReportError(503, "schema_unavailable", "超时升级所需 V11 迁移尚未接入，当前暂不可查询")
    repair_columns = {
        row["name"] for row in connection.execute("PRAGMA table_info(repair_order)")
    }
    if "seat_id" not in repair_columns:
        raise ReportError(503, "schema_unavailable", "座位报修所需迁移尚未接入，当前暂不可提交")


def _require_active_user(connection: sqlite3.Connection, user_id: int) -> None:
    row = connection.execute("SELECT status FROM app_user WHERE id = ?", (user_id,)).fetchone()
    if row is None or row["status"] != "ACTIVE":
        raise ReportError(401, "unauthenticated", "账号已失效或被禁用，请重新登录")


def _permissions_for(connection: sqlite3.Connection, user_id: int) -> set[str]:
    return {row["code"] for row in connection.execute(
        """SELECT DISTINCT p.code FROM user_role AS ur
           JOIN role_permission AS rp ON rp.role_id = ur.role_id
           JOIN permission AS p ON p.id = rp.permission_id
           WHERE ur.user_id = ?""", (user_id,),
    )}


def _require_permission(permissions: set[str], code: str) -> None:
    if code not in permissions:
        raise ReportError(403, "forbidden", f"当前账号没有 {code} 权限")


def _require_transition(current_state: str, target_state: str, message: str) -> None:
    try:
        validate_transition(current_state, target_state)
    except InvalidStateTransition as error:
        raise ReportError(409, "conflict", message) from error


def _require_reporter(connection: sqlite3.Connection, reporter_id: int) -> None:
    # 保留创建/房间候选的调用入口；读取工单不复用 repair:report 要求。
    _require_active_user(connection, reporter_id)
    _require_permission(_permissions_for(connection, reporter_id), "repair:report")


def reportable_rooms(connection: sqlite3.Connection, room_id: int | None = None) -> list[dict]:
    """列表与创建的唯一位置规则：存在即允许，包括 is_active=0 的停借资产。"""
    if room_id is not None and room_id > 9223372036854775807:
        return []  # SQLite INTEGER 主键范围之外一定不存在，避免绑定溢出成为 500。
    sql = "SELECT id, name, is_active FROM room"
    parameters = ()
    if room_id is not None:
        sql += " WHERE id = ?"
        parameters = (room_id,)
    return [dict(row) for row in connection.execute(sql + " ORDER BY name, id", parameters)]


def list_rooms(database_path: Path, reporter_id: int) -> list[dict]:
    _database_ready(database_path)
    with connect_database(database_path, read_only=True) as connection:
        connection.execute("BEGIN")
        _schema_ready(connection)
        _require_reporter(connection, reporter_id)
        return reportable_rooms(connection)


def list_reportable_seats(database_path: Path, reporter_id: int, room_id: int) -> list[dict]:
    _database_ready(database_path)
    with connect_database(database_path, read_only=True) as connection:
        connection.execute("BEGIN")
        _schema_ready(connection)
        _require_reporter(connection, reporter_id)
        if room_id <= 0:
            raise ReportError(422, "invalid_request", "room_id 必须为正整数")
        if room_id > 9223372036854775807:
            return []
        return [
            {
                "id": seat.id,
                "label": seat.label,
                "location": seat.location,
                "has_power": seat.has_power,
            }
            for seat in spaces_adapter.seats(connection, room_id)
        ]


def create_report(database_path: Path, reporter_id: int, payload: ReportCreate) -> dict:
    _database_ready(database_path)
    with connect_database(database_path) as connection:
        # 在身份/权限读取之前取得写事务；其他写入者不能在检查与插入之间撤权。
        connection.execute("BEGIN IMMEDIATE")
        _schema_ready(connection)
        _require_reporter(connection, reporter_id)
        if not reportable_rooms(connection, payload.room_id):
            raise ReportError(422, "unknown_room", "所选房间不存在或当前不可报修，请重新加载房间")
        selected_seat = None
        if payload.seat_id is not None:
            if payload.seat_id > 9223372036854775807:
                raise ReportError(422, "unknown_seat", "所选座位不存在或当前不可报修，请重新加载座位")
            selected_seat = next(
                (seat for seat in spaces_adapter.seats(connection, payload.room_id)
                 if seat.id == payload.seat_id),
                None,
            )
            if selected_seat is None:
                raise ReportError(422, "unknown_seat", "所选座位不存在或当前不可报修，请重新加载座位")
        order_id = insert_repair_order(
            connection, reporter_id=reporter_id, room_id=payload.room_id,
            seat_id=payload.seat_id,
            fault_type=payload.fault_type, description=payload.description,
        )
        item = dict(connection.execute(
            """SELECT id, status, created_at, seat_id,
                      ? AS seat_label, ? AS seat_location
               FROM repair_order WHERE id = ?""",
            (selected_seat.label if selected_seat else None,
             selected_seat.location if selected_seat else None, order_id),
        ).fetchone())
    # 上面的上下文已成功 COMMIT；失败包括提交阶段的锁冲突会回滚并抛出。
    return item


def list_my_orders(database_path: Path, user_id: int) -> dict:
    _database_ready(database_path)
    with connect_database(database_path, read_only=True) as connection:
        connection.execute("BEGIN")
        _schema_ready(connection)
        _require_active_user(connection, user_id)
        _require_permission(_permissions_for(connection, user_id), "repair:read_own")
        items = list_owned_orders(connection, user_id)
        return {"items": items, "total": len(items)}


def read_order(database_path: Path, user_id: int, raw_order_id: str) -> dict:
    _database_ready(database_path)
    with connect_database(database_path, read_only=True) as connection:
        connection.execute("BEGIN")
        _schema_ready(connection)
        _require_active_user(connection, user_id)
        permissions = _permissions_for(connection, user_id)
        if not permissions.intersection({"repair:read_own", "repair:read_assigned", "repair:assign"}):
            raise ReportError(403, "forbidden", "当前账号没有工单查看权限")
        # 先验证功能权限，再解析/查询目标；不按目标存在性改变 403。
        order_id = parse_order_id(raw_order_id)
        item = None if order_id is None else find_visible_order(
            connection, order_id, user_id=user_id,
            allow_management="repair:assign" in permissions,
            allow_own="repair:read_own" in permissions,
            allow_assigned="repair:read_assigned" in permissions,
        )
        if item is None:
            raise ReportError(404, "not_found", "工单不存在或不可访问")
        # 验收/驳回是报修人动作；权限来自 repair:report，动作前仍会重新核实。
        can_act = (
            item["status"] == "PENDING_ACCEPTANCE"
            and item["reporter_id"] == user_id
            and "repair:report" in permissions
        )
        item["can_accept"] = can_act
        item["can_reject"] = can_act
        return item


def _require_dispatcher(connection: sqlite3.Connection, user_id: int) -> None:
    _require_active_user(connection, user_id)
    _require_permission(_permissions_for(connection, user_id), "repair:assign")


def assigned_orders(database_path: Path, user_id: int, status: str | None) -> dict:
    _database_ready(database_path)
    with connect_database(database_path, read_only=True) as connection:
        connection.execute("BEGIN")
        _schema_ready(connection)
        _require_active_user(connection, user_id)
        permissions = _permissions_for(connection, user_id)
        _require_permission(permissions, "repair:read_assigned")
        if status is not None and status not in ("ASSIGNED", "IN_REPAIR", "PENDING_ACCEPTANCE"):
            raise ReportError(
                422, "invalid_request",
                "status 仅允许 ASSIGNED、IN_REPAIR 或 PENDING_ACCEPTANCE，查询全部时请省略",
            )
        items = list_assigned_orders(connection, user_id, status)
        for item in items:
            item["can_start"] = "repair:start" in permissions and item["status"] == "ASSIGNED"
            item["can_complete"] = "repair:start" in permissions and item["status"] == "IN_REPAIR"
        return {"items": items, "total": len(items)}


def start_repair(database_path: Path, user_id: int, raw_order_id: str) -> dict:
    _database_ready(database_path)
    order_id = parse_order_id(raw_order_id)
    if order_id is None:
        raise ReportError(404, "not_found", "工单不存在或不可访问")

    # 先用只读连接校验操作并取得位置；关闭该连接后才发 HTTP，避免网络等待时持有 SQLite 锁。
    with connect_database(database_path, read_only=True) as connection:
        connection.execute("BEGIN")
        _schema_ready(connection)
        _require_active_user(connection, user_id)
        _require_permission(_permissions_for(connection, user_id), "repair:start")
        item = find_maintenance_target(connection, order_id)
        if item is None:
            raise ReportError(404, "not_found", "工单不存在或不可访问")
        if item["assigned_to"] != user_id:
            raise ReportError(403, "forbidden", "只有实际受理人可以开始维修")
        if item["status"] not in {"ASSIGNED", "IN_REPAIR"}:
            _require_transition(
                item["status"], "IN_REPAIR",
                "工单状态已变化，仅已派单工单可以开始维修，请重新查询",
            )
    try:
        m1_maintenance.hold_order(order_id, item["room_id"], item["seat_id"])
    except m1_maintenance.M1MaintenanceError as error:
        raise ReportError(error.status_code, error.code, error.message) from error

    with connect_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _schema_ready(connection)
        _require_active_user(connection, user_id)
        _require_permission(_permissions_for(connection, user_id), "repair:start")
        item = None if order_id is None else find_start_target(connection, order_id)
        if item is None:
            raise ReportError(404, "not_found", "工单不存在或不可访问")
        if item["assigned_to"] != user_id:
            raise ReportError(403, "forbidden", "只有实际受理人可以开始维修")
        if item["status"] == "ASSIGNED":
            if start_assigned_order(connection, order_id, user_id) != 1:
                raise ReportError(409, "conflict", "工单状态已变化，本次未开始维修，请重新查询")
        elif item["status"] != "IN_REPAIR":
            _require_transition(
                item["status"], "IN_REPAIR",
                "工单状态已变化，仅已派单工单可以开始维修，请重新查询",
            )
        summary = connection.execute(
            "SELECT id, status, started_at, updated_at FROM repair_order WHERE id = ?", (order_id,),
        ).fetchone()
        if summary is None:
            raise RuntimeError("开始维修后无法读取状态")
        result = dict(summary)
    return result  # 必须完成 COMMIT；不经详情接口，不隐式授予正文读取权。


def complete_repair(database_path: Path, user_id: int, raw_order_id: str) -> dict:
    _database_ready(database_path)
    with connect_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _schema_ready(connection)
        _require_active_user(connection, user_id)
        _require_permission(_permissions_for(connection, user_id), "repair:start")
        order_id = parse_order_id(raw_order_id)
        item = None if order_id is None else find_start_target(connection, order_id)
        if item is None:
            raise ReportError(404, "not_found", "工单不存在或不可访问")
        if item["assigned_to"] != user_id:
            raise ReportError(403, "forbidden", "只有实际受理人可以提交完工")
        _require_transition(
            item["status"], "PENDING_ACCEPTANCE",
            "工单状态已变化，仅维修中工单可以提交完工，请重新查询",
        )
        if complete_in_repair_order(connection, order_id, user_id) != 1:
            raise ReportError(409, "conflict", "工单状态已变化，本次未提交完工，请重新查询")
        summary = connection.execute(
            "SELECT id, status, completed_at, updated_at FROM repair_order WHERE id = ?", (order_id,),
        ).fetchone()
        if summary is None:
            raise RuntimeError("提交完工后无法读取状态")
        result = dict(summary)
    return result  # 必须完成 COMMIT；不经详情接口，不隐式授予正文读取权。


def accept_repair(
    database_path: Path, user_id: int, raw_order_id: str, payload: AcceptanceCreate,
) -> dict:
    _database_ready(database_path)
    with connect_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _schema_ready(connection)
        _require_reporter(connection, user_id)
        order_id = parse_order_id(raw_order_id)
        item = None if order_id is None else find_reporter_target(connection, order_id)
        if item is None:
            raise ReportError(404, "not_found", "工单不存在或不可访问")
        if item["reporter_id"] != user_id:
            raise ReportError(403, "forbidden", "只有报修人可以验收该工单")
        if item["status"] == "DONE":
            saved_rating = connection.execute(
                "SELECT rating FROM repair_order WHERE id = ?", (order_id,),
            ).fetchone()["rating"]
            if saved_rating != payload.rating:
                raise ReportError(409, "conflict", "工单已验收；重试时须沿用原评价")
        else:
            _require_transition(
                item["status"], "DONE",
                "工单状态已变化，仅待验收工单可以验收，请重新查询",
            )
            if accept_pending_order(connection, order_id, user_id, payload.rating) != 1:
                raise ReportError(409, "conflict", "工单状态已变化，本次未验收，请重新查询")
        summary = connection.execute(
            """SELECT id, status, completed_at, accepted_at, rating, updated_at
               FROM repair_order WHERE id = ?""", (order_id,),
        ).fetchone()
        if summary is None:
            raise RuntimeError("验收后无法读取状态")
        result = dict(summary)
    # DONE 已提交后才释放 M1 占用；失败返回明确错误，相同验收请求可重试该释放。
    try:
        m1_maintenance.release_order(order_id)
    except m1_maintenance.M1MaintenanceError as error:
        raise ReportError(
            503, "dependency_unavailable",
            "验收状态已保存，但 M1 座位恢复未同步；请以相同请求重试",
        ) from error
    return result  # 必须完成 COMMIT；不经详情接口，不隐式授予正文读取权。


def reject_repair(database_path: Path, user_id: int, raw_order_id: str) -> dict:
    _database_ready(database_path)
    with connect_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _schema_ready(connection)
        _require_reporter(connection, user_id)
        order_id = parse_order_id(raw_order_id)
        item = None if order_id is None else find_reporter_target(connection, order_id)
        if item is None:
            raise ReportError(404, "not_found", "工单不存在或不可访问")
        if item["reporter_id"] != user_id:
            raise ReportError(403, "forbidden", "只有报修人可以驳回该工单")
        _require_transition(
            item["status"], "IN_REPAIR",
            "工单状态已变化，仅待验收工单可以驳回返修，请重新查询",
        )
        if reject_pending_order(connection, order_id, user_id) != 1:
            raise ReportError(409, "conflict", "工单状态已变化，本次未驳回，请重新查询")
        summary = connection.execute(
            """SELECT id, status, started_at, completed_at, accepted_at, rating, updated_at
               FROM repair_order WHERE id = ?""", (order_id,),
        ).fetchone()
        if summary is None:
            raise RuntimeError("驳回后无法读取状态")
        result = dict(summary)
    return result  # 必须完成 COMMIT；不经详情接口，不隐式授予正文读取权。


def dispatch_queue(database_path: Path, user_id: int, status: str) -> dict:
    _database_ready(database_path)
    with connect_database(database_path, read_only=True) as connection:
        connection.execute("BEGIN")
        _schema_ready(connection, assignment=True)
        _require_dispatcher(connection, user_id)
        if status not in ORDER_STATES:
            raise ReportError(422, "invalid_request", "status 仅允许 REPORTED、ASSIGNED 或 IN_REPAIR")
        items = list_dispatch_orders(connection, status)
        return {"items": items, "total": len(items)}


def list_escalations(
    database_path: Path, user_id: int, *, stage: str | None, before_id: int | None, limit: int,
) -> dict:
    _database_ready(database_path)
    if not 1 <= limit <= 200 or (before_id is not None and not 1 <= before_id <= 9223372036854775807):
        raise ReportError(422, "invalid_request", "limit 或 before_id 超出允许范围")
    if stage not in (None, "ASSIGNMENT_TIMEOUT", "REPAIR_TIMEOUT"):
        raise ReportError(422, "invalid_request", "stage 仅允许 ASSIGNMENT_TIMEOUT 或 REPAIR_TIMEOUT")
    with connect_database(database_path, read_only=True) as connection:
        connection.execute("BEGIN")
        _schema_ready(connection, escalation=True)
        _require_dispatcher(connection, user_id)
        rows = list_escalation_events(
            connection, stage=stage, before_id=before_id, limit=limit + 1,
        )
        has_more = len(rows) > limit
        items = rows[:limit]
        next_before_id = items[-1]["id"] if has_more and items else None
        return {"items": items, "next_before_id": next_before_id}


def list_repairers(database_path: Path, user_id: int) -> dict:
    _database_ready(database_path)
    with connect_database(database_path, read_only=True) as connection:
        connection.execute("BEGIN")
        _schema_ready(connection, assignment=True)
        _require_dispatcher(connection, user_id)
        return {"items": eligible_repairers(connection)}


def assign_order(database_path: Path, user_id: int, raw_order_id: str, payload: AssignmentCreate) -> dict:
    _database_ready(database_path)
    with connect_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _schema_ready(connection, assignment=True)
        _require_dispatcher(connection, user_id)  # 功能权限先于目标存在性及状态。
        order_id = parse_order_id(raw_order_id)
        item = None if order_id is None else find_visible_order(
            connection, order_id, user_id=user_id,
            allow_management=True, allow_own=False, allow_assigned=False,
        )
        if item is None:
            raise ReportError(404, "not_found", "工单不存在或不可访问")
        _require_transition(
            item["status"], "ASSIGNED", "工单状态已变化，仅已报修工单可以派单，请刷新详情",
        )
        if not eligible_repairers(connection, payload.assigned_to):
            raise ReportError(422, "invalid_repairer", "所选人员不具备当前维修资格，请重新加载候选")
        if assign_reported_order(connection, order_id, payload.assigned_to, user_id) != 1:
            raise ReportError(409, "conflict", "工单状态已变化，本次未派单，请刷新详情")
        updated = find_visible_order(
            connection, order_id, user_id=user_id,
            allow_management=True, allow_own=False, allow_assigned=False,
        )
        if updated is None:
            raise RuntimeError("派单后无法读取工单")
        record_event(connection, user_id, "m3.work_order.assigned", "work_order", order_id)
    return updated  # COMMIT 完成后返回；提交错误由上下文回滚并抛出。


def reassign_order(database_path: Path, user_id: int, raw_order_id: str, payload: AssignmentCreate) -> dict:
    _database_ready(database_path)
    with connect_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _schema_ready(connection, assignment=True)
        _require_dispatcher(connection, user_id)
        order_id = parse_order_id(raw_order_id)
        item = None if order_id is None else find_visible_order(
            connection, order_id, user_id=user_id,
            allow_management=True, allow_own=False, allow_assigned=False,
        )
        if item is None:
            raise ReportError(404, "not_found", "工单不存在或不可访问")
        if item["status"] != "ASSIGNED":
            raise ReportError(409, "conflict", "仅已派单且尚未开始维修的工单可以重新指派")
        if item["assigned_to"] == payload.assigned_to:
            raise ReportError(409, "conflict", "所选维修人员已是当前受理人")
        if not eligible_repairers(connection, payload.assigned_to):
            raise ReportError(422, "invalid_repairer", "所选人员不具备当前维修资格，请重新加载候选")
        if reassign_assigned_order(
            connection, order_id, item["assigned_to"], payload.assigned_to, user_id,
        ) != 1:
            raise ReportError(409, "conflict", "工单指派状态已变化，本次未重新指派，请刷新详情")
        updated = find_visible_order(
            connection, order_id, user_id=user_id,
            allow_management=True, allow_own=False, allow_assigned=False,
        )
        if updated is None:
            raise RuntimeError("重新指派后无法读取工单")
        record_event(connection, user_id, "m3.work_order.reassigned", "work_order", order_id)
    return updated  # COMMIT 完成后返回；提交错误由上下文回滚并抛出。
