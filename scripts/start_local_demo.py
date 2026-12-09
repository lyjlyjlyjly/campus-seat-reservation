"""Start the local demo with isolated data and process-only credentials."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from threading import Event, Thread


ROOT = Path(__file__).resolve().parents[1]
DEMO_DATABASE = ROOT / "var" / "local-demo.sqlite3"
M1_SCAN_SECONDS = 30
OTHER_SCAN_TICKS = 10  # M2 and M3 every five minutes.


def _scan(module: str, environment: dict[str, str], *args: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", module, *args],
        cwd=ROOT, env=environment, check=False,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode:
        print(f"超时扫描失败（{module}）：{result.stderr.strip()}", file=sys.stderr, flush=True)
    elif re.search(r" [1-9][0-9]* 条", result.stdout):
        print(result.stdout.strip(), flush=True)


def _scan_loop(stop: Event, environment: dict[str, str]) -> None:
    ticks = 0
    while not stop.wait(M1_SCAN_SECONDS):
        _scan("app.m1.attendance_cli", environment, "expire")
        if ticks % OTHER_SCAN_TICKS == 0:
            if environment.get("M2_APPROVAL_TIMEOUT_HOURS"):
                _scan("app.m2.expiration_cli", environment)
            _scan("app.m3.escalation_cli", environment)
        ticks += 1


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
    print("本机超时扫描：M1 每 30 秒，M2/M3 每 5 分钟；超时阈值保持原配置。", flush=True)
    if not environment.get("M2_APPROVAL_TIMEOUT_HOURS"):
        print("M2_APPROVAL_TIMEOUT_HOURS 未配置，演示期间跳过 M2 超时扫描。", flush=True)
    environment["PYTHONIOENCODING"] = "utf-8"
    server = subprocess.Popen(
        [
            sys.executable, "-m", "uvicorn", "app.main:app",
            "--host", "127.0.0.1", "--port", str(args.port),
        ],
        cwd=ROOT, env=environment,
    )
    stop = Event()
    worker = Thread(target=_scan_loop, args=(stop, environment), daemon=True)
    worker.start()
    try:
        return server.wait()
    except KeyboardInterrupt:
        return 130
    finally:
        stop.set()
        worker.join(timeout=10)
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()

if __name__ == "__main__":
    raise SystemExit(main())
