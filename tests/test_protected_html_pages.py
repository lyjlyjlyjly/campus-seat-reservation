"""LOCAL-079：受保护 HTML 页仅对明确请求 HTML 的页面导航给出登录/无权引导。"""

from fastapi.testclient import TestClient

from app.main import create_app


HTML = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
PAGES = ("/m2/auth/roles/page", "/m2/audit", "/d/spaces/admin")
PAGE_MARKERS = {
    "/m2/auth/roles/page": "角色权限设置",
    "/m2/audit": "操作审计",
    "/d/spaces/admin": "空间目录",
}


def _login(client: TestClient, username: str, password: str) -> None:
    response = client.post("/m2/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text


def test_protected_pages_keep_json_by_default_and_guide_only_for_html_navigation(seeded_settings):
    application = create_app(seeded_settings)
    with TestClient(application) as anonymous, TestClient(application) as student, \
            TestClient(application) as admin:
        _login(student, "student01", "Student#2026")
        _login(admin, "admin01", "Admin#2026")

        for path in PAGES:
            default = anonymous.get(path)
            assert default.status_code == 401, path
            assert default.headers["content-type"].startswith("application/json"), path
            if path.startswith("/d/spaces/"):
                assert default.json()["detail"]["code"] == "unauthenticated", path
            else:
                assert default.json() == {"error": "unauthenticated", "message": "请先登录"}, path

            guided = anonymous.get(path, headers=HTML)
            assert guided.status_code == 401, path
            assert guided.headers["content-type"].startswith("text/html"), path
            assert guided.headers["cache-control"] == "no-store", path
            assert "前往登录" in guided.text and 'href="/"' in guided.text, path
            assert "/m2/login?next=" in guided.text, path
            assert PAGE_MARKERS[path] not in guided.text, path

            default_denied = student.get(path)
            assert default_denied.status_code == 403, path
            assert default_denied.headers["content-type"].startswith("application/json"), path
            if path.startswith("/d/spaces/"):
                assert default_denied.json()["detail"]["message"] == "需要管理员权限", path
            else:
                assert default_denied.json()["error"] == "forbidden", path

            friendly = student.get(path, headers=HTML)
            assert friendly.status_code == 403, path
            assert friendly.headers["content-type"].startswith("text/html"), path
            assert "无权访问" in friendly.text and "返回首页" in friendly.text, path
            assert "切换账号" in friendly.text, path
            assert PAGE_MARKERS[path] not in friendly.text, path

            allowed = admin.get(path)
            assert allowed.status_code == 200, path
            assert allowed.headers["content-type"].startswith("text/html"), path
            assert PAGE_MARKERS[path] in allowed.text, path


def test_api_responses_remain_json_even_when_html_is_accepted(seeded_settings):
    application = create_app(seeded_settings)
    with TestClient(application) as anonymous, TestClient(application) as admin:
        _login(admin, "admin01", "Admin#2026")
        for path in ("/m2/auth/roles", "/m2/audit/events", "/d/spaces/buildings", "/d/spaces/seats"):
            response = anonymous.get(path, headers=HTML)
            assert response.status_code == 401, path
            assert response.headers["content-type"].startswith("application/json"), path
            if path.startswith("/d/spaces/"):
                assert response.json()["detail"]["code"] == "unauthenticated", path
            else:
                assert response.json()["error"] == "unauthenticated", path
        for path in ("/m2/auth/roles", "/m2/audit/events", "/d/spaces/buildings"):
            response = admin.get(path, headers=HTML)
            assert response.status_code == 200, path
            assert response.headers["content-type"].startswith("application/json"), path
            assert "items" in response.json(), path
