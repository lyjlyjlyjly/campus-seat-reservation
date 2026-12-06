"""账号与授权查询：只读取，不写其他模块的表。"""

import sqlite3
from dataclasses import dataclass
from typing import Optional

from app.d.audit import record_event


@dataclass(frozen=True)
class Credentials:
    """登录校验所需的最小字段，不含展示信息。"""

    id: int
    password_hash: str
    status: str


@dataclass(frozen=True)
class SessionUser:
    """一次请求内的身份快照：角色与权限在认证时展开，便于直接判断。"""

    id: int
    username: str
    display_name: str
    roles: tuple[str, ...]
    permissions: tuple[str, ...]
    department_code: Optional[str] = None

    def can(self, permission: str) -> bool:
        return permission in self.permissions


def find_credentials(connection: sqlite3.Connection, username: str) -> Optional[Credentials]:
    row = connection.execute(
        "SELECT id, password_hash, status FROM app_user WHERE username = ?", (username,)
    ).fetchone()
    if row is None:
        return None
    return Credentials(id=row["id"], password_hash=row["password_hash"], status=row["status"])


def load_identity(connection: sqlite3.Connection, user_id: int) -> Optional[SessionUser]:
    row = connection.execute(
        "SELECT id, username, display_name, status, department_code "
        "FROM app_user WHERE id = ?",
        (user_id,),
    ).fetchone()
    if row is None or row["status"] != "ACTIVE":
        return None
    roles = tuple(
        item["code"]
        for item in connection.execute(
            """
            SELECT r.code
            FROM user_role AS ur
            JOIN role AS r ON r.id = ur.role_id
            WHERE ur.user_id = ?
            ORDER BY r.code
            """,
            (user_id,),
        )
    )
    permissions = tuple(
        item["code"]
        for item in connection.execute(
            """
            SELECT DISTINCT p.code
            FROM user_role AS ur
            JOIN role_permission AS rp ON rp.role_id = ur.role_id
            JOIN permission AS p ON p.id = rp.permission_id
            WHERE ur.user_id = ?
            ORDER BY p.code
            """,
            (user_id,),
        )
    )
    return SessionUser(
        id=row["id"],
        username=row["username"],
        display_name=row["display_name"],
        roles=roles,
        permissions=permissions,
        department_code=row["department_code"],
    )


class DepartmentAssignmentError(Exception):
    """账号院系配置失败，供路由映射为稳定的 HTTP 错误。"""

    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def list_users(connection: sqlite3.Connection) -> list[dict]:
    """返回管理员可见的最小账号信息，不读取凭据或会话表。"""
    rows = connection.execute(
        """
        SELECT id, username, display_name, department_code
        FROM app_user
        ORDER BY id
        """
    ).fetchall()
    return [
        {
            "id": row["id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "department_code": row["department_code"],
        }
        for row in rows
    ]


def assign_department(
    connection: sqlite3.Connection,
    user_id: int,
    department_code: Optional[str],
    *,
    actor_user_id: int,
) -> dict:
    """为账号设置启用院系或清除归属；调用方须在写事务中调用。"""
    user = connection.execute(
        "SELECT id, username, display_name FROM app_user WHERE id = ?", (user_id,)
    ).fetchone()
    if user is None:
        raise DepartmentAssignmentError(404, "not_found", "账号不存在")

    if department_code is not None:
        department = connection.execute(
            "SELECT code FROM department WHERE code = ? AND is_active = 1",
            (department_code,),
        ).fetchone()
        if department is None:
            raise DepartmentAssignmentError(
                422, "invalid_request", "院系不存在或已停用"
            )

    connection.execute(
        "UPDATE app_user SET department_code = ? WHERE id = ?",
        (department_code, user_id),
    )
    record_event(
        connection,
        actor_user_id,
        "auth.user.department_assigned",
        "app_user",
        user_id,
    )
    return {
        "id": user["id"],
        "username": user["username"],
        "display_name": user["display_name"],
        "department_code": department_code,
    }
