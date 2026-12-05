import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.bootstrap import initialize_database
from app.common.db import connect_database
from app.m1 import reservations


class OpenSpaces:
    def seat_ids(self, db, room_id):
        return {1: (1, 2)}.get(room_id, ())

    def available(self, db, seat_id, start, end):
        return seat_id == 1 and start.hour >= 1 and end.hour <= 10


class ReservationsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "test.sqlite"
        self.start = datetime.now(timezone.utc).replace(
            hour=2, minute=0, second=0, microsecond=0
        ) + timedelta(days=1)
        self.end = self.start + timedelta(hours=2)
        initialize_database(self.path)
        with connect_database(self.path) as db:
            db.execute(
                "INSERT INTO app_user (id, username, password_hash, display_name) "
                "VALUES (1, 'test_booker', 'test-only', '预约测试用户')"
            )
            has_reservation_schema = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='reservation'"
            ).fetchone()
            if not has_reservation_schema:
                db.executescript(
                    Path("app/m1/sql/reservations.sql").read_text(encoding="utf-8")
                )

    def book(self, start=None, end=None, seat_id=1):
        with connect_database(self.path) as db:
            return reservations.book(
                db, OpenSpaces(), 1, seat_id, start or self.start, end or self.end
            )

    def test_m1_r07_search_excludes_closed_and_occupied_seats(self):
        def search(start, end):
            with connect_database(self.path, read_only=True) as db:
                return reservations.search(db, OpenSpaces(), 1, start, end)

        self.assertEqual(search(self.start, self.end), [1])
        self.book()
        self.assertEqual(search(self.start, self.end), [])
        self.assertEqual(search(self.end, self.end + timedelta(hours=1)), [1])

    def test_m1_r03_validation(self):
        for start, end, seat_id in (
            (self.start + timedelta(minutes=2), self.end, 1),
            (self.start, self.start + timedelta(hours=5), 1),
            (self.end, self.start, 1),
            (self.start.replace(tzinfo=None), self.end, 1),
            (self.start, self.end, 2),
        ):
            with self.subTest(start=start, end=end, seat_id=seat_id):
                with self.assertRaises(reservations.ReservationError):
                    self.book(start, end, seat_id)
        with connect_database(self.path) as db:
            self.assertEqual(reservations.list_owned(db, 1), [])

    def test_m1_r03_overlap_and_adjacent(self):
        self.assertEqual(self.book()["status"], "BOOKED")
        with self.assertRaises(reservations.ReservationError):
            self.book()
        self.assertEqual(
            self.book(self.end, self.end + timedelta(hours=1))["status"], "BOOKED"
        )

    def test_m1_r03_concurrent(self):
        def attempt(_):
            try:
                return self.book()["status"]
            except reservations.ReservationError as exc:
                return exc.status

        with ThreadPoolExecutor(2) as executor:
            results = list(executor.map(attempt, range(2)))
        self.assertCountEqual(results, ["BOOKED", 409])

    def test_m1_r08_owner_and_cancel(self):
        identifier = self.book()["id"]
        for action in (reservations.detail, reservations.cancel):
            with self.assertRaises(reservations.ReservationError) as failure:
                with connect_database(self.path) as db:
                    action(db, 2, identifier)
            self.assertEqual(failure.exception.status, 404)
        with connect_database(self.path) as db:
            self.assertEqual(reservations.cancel(db, 1, identifier)["status"], "CANCELLED")
        with self.assertRaises(reservations.ReservationError) as failure:
            with connect_database(self.path) as db:
                reservations.cancel(db, 1, identifier)
        self.assertEqual(failure.exception.status, 409)
        self.assertEqual(self.book()["status"], "BOOKED")

    def test_m1_r03_rolls_back_when_history_write_fails(self):
        with connect_database(self.path) as db:
            db.execute("""
                CREATE TRIGGER fail_history BEFORE INSERT ON reservation_status_history
                BEGIN SELECT RAISE(ABORT, 'test failure'); END
            """)
        with self.assertRaises(sqlite3.IntegrityError):
            self.book()
        with connect_database(self.path) as db:
            self.assertEqual(reservations.list_owned(db, 1), [])
