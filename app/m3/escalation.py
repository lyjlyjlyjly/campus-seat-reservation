"""M3 超时扫描：按当前业务阶段只写入一次审计事件。"""

from datetime import datetime, timedelta, timezone
import os
import sqlite3
from pathlib import Path
from typing import Mapping

from app.common.db import connect_database
from app.m3.repository import find_escalation_candidates, insert_escalation_event


UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
DEFAULT_ASSIGNMENT_TIMEOUT_HOURS = 24
DEFAULT_REPAIR_TIMEOUT_HOURS = 72
MAX_SQLITE_INTEGER = 9223372036854775807


def _validate_timeout_hours(hours: int, *, variable: str) -> int:
    if type(hours) is not int or hours <= 0 or hours > MAX_SQLITE_INTEGER:
        raise ValueError(f"{variable} 必须是可处理的正整数")
    try:
        timedelta(hours=hours)
    except OverflowError as error:
        raise ValueError(f"{variable} 超出可处理范围") from error
    return hours


def parse_timeout_hours(raw: str | None, *, variable: str, default: int) -> int:
    """环境变量缺省时使用默认值；显式配置只接受 ASCII 正整数。"""
    if raw is None:
        hours = default
    elif not isinstance(raw, str) or not raw.isascii() or not raw.isdecimal() or len(raw) > 19:
        raise ValueError(f"{variable} 必须是正整数")
    else:
        hours = int(raw)
    return _validate_timeout_hours(hours, variable=variable)


def timeout_thresholds(environ: Mapping[str, str] | None = None) -> tuple[int, int]:
    values = os.environ if environ is None else environ
    assignment = parse_timeout_hours(
        values.get("M3_ASSIGNMENT_TIMEOUT_HOURS"),
        variable="M3_ASSIGNMENT_TIMEOUT_HOURS", default=DEFAULT_ASSIGNMENT_TIMEOUT_HOURS,
    )
    repair = parse_timeout_hours(
        values.get("M3_REPAIR_TIMEOUT_HOURS"),
        variable="M3_REPAIR_TIMEOUT_HOURS", default=DEFAULT_REPAIR_TIMEOUT_HOURS,
    )
    return assignment, repair


def _as_utc_seconds(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("now 必须带时区")
    try:
        return value.astimezone(timezone.utc).replace(microsecond=0)
    except (OverflowError, ValueError) as error:
        raise ValueError("now 超出 UTC 时间范围") from error


def _parse_database_timestamp(value: str) -> datetime:
    try:
        parsed = datetime.strptime(value, UTC_FORMAT).replace(tzinfo=timezone.utc)
    except (TypeError, ValueError) as error:
        raise ValueError("工单阶段时间不是规范 UTC 时间") from error
    if parsed.strftime(UTC_FORMAT) != value:
        raise ValueError("工单阶段时间不是规范 UTC 时间")
    return parsed


def _require_v11(connection: sqlite3.Connection) -> None:
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    table = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'repair_order_escalation'"
    ).fetchone()
    if version < 11 or table is None:
        raise ValueError("M3 超时升级所需的 V11 迁移尚未应用")


def scan_overdue_orders(
    database_path: Path,
    *,
    assignment_timeout_hours: int = DEFAULT_ASSIGNMENT_TIMEOUT_HOURS,
    repair_timeout_hours: int = DEFAULT_REPAIR_TIMEOUT_HOURS,
    now: datetime | None = None,
) -> dict[str, int]:
    """一次性扫描。重复或并发调用只会插入每工单、每阶段的首条事件。"""
    assignment_timeout_hours = _validate_timeout_hours(
        assignment_timeout_hours, variable="assignment_timeout_hours",
    )
    repair_timeout_hours = _validate_timeout_hours(
        repair_timeout_hours, variable="repair_timeout_hours",
    )
    current = _as_utc_seconds(now or datetime.now(timezone.utc))
    now_text = current.strftime(UTC_FORMAT)
    thresholds = {
        "ASSIGNMENT_TIMEOUT": assignment_timeout_hours,
        "REPAIR_TIMEOUT": repair_timeout_hours,
    }
    try:
        cutoffs = {
            stage: (current - timedelta(hours=hours)).strftime(UTC_FORMAT)
            for stage, hours in thresholds.items()
        }
    except OverflowError as error:
        raise ValueError("超时阈值超出可处理时间范围") from error

    counts = {stage: 0 for stage in thresholds}
    with connect_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _require_v11(connection)
        for stage, hours in thresholds.items():
            candidates = find_escalation_candidates(
                connection, stage=stage, cutoff_at=cutoffs[stage], now_at=now_text,
            )
            for item in candidates:
                started = _parse_database_timestamp(item["stage_started_at"])
                try:
                    deadline_at = started + timedelta(hours=hours)
                except OverflowError as error:
                    raise ValueError("工单阶段截止时间超出可处理范围") from error
                ended_at = item["stage_ended_at"]
                ended = current if ended_at is None else _parse_database_timestamp(ended_at)
                if ended < deadline_at:
                    continue
                counts[stage] += insert_escalation_event(
                    connection,
                    order_id=item["id"],
                    stage=stage,
                    threshold_hours=hours,
                    stage_started_at=item["stage_started_at"],
                    deadline_at=deadline_at.strftime(UTC_FORMAT),
                    escalated_at=now_text,
                )
    return counts
