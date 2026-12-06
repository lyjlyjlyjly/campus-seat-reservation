import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from app.common.db import connect_database
from app.m1 import attendance, reservations


START = datetime(2035, 1, 2, 1, tzinfo=timezone.utc)
SECRET = b"test-only-secret-material-for-m1-attendance"


class AttendanceSpaces:
    def seat_ids(self, db, room_id):
        return {1: (11, 12, 13), 2: (21,)}.get(room_id, ())


def seed_booking(database, seat_id=11, start=START, status="BOOKED"):
    with connect_database(database) as db:
        return db.execute(
            """INSERT INTO reservation (user_id, seat_id, start_at, end_at, status)
               VALUES (1, ?, ?, ?, ?)""",
            (seat_id, reservations.utc_text(start),
             reservations.utc_text(start + timedelta(hours=1)), status),
        ).lastrowid


def test_m1_r04_daily_code_and_owner_check_in(booking_database):
    identifier = seed_booking(booking_database)
    now = START + timedelta(minutes=5)
    day = now.astimezone(attendance.BEIJING).date()
    code = attendance.daily_code(1, day, SECRET)
    assert code != attendance.daily_code(1, day + timedelta(days=1), SECRET)
    assert code != attendance.daily_code(2, day, SECRET)

    def submit(user_id, room_id, entered_code, submitted_at):
        with connect_database(booking_database) as db:
            return attendance.check_in(
                db, AttendanceSpaces(), user_id, identifier, room_id, entered_code, SECRET, submitted_at
            )

    wrong = str((int(code) + 1) % 100_000_000).zfill(8)
    for user, room, entered, at, expected in (
        (2, 1, code, now, 404),
        (1, 2, code, now, 422),
        (1, 1, wrong, now, 422),
        (1, 1, "１２３４５６７８", now, 422),
        (1, 1, code, START - timedelta(seconds=1), 409),
        (1, 1, code, START + timedelta(minutes=15), 409),
    ):
        with pytest.raises(reservations.ReservationError) as error:
            submit(user, room, entered, at)
        assert error.value.status == expected

    assert submit(1, 1, code, now)["status"] == "CHECKED_IN"
    with pytest.raises(reservations.ReservationError) as duplicate:
        submit(1, 1, code, now)
    assert duplicate.value.status == 409
    with connect_database(booking_database, read_only=True) as db:
        history = db.execute("SELECT status, changed_at FROM reservation_status_history").fetchall()
        assert [tuple(row) for row in history] == [("CHECKED_IN", "2035-01-02T01:05:00Z")]


def test_m1_r06_expiry_is_idempotent_and_releases_seat(booking_database):
    expired = seed_booking(booking_database)
    checked_in = seed_booking(booking_database, seat_id=12, status="CHECKED_IN")
    now = START + timedelta(minutes=15)
    with connect_database(booking_database) as db:
        assert attendance.expire_unattended(db, now - timedelta(seconds=1)) == 0
        assert reservations.occupied(db, 11, START, START + timedelta(hours=1))
    with connect_database(booking_database) as db:
        assert attendance.expire_unattended(db, now) == 1
    with connect_database(booking_database) as db:
        assert attendance.expire_unattended(db, now + timedelta(minutes=1)) == 0
        assert not reservations.occupied(db, 11, START, START + timedelta(hours=1))
        assert reservations.detail(db, 1, expired)["status"] == "NO_SHOW"
        assert reservations.detail(db, 1, checked_in)["status"] == "CHECKED_IN"
        events = db.execute("SELECT reservation_id, status FROM reservation_status_history").fetchall()
        assert [tuple(event) for event in events] == [(expired, "NO_SHOW")]


def test_m1_r04_rejects_check_in_for_seat_under_maintenance(booking_database):
    from app.m1 import maintenance

    identifier = seed_booking(booking_database)
    with connect_database(booking_database) as db:
        db.execute("INSERT INTO room (id, name, capacity) VALUES (1, '维修中教室', 12)")
    with connect_database(booking_database) as db:
        maintenance.hold_room(db, 9100, 1)

    now = START + timedelta(minutes=5)
    code = attendance.daily_code(1, now.astimezone(attendance.BEIJING).date(), SECRET)
    with pytest.raises(reservations.ReservationError) as error:
        with connect_database(booking_database) as db:
            attendance.check_in(
                db, AttendanceSpaces(), 1, identifier, 1, code, SECRET, now,
            )
    assert error.value.status == 409
    with connect_database(booking_database, read_only=True) as db:
        assert reservations.detail(db, 1, identifier)["status"] == "BOOKED"


def test_m1_r09_statistics_uses_beijing_day_and_room(booking_database):
    day = START.astimezone(attendance.BEIJING).date()
    midnight_utc = datetime(2035, 1, 1, 16, tzinfo=timezone.utc)
    seed_booking(booking_database, 11, midnight_utc, "CHECKED_IN")
    seed_booking(booking_database, 12, START, "NO_SHOW")
    seed_booking(booking_database, 13, START, "CANCELLED")
    seed_booking(booking_database, 21, START, "NO_SHOW")
    seed_booking(booking_database, 11, midnight_utc - timedelta(hours=1), "BOOKED")
    seed_booking(booking_database, 12, midnight_utc + timedelta(days=1), "BOOKED")

    with connect_database(booking_database, read_only=True) as db:
        assert attendance.room_statistics(db, AttendanceSpaces(), 1, day) == {
            "reservations": 3, "checked_in": 1, "no_show": 1, "cancelled": 1,
        }


def test_m1_r06_rolls_back_event_when_expiry_write_fails(booking_database):
    identifier = seed_booking(booking_database)
    with connect_database(booking_database) as db:
        db.execute("""
            CREATE TRIGGER fail_expiry BEFORE UPDATE OF status ON reservation
            WHEN new.status = 'NO_SHOW'
            BEGIN SELECT RAISE(ABORT, 'test failure'); END
        """)
    with pytest.raises(sqlite3.IntegrityError):
        with connect_database(booking_database) as db:
            attendance.expire_unattended(db, START + timedelta(minutes=15))
    with connect_database(booking_database, read_only=True) as db:
        assert reservations.detail(db, 1, identifier)["status"] == "BOOKED"
        assert db.execute("SELECT COUNT(*) FROM reservation_status_history").fetchone()[0] == 0


def test_m1_r04_authenticated_check_in_http(client, booking_database, monkeypatch):
    from app.m1.router import current_user_id

    now = datetime.now(timezone.utc)
    start = now.replace(second=0, microsecond=0) - timedelta(minutes=1)
    identifier = seed_booking(booking_database, start=start)
    url = f"/m1/reservations/{identifier}/check-in"
    secret = SECRET.decode()
    code = attendance.daily_code(1, now.astimezone(attendance.BEIJING).date(), SECRET)
    payload = {"room_id": 1, "code": code}
    client.app.state.m1_spaces = AttendanceSpaces()
    assert client.post(url, json=payload).status_code == 401

    identity = 1
    client.app.dependency_overrides[current_user_id] = lambda: identity
    monkeypatch.delenv("CAMPUS_M1_CHECK_IN_SECRET", raising=False)
    assert client.post(url, json=payload).status_code == 503

    monkeypatch.setenv("CAMPUS_M1_CHECK_IN_SECRET", secret)
    identity = 2
    assert client.post(url, json=payload).status_code == 404

    identity = 1
    assert client.post(url, json={**payload, "user_id": 2}).status_code == 422
    assert client.post(url, json={**payload, "code": "invalid"}).status_code == 422
    assert client.post(url, json={**payload, "room_id": 2}).status_code == 422
    checked_in = client.post(url, json=payload)
    assert checked_in.status_code == 200
    assert checked_in.json()["status"] == "CHECKED_IN"
    assert client.get(f"/m1/reservations/{identifier}").json() == checked_in.json()
    assert client.post(url, json=payload).status_code == 409


def test_m1_r04_and_r06_operator_commands(booking_database, monkeypatch, capsys):
    from app.m1.attendance_cli import main

    monkeypatch.setenv("CAMPUS_DATABASE_PATH", str(booking_database))
    monkeypatch.setenv("CAMPUS_M1_CHECK_IN_SECRET", SECRET.decode())
    with connect_database(booking_database) as db:
        db.execute("INSERT INTO room (id, name, capacity) VALUES (1, '测试教室', 10)")
    now = datetime.now(timezone.utc)
    identifier = seed_booking(booking_database, start=now - timedelta(hours=1))

    assert main(["code", "1"]) == 0
    output = capsys.readouterr().out.strip()
    day = now.astimezone(attendance.BEIJING).date()
    assert output == attendance.daily_code(1, day, SECRET)
    assert main(["expire"]) == 0
    assert "1 条" in capsys.readouterr().out
    assert main(["expire"]) == 0
    assert "0 条" in capsys.readouterr().out
    with connect_database(booking_database, read_only=True) as db:
        assert reservations.detail(db, 1, identifier)["status"] == "NO_SHOW"


def test_m1_r02_operations_endpoints_require_login(client):
    assert client.get("/m1/operations/rooms/1/code").status_code == 401
    assert client.get("/m1/operations/rooms/1/opening-hours").status_code == 401


def test_m1_r04_and_r09_operations_api_use_configured_permission(client, booking_database, monkeypatch, m1_permission_user):
    code_url = "/m1/operations/rooms/1/code"
    stats_url = "/m1/operations/rooms/1/statistics"
    day = START.astimezone(attendance.BEIJING).date()
    permissions = m1_permission_user
    assert client.get("/m1/operations").status_code == 200
    assert client.get("/assets/m1/operations.js").status_code == 200
    client.app.state.m1_spaces = AttendanceSpaces()
    permissions.add("m1:manage_opening_hours")
    assert client.get(code_url).status_code == 403
    assert client.get(stats_url, params={"day": day.isoformat()}).status_code == 403

    permissions.add("m1:operate")
    with connect_database(booking_database) as db:
        db.execute("INSERT INTO room (id, name, capacity) VALUES (1, '测试教室', 12)")
    monkeypatch.delenv("CAMPUS_M1_CHECK_IN_SECRET", raising=False)
    assert client.get(code_url).status_code == 503
    monkeypatch.setenv("CAMPUS_M1_CHECK_IN_SECRET", SECRET.decode())
    displayed = client.get(code_url)
    assert displayed.status_code == 200
    assert displayed.headers["Cache-Control"] == "no-store"
    assert displayed.json()["room"]["name"] == "测试教室"
    code_date = datetime.fromisoformat(displayed.json()["date"]).date()
    assert displayed.json()["code"] == attendance.daily_code(1, code_date, SECRET)
    assert client.get("/m1/operations/rooms/2/code").status_code == 404

    seed_booking(booking_database, 11, START, "CHECKED_IN")
    seed_booking(booking_database, 12, START, "NO_SHOW")
    seed_booking(booking_database, 21, START, "NO_SHOW")
    stats = client.get(stats_url, params={"day": day.isoformat()})
    assert stats.status_code == 200
    assert stats.json() == {"reservations": 2, "checked_in": 1, "no_show": 1, "cancelled": 0}


def test_m1_r06_watch_repeats_expiry_without_duplicate_event(booking_database, monkeypatch, capsys):
    from app.m1 import attendance_cli

    monkeypatch.setenv("CAMPUS_DATABASE_PATH", str(booking_database))
    identifier = seed_booking(booking_database, start=datetime.now(timezone.utc) - timedelta(hours=1))
    delays = []

    def stop_after_two_cycles(seconds):
        delays.append(seconds)
        if len(delays) == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(attendance_cli, "sleep", stop_after_two_cycles)
    assert attendance_cli.main(["watch", "--interval", "1"]) == 0
    assert delays == [1, 1]
    assert capsys.readouterr().out.count("已处理 1 条") == 1
    with connect_database(booking_database, read_only=True) as db:
        rows = db.execute(
            "SELECT reservation_id, status FROM reservation_status_history"
        ).fetchall()
        assert [tuple(row) for row in rows] == [(identifier, "NO_SHOW")]
