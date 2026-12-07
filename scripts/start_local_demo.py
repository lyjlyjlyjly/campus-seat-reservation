"""Start the local demo with isolated data and process-only credentials."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import secrets
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
DEMO_DATABASE = ROOT / "var" / "local-demo.sqlite3"


def _port(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("端口必须是整数") from error
    if not 1 <= number <= 65535:
        raise argparse.ArgumentTypeError("端口必须在 1–65535 之间")
    return number


def main() -> int:
    parser = argparse.ArgumentParser(description="启动本机校园资源服务演示环境")
    parser.add_argument("--port", type=_port, default=8000, help="回环端口，默认 8000")
    args = parser.parse_args()

    environment = os.environ.copy()
    environment["CAMPUS_DATABASE_PATH"] = str(DEMO_DATABASE)
    environment["CAMPUS_M1_BASE_URL"] = f"http://127.0.0.1:{args.port}"
    for name in (
        "CAMPUS_M1_CHECK_IN_SECRET",
        "CAMPUS_M1_INTERNAL_TOKEN",
        "CAMPUS_M1_MAINTENANCE_TOKEN",
    ):
        environment[name] = secrets.token_urlsafe(32)

    first_run = not DEMO_DATABASE.exists()
    bootstrap = [sys.executable, "-m", "app.bootstrap"]
    if first_run:
        bootstrap.append("--seed")
    initialized = subprocess.run(bootstrap, cwd=ROOT, env=environment, check=False)
    if initialized.returncode:
        return initialized.returncode

    print(f"本机演示地址：http://127.0.0.1:{args.port}/", flush=True)
    print(f"演示数据库：{DEMO_DATABASE}（{'首次写入演示账号' if first_run else '保留现有记录'}）", flush=True)
    try:
        return subprocess.call(
            [
                sys.executable, "-m", "uvicorn", "app.main:app",
                "--host", "127.0.0.1", "--port", str(args.port),
            ],
            cwd=ROOT,
            env=environment,
        )
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
