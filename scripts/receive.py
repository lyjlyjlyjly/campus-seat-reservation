#!/usr/bin/python3 -I
"""User-level deployment receiver installed by bootstrap.sh. Never runs as root."""

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.request import ProxyHandler, build_opener


MAX_BYTES = 64 * 1024 * 1024
BASE = Path(__file__).resolve().parent


def request(args, name):
    if args == ["--forced"]:
        command, *args = os.environ["SSH_ORIGINAL_COMMAND"].split()
        if command != f".local/share/{name}/receive.py":
            raise ValueError("Wrong deployment target")
    sha, digest, tag = args
    if not re.fullmatch("[0-9a-f]{40}", sha) or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("Invalid commit or digest")
    if name == "campus-seat-test" and tag == "test":
        return sha, digest, sha
    if name == "campus-seat-production" and re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        return sha, digest, f"{tag}+{sha}"
    raise ValueError("Invalid environment or tag")


def unpack(stream, digest, dest):
    data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Invalid archive size or digest")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        for member in archive:
            path = Path(member.name)
            if (not (member.isdir() or member.isfile()) or ".." in path.parts
                    or not path.parts or path.parts[0] not in {"app", "web", "database", "requirements.txt"}):
                raise ValueError("Unexpected deployment entry")
            archive.extract(member, dest, filter="data")


def prepare(release, version):
    python = release / ".venv/bin/python"
    subprocess.run(["python3", "-m", "venv", str(release / ".venv")], check=True)
    subprocess.run([python, "-m", "pip", "install", "--no-cache-dir", "--disable-pip-version-check",
                    "--only-binary=:all:", "-q", "-r", "requirements.txt"], cwd=release, check=True)
    schema = int(subprocess.check_output([
        python, "-c", "from app.bootstrap import find_migrations, MIGRATIONS_DIR; "
        "print(len(find_migrations(MIGRATIONS_DIR)))"
    ], cwd=release))
    (release / "version.env").write_text(f"CAMPUS_VERSION={version}\n")
    (release / "schema").write_text(str(schema))
    return python, schema


def database_version(db, backup=None):
    if not db.is_file() or not db.stat().st_size:
        raise ValueError("Missing or empty database")
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as source:
        schema = source.execute("PRAGMA user_version").fetchone()[0]
        if backup:
            with closing(sqlite3.connect(backup)) as copy:
                source.backup(copy)
                if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("Backup integrity check failed")
    return schema


def verify(url, version, schema, attempts=30):
    http = build_opener(ProxyHandler({}))
    for attempt in range(attempts):
        try:
            with http.open(url + "/health", timeout=2) as response:
                health = json.load(response)
            with http.open(url + "/version", timeout=2) as response:
                running = json.load(response)["version"]
            if (health["status"], health["database"], health["schema_version"], running) != (
                "ok", "ok", schema, version
            ):
                raise ValueError(f"Unexpected health/version: {health}, {running}")
            for path in ("/m1/booking", "/m2/login", "/m3/report", "/assets/styles.css"):
                with http.open(url + path, timeout=2) as response:
                    if response.status != 200 or not response.read(1):
                        raise ValueError(f"Bad response for {path}")
            print(f"Verified version={version} schema={schema} M1/M2/M3 + CSS", flush=True)
            return
        except OSError:
            if attempt + 1 == attempts:
                raise
            time.sleep(1)


def systemctl(*args):
    subprocess.run(["systemctl", "--user", *args], check=True)


def switch(release):
    link = BASE / "next"
    link.unlink(missing_ok=True)
    link.symlink_to(release)
    link.replace(BASE / "current")


def activate(release, python, schema, version, config):
    db = BASE / "campus.sqlite3"
    url = config["CAMPUS_M1_BASE_URL"]
    current = BASE / "current"
    old = current.resolve(strict=True) if current.is_symlink() else None
    web = BASE.name + "-web.service"
    workers = [BASE.name + suffix for suffix in ("-m1.service", "-m2.timer", "-m3.timer")
               if config["M2_APPROVAL_TIMEOUT_HOURS"]]
    jobs = [unit.replace(".timer", ".service") for unit in workers if unit.endswith(".timer")]
    old_schema = int((old / "schema").read_text()) if old else None
    if old and database_version(db) != old_schema:
        raise ValueError("Live database differs from the previous release; manual review required")
    if db.exists() and database_version(db) > schema:
        raise ValueError("Refusing database downgrade")
    marker = BASE / "recovery-required"
    marker.touch(exist_ok=False)
    try:
        if workers:
            systemctl("stop", *workers)
            # Let any outstanding oneshot complete before stopping the web API.
            for job in jobs:
                for _ in range(60):
                    state = subprocess.check_output(["systemctl", "--user", "show", "-p", "ActiveState",
                                                     "--value", job], text=True).strip()
                    if state in {"inactive", "failed"}:
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError(f"{job} is still running")
        systemctl("stop", web)
    except BaseException:
        if old and workers:
            systemctl("start", *workers)
        marker.unlink()
        raise
    try:
        if db.exists():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            previous = (old / "version.env").read_text().strip().split("=", 1)[1] if old else "initial"
            backup = BASE / "backups" / f"{stamp}-{previous}.sqlite3"
            before = database_version(db, backup)
            print(f"Backup {backup.name} schema={before}", flush=True)
        elif old:
            raise ValueError("Live database disappeared")
        subprocess.run([python, "-m", "app.bootstrap", "--database", db], cwd=release, check=True)
        switch(release)
        systemctl("start", web)
        verify(url, version, schema)
        if workers:
            systemctl("start", *workers)
        for unit in [web, *workers]:
            systemctl("is-active", "--quiet", unit)
        systemctl("enable", web, *workers)
        marker.unlink()
    except BaseException:
        systemctl("stop", *workers, *jobs, web)
        current.unlink(missing_ok=True)
        if old and database_version(db) == old_schema:
            switch(old)
            systemctl("start", web)
            verify(url, (old / "version.env").read_text().strip().split("=", 1)[1], old_schema)
            if workers:
                systemctl("start", *workers)
            marker.unlink()
            print("Restored previous release; deployment failed", file=sys.stderr)
        else:
            print("Stopped: inspect migration and backup before recovery", file=sys.stderr)
        raise


def main():
    import fcntl

    if os.geteuid() == 0:
        raise PermissionError("Use a dedicated non-root account")
    os.umask(0o077)
    sha, digest, version = request(sys.argv[1:], BASE.name)
    with (BASE / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        config = dict(line.split("=", 1) for line in (BASE / "app.env").read_text().splitlines())
        if Path(config["CAMPUS_DATABASE_PATH"]) != BASE / "campus.sqlite3":
            raise ValueError("Unexpected database path")
        if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]+", config["CAMPUS_M1_BASE_URL"]):
            raise ValueError("Expected a loopback service")
        keys = {config["CAMPUS_M1_" + k] for k in ("CHECK_IN_SECRET", "INTERNAL_TOKEN", "MAINTENANCE_TOKEN")}
        if len(keys) != 3 or any(len(k) < 32 for k in keys):
            raise ValueError("Invalid service credentials")
        if (BASE / "recovery-required").exists():
            raise RuntimeError("Manual recovery required")
        release = Path(tempfile.mkdtemp(prefix=sha + "-", dir=BASE / "releases"))
        try:
            unpack(sys.stdin.buffer, digest, release)
            python, schema = prepare(release, version)
            activate(release, python, schema, version, config)
        except BaseException:
            if (BASE / "current").resolve() != release:
                shutil.rmtree(release)
            raise


if __name__ == "__main__":
    main()
