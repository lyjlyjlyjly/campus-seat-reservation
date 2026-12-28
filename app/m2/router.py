"""M2 路由：整教室申请、两级审批与申请人撤销（M2-R01–R05 部分）。

权限口径：提交申请需要 `room:apply`（teacher、org_leader），审批需要 `room:approve`
（approver、admin）。申请人只能撤销待审申请；M2→M1 整教室占用按 LOCAL-062 协调顺序调用。
"""

import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

from app.common.config import PROJECT_ROOT
from app.common.db import connect_database

from app.d.auth.dependencies import current_user, require_permission
from app.d.auth.errors import api_error, html_access_response, is_html_navigation
from app.d.auth.users import SessionUser
from app.d.audit import list_events
from app.m2 import applications, m1_room_blocks
from app.m2.times import InvalidBookingConfiguration, InvalidPeriod, max_booking_hours, parse_period

router = APIRouter()

_TEMPLATES = PROJECT_ROOT / "web" / "templates"

APPLY_PERMISSION = "room:apply"
APPROVE_PERMISSION = "room:approve"


class ApplicationCreate(BaseModel):
    room_id: int = Field(gt=0)
    start_at: str = Field(min_length=10, max_length=40)
    end_at: str = Field(min_length=10, max_length=40)
    purpose: str = Field(min_length=2, max_length=200)
    attendee_count: int = Field(ge=1, le=500)

    @field_validator("purpose", mode="before")
    @classmethod
    def strip_purpose(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class DecisionCreate(BaseModel):
    note: Optional[str] = Field(default=None, max_length=200)

    @field_validator("note", mode="before")
    @classmethod
    def strip_note(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value


def _rejected(error: applications.ApplicationRejected) -> Exception:
    return api_error(error.status_code, error.message, error.code)


def audit_admin(user: SessionUser = Depends(current_user)) -> SessionUser:
    if "admin" not in user.roles:
        raise api_error(403, "需要管理员角色")
    return user


@router.get("/login", include_in_schema=False)
def login_page() -> FileResponse:
    """登录页公开可访问；页面本身不渲染任何用户数据。"""
    return FileResponse(_TEMPLATES / "m2-login.html")


@router.get("/apply", include_in_schema=False)
def apply_page() -> FileResponse:
    return FileResponse(_TEMPLATES / "m2-apply.html")


@router.get("/approve", include_in_schema=False)
def approve_page() -> FileResponse:
    return FileResponse(_TEMPLATES / "m2-approve.html")


@router.get("/audit", include_in_schema=False)
def audit_page(request: Request):
    try:
        audit_admin(current_user(request))
    except HTTPException as error:
        if is_html_navigation(request):
            return html_access_response(request, error.status_code)
        raise
    return FileResponse(
        _TEMPLATES / "m2-audit.html",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/audit/events", tags=["操作审计"])
def get_audit_events(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    before_id: Optional[int] = Query(default=None, gt=0),
    _user: SessionUser = Depends(audit_admin),
) -> dict:
    with connect_database(request.app.state.settings.database_path, read_only=True) as connection:
        items = list_events(connection, limit=limit, before_id=before_id)
    return {"items": items}


@router.get("/rooms", tags=["M2 教室借用"])
def list_rooms(request: Request, _user: SessionUser = Depends(current_user)) -> dict:
    """登录后即可读取，供申请表单选择教室；写主数据仍归 G3。"""
    return {"items": applications.list_rooms(request.app.state.settings.database_path)}


@router.get("/booking-policy", tags=["M2 教室借用"])
def booking_policy(_user: SessionUser = Depends(current_user)) -> dict:
    """返回已登录申请页应展示的最大借用时长。"""
    try:
        return {"max_booking_hours": max_booking_hours()}
    except InvalidBookingConfiguration as error:
        raise api_error(503, str(error), "configuration_unavailable") from error


@router.post("/applications", status_code=201, tags=["M2 教室借用"])
def create_application(
    payload: ApplicationCreate,
    request: Request,
    user: SessionUser = Depends(require_permission(APPLY_PERMISSION)),
) -> dict:
    try:
        start_at, end_at, hours = parse_period(payload.start_at, payload.end_at)
    except InvalidBookingConfiguration as error:
        raise api_error(503, str(error), "configuration_unavailable") from error
    except InvalidPeriod as error:
        raise api_error(422, str(error), "invalid_request") from error

    try:
        item = applications.create_application(
            request.app.state.settings.database_path,
            applicant_id=user.id,
            room_id=payload.room_id,
            start_at=start_at,
            end_at=end_at,
            purpose=payload.purpose,
            attendee_count=payload.attendee_count,
        )
    except applications.ApplicationRejected as error:
        raise _rejected(error) from error
    item["hours"] = hours
    return item


@router.get("/applications", tags=["M2 教室借用"])
def list_my_applications(
    request: Request,
    status: Optional[str] = Query(default=None, description="只看某个状态"),
    user: SessionUser = Depends(require_permission(APPLY_PERMISSION)),
) -> dict:
    if status is not None and status not in applications.STATUSES:
        raise api_error(422, "未知的申请状态", "invalid_request")
    statuses = (status,) if status else ()
    items = applications.list_applications(
        request.app.state.settings.database_path, applicant_id=user.id, statuses=statuses
    )
    return {"items": items, "total": len(items)}


@router.get(
    "/applications/pending",
    tags=["M2 教室借用"],
    summary="列出一级和二级待审批申请",
)
def list_pending_applications(
    request: Request,
    _user: SessionUser = Depends(require_permission(APPROVE_PERMISSION)),
) -> dict:
    items = applications.list_applications(
        request.app.state.settings.database_path,
        statuses=applications.PENDING_STATUSES,
    )
    return {"items": items, "total": len(items)}


@router.get("/applications/{application_id}", tags=["M2 教室借用"])
def get_application(
    application_id: int, request: Request, user: SessionUser = Depends(current_user)
) -> dict:
    item = applications.get_application(request.app.state.settings.database_path, application_id)
    if item is None:
        raise api_error(404, "申请不存在", "not_found")
    if item["applicant"]["id"] != user.id and not user.can(APPROVE_PERMISSION):
        raise api_error(403, "只能查看自己提交的申请", "forbidden")
    return item


@router.post(
    "/applications/{application_id}/cancel",
    tags=["M2 教室借用"],
    summary="撤销本人待审批申请",
    description="仅本人可撤销 PENDING_L1 或 PENDING_L2 状态的申请；已审批或已结束的申请不可撤销。",
)
def cancel_application(
    application_id: int,
    request: Request,
    user: SessionUser = Depends(require_permission(APPLY_PERMISSION)),
) -> dict:
    try:
        item = applications.cancel_application(
            request.app.state.settings.database_path,
            application_id=application_id,
            applicant_id=user.id,
        )
    except applications.ApplicationRejected as error:
        if error.code == "conflict" and m1_room_blocks.token_present():
            current = applications.get_application(
                request.app.state.settings.database_path, application_id,
            )
            if (
                current is not None
                and current["applicant"]["id"] == user.id
                and current["status"] == applications.STATUS_CANCELLED
            ):
                _release_m1_hold(request, application_id, retry=True)
        raise _rejected(error) from error
    if m1_room_blocks.token_present():
        _release_m1_hold(request, application_id, retry=True)
    return item


@router.post(
    "/applications/{application_id}/revoke",
    tags=["M2 教室借用"],
    summary="撤销已批准申请并恢复 M1 教室时段",
    description=(
        "仅 room:approve 权限者可撤销 APPROVED 申请。M2 先记录 REVOKED，再释放 M1 占用；"
        "若释放失败，重复调用本接口可重试。"
    ),
)
def revoke_application(
    application_id: int,
    request: Request,
    user: SessionUser = Depends(require_permission(APPROVE_PERMISSION)),
) -> dict:
    try:
        item = applications.revoke_application(
            request.app.state.settings.database_path,
            application_id=application_id,
            approver_id=user.id,
        )
    except applications.ApplicationRejected as error:
        raise _rejected(error) from error
    _release_m1_hold(request, application_id, retry=True)
    return item


@router.post("/applications/{application_id}/approve", tags=["M2 教室借用"])
def approve_application(
    application_id: int,
    payload: DecisionCreate,
    request: Request,
    user: SessionUser = Depends(require_permission(APPROVE_PERMISSION)),
) -> dict:
    return _decide(request, user, application_id, approved=True, note=payload.note)


@router.post("/applications/{application_id}/reject", tags=["M2 教室借用"])
def reject_application(
    application_id: int,
    payload: DecisionCreate,
    request: Request,
    user: SessionUser = Depends(require_permission(APPROVE_PERMISSION)),
) -> dict:
    if not payload.note:
        raise api_error(422, "驳回必须填写理由", "invalid_request")
    return _decide(request, user, application_id, approved=False, note=payload.note)


def _decide(
    request: Request, user: SessionUser, application_id: int, *, approved: bool, note: Optional[str]
) -> dict:
    database_path = request.app.state.settings.database_path
    snapshot = None
    if approved:
        try:
            snapshot = applications.final_approval_snapshot(
                database_path, application_id=application_id, approver_id=user.id,
            )
        except applications.ApplicationRejected as error:
            raise _rejected(error) from error
        if snapshot is not None:
            try:
                m1_room_blocks.create_application_hold(
                    snapshot["id"], snapshot["room_id"], snapshot["start_at"], snapshot["end_at"],
                )
            except m1_room_blocks.M1RoomBlockError as error:
                raise _m1_error(error) from error

    try:
        item = applications.decide_application(
            database_path,
            application_id=application_id,
            approver_id=user.id,
            approved=approved,
            note=note,
        )
    except applications.ApplicationRejected as error:
        if snapshot is not None:
            current = applications.get_application(database_path, application_id)
            if current is None or current["status"] != applications.STATUS_APPROVED:
                _release_m1_hold(request, application_id, retry=False)
        elif error.code == "conflict":
            current = applications.get_application(database_path, application_id)
            if current is not None and current["status"] in {
                applications.STATUS_REJECTED,
                applications.STATUS_REVOKED,
                applications.STATUS_CANCELLED,
            } and m1_room_blocks.token_present():
                _release_m1_hold(request, application_id, retry=False)
        raise _rejected(error) from error
    except sqlite3.Error as error:
        if snapshot is None:
            raise
        current = applications.get_application(database_path, application_id)
        if current is None or current["status"] != applications.STATUS_APPROVED:
            _release_m1_hold(request, application_id, retry=False)
        raise api_error(503, "审批状态暂未保存，请刷新申请后重试", "database_busy") from error

    if item["status"] == applications.STATUS_REJECTED and m1_room_blocks.token_present():
        _release_m1_hold(request, application_id, retry=True)
    return item


def _release_m1_hold(request: Request, application_id: int, *, retry: bool) -> None:
    try:
        m1_room_blocks.release_application_hold(application_id)
    except m1_room_blocks.M1RoomBlockError as error:
        if retry:
            message = "M2 状态已保存，但 M1 教室恢复未同步；请修复依赖后重复同一请求重试"
        else:
            message = "申请状态已变化且 M1 占用补偿失败；请重试审批请求以完成恢复"
        raise api_error(503, message, "dependency_unavailable") from error


def _m1_error(error: m1_room_blocks.M1RoomBlockError) -> Exception:
    return api_error(error.status_code, error.message, error.code)
