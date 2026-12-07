#!/usr/bin/env python3
"""初始化本地 SQLite 并启动校园资源服务平台。"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent


def project_python() -> Path:
    """优先选择项目虚拟环境；不存在时使用启动脚本的解释器。"""
    if os.name == "nt":
        virtualenv_python = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
    else:
        virtualenv_python = PROJECT_ROOT / ".venv" / "bin" / "python"
    return virtualenv_python if virtualenv_python.is_file() else Path(sys.executable)


def dependency_instructions() -> str:
    """返回当前平台的依赖准备命令。"""
    if os.name == "nt":
        create_venv = "python -m venv .venv"
        install = r".\.venv\Scripts\python.exe -m pip install -r requirements.txt"
    else:
        create_venv = "python3 -m venv .venv"
        install = ".venv/bin/python -m pip install -r requirements.txt"

    venv_python = PROJECT_ROOT / ".venv" / (
        "Scripts/python.exe" if os.name == "nt" else "bin/python"
    )
    commands = [install] if venv_python.is_file() else [create_venv, install]
    return "\n".join(f"  {command}" for command in commands)


def check_runtime(python: Path) -> bool:
    """启动前检查 Python 版本及应用运行依赖。"""
    try:
        version = subprocess.run(
            [
                str(python),
                "-c",
                "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)",
            ],
            cwd=PROJECT_ROOT,
            check=False,
        )
    except OSError as error:
        print(f"无法启动 Python 解释器：{error}", file=sys.stderr)
        return False

    if version.returncode != 0:
        print("项目需要 Python 3.10 或更高版本。", file=sys.stderr)
        return False

    dependencies = subprocess.run(
        [str(python), "-c", "import fastapi, uvicorn"],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if dependencies.returncode == 0:
        return True

    print(
        "无法导入 FastAPI、Uvicorn 或其运行依赖。请在项目根目录准备依赖后再启动：\n"
        f"{dependency_instructions()}",
        file=sys.stderr,
    )
    if dependencies.stderr:
        print(dependencies.stderr.strip(), file=sys.stderr)
    return False


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="初始化数据库并启动校园资源服务平台本地服务"
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="服务监听地址（默认：127.0.0.1）",
    )
    parser.add_argument(
        "--port",
        default=8000,
        type=int,
        help="服务监听端口（默认：8000）",
    )
    parser.add_argument(
        "--seed",
        action="store_true",
        help="显式写入虚构演示账号与教室数据",
    )
    arguments = parser.parse_args()
    if not 1 <= arguments.port <= 65535:
        parser.error("--port 必须在 1 到 65535 之间")
    return arguments


def main() -> int:
    arguments = parse_arguments()
    python = project_python()
    if not check_runtime(python):
        return 1

    initialize = [str(python), "-m", "app.bootstrap"]
    if arguments.seed:
        initialize.append("--seed")

    try:
        result = subprocess.run(initialize, cwd=PROJECT_ROOT, check=False)
        if result.returncode != 0:
            return result.returncode

        print(
            f"服务监听地址：{arguments.host}:{arguments.port}（按 Ctrl+C 停止）",
            flush=True,
        )
        return subprocess.run(
            [
                str(python),
                "-m",
                "uvicorn",
                "app.main:app",
                "--reload",
                "--host",
                arguments.host,
                "--port",
                str(arguments.port),
            ],
            cwd=PROJECT_ROOT,
            check=False,
        ).returncode
    except KeyboardInterrupt:
        print("\n服务已停止。")
        return 130
    except OSError as error:
        print(f"启动失败：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
