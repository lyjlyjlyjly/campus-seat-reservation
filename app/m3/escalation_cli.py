"""单次扫描 M3 派单与维修超时并记录升级事件。"""

import argparse
from datetime import datetime, timezone
import sqlite3

from app.common.config import get_settings
from app.m3.escalation import scan_overdue_orders, timeout_thresholds


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="记录已超时的 M3 派单与维修阶段；阈值可由 M3_*_TIMEOUT_HOURS 配置",
        epilog="本命令每次只扫描一次；请由部署方的周期调度器定期调用。",
    )
    parser.parse_args(argv)
    try:
        assignment_hours, repair_hours = timeout_thresholds()
    except ValueError as error:
        parser.error(str(error))

    try:
        counts = scan_overdue_orders(
            get_settings().database_path,
            assignment_timeout_hours=assignment_hours,
            repair_timeout_hours=repair_hours,
            now=datetime.now(timezone.utc),
        )
    except (OSError, sqlite3.Error, ValueError):
        parser.exit(1, "记录 M3 超时升级失败，请检查配置、数据库及 V11 迁移状态。\n")

    assignment_count = counts["ASSIGNMENT_TIMEOUT"]
    repair_count = counts["REPAIR_TIMEOUT"]
    print(f"已记录超时升级 {assignment_count + repair_count} 条（派单 {assignment_count}，维修 {repair_count}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
