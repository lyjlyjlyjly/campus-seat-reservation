"""认证接口：登录、退出、当前身份。挂在 /m2 下，三组共用同一会话。"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.common.config import PROJECT_ROOT
from app.common.db import connect_database
from app.d.auth import users
from app.d.auth.errors import api_error, html_access_response, is_html_navigation
from app.d.auth.dependencies import current_user
from app.d.auth.password import verify_password
from app.d.auth.session import (
    COOKIE_NAME,
    SESSION_TTL_MINUTES,
    create_session,
    find_session_user,
    revoke_session,
)
from app.d.auth.role_permissions import (
    RolePermissionError,
    list_permissions,
    list_role_permissions,
    replace_role_permissions,
)
from app.d.auth.users import SessionUser, find_credentials


router = APIRouter()

# 账号不存在时也做一次同等代价的派生校验，避免用响应时间枚举用户名。
_DUMMY_HASH = "pbkdf2_sha256$200000$" + "00" * 16 + "$" + "11" * 32


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class RolePermissionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    permission_codes: list[str] = Field(max_length=100)

    @field_validator("permission_codes")
    @classmethod
    def unique_permission_codes(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("权限码不能重复")
        return value


class UserDepartmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_code: str | None = Field(min_length=1, max_length=64)

    @field_validator("department_code")
    @classmethod
    def department_code_has_no_padding(cls, value: str | None) -> str | None:
        if value is not None and value.strip() != value:
            raise ValueError("院系代码不能包含首尾空白")
        return value


def admin_user(user: SessionUser = Depends(current_user)) -> SessionUser:
    if "admin" not in user.roles:
        raise api_error(403, "需要管理员角色")
    return user


def _role_permission_error(error: RolePermissionError):
    return api_error(error.status_code, error.message, error.code)


def _identity(user: SessionUser) -> dict:
    return {
        "username": user.username,
        "display_name": user.display_name,
        "roles": list(user.roles),
        "permissions": list(user.permissions),
        "department_code": user.department_code,
    }


def _department_assignment_error(error: users.DepartmentAssignmentError):
    return api_error(error.status_code, error.message, error.code)


@router.post("/auth/login", tags=["认证"])
def login(payload: LoginRequest, request: Request, response: Response) -> dict:
    settings = request.app.state.settings
    with connect_database(settings.database_path) as connection:
        credentials = find_credentials(connection, payload.username)

    stored = credentials.password_hash if credentials is not None else _DUMMY_HASH
    matched = verify_password(payload.password, stored)
    if credentials is None or not matched or credentials.status != "ACTIVE":
        # 不区分“账号不存在”“口令错误”“账号停用”，也不创建会话。
        raise api_error(401, "用户名或口令错误")

    token, expires_at = create_session(settings.database_path, credentials.id)
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_TTL_MINUTES * 60,
        httponly=True,
        samesite="lax",
        path="/",
    )
    user = find_session_user(settings.database_path, token)
    if user is None:  # 并发删除等极端情况，不返回半成品会话。
        raise api_error(401, "登录失败，请重试")

    payload_identity = _identity(user)
    payload_identity["expires_at"] = expires_at
    return payload_identity


@router.post("/auth/logout", tags=["认证"])
def logout(request: Request, response: Response) -> dict:
    settings = request.app.state.settings
    token = request.cookies.get(COOKIE_NAME, "")
    revoked = revoke_session(settings.database_path, token) if token else False
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"status": "logged_out", "revoked": revoked}


@router.get("/auth/me", tags=["认证"])
def me(user: SessionUser = Depends(current_user)) -> dict:
    return _identity(user)


@router.get("/auth/users", tags=["认证与账号"])
def get_users(request: Request, _user: SessionUser = Depends(admin_user)) -> dict:
    with connect_database(request.app.state.settings.database_path, read_only=True) as connection:
        items = users.list_users(connection)
    return {"items": items, "total": len(items)}


@router.put("/auth/users/{user_id}/department", tags=["认证与账号"])
def put_user_department(
    user_id: int,
    payload: UserDepartmentUpdate,
    request: Request,
    user: SessionUser = Depends(admin_user),
) -> dict:
    try:
        with connect_database(request.app.state.settings.database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            item = users.assign_department(
                connection,
                user_id,
                payload.department_code,
                actor_user_id=user.id,
            )
        return item
    except users.DepartmentAssignmentError as error:
        raise _department_assignment_error(error) from error


@router.get("/auth/roles/page", include_in_schema=False)
def role_permissions_page(request: Request):
    try:
        admin_user(current_user(request))
    except HTTPException as error:
        if is_html_navigation(request):
            return html_access_response(request, error.status_code)
        raise
    return FileResponse(
        PROJECT_ROOT / "web" / "templates" / "m2-role-permissions.html",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/auth/roles", tags=["认证与权限"])
def get_role_permissions(
    request: Request, _user: SessionUser = Depends(admin_user)
) -> dict:
    return {
        "items": list_role_permissions(request.app.state.settings.database_path),
        "permissions": list_permissions(request.app.state.settings.database_path),
    }


@router.put("/auth/roles/{role_code}/permissions", tags=["认证与权限"])
def put_role_permissions(
    role_code: str,
    payload: RolePermissionUpdate,
    request: Request,
    user: SessionUser = Depends(admin_user),
) -> dict:
    try:
        return replace_role_permissions(
            request.app.state.settings.database_path,
            role_code,
            payload.permission_codes,
            actor_user_id=user.id,
        )
    except RolePermissionError as error:
        raise _role_permission_error(error) from error
