"""M3 房间报修；由现有 app.main 挂载到 /m3。"""

from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from app.common.config import PROJECT_ROOT
from app.m3.errors import M3Route, ReportError
from app.m3.identity import authenticated_reporter
from app.m3.models import (
    AcceptanceCreate, AssignmentCreate, RepairReject, RepairStart, ReportCreate, parse_order_id,
)
from app.m3 import service


router = APIRouter(route_class=M3Route)

_DETAIL_RETURNS = {
    "dispatch": ("/m3/dispatch", "管理派单"),
    "assigned": ("/m3/assigned", "我受理的工单"),
    "escalations": ("/m3/escalations", "超时升级记录"),
    "report": ("/m3/report", "新建报修"),
}
_DEFAULT_DETAIL_RETURN = ("/m3/my-orders", "我的工单")


def _detail_return(request: Request) -> tuple[str, str]:
    source = request.query_params.get("from")
    if source in _DETAIL_RETURNS:
        return _DETAIL_RETURNS[source]
    referrer = request.headers.get("referer", "")
    try:
        previous = urlsplit(referrer)
        current = urlsplit(str(request.base_url))
    except ValueError:
        return _DEFAULT_DETAIL_RETURN
    if (previous.scheme, previous.netloc) == (current.scheme, current.netloc):
        for href, label in _DETAIL_RETURNS.values():
            if previous.path == href:
                return href, label
    return _DEFAULT_DETAIL_RETURN


def _page(
    request: Request, filename: str, order_id: str = "",
    detail_return: tuple[str, str] = _DEFAULT_DETAIL_RETURN,
) -> HTMLResponse:
    # 仅替换服务端布尔值及已验证的 ASCII 数字 ID，不渲染任意用户文本。
    login_available = any(getattr(route, "path", None) == "/m2/login" for route in request.app.routes)
    page = (PROJECT_ROOT / "web/templates/m3" / filename).read_text(encoding="utf-8")
    page = (page.replace("{{LOGIN_AVAILABLE}}", "true" if login_available else "false")
                .replace("{{ORDER_ID}}", order_id))
    if filename == "order-detail.html":
        page = page.replace(
            'id="order-back-link" href="/m3/my-orders">← 返回我的工单',
            f'id="order-back-link" href="{detail_return[0]}">← 返回{detail_return[1]}',
        )
    return HTMLResponse(page, headers={"Cache-Control": "no-store"} if filename == "order-detail.html" else None)


@router.get("/report", include_in_schema=False, response_class=HTMLResponse)
def report_page(request: Request) -> HTMLResponse:
    return _page(request, "report.html")


@router.get("/my-orders", include_in_schema=False, response_class=HTMLResponse)
def my_orders_page(request: Request) -> HTMLResponse:
    return _page(request, "my-orders.html")


@router.get("/dispatch", include_in_schema=False, response_class=HTMLResponse)
def dispatch_page(request: Request) -> HTMLResponse:
    return _page(request, "dispatch.html")


@router.get("/escalations", include_in_schema=False, response_class=HTMLResponse)
def escalation_page(request: Request) -> HTMLResponse:
    return _page(request, "escalations.html")


@router.get("/orders/{order_id}", include_in_schema=False, response_class=HTMLResponse)
def order_page(order_id: str, request: Request) -> HTMLResponse:
    parse_order_id(order_id)  # 模板只允许十进制数字，不填入任意路径内容或工单资料。
    return _page(request, "order-detail.html", order_id, _detail_return(request))


@router.get("/assigned", include_in_schema=False, response_class=HTMLResponse)
def assigned_page(request: Request) -> HTMLResponse:
    return _page(request, "assigned.html")


@router.get("/rooms")
def rooms(request: Request, reporter_id: int = Depends(authenticated_reporter)) -> dict:
    return {"items": service.list_rooms(request.app.state.settings.database_path, reporter_id)}


@router.get("/rooms/{room_id}/seats")
def room_seats(
    room_id: int, request: Request,
    reporter_id: int = Depends(authenticated_reporter),
) -> dict:
    return {"items": service.list_reportable_seats(
        request.app.state.settings.database_path, reporter_id, room_id,
    )}


@router.post("/work-orders", status_code=201)
def create_work_order(
    payload: ReportCreate, request: Request, reporter_id: int = Depends(authenticated_reporter),
) -> dict:
    return service.create_report(request.app.state.settings.database_path, reporter_id, payload)


@router.get("/work-orders")
def my_orders(request: Request, reporter_id: int = Depends(authenticated_reporter)) -> dict:
    if request.query_params:
        raise ReportError(422, "invalid_request", "本人工单列表不接受查询参数，身份由服务端确定")
    return service.list_my_orders(request.app.state.settings.database_path, reporter_id)


@router.get("/work-orders/dispatch")
def dispatch_orders(request: Request, status: str = "REPORTED", reporter_id: int = Depends(authenticated_reporter)) -> dict:
    return service.dispatch_queue(request.app.state.settings.database_path, reporter_id, status)


@router.get("/repairers")
def repairers(request: Request, reporter_id: int = Depends(authenticated_reporter)) -> dict:
    return service.list_repairers(request.app.state.settings.database_path, reporter_id)


@router.get("/work-orders/assigned")
def assigned_work_orders(request: Request, status: str | None = None, reporter_id: int = Depends(authenticated_reporter)) -> dict:
    if set(request.query_params) - {"status"} or len(request.query_params.getlist("status")) > 1:
        raise ReportError(422, "invalid_request", "本人受理列表仅接受一个可选 status，身份由服务端确定")
    return service.assigned_orders(request.app.state.settings.database_path, reporter_id, status)


@router.get("/work-orders/escalations")
def escalation_events(request: Request, reporter_id: int = Depends(authenticated_reporter)) -> dict:
    params = request.query_params
    allowed = {"stage", "limit", "before_id"}
    if set(params.keys()) - allowed or any(len(params.getlist(key)) > 1 for key in allowed):
        raise ReportError(422, "invalid_request", "事件查询仅接受单个 stage、limit 和 before_id")

    stage = params.get("stage")
    if stage not in (None, "ASSIGNMENT_TIMEOUT", "REPAIR_TIMEOUT"):
        raise ReportError(422, "invalid_request", "stage 仅允许 ASSIGNMENT_TIMEOUT 或 REPAIR_TIMEOUT")

    def positive_integer(name: str, default: int | None) -> int | None:
        raw = params.get(name)
        if raw is None:
            return default
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 19:
            raise ReportError(422, "invalid_request", f"{name} 必须是正整数")
        value = int(raw)
        if value <= 0 or value > 9223372036854775807:
            raise ReportError(422, "invalid_request", f"{name} 超出允许范围")
        return value

    limit = positive_integer("limit", 100)
    before_id = positive_integer("before_id", None)
    if limit is None or limit > 200:
        raise ReportError(422, "invalid_request", "limit 必须在 1 到 200 之间")
    return service.list_escalations(
        request.app.state.settings.database_path, reporter_id,
        stage=stage, before_id=before_id, limit=limit,
    )


@router.post("/work-orders/{order_id}/start")
def start_work_order(
    order_id: str, payload: RepairStart, request: Request,
    reporter_id: int = Depends(authenticated_reporter),
) -> dict:
    return service.start_repair(request.app.state.settings.database_path, reporter_id, order_id)


@router.post("/work-orders/{order_id}/complete")
def complete_work_order(
    order_id: str, payload: RepairStart, request: Request,
    reporter_id: int = Depends(authenticated_reporter),
) -> dict:
    return service.complete_repair(request.app.state.settings.database_path, reporter_id, order_id)


@router.post("/work-orders/{order_id}/accept")
def accept_work_order(
    order_id: str, payload: AcceptanceCreate, request: Request,
    reporter_id: int = Depends(authenticated_reporter),
) -> dict:
    return service.accept_repair(request.app.state.settings.database_path, reporter_id, order_id, payload)


@router.post("/work-orders/{order_id}/reject")
def reject_work_order(
    order_id: str, payload: RepairReject, request: Request,
    reporter_id: int = Depends(authenticated_reporter),
) -> dict:
    return service.reject_repair(request.app.state.settings.database_path, reporter_id, order_id)


@router.post("/work-orders/{order_id}/assign")
def assign_work_order(
    order_id: str, payload: AssignmentCreate, request: Request,
    reporter_id: int = Depends(authenticated_reporter),
) -> dict:
    return service.assign_order(request.app.state.settings.database_path, reporter_id, order_id, payload)


@router.post("/work-orders/{order_id}/reassign")
def reassign_work_order(
    order_id: str, payload: AssignmentCreate, request: Request,
    reporter_id: int = Depends(authenticated_reporter),
) -> dict:
    return service.reassign_order(request.app.state.settings.database_path, reporter_id, order_id, payload)


# /work-orders 下的静态路径必须声明在此动态路径之前。
@router.get("/work-orders/{order_id}")
def order_detail(order_id: str, request: Request, reporter_id: int = Depends(authenticated_reporter)) -> dict:
    return service.read_order(request.app.state.settings.database_path, reporter_id, order_id)
