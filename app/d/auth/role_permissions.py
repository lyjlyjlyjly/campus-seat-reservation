"""D-R02 角色权限映射查询与替换。"""

import sqlite3

from app.common.db import connect_database
from app.d.audit import record_event


class RolePermissionError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _role_item(connection: sqlite3.Connection, role: sqlite3.Row) -> dict:
    permissions = connection.execute(
        """SELECT p.code
           FROM role_permission AS rp
           JOIN permission AS p ON p.id = rp.permission_id
           WHERE rp.role_id = ? ORDER BY p.code""",
        (role["id"],),
    ).fetchall()
    return {
        "code": role["code"],
        "name": role["name"],
        "permission_codes": [permission["code"] for permission in permissions],
    }


def list_role_permissions(database_path) -> list[dict]:
    with connect_database(database_path, read_only=True) as connection:
        roles = connection.execute(
            "SELECT id, code, name FROM role ORDER BY code"
        ).fetchall()
        return [_role_item(connection, role) for role in roles]


def list_permissions(database_path) -> list[dict]:
    with connect_database(database_path, read_only=True) as connection:
        rows = connection.execute(
            "SELECT code, description FROM permission ORDER BY code"
        ).fetchall()
        return [dict(row) for row in rows]


def replace_role_permissions(
    database_path, role_code: str, permission_codes: list[str], *, actor_user_id: int
) -> dict:
    if len(set(permission_codes)) != len(permission_codes):
        raise RolePermissionError(422, "invalid_request", "权限码不能重复")

    with connect_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        role = connection.execute(
            "SELECT id, code, name FROM role WHERE code = ?", (role_code,)
        ).fetchone()
        if role is None:
            raise RolePermissionError(404, "not_found", "角色不存在")
        if role_code == "admin":
            raise RolePermissionError(409, "conflict", "内置 admin 角色权限不可修改")

        permission_ids: dict[str, int] = {}
        if permission_codes:
            placeholders = ", ".join("?" for _ in permission_codes)
            rows = connection.execute(
                f"SELECT id, code FROM permission WHERE code IN ({placeholders})",
                permission_codes,
            ).fetchall()
            permission_ids = {row["code"]: row["id"] for row in rows}
        unknown = sorted(set(permission_codes) - permission_ids.keys())
        if unknown:
            raise RolePermissionError(422, "invalid_request", "包含未知权限码")

        connection.execute("DELETE FROM role_permission WHERE role_id = ?", (role["id"],))
        connection.executemany(
            "INSERT INTO role_permission (role_id, permission_id) VALUES (?, ?)",
            [(role["id"], permission_ids[code]) for code in permission_codes],
        )
        item = _role_item(connection, role)
        record_event(
            connection,
            actor_user_id,
            "auth.role.permissions_replaced",
            "role",
            role["id"],
        )
        return item
