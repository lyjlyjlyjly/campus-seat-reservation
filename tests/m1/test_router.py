from importlib.util import find_spec


def test_reservations_reject_without_shared_auth_or_session(client):
    response = client.get("/m1/reservations")
    try:
        shared_auth_available = find_spec("app.d.auth.dependencies") is not None
    except ModuleNotFoundError:
        shared_auth_available = False

    if shared_auth_available:
        assert response.status_code == 401
        assert response.json()["detail"] == {"code": "unauthenticated", "message": "请先登录"}
    else:
        assert response.status_code == 503
        assert response.json()["detail"] == "共享登录尚未接入"


def test_search_reports_missing_spaces(client):
    response = client.get(
        "/m1/rooms/1/available-seats",
        params={"start_at": "2030-01-01T09:00:00+08:00",
                "end_at": "2030-01-01T11:00:00+08:00"},
    )
    assert response.status_code == 503
    assert response.json()["detail"] == "空间主数据尚未接入"
