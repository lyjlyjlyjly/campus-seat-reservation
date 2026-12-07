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


def test_m1_repair_page_links_to_actual_m3_pages(client):
    response = client.get("/m1/repair")
    assert response.status_code == 200
    for target in ("/m3/report", "/m3/my-orders"):
        assert f'href="{target}"' in response.text
        destination = client.get(target)
        assert destination.status_code == 200
        assert destination.headers["content-type"].startswith("text/html")

    response = client.get("/m3/rooms")
    assert response.status_code in (401, 503)
    if response.status_code == 503:
        assert response.json()["error"] == "auth_unavailable"
    else:
        assert response.json()["error"] == "unauthenticated"


def test_m1_r07_rooms_read_shared_v1(client, settings):
    from app.bootstrap import initialize_database
    from app.common.db import connect_database

    initialize_database(settings.database_path)
    with connect_database(settings.database_path) as db:
        db.executemany(
            "INSERT INTO room (id, name, capacity, is_active) VALUES (?, ?, ?, ?)",
            [(41, "开放教室", 30, 1), (42, "停用教室", 20, 0)],
        )
    assert client.get("/m1/rooms").json() == [
        {"id": 41, "name": "开放教室", "capacity": 30}
    ]
    assert client.get("/m1/rooms/41").json()["capacity"] == 30
    assert client.get("/m1/rooms/42").status_code == 404


def test_m1_booking_page_and_javascript_are_served(client):
    from html.parser import HTMLParser

    class BookingScript(HTMLParser):
        source = None

        def handle_starttag(self, tag, attrs):
            if tag == "script":
                self.source = dict(attrs).get("src")

    page = client.get("/m1/booking")
    assert page.status_code == 200
    assert 'href="/m1/repair"' in page.text
    assert 'data-site-shell' in page.text
    assert '/assets/site-shell.js' in page.text
    assert client.get("/m1/operations").status_code == 200
    parser = BookingScript()
    parser.feed(page.text)
    assert parser.source == "/assets/m1/booking.js"
    assert client.get(parser.source).status_code == 200


def test_m1_booking_page_serves_time_selectors_and_seat_grid_assets(client):
    page = client.get("/m1/booking")
    assert page.status_code == 200
    for marker in (
        'id="booking-date"',
        'id="start-hour"',
        'id="duration-hours"',
        'id="seat-legend"',
        'class="seat-grid"',
    ):
        assert marker in page.text
    assert 'type="datetime-local"' not in page.text
    css = client.get("/assets/m1/booking.css")
    assert css.status_code == 200
    assert ".seat-grid" in css.text and ".seat-card" in css.text


def test_m1_r03_and_r08_http_booking_lifecycle(client, booking_database):
    from datetime import datetime, timedelta, timezone
    from app.m1.router import current_user_id
    from app.m1.seats import Seat

    class StudyRoom:
        def seat_ids(self, db, room_id):
            return [seat.id for seat in self.seats(db, room_id)]

        def seats(self, db, room_id):
            if room_id != 4:
                return ()
            return (
                Seat(17, "A-17", "靠窗", True),
                Seat(18, "A-18", "靠门", False),
                Seat(19, "A-19", "靠墙", True),
            )

        def available(self, db, seat_id, start, end):
            return seat_id in (17, 18)

    identity = 1
    client.app.dependency_overrides[current_user_id] = lambda: identity
    client.app.state.m1_spaces = StudyRoom()
    start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        minute=0, second=0, microsecond=0
    )
    interval = {
        "start_at": start.isoformat(),
        "end_at": (start + timedelta(hours=2)).isoformat(),
    }
    search_url = "/m1/rooms/4/available-seats"
    reservation_url = "/m1/reservations"
    payload = {"seat_id": 17, **interval}

    assert client.get(search_url, params=interval).json() == [17, 18]
    created = client.post(reservation_url, json=payload)
    assert created.status_code == 201
    detail_url = f"{reservation_url}/{created.json()['id']}"
    assert client.get(search_url, params=interval).json() == [18]
    catalog = client.get("/m1/rooms/4/seats", params=interval).json()
    assert catalog == [
        {"id": 17, "label": "A-17", "location": "靠窗", "has_power": True, "status": "RESERVED"},
        {"id": 18, "label": "A-18", "location": "靠门", "has_power": False, "status": "AVAILABLE"},
        {"id": 19, "label": "A-19", "location": "靠墙", "has_power": True, "status": "UNAVAILABLE"},
    ]
    filtered = client.get("/m1/rooms/4/seats", params={**interval, "power_only": True})
    assert filtered.json() == [catalog[0], catalog[2]]
    assert client.post(reservation_url, json=payload).status_code == 409
    assert client.get(reservation_url).json() == [created.json()]

    identity = 2
    assert client.get(detail_url).status_code == 404
    assert client.post(f"{detail_url}/cancel").status_code == 404

    identity = 1
    assert client.get(detail_url).json() == created.json()
    assert client.post(f"{detail_url}/cancel").json()["status"] == "CANCELLED"
    assert client.get(search_url, params=interval).json() == [17, 18]
    assert client.post(reservation_url, json=payload).status_code == 201


def test_m1_r07_catalog_reports_missing_seat_detail_adapter(client):
    client.app.state.m1_spaces = object()
    response = client.get(
        "/m1/rooms/4/seats",
        params={"start_at": "2030-01-01T09:00:00+08:00",
                "end_at": "2030-01-01T11:00:00+08:00"},
    )
    assert response.status_code == 503
    assert response.json()["detail"] == "座位详情尚未接入"


def test_m1_r03_configured_limit_and_past_times(client, booking_database, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.m1.router import current_user_id

    class OpenRoom:
        def seat_ids(self, db, room_id):
            return (17,)

        def available(self, db, seat_id, start, end):
            return True

    client.app.dependency_overrides[current_user_id] = lambda: 1
    client.app.state.m1_spaces = OpenRoom()
    start = datetime.now(timezone.utc).replace(
        minute=0, second=0, microsecond=0
    ) + timedelta(days=1)
    search_url = "/m1/rooms/4/available-seats"

    def query(begin, duration):
        return {
            "start_at": begin.isoformat(),
            "end_at": (begin + timedelta(hours=duration)).isoformat(),
        }

    def submit(interval):
        return client.post("/m1/reservations", json={"seat_id": 17, **interval})

    monkeypatch.setenv("CAMPUS_M1_MAX_HOURS", "2")
    too_long = query(start, 3)
    past = query(start - timedelta(days=2), 1)
    for rejected in (too_long, past):
        assert client.get(search_url, params=rejected).status_code == 422
        assert submit(rejected).status_code == 422

    allowed = query(start, 2)
    monkeypatch.setenv("CAMPUS_M1_MAX_HOURS", "0")
    assert client.get(search_url, params=allowed).status_code == 503
    assert submit(allowed).status_code == 503
    assert client.get("/m1/reservations").json() == []

    monkeypatch.setenv("CAMPUS_M1_MAX_HOURS", "2")
    assert client.get(search_url, params=allowed).json() == [17]
    assert submit(allowed).status_code == 201
