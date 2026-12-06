"""M2 经 loopback HTTP 请求 M1 管理整教室占用。"""

import json
import os
import socket
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener


_BASE_URL_ENV = "CAMPUS_M1_BASE_URL"
_TOKEN_ENV = "CAMPUS_M1_INTERNAL_TOKEN"
_TIMEOUT_SECONDS = 3.0
_MAX_RESPONSE_BYTES = 16 * 1024


class M1RoomBlockError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def token_present() -> bool:
    return bool(os.environ.get(_TOKEN_ENV, "").strip())


def _base_url() -> str:
    value = os.environ.get(_BASE_URL_ENV, "http://127.0.0.1:8000").strip()
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
        parsed.port
    except ValueError as error:
        raise M1RoomBlockError(503, "dependency_unavailable", "M1 本机地址配置无效") from error
    if (
        parsed.scheme != "http"
        or hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise M1RoomBlockError(503, "dependency_unavailable", "M1 地址必须是 HTTP loopback 地址")
    return value.rstrip("/")


def _token() -> str:
    value = os.environ.get(_TOKEN_ENV, "")
    if len(value.encode("utf-8")) < 32:
        raise M1RoomBlockError(503, "dependency_unavailable", "M1 整室占用令牌尚未配置")
    return value


def _request(method: str, path: str, payload: dict | None = None, *, missing_ok: bool = False):
    base_url = _base_url()
    token = _token()
    data = None if payload is None else json.dumps(payload, separators=(",", ":")).encode("utf-8")
    request = Request(
        f"{base_url}{path}",
        data=data,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
        method=method,
    )
    # 本机模块调用不应被全局 HTTP_PROXY/HTTPS_PROXY 转发。
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(request, timeout=_TIMEOUT_SECONDS) as response:
            status = response.status
            body = response.read(_MAX_RESPONSE_BYTES + 1)
    except HTTPError as error:
        status = error.code
        body = error.read(_MAX_RESPONSE_BYTES + 1)
    except (URLError, TimeoutError, socket.timeout, OSError) as error:
        raise M1RoomBlockError(
            503, "dependency_unavailable", "M1 教室占用服务暂不可用，请重试",
        ) from error

    if status == 404 and missing_ok:
        return None
    if status == 409:
        raise M1RoomBlockError(
            409, "conflict", "M1 该时段已有预约或教室占用，审批未完成",
        )
    expected = {200, 201} if method == "POST" else {200}
    if status not in expected:
        raise M1RoomBlockError(
            503, "dependency_unavailable", "M1 教室占用同步失败，请重试",
        )
    if len(body) > _MAX_RESPONSE_BYTES:
        raise M1RoomBlockError(503, "dependency_unavailable", "M1 返回内容超出允许范围")
    try:
        decoded = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise M1RoomBlockError(503, "dependency_unavailable", "M1 响应格式无效") from error
    if not isinstance(decoded, dict):
        raise M1RoomBlockError(503, "dependency_unavailable", "M1 响应格式无效")
    return decoded


def _validate_source(record: dict, application_id: int) -> None:
    if (
        record.get("source_module") != "M2"
        or record.get("source_type") != "ROOM_APPLICATION"
        or record.get("source_id") != application_id
        or type(record.get("id")) is not int
        or record["id"] <= 0
        or record.get("status") not in {"ACTIVE", "RELEASED"}
    ):
        raise M1RoomBlockError(503, "dependency_unavailable", "M1 返回的占用来源记录不匹配")


def create_application_hold(
    application_id: int,
    room_id: int,
    start_at: str,
    end_at: str,
) -> dict:
    """幂等创建最终审批对应的整教室占用。"""
    record = _request(
        "POST",
        "/m1/internal/room-blocks",
        {
            "room_id": room_id,
            "start_at": start_at,
            "end_at": end_at,
            "source_id": application_id,
        },
    )
    _validate_source(record, application_id)
    if (
        record.get("room_id") != room_id
        or record.get("start_at") != start_at
        or record.get("end_at") != end_at
    ):
        raise M1RoomBlockError(503, "dependency_unavailable", "M1 占用记录与教室申请内容不匹配")
    if record["status"] != "ACTIVE":
        raise M1RoomBlockError(
            409, "conflict", "该教室申请的占用已释放，拒绝延迟重新锁定",
        )
    return record


def release_application_hold(application_id: int) -> dict | None:
    """按唯一来源查找并幂等释放申请占用；旧申请没有记录时无操作。"""
    record = _request(
        "GET",
        f"/m1/internal/room-blocks/by-source/{application_id}",
        missing_ok=True,
    )
    if record is None:
        return None
    _validate_source(record, application_id)
    if record["status"] == "RELEASED":
        return record

    released = _request("DELETE", f"/m1/internal/room-blocks/{record['id']}")
    _validate_source(released, application_id)
    if (
        released.get("id") != record["id"]
        or released.get("status") != "RELEASED"
        or not isinstance(released.get("released_at"), str)
        or not released["released_at"]
    ):
        raise M1RoomBlockError(503, "dependency_unavailable", "M1 未确认教室占用已释放")
    return released
