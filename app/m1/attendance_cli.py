"""M1 运维命令，由部署方在应用运行环境内调用。"""

import argparse
from datetime import datetime, timezone
import os
import sqlite3
from time import sleep

from app.common.config import get_settings
from app.common.db import connect_database
from app.m1 import attendance, rooms
from app.m1.reservations import ReservationError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成今日签到码或处理未签到预约")
    commands = parser.add_subparsers(dest="command", required=True)
    code = commands.add_parser("code", help="生成当前北京时间的教室码")
    code.add_argument("room_id", type=int)
    commands.add_parser("expire", help="处理已经超过签到时限的预约")
    watch = commands.add_parser("watch", help="持续轮询已超时的预约")
    watch.add_argument("--interval", type=int, default=30, metavar="SECONDS")
    args = parser.parse_args(argv)
    if args.command == "watch" and args.interval < 1:
        parser.error("轮询间隔至少为 1 秒")
    now = datetime.now(timezone.utc)
    try:
        if args.command == "code":
            if not 0 < args.room_id <= 9223372036854775807:
                parser.error("room_id 必须为 SQLite 范围内的正整数")
            secret = os.environ.get("CAMPUS_M1_CHECK_IN_SECRET", "").encode("utf-8")
            if len(secret) < 32:
                parser.error("签到密钥尚未配置")
            with connect_database(get_settings().database_path, read_only=True) as db:
                rooms.room_detail(db, args.room_id)
            print(attendance.daily_code(args.room_id, now.astimezone(attendance.BEIJING).date(), secret))
        else:
            database = get_settings().database_path
            while True:
                with connect_database(database) as db:
                    count = attendance.expire_unattended(db, datetime.now(timezone.utc))
                if args.command == "expire" or count:
                    print(f"已处理 {count} 条未签到预约", flush=True)
                if args.command == "expire":
                    break
                sleep(args.interval)
    except KeyboardInterrupt:
        return 0
    except ReservationError as exc:
        parser.exit(1, f"{exc}\n")
    except sqlite3.Error:
        parser.exit(1, "签到数据库暂不可用，请检查数据库与迁移状态。\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
