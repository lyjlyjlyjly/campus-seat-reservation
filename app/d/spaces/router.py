"""D-R03 空间主数据管理 API；应用装配由 infra 负责。"""

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.common.config import PROJECT_ROOT
from app.common.db import connect_database
from app.d.auth.dependencies import current_user
from app.d.auth.errors import api_error, html_access_response, is_html_navigation
from app.d.auth.users import SessionUser
from app.d.spaces import repository


router = APIRouter(tags=["D 空间主数据"])
EntityId = Annotated[int, Path(gt=0, le=9223372036854775807)]


def _code(value: object) -> object:
    return value.strip().upper() if isinstance(value, str) else value


def _require_update(model: BaseModel) -> BaseModel:
    if not model.model_fields_set:
        raise ValueError("至少提供一个要更新的字段")
    return model


def _reject_null_updates(model: BaseModel, nullable: tuple[str, ...] = ()) -> BaseModel:
    if any(name in model.model_fields_set and getattr(model, name) is None
           for name in model.model_fields_set if name not in nullable):
        raise ValueError("更新字段不能为 null")
    return _require_update(model)


class BuildingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Z0-9][A-Z0-9_-]*$")
    name: str = Field(min_length=1, max_length=120)

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: object) -> object:
        return _code(value)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class BuildingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    is_active: bool | None = Field(default=None, strict=True)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def has_changes(self):
        return _reject_null_updates(self)


class DepartmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Z0-9][A-Z0-9_-]*$")
    name: str = Field(min_length=1, max_length=120)

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: object) -> object:
        return _code(value)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class DepartmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    is_active: bool | None = Field(default=None, strict=True)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def has_changes(self):
        return _reject_null_updates(self)


class RoomCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    capacity: int = Field(strict=True, gt=0, le=10000)
    building_id: int = Field(strict=True, gt=0, le=9223372036854775807)
    room_type: str = Field(min_length=1, max_length=40, pattern=r"^[A-Z0-9][A-Z0-9_-]*$")
    department_code: str | None = Field(default=None, min_length=1, max_length=32)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("room_type", mode="before")
    @classmethod
    def normalize_room_type(cls, value: object) -> object:
        return _code(value)

    @field_validator("department_code", mode="before")
    @classmethod
    def normalize_department_code(cls, value: object) -> object:
        return _code(value)


class RoomUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    capacity: int | None = Field(default=None, strict=True, gt=0, le=10000)
    building_id: int | None = Field(default=None, strict=True, gt=0, le=9223372036854775807)
    room_type: str | None = Field(
        default=None, min_length=1, max_length=40, pattern=r"^[A-Z0-9][A-Z0-9_-]*$"
    )
    department_code: str | None = Field(default=None, min_length=1, max_length=32)
    is_active: bool | None = Field(default=None, strict=True)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("room_type", mode="before")
    @classmethod
    def normalize_room_type(cls, value: object) -> object:
        return _code(value)

    @field_validator("department_code", mode="before")
    @classmethod
    def normalize_department_code(cls, value: object) -> object:
        return _code(value)

    @model_validator(mode="after")
    def has_changes(self):
        return _reject_null_updates(self, nullable=("building_id", "department_code"))


class SeatCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    room_id: int = Field(strict=True, gt=0, le=9223372036854775807)
    label: str = Field(min_length=1, max_length=40)
    location: str = Field(min_length=1, max_length=120)
    has_power: bool = Field(default=False, strict=True)

    @field_validator("label", "location", mode="before")
    @classmethod
    def normalize_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class SeatUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str | None = Field(default=None, min_length=1, max_length=40)
    location: str | None = Field(default=None, min_length=1, max_length=120)
    has_power: bool | None = Field(default=None, strict=True)
    is_active: bool | None = Field(default=None, strict=True)

    @field_validator("label", "location", mode="before")
    @classmethod
    def normalize_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def has_changes(self):
        return _reject_null_updates(self)


def _run(request: Request, action, *args, read_only: bool = False, **kwargs):
    try:
        with connect_database(
            request.app.state.settings.database_path, read_only=read_only
        ) as db:
            if not read_only:
                db.execute("BEGIN IMMEDIATE")
            return action(db, *args, **kwargs)
    except repository.SpaceError as error:
        raise api_error(error.status_code, error.message) from error
    except sqlite3.IntegrityError as error:
        raise api_error(409, "空间主数据与已有记录冲突") from error
    except sqlite3.OperationalError as error:
        if str(error).startswith("no such table:"):
            raise api_error(503, "空间主数据迁移尚未安装") from error
        raise


def _user(user: SessionUser = Depends(current_user)) -> SessionUser:
    return user


def _manager(user: SessionUser = Depends(current_user)) -> SessionUser:
    if "admin" not in user.roles:
        raise api_error(403, "需要管理员权限")
    return user


def _values(model: BaseModel) -> dict:
    return model.model_dump(exclude_unset=True)


@router.get("/admin", include_in_schema=False)
def spaces_admin_page(request: Request):
    try:
        _manager(current_user(request))
    except HTTPException as error:
        if is_html_navigation(request):
            return html_access_response(request, error.status_code)
        raise
    return FileResponse(
        PROJECT_ROOT / "web" / "templates" / "d" / "spaces" / "index.html"
    )


@router.get("/buildings")
def buildings(
    request: Request,
    include_inactive: bool = Query(default=True),
    _user: SessionUser = Depends(_user),
) -> dict:
    items = _run(request, repository.list_buildings, include_inactive, read_only=True)
    return {"items": items, "total": len(items)}


@router.post("/buildings", status_code=201)
def create_building(
    payload: BuildingCreate,
    request: Request,
    _user: SessionUser = Depends(_manager),
) -> dict:
    return _run(request, repository.create_building, payload.code, payload.name)


@router.get("/buildings/{building_id}")
def building_detail(
    request: Request, building_id: EntityId, _user: SessionUser = Depends(_user)
) -> dict:
    return _run(request, repository.get_building, building_id, read_only=True)


@router.put("/buildings/{building_id}")
def update_building(
    building_id: EntityId,
    payload: BuildingUpdate,
    request: Request,
    _user: SessionUser = Depends(_manager),
) -> dict:
    return _run(request, repository.update_building, building_id, _values(payload))


@router.delete("/buildings/{building_id}", status_code=204, response_class=Response)
def delete_building(
    building_id: EntityId,
    request: Request,
    _user: SessionUser = Depends(_manager),
) -> Response:
    _run(request, repository.deactivate_building, building_id)
    return Response(status_code=204)


@router.get("/departments")
def departments(
    request: Request,
    include_inactive: bool = Query(default=True),
    _user: SessionUser = Depends(_user),
) -> dict:
    items = _run(request, repository.list_departments, include_inactive, read_only=True)
    return {"items": items, "total": len(items)}


@router.post("/departments", status_code=201)
def create_department(
    payload: DepartmentCreate,
    request: Request,
    _user: SessionUser = Depends(_manager),
) -> dict:
    return _run(request, repository.create_department, payload.code, payload.name)


@router.get("/departments/{code}")
def department_detail(
    request: Request, code: str, _user: SessionUser = Depends(_user)
) -> dict:
    return _run(request, repository.get_department, _code(code), read_only=True)


@router.put("/departments/{code}")
def update_department(
    code: str,
    payload: DepartmentUpdate,
    request: Request,
    _user: SessionUser = Depends(_manager),
) -> dict:
    return _run(request, repository.update_department, _code(code), _values(payload))


@router.delete("/departments/{code}", status_code=204, response_class=Response)
def delete_department(
    code: str,
    request: Request,
    _user: SessionUser = Depends(_manager),
) -> Response:
    _run(request, repository.deactivate_department, _code(code))
    return Response(status_code=204)


@router.get("/rooms")
def rooms(
    request: Request,
    include_inactive: bool = Query(default=True),
    _user: SessionUser = Depends(_user),
) -> dict:
    items = _run(request, repository.list_rooms, include_inactive, read_only=True)
    return {"items": items, "total": len(items)}


@router.post("/rooms", status_code=201)
def create_room(
    payload: RoomCreate,
    request: Request,
    _user: SessionUser = Depends(_manager),
) -> dict:
    return _run(
        request, repository.create_room,
        name=payload.name,
        capacity=payload.capacity,
        building_id=payload.building_id,
        room_type=payload.room_type,
        department_code=payload.department_code,
    )


@router.get("/rooms/{room_id}")
def room_detail(
    request: Request, room_id: EntityId, _user: SessionUser = Depends(_user)
) -> dict:
    return _run(request, repository.get_room, room_id, read_only=True)


@router.put("/rooms/{room_id}")
def update_room(
    room_id: EntityId,
    payload: RoomUpdate,
    request: Request,
    _user: SessionUser = Depends(_manager),
) -> dict:
    return _run(request, repository.update_room, room_id, _values(payload))


@router.delete("/rooms/{room_id}", status_code=204, response_class=Response)
def delete_room(
    room_id: EntityId,
    request: Request,
    _user: SessionUser = Depends(_manager),
) -> Response:
    _run(request, repository.deactivate_room, room_id)
    return Response(status_code=204)


@router.get("/seats")
def seats(
    request: Request,
    include_inactive: bool = Query(default=True),
    _user: SessionUser = Depends(_user),
) -> dict:
    items = _run(request, repository.list_seats, include_inactive, read_only=True)
    return {"items": items, "total": len(items)}


@router.post("/seats", status_code=201)
def create_seat(
    payload: SeatCreate,
    request: Request,
    _user: SessionUser = Depends(_manager),
) -> dict:
    return _run(
        request, repository.create_seat,
        room_id=payload.room_id,
        label=payload.label,
        location=payload.location,
        has_power=payload.has_power,
    )


@router.get("/seats/{seat_id}")
def seat_detail(
    request: Request, seat_id: EntityId, _user: SessionUser = Depends(_user)
) -> dict:
    return _run(request, repository.get_seat, seat_id, read_only=True)


@router.put("/seats/{seat_id}")
def update_seat(
    seat_id: EntityId,
    payload: SeatUpdate,
    request: Request,
    _user: SessionUser = Depends(_manager),
) -> dict:
    return _run(request, repository.update_seat, seat_id, _values(payload))


@router.delete("/seats/{seat_id}", status_code=204, response_class=Response)
def delete_seat(
    seat_id: EntityId,
    request: Request,
    _user: SessionUser = Depends(_manager),
) -> Response:
    _run(request, repository.deactivate_seat, seat_id)
    return Response(status_code=204)
