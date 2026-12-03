"""M1 预约 HTTP 入口，由 app.main 挂载到 /m1。"""

from datetime import datetime
from importlib import import_module
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.common.db import connect_database
from app.m1 import reservations


router = APIRouter()


class Booking(BaseModel):
    seat_id: int
    start_at: datetime
    end_at: datetime


def current_user_id(request: Request) -> int:
    try:
        auth = import_module("app.d.auth.dependencies")
    except ModuleNotFoundError as exc:
        if exc.name != "app.d.auth.dependencies":
            raise
        raise HTTPException(503, "共享登录尚未接入") from exc
    return auth.current_user(request).id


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
            str(exc) in {"no such table: reservation", "database is locked",
                         "unable to open database file"}
        ):
            raise HTTPException(503, "预约数据库暂不可用，请稍后重试") from exc
        raise


@router.get("/rooms/{room_id}/available-seats")
def available_seats(
    request: Request, room_id: int, start_at: datetime, end_at: datetime,
    adapter: reservations.Spaces = Depends(spaces),
):
    return run(request, reservations.search, adapter, room_id, start_at, end_at, read_only=True)


@router.post("/reservations", status_code=201)
def create_reservation(
    request: Request, booking: Booking, user_id: int = Depends(current_user_id),
    adapter: reservations.Spaces = Depends(spaces),
):
    return run(
        request, reservations.book, adapter, user_id,
        booking.seat_id, booking.start_at, booking.end_at,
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
