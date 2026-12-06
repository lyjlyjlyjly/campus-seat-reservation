"""通过 loopback HTTP 调用 M1 的维修占用接口。"""

import hmac
import json
import os
import socket
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener


_TOKEN_ENV = "CAMPUS_M1_MAINTENANCE_TOKEN"
_BASE_URL_ENV = "CAMPUS_M1_BASE_URL"
_TIMEOUT_SECONDS = 3.0
_MAX_RESPONSE_BYTES = 16 * 1024


class M1MaintenanceError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _base_url() -> str:
    value = os.environ.get(_BASE_URL_ENV, "http://127.0.0.1:8000").strip()
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
        parsed.port  # Force validation of malformed port values.
    except ValueError as error:
        raise M1MaintenanceError(503, "dependency_unavailable", "M1 本机地址配置无效") from error
    if (
        parsed.scheme != "http"
        or hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise M1MaintenanceError(503, "dependency_unavailable", "M1 地址必须是 HTTP loopback 地址")
    return value.rstrip("/")


def _token() -> str:
    value = os.environ.get(_TOKEN_ENV, "")
    other = os.environ.get("CAMPUS_M1_INTERNAL_TOKEN", "")
    if len(value.encode("utf-8")) < 32 or (
        other and hmac.compare_digest(value, other)
    ):
        raise M1MaintenanceError(503, "dependency_unavailable", "M1 维修调用令牌未单独配置")
    return value


def _request(method: str, path: str, payload: dict | None = None) -> dict:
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
    # Never route a loopback service call through HTTP_PROXY/HTTPS_PROXY.
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(request, timeout=_TIMEOUT_SECONDS) as response:
            status = response.status
            body = response.read(_MAX_RESPONSE_BYTES + 1)
    except HTTPError as error:
        status = error.code
        body = error.read(_MAX_RESPONSE_BYTES + 1)
    except (URLError, TimeoutError, socket.timeout, OSError) as error:
        raise M1MaintenanceError(
            503, "dependency_unavailable", "M1 维修状态服务暂不可用，请重试",
        ) from error

    if method == "DELETE" and status == 404:
        raise M1MaintenanceError(404, "not_found", "M1 中不存在该工单的维修占用")
    if len(body) > _MAX_RESPONSE_BYTES:
        raise M1MaintenanceError(503, "dependency_unavailable", "M1 返回内容超出允许范围")
    if status == 409:
        raise M1MaintenanceError(409, "conflict", "M1 维修占用冲突，请刷新工单和座位状态")
    if status not in ({200, 201} if method == "POST" else {200}):
        raise M1MaintenanceError(503, "dependency_unavailable", "M1 维修状态同步失败，请重试")
    try:
        decoded = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise M1MaintenanceError(503, "dependency_unavailable", "M1 响应格式无效") from error
    if not isinstance(decoded, dict):
        raise M1MaintenanceError(503, "dependency_unavailable", "M1 响应格式无效")
    return decoded


def hold_order(order_id: int, room_id: int, seat_id: int | None) -> None:
    record = _request(
        "POST",
        "/m1/internal/maintenance-holds",
        {"order_id": order_id, "room_id": room_id, "seat_id": seat_id},
    )
    if (
        record.get("source_module") != "M3"
        or record.get("source_id") != order_id
        or record.get("room_id") != room_id
        or record.get("seat_id") != seat_id
    ):
        raise M1MaintenanceError(503, "dependency_unavailable", "M1 返回的维修记录与请求不符")
    if record.get("released_at") is not None:
        raise M1MaintenanceError(409, "conflict", "该工单的维修占用已释放，拒绝延迟重锁")


def release_order(order_id: int) -> None:
    try:
        record = _request("DELETE", f"/m1/internal/maintenance-holds/{order_id}")
    except M1MaintenanceError as error:
        if error.status_code == 404:
            return  # 已无活动占用，按幂等释放成功处理。
        raise
    if record.get("source_module") != "M3" or record.get("source_id") != order_id:
        raise M1MaintenanceError(503, "dependency_unavailable", "M1 返回的维修记录与工单不符")
    if not isinstance(record.get("released_at"), str) or not record["released_at"]:
        raise M1MaintenanceError(503, "dependency_unavailable", "M1 未确认维修占用已释放")
