from datetime import datetime, timedelta, timezone
from app.common.db import connect_database
from app.m1 import opening_hours
from app.m1.router import current_user_id
from app.m1.seats import Seat


class Catalog:
    def seat_ids(self, db, room_id):
        return (31,) if room_id == 11 else ()

    def seats(self, db, room_id):
        return [Seat(identifier, "A-31", "靠窗", True) for identifier in self.seat_ids(db, room_id)]

    def available(self, db, seat_id, start, end):
        return seat_id == 31


def test_m1_r01_opening_hours_use_configured_permission(client, booking_database, m1_permission_user):
    with connect_database(booking_database) as db:
        db.execute("INSERT INTO room (id, name, capacity) VALUES (11, '测试教室', 20)")
    client.app.state.m1_spaces = Catalog()
    client.app.dependency_overrides[current_user_id] = lambda: 1
    permissions = m1_permission_user
    start = (datetime.now(opening_hours.BEIJING) + timedelta(days=2)).replace(
        hour=9, minute=0, second=0, microsecond=0,
    )
    params = {"start_at": start.isoformat(), "end_at": (start + timedelta(hours=2)).isoformat()}
    rule = "/m1/operations/rooms/11/opening-hours"
    day_rule = f"{rule}/{start.weekday()}"
    ids = "/m1/rooms/11/available-seats"
    details = "/m1/rooms/11/seats"
    booking = {"seat_id": 31, **params}

    permissions.add("m1:operate")
    assert client.get(rule).status_code == 403
    assert client.put(day_rule, json={"open_hour": 10, "close_hour": 12}).status_code == 403
    assert client.delete(day_rule).status_code == 403
    assert client.get(ids, params=params).json() == [31]

    permissions.add("m1:manage_opening_hours")
    result = client.put(day_rule, json={"open_hour": 10, "close_hour": 12})
    assert result.status_code == 200
    assert client.get(rule).json() == [result.json()]
    assert client.get(ids, params=params).json() == []
    assert client.get(details, params=params).json()[0]["status"] == "UNAVAILABLE"
    assert client.post("/m1/reservations", json=booking).status_code == 409
    assert client.get("/m1/reservations").json() == []
    assert client.put(day_rule, json={"open_hour": 14, "close_hour": 12}).status_code == 422

    assert client.delete(day_rule).status_code == 204
    assert client.get(ids, params=params).json() == [31]
    assert client.post("/m1/reservations", json=booking).status_code == 201


def test_m1_r01_cross_midnight_requires_both_days_to_be_open(booking_database):
    start = datetime(2035, 1, 1, 23, tzinfo=opening_hours.BEIJING)
    midnight = start + timedelta(hours=1)
    end = midnight + timedelta(hours=1)
    with connect_database(booking_database) as db:
        db.execute("INSERT INTO room (id, name, capacity) VALUES (11, '测试教室', 20)")
        db.executemany(
            "INSERT INTO m1_room_opening_hours VALUES (11, ?, ?, ?)",
            [(start.weekday(), 23, 24), (midnight.weekday(), 0, 0)],
        )
        assert opening_hours.closed_rooms(db, start.astimezone(timezone.utc), midnight) == set()
        assert opening_hours.closed_rooms(db, start, end) == {11}
