from types import SimpleNamespace

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.m3 import identity


@pytest.mark.parametrize("mode,status,code", [
    ("valid", 201, None), ("no-session", 401, "unauthenticated"),
    ("transitive-missing", 500, "internal_error"), ("broken", 500, "internal_error"),
])
def test_m3_r01_identity_adapter_uses_only_server_result(monkeypatch, report_app, report_client, mode, status, code):
    report_app.dependency_overrides.clear()

    def load(name):
        assert name == "app.d.auth.dependencies"
        if mode == "transitive-missing":
            raise ModuleNotFoundError("missing implementation dependency", name="app.d.auth.session")
        def current_user(request):
            assert isinstance(request, Request)
            if mode == "no-session":
                raise HTTPException(401, "private auth diagnostics")
            if mode == "broken":
                raise RuntimeError("private auth bug")
            return SimpleNamespace(id=1)  # 仅身份边界替身；业务授权仍查询真实临时库。
        return SimpleNamespace(current_user=current_user)
    monkeypatch.setattr(identity, "import_module", load)
    response = report_client.post("/m3/work-orders", json={"room_id": 10, "fault_type": "OTHER", "description": "损坏"}, headers={"X-User-Id": "2"})
    assert response.status_code == status
    if code:
        assert response.json()["error"] == code
        assert "private" not in response.text


def test_m3_errors_stay_local_with_future_shared_handler(report_app):
    async def shared_handler(request, error):
        return JSONResponse({"shared": True}, status_code=error.status_code)
    report_app.add_exception_handler(HTTPException, shared_handler)

    def unauthenticated():
        raise HTTPException(401, "login required")
    report_app.dependency_overrides[identity.authenticated_reporter] = unauthenticated

    @report_app.get("/shared-test")
    def shared_route():
        raise HTTPException(401)

    # 在应用启动、构建 middleware stack 之前安装未来的共享处理器。
    with TestClient(report_app) as client:
        assert client.get("/m3/rooms").json()["error"] == "unauthenticated"
        assert client.get("/shared-test").json() == {"shared": True}


def test_m3_page_and_assets_are_public_without_broken_login_link(report_client, report_app, monkeypatch):
    # 显式隔离外部登录页面，不依赖 G2 是否合入。
    monkeypatch.setattr(
        report_app.router,
        "routes",
        [
            route for route in report_app.router.routes
            if getattr(route, "path", None) != "/m2/login"
        ],
    )
    response = report_client.get("/m3/report")
    assert response.status_code == 200
    assert 'id="seat-id" name="seat_id"' in response.text
    assert 'for="seat-id"' in response.text
    assert 'data-login-available="false"' in response.text
    assert 'id="report-login" href="/m2/login" hidden' in response.text
    assert "maxlength=" not in response.text  # 原生 maxlength 按 UTF-16 计数，不适用于本契约。
    for asset in ["/assets/styles.css", "/assets/m3/report.css", "/assets/m3/report.js"]:
        assert report_client.get(asset).status_code == 200

    @report_app.get("/m2/login")
    def future_login():
        return {}
    assert 'data-login-available="true"' in report_client.get("/m3/report").text


@pytest.mark.parametrize(("source", "href", "label"), [
    ("dispatch", "/m3/dispatch", "管理派单"),
    ("assigned", "/m3/assigned", "我受理的工单"),
    ("escalations", "/m3/escalations", "超时升级记录"),
    ("report", "/m3/report", "新建报修"),
])
def test_m3_detail_return_is_rendered_from_fixed_source(report_client, source, href, label):
    response = report_client.get(f"/m3/orders/41?from={source}")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert f'id="order-back-link" href="{href}">← 返回{label}</a>' in response.text
    assert "{{BACK_" not in response.text


def test_m3_detail_return_recovers_same_origin_referrer_but_rejects_external(report_client):
    origin = str(report_client.base_url).rstrip("/")
    from_dispatch = report_client.get(
        "/m3/orders/41", headers={"referer": f"{origin}/m3/dispatch"},
    )
    assert 'href="/m3/dispatch">← 返回管理派单</a>' in from_dispatch.text
    external = report_client.get(
        "/m3/orders/41?from=https%3A%2F%2Fevil.example",
        headers={"referer": "https://evil.example/m3/dispatch"},
    )
    assert 'href="/m3/my-orders">← 返回我的工单</a>' in external.text
