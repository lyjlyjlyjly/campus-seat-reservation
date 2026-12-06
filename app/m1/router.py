"""M1 预约 HTTP 入口，由 app.main 挂载到 /m1。"""

from datetime import date, datetime, timezone
import hmac
from importlib import import_module
import os
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from app.common.config import PROJECT_ROOT
from app.common.db import connect_database
from app.d.auth.dependencies import require_permission
from app.m1 import attendance, maintenance, reminders, reservations, room_blocks, rooms, seats


router = APIRouter()
RoomId = Annotated[int, Path(gt=0, le=9223372036854775807)]
BlockId = Annotated[int, Path(gt=0, le=9223372036854775807)]
Weekday = Annotated[int, Path(ge=0, le=6)]


@router.get("/operations", include_in_schema=False)
def operations_page() -> FileResponse:
    return FileResponse(PROJECT_ROOT / "web/templates/m1/operations.html")


@router.get("/booking", include_in_schema=False)
def booking_page() -> FileResponse:
    return FileResponse(PROJECT_ROOT / "web/templates/m1/booking.html")


@router.get("/repair", include_in_schema=False)
def repair_page() -> FileResponse:
    return FileResponse(PROJECT_ROOT / "web/templates/m1/repair.html")


class Booking(BaseModel):
    seat_id: int
    start_at: datetime
    end_at: datetime


class Rebook(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_at: datetime
    end_at: datetime


class OpeningHours(BaseModel):
    model_config = ConfigDict(extra="forbid")
    open_hour: int = Field(strict=True, ge=0, le=23)
    close_hour: int = Field(strict=True, ge=0, le=24)


class CheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    room_id: int = Field(strict=True, gt=0, le=9223372036854775807)
    code: str = Field(pattern=r"^[0-9]{8}$")


class RoomBlockCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    room_id: int = Field(strict=True, gt=0, le=9223372036854775807)
    start_at: datetime
    end_at: datetime
    source_id: int = Field(strict=True, gt=0, le=9223372036854775807)


class MaintenanceHoldCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: int = Field(strict=True, gt=0, le=9223372036854775807)
    room_id: int = Field(strict=True, gt=0, le=9223372036854775807)
    seat_id: int | None = Field(default=None, strict=True, gt=0, le=9223372036854775807)


def current_user(request: Request):
    cached = getattr(request.state, "m1_session_user", None)
    if cached is not None:
        return cached
    try:
        auth = import_module("app.d.auth.dependencies")
    except ModuleNotFoundError as exc:
        if exc.name != "app.d.auth.dependencies":
            raise
        raise HTTPException(503, "共享登录尚未接入") from exc
    user = auth.current_user(request)
    request.state.m1_session_user = user
    return user


def optional_current_user(request: Request):
    """目录允许匿名访问；无效或不可用会话按公共用户处理。"""
    if hasattr(request.state, "m1_session_user"):
        return request.state.m1_session_user
    try:
        return current_user(request)
    except HTTPException as exc:
        if exc.status_code == 401 or (
            exc.status_code == 503 and exc.detail == "共享登录尚未接入"
        ):
            request.state.m1_session_user = None
            return None
        raise


def current_user_id(user=Depends(current_user)) -> int:
    return user.id


require_opening_hours_permission = require_permission("m1:manage_opening_hours")
require_operations_permission = require_permission("m1:operate")


def check_in_secret() -> bytes:
    secret = os.environ.get("CAMPUS_M1_CHECK_IN_SECRET", "").encode("utf-8")
    if len(secret) < 32:
        raise HTTPException(503, "签到密钥尚未配置")
    return secret


def require_internal_token(request: Request) -> str:
    configured = os.environ.get("CAMPUS_M1_INTERNAL_TOKEN", "")
    if len(configured.encode("utf-8")) < 32:
        raise HTTPException(503, "内部调用令牌尚未配置")
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer ") or not hmac.compare_digest(header[7:], configured):
        raise HTTPException(401, "内部调用认证失败")
    return "M2"


def require_maintenance_token(request: Request) -> str:
    configured = os.environ.get("CAMPUS_M1_MAINTENANCE_TOKEN", "")
    room_block_token = os.environ.get("CAMPUS_M1_INTERNAL_TOKEN", "")
    if len(configured.encode("utf-8")) < 32 or (
        len(room_block_token.encode("utf-8")) >= 32
        and hmac.compare_digest(configured, room_block_token)
    ):
        raise HTTPException(503, "M3 维修调用令牌未单独配置")
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer ") or not hmac.compare_digest(header[7:], configured):
        raise HTTPException(401, "M3 内部调用认证失败")
    return "M3"


def spaces(request: Request) -> reservations.Spaces:
    adapter = getattr(request.app.state, "m1_spaces", None)
    if adapter is None:
        raise HTTPException(503, "空间主数据尚未接入")
    return adapter


def run(request: Request, action, *args, read_only: bool = False):
    try:
        with connect_database(request.app.state.settings.database_path, read_only=read_only) as db:
            return action(db, *args)
    except reservations.ReservationError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    except sqlite3.OperationalError as exc:
        code = getattr(exc, "sqlite_errorname", "")
        if code.startswith(("SQLITE_BUSY", "SQLITE_LOCKED", "SQLITE_CANTOPEN")) or (
            str(exc) in {"no such table: reservation", "no such table: room",
                         "no such table: seat",
                         "no such table: m1_room_opening_hours", "no such table: m1_maintenance_hold",
                         "no such table: m1_room_block",
                         "database is locked",
                         "unable to open database file"}
        ):
            raise HTTPException(503, "预约数据库暂不可用，请稍后重试") from exc
        raise


@router.get("/rooms")
def list_rooms(request: Request, user=Depends(optional_current_user)):
    adapter = getattr(request.app.state, "m1_spaces", None)
    department_code = None if user is None else user.department_code
    return run(request, rooms.list_rooms, adapter, department_code, read_only=True)


@router.get("/rooms/{room_id}")
def room_detail(
    request: Request, room_id: int, user=Depends(optional_current_user),
):
    adapter = getattr(request.app.state, "m1_spaces", None)
    department_code = None if user is None else user.department_code
    return run(request, rooms.room_detail, room_id, adapter, department_code, read_only=True)


@router.get("/rooms/{room_id}/seats")
def list_seats(
    request: Request, room_id: int, start_at: datetime, end_at: datetime,
    power_only: bool = False, adapter: seats.SeatCatalog = Depends(spaces),
    user=Depends(optional_current_user),
):
    if not callable(getattr(adapter, "seats", None)):
        raise HTTPException(503, "座位详情尚未接入")
    return run(
        request, seats.list_seats, adapter, room_id,
        start_at, end_at, power_only,
        None if user is None else user.department_code, read_only=True,
    )


@router.get("/rooms/{room_id}/available-seats")
def available_seats(
    request: Request, room_id: int, start_at: datetime, end_at: datetime,
    adapter: reservations.Spaces = Depends(spaces),
    user=Depends(optional_current_user),
):
    return run(
        request, reservations.search, adapter, room_id, start_at, end_at,
        None if user is None else user.department_code, read_only=True,
    )


@router.post("/reservations", status_code=201)
def create_reservation(
    request: Request, booking: Booking, user_id: int = Depends(current_user_id),
    adapter: reservations.Spaces = Depends(spaces),
    user=Depends(optional_current_user),
):
    return run(
        request, reservations.book, adapter, user_id,
        booking.seat_id, booking.start_at, booking.end_at,
        None if user is None else user.department_code,
    )


@router.post("/reservations/{reservation_id}/rebook", status_code=201)
def rebook_reservation(
    request: Request, reservation_id: int, payload: Rebook,
    user_id: int = Depends(current_user_id),
    adapter: reservations.Spaces = Depends(spaces),
    user=Depends(optional_current_user),
):
    return run(
        request, reservations.rebook, adapter, user_id, reservation_id,
        payload.start_at, payload.end_at,
        None if user is None else user.department_code,
    )


@router.get("/reservations")
def my_reservations(request: Request, user_id: int = Depends(current_user_id)):
    return run(request, reservations.list_owned, user_id, read_only=True)


@router.get("/reservations/{reservation_id}")
def reservation_detail(
    request: Request, reservation_id: int, user_id: int = Depends(current_user_id),
):
    return run(request, reservations.detail, user_id, reservation_id, read_only=True)


@router.post("/reservations/{reservation_id}/cancel")
def cancel_reservation(
    request: Request, reservation_id: int, user_id: int = Depends(current_user_id),
):
    return run(request, reservations.cancel, user_id, reservation_id)


@router.post("/reservations/{reservation_id}/check-in")
def check_in_reservation(
    request: Request,
    reservation_id: int,
    payload: CheckIn,
    user_id: int = Depends(current_user_id),
    adapter: reservations.Spaces = Depends(spaces),
):
    secret = check_in_secret()
    return run(
        request, attendance.check_in, adapter, user_id, reservation_id,
        payload.room_id, payload.code, secret, datetime.now(timezone.utc),
    )


@router.get("/operations/rooms/{room_id}/code", dependencies=[Depends(require_operations_permission)])
def room_code(request: Request, response: Response, room_id: RoomId):
    secret = check_in_secret()
    room = run(request, rooms.room_detail, room_id, read_only=True)
    day = datetime.now(attendance.BEIJING).date()
    response.headers["Cache-Control"] = "no-store"
    return {"room": room, "date": day.isoformat(), "code": attendance.daily_code(room_id, day, secret)}


@router.get("/operations/rooms/{room_id}/statistics", dependencies=[Depends(require_operations_permission)])
def statistics(
    request: Request, response: Response, room_id: RoomId, day: date,
    adapter: reservations.Spaces = Depends(spaces),
):
    run(request, rooms.room_detail, room_id, read_only=True)
    result = run(request, attendance.room_statistics, adapter, room_id, day, read_only=True)
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get("/reservation-reminders")
def reservation_reminders(request: Request, user_id: int = Depends(current_user_id)):
    return run(
        request, reminders.current_reminders, user_id, datetime.now(timezone.utc), read_only=True,
    )


@router.get("/reservations/{reservation_id}/history")
def reservation_history(
    request: Request, reservation_id: int, user_id: int = Depends(current_user_id),
):
    return run(request, reservations.status_history, user_id, reservation_id, read_only=True)


@router.get("/operations/rooms/{room_id}/opening-hours", dependencies=[Depends(require_opening_hours_permission)])
def get_opening_hours(request: Request, room_id: RoomId):
    return run(request, rooms.list_opening_hours, room_id, read_only=True)


@router.put("/operations/rooms/{room_id}/opening-hours/{weekday}", dependencies=[Depends(require_opening_hours_permission)])
def set_opening_hours(
    request: Request, room_id: RoomId, weekday: Weekday, payload: OpeningHours,
    user_id: int = Depends(current_user_id),
):
    return run(
        request, rooms.set_opening_hours, user_id, room_id, weekday,
        payload.open_hour, payload.close_hour,
    )


@router.delete(
    "/operations/rooms/{room_id}/opening-hours/{weekday}",
    dependencies=[Depends(require_opening_hours_permission)], status_code=204, response_class=Response,
)
def clear_opening_hours(
    request: Request, room_id: RoomId, weekday: Weekday,
    user_id: int = Depends(current_user_id),
):
    run(request, rooms.clear_opening_hours, user_id, room_id, weekday)
    return Response(status_code=204)


@router.get("/operations/rooms/{room_id}/maintenance-history", dependencies=[Depends(require_operations_permission)])
def maintenance_history(request: Request, room_id: RoomId):
    return run(request, maintenance.room_history, room_id, read_only=True)


@router.post("/internal/maintenance-holds")
def create_maintenance_hold(
    request: Request,
    response: Response,
    payload: MaintenanceHoldCreate,
    caller: str = Depends(require_maintenance_token),
):
    record, created = run(
        request, maintenance.create_hold, payload.order_id, payload.room_id, payload.seat_id,
    )
    response.status_code = 201 if created else 200
    return record


@router.delete(
    "/internal/maintenance-holds/{order_id}",
    dependencies=[Depends(require_maintenance_token)],
)
def release_maintenance_hold(request: Request, order_id: BlockId):
    return run(request, maintenance.release_room, order_id)


@router.get("/operations/rooms/{room_id}/room-blocks", dependencies=[Depends(require_operations_permission)])
def room_block_history(request: Request, room_id: RoomId):
    return run(request, room_blocks.room_history, room_id, read_only=True)


@router.post("/internal/room-blocks")
def create_room_block(
    request: Request,
    response: Response,
    payload: RoomBlockCreate,
    caller: str = Depends(require_internal_token),
    adapter: reservations.Spaces = Depends(spaces),
):
    record, created = run(
        request,
        room_blocks.create_block,
        adapter,
        payload.room_id,
        payload.start_at,
        payload.end_at,
        payload.source_id,
        caller,
    )
    response.status_code = 201 if created else 200
    return record


@router.get("/internal/room-blocks/{block_id}", dependencies=[Depends(require_internal_token)])
def get_room_block(request: Request, block_id: BlockId):
    return run(request, room_blocks.get_block, block_id, read_only=True)


@router.get(
    "/internal/room-blocks/by-source/{source_id}",
    dependencies=[Depends(require_internal_token)],
)
def get_room_block_by_source(request: Request, source_id: BlockId):
    return run(request, room_blocks.get_block_by_source, source_id, read_only=True)


@router.delete("/internal/room-blocks/{block_id}", dependencies=[Depends(require_internal_token)])
def release_room_block(request: Request, block_id: BlockId):
    return run(request, room_blocks.release_block, block_id)
