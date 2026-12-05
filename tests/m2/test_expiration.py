from datetime import datetime, timezone

import pytest

from app.common.db import connect_database
from app.m2 import expiration
from app.m2.expiration_cli import main


FIXED_NOW = datetime(2035, 1, 1, 12, tzinfo=timezone.utc)


def _add_application(
    database_path,
    *,
    status: str,
    start_at: str,
    updated_at: str,
    decision_note: str | None = None,
) -> int:
    with connect_database(database_path) as connection:
        applicant_id = connection.execute(
            "SELECT id FROM app_user WHERE username = 'teacher01'"
        ).fetchone()["id"]
        room_id = connection.execute("SELECT id FROM room ORDER BY id LIMIT 1").fetchone()["id"]
        cursor = connection.execute(
            """
            INSERT INTO room_application
                (applicant_id, room_id, start_at, end_at, purpose, attendee_count,
                 status, decision_note, updated_at)
            VALUES (?, ?, ?, ?, '测试申请', 1, ?, ?, ?)
            """,
            (
                applicant_id,
                room_id,
                start_at,
                "2035-01-03T12:00:00Z",
                status,
                decision_note,
                updated_at,
            ),
        )
        return cursor.lastrowid


def test_m2_r04_expires_pending_by_stage_age_or_start_and_is_idempotent(seeded_settings):
    database = seeded_settings.database_path
    aged_l1 = _add_application(
        database,
        status="PENDING_L1",
        start_at="2035-01-02T12:00:00Z",
        updated_at="2035-01-01T00:00:00Z",
        decision_note="保留原审批记录",
    )
    aged_l2 = _add_application(
        database,
        status="PENDING_L2",
        start_at="2035-01-02T12:00:00Z",
        updated_at="2034-12-31T23:59:59Z",
    )
    start_passed = _add_application(
        database,
        status="PENDING_L1",
        start_at="2035-01-01T12:00:00Z",
        updated_at="2035-01-01T11:30:00Z",
    )
    below_threshold = _add_application(
        database,
        status="PENDING_L1",
        start_at="2035-01-02T12:00:00Z",
        updated_at="2035-01-01T00:00:01Z",
    )
    terminal_ids = {
        status: _add_application(
            database,
            status=status,
            start_at="2035-01-02T12:00:00Z",
            updated_at="2034-12-31T00:00:00Z",
        )
        for status in ("APPROVED", "REJECTED", "REVOKED", "CANCELLED")
    }

    assert expiration.expire_pending_applications(
        database, timeout_hours=12, now=FIXED_NOW
    ) == 3
    assert expiration.expire_pending_applications(
        database, timeout_hours=12, now=FIXED_NOW
    ) == 0

    with connect_database(database, read_only=True) as connection:
        rows = {
            row["id"]: row
            for row in connection.execute(
                "SELECT id, status, updated_at, decision_note FROM room_application"
            )
        }
    for application_id in (aged_l1, aged_l2, start_passed):
        assert rows[application_id]["status"] == "REVOKED"
        assert rows[application_id]["updated_at"] == "2035-01-01T12:00:00Z"
    assert rows[aged_l1]["decision_note"] == "保留原审批记录"
    assert rows[below_threshold]["status"] == "PENDING_L1"
    assert rows[below_threshold]["updated_at"] == "2035-01-01T00:00:01Z"
    for status, application_id in terminal_ids.items():
        assert rows[application_id]["status"] == status


@pytest.mark.parametrize("raw", [None, "", "0", "-1", "1.5", "many"])
def test_m2_r04_rejects_missing_or_invalid_timeout_configuration(raw):
    with pytest.raises(ValueError, match="M2_APPROVAL_TIMEOUT_HOURS"):
        expiration.parse_timeout_hours(raw)


def test_m2_r04_cli_rejects_invalid_configuration_without_creating_database(
    monkeypatch, tmp_path, capsys
):
    database = tmp_path / "should-not-exist.sqlite3"
    monkeypatch.setenv("CAMPUS_DATABASE_PATH", str(database))
    monkeypatch.setenv("M2_APPROVAL_TIMEOUT_HOURS", "0")

    with pytest.raises(SystemExit) as result:
        main([])

    assert result.value.code == 2
    assert "M2_APPROVAL_TIMEOUT_HOURS" in capsys.readouterr().err
    assert not database.exists()


def test_m2_r04_cli_help_names_required_timeout_configuration(capsys):
    with pytest.raises(SystemExit) as result:
        main(["--help"])

    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "M2_APPROVAL_TIMEOUT_HOURS" in help_text
    assert "周期调度器定期调用" in help_text


def test_m2_r04_cli_runs_real_expiration_logic(seeded_settings, monkeypatch, capsys):
    database = seeded_settings.database_path
    expired_id = _add_application(
        database,
        status="PENDING_L1",
        start_at="2020-01-01T10:00:00Z",
        updated_at="2020-01-01T09:00:00Z",
    )
    monkeypatch.setenv("CAMPUS_DATABASE_PATH", str(database))
    monkeypatch.setenv("M2_APPROVAL_TIMEOUT_HOURS", "24")

    assert main([]) == 0
    assert capsys.readouterr().out == "已撤销 1 条超时申请\n"
    with connect_database(database, read_only=True) as connection:
        row = connection.execute(
            "SELECT status FROM room_application WHERE id = ?", (expired_id,)
        ).fetchone()
    assert row["status"] == "REVOKED"
