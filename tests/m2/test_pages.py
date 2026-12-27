"""G2 页面可访问性：登录、申请、审批三个页面与它们引用的静态资源。

不启动浏览器，只断言服务端交付的 HTML/JS/CSS，交互逻辑靠 API 测试覆盖。
"""

from fastapi.testclient import TestClient

PAGES = {
    "/m2/login": ('data-page="login"', "登录"),
    "/m2/apply": ('data-page="apply"', "整教室借用申请"),
    "/m2/approve": ('data-page="approve"', "教室借用审批台"),
}


def test_pages_are_served_without_login(seeded_client: TestClient):
    for path, (marker, title) in PAGES.items():
        response = seeded_client.get(path)
        assert response.status_code == 200, path
        assert response.headers["content-type"].startswith("text/html"), path
        body = response.text
        assert marker in body, path
        assert title in body, path
        assert "/assets/m2.js" in body and "/assets/m2.css" in body, path
        if path != "/m2/login":
            # 业务页只通过接口取数，服务端不渲染任何账号数据。
            assert "Teacher#2026" not in body


def test_static_assets_are_served(seeded_client: TestClient):
    for path in (
        "/assets/m2.js", "/assets/m2.css", "/assets/site-shell.js",
        "/assets/site-shell.css", "/assets/d/audit/events.js",
    ):
        response = seeded_client.get(path)
        assert response.status_code == 200, path
        assert len(response.text) > 200, path

    approve_page = seeded_client.get("/m2/approve").text
    approve_script = seeded_client.get("/assets/m2.js").text
    assert "审批阶段" in approve_page
    assert "一级通过" in approve_script
    assert "二级通过" in approve_script
    assert 'data-site-shell' in approve_page
    assert '/assets/site-shell.js' in approve_page
    shell_script = seeded_client.get("/assets/site-shell.js").text
    assert '"/m2/audit"' in shell_script
    assert 'role: "admin"' in shell_script


def test_m2_r05_cancel_endpoint_documents_allowed_states(seeded_client: TestClient):
    response = seeded_client.get("/openapi.json")
    assert response.status_code == 200
    operation = response.json()["paths"]["/m2/applications/{application_id}/cancel"]["post"]
    assert operation["summary"] == "撤销本人待审批申请"
    assert "PENDING_L1" in operation["description"]
    assert "PENDING_L2" in operation["description"]
    assert "已审批或已结束" in operation["description"]


def test_m2_r03_pending_endpoint_documents_both_stages(seeded_client: TestClient):
    response = seeded_client.get("/openapi.json")
    assert response.status_code == 200
    operation = response.json()["paths"]["/m2/applications/pending"]["get"]
    assert operation["summary"] == "列出一级和二级待审批申请"


def test_m2_r06_revoke_endpoint_documents_permission_and_retry(seeded_client: TestClient):
    response = seeded_client.get("/openapi.json")
    assert response.status_code == 200
    operation = response.json()["paths"]["/m2/applications/{application_id}/revoke"]["post"]
    assert operation["summary"] == "撤销已批准申请并恢复 M1 教室时段"
    assert "room:approve" in operation["description"]
    assert "重复调用本接口可重试" in operation["description"]


def test_login_page_does_not_expose_seed_credentials(seeded_client: TestClient):
    body = seeded_client.get("/m2/login").text
    assert 'name="username"' in body
    assert 'name="password"' in body
    assert "演示账号" not in body
    for credential in (
        "teacher01", "Teacher#2026", "leader01", "Leader#2026",
        "approver01", "Approver#2026", "student01", "Student#2026",
    ):
        assert credential not in body


def test_m2_time_labels_and_formatter_are_explicitly_beijing(seeded_client: TestClient):
    apply_page = seeded_client.get("/m2/apply").text
    approve_page = seeded_client.get("/m2/approve").text
    assert "开始整点（北京时间）" in apply_page
    assert "时段（北京时间）" in apply_page
    assert "时段（北京时间）" in approve_page
    for stale in ("开始整点（本地时间）", "时段（本地）"):
        assert stale not in apply_page
        assert stale not in approve_page
    script = seeded_client.get("/assets/m2.js").text
    assert 'timeZone: "Asia/Shanghai"' in script
    assert 'hourCycle: "h23"' in script
    assert "slice(11, 16)" not in script
    assert '" (UTC) · "' not in script
