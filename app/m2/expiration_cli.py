"""单次处理超时教室申请；部署方可用现有调度器周期调用。"""

import argparse
from datetime import datetime, timezone
import os
import sqlite3

from app.common.config import get_settings
from app.m2 import applications, expiration, m1_room_blocks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="撤销已超时的待审批教室申请；时限由 M2_APPROVAL_TIMEOUT_HOURS 配置",
        epilog="本命令每次只处理一次；请由部署方的周期调度器定期调用。",
    )
    parser.parse_args(argv)
    try:
        timeout_hours = expiration.parse_timeout_hours(
            os.environ.get("M2_APPROVAL_TIMEOUT_HOURS")
        )
    except ValueError as error:
        parser.error(str(error))

    try:
        count = expiration.expire_pending_applications(
            get_settings().database_path,
            timeout_hours=timeout_hours,
            now=datetime.now(timezone.utc),
        )
    except (sqlite3.Error, ValueError):
        parser.exit(1, "处理超时申请失败，请检查时限配置、数据库和迁移状态。\n")

    if m1_room_blocks.token_present():
        try:
            for application_id in applications.list_terminal_application_ids(
                get_settings().database_path,
            ):
                m1_room_blocks.release_application_hold(application_id)
        except (sqlite3.Error, m1_room_blocks.M1RoomBlockError):
            parser.exit(
                1,
                "申请状态已处理，但 M1 教室恢复未同步；修复依赖后重试本命令。\n",
            )

    print(f"已撤销 {count} 条超时申请")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
