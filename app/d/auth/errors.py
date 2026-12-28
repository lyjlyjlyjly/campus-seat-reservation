"""G2 的 /m2 接口错误响应体：{"error": "<code>", "message": "<中文说明>"}。

其他模块保留各自现有的 HTTP 错误响应约定；M3 在其路由内适配共享认证异常。
"""

from html import escape
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


DEFAULT_CODES = {
    400: "bad_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    422: "invalid_request",
    500: "internal_error",
}


def api_error(status_code: int, message: str, code: str = "") -> HTTPException:
    """构造带固定错误码的异常，交给 install_error_handlers 渲染。"""
    return HTTPException(
        status_code=status_code,
        detail={"code": code or DEFAULT_CODES.get(status_code, "error"), "message": message},
    )


def _render(status_code: int, detail) -> JSONResponse:
    if isinstance(detail, dict) and "message" in detail:
        code = str(detail.get("code") or DEFAULT_CODES.get(status_code, "error"))
        message = str(detail["message"])
    else:
        code = DEFAULT_CODES.get(status_code, "error")
        message = str(detail)
    return JSONResponse(status_code=status_code, content={"error": code, "message": message})


def install_error_handlers(application: FastAPI) -> None:
    @application.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, error: StarletteHTTPException):
        if not request.url.path.startswith("/m2/"):
            return await http_exception_handler(request, error)
        return _render(error.status_code, error.detail)

    @application.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, error: RequestValidationError):
        if not request.url.path.startswith("/m2/"):
            return await request_validation_exception_handler(request, error)
        # 只回报字段位置，不回显完整输入，避免把口令写进响应或日志。
        first = error.errors()[0] if error.errors() else {}
        location = ".".join(str(part) for part in first.get("loc", ()) if part != "body")
        message = f"请求参数不合法：{location or 'body'}"
        return _render(422, {"code": "invalid_request", "message": message})


def is_html_navigation(request: Request) -> bool:
    """只有浏览器明确请求 HTML 的页面导航才使用引导页，API 与默认请求保持 JSON。"""
    return "text/html" in request.headers.get("accept", "").lower()


def html_access_response(request: Request, status_code: int) -> HTMLResponse:
    """受保护 HTML 页的未登录/无权引导；不包含任何业务数据。"""
    target = request.url.path
    if request.url.query:
        target += "?" + request.url.query
    login_href = "/m2/login?" + urlencode({"next": target})
    if status_code == 401:
        title = "需要登录"
        message = "请先登录后再访问此页面。"
        action = f'<a href="{escape(login_href, quote=True)}">前往登录</a>'
    else:
        title = "无权访问"
        message = "当前账号没有访问此页面的权限。"
        action = f'<a href="{escape(login_href, quote=True)}">切换账号</a>'
    body = (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{title} · 校园资源服务平台</title>'
        '<style>body{margin:0;padding:32px 24px;background:#f2f5f8;color:#173047;'
        'font:16px/1.7 "Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}'
        'main{max-width:36rem;margin:4rem auto;padding:1.25rem 1.5rem;border:1px solid #d9e3eb;'
        'border-radius:12px;background:#fff;box-shadow:0 8px 28px rgba(23,48,71,.06)}'
        'h1{font-size:1.3rem;margin:0 0 .5rem}p{margin:0 0 1rem}'
        'a{display:inline-block;margin-right:.75rem;padding:.45rem .9rem;border:1px solid #245d84;'
        'border-radius:6px;color:#245d84;text-decoration:none}a:hover{background:#eef3f7}'
        'a:focus-visible{outline:3px solid #648dae;outline-offset:3px}</style></head>'
        f'<body><main><h1>{title}</h1><p>{message}</p><p>{action}'
        '<a href="/">返回首页</a></p></main></body></html>'
    )
    return HTMLResponse(body, status_code=status_code, headers={"Cache-Control": "no-store"})
