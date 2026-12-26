"""Exercise release inputs, real SQLite backup and HTTP readiness checks."""

from contextlib import closing
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
import json
import sqlite3
import tarfile
import threading

import pytest

from scripts.receive import database_version, request, unpack, verify


SHA = "a" * 40
DIGEST = "b" * 64


def test_forced_key_restricts_target_and_release(monkeypatch):
    args = [SHA, DIGEST, "v1.2.3"]
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", ".local/share/campus-seat-production/receive.py " + " ".join(args))
    assert request(["--forced"], "campus-seat-production")[2] == f"v1.2.3+{SHA}"
    with pytest.raises(ValueError):
        request(["--forced"], "campus-seat-test")
    with pytest.raises(ValueError):
        request([SHA, DIGEST, "test"], "campus-seat-production")
    with pytest.raises(ValueError):
        request([SHA, DIGEST, "v1.2.3;"], "campus-seat-production")
    assert request([SHA, DIGEST, "test"], "campus-seat-test")[2] == SHA


def test_invalid_archive_or_digest_rejected(tmp_path):
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as bundle:
        bundle.addfile(tarfile.TarInfo("app/../../outside"))
    data = buf.getvalue()
    with pytest.raises(ValueError, match="digest"):
        unpack(BytesIO(data), DIGEST, tmp_path)
    with pytest.raises(ValueError, match="entry"):
        unpack(BytesIO(data), hashlib.sha256(data).hexdigest(), tmp_path)
    assert not list(tmp_path.iterdir())


def test_backup_captures_committed_wal_and_preserves_previous_state(tmp_path):
    db, backup = tmp_path / "live.db", tmp_path / "backup.db"
    with pytest.raises(ValueError):
        database_version(db)
    assert not db.exists()
    with closing(sqlite3.connect(db)) as live:
        live.executescript("PRAGMA journal_mode=WAL; PRAGMA user_version=8; CREATE TABLE t(x); INSERT INTO t VALUES(1);")
        assert database_version(db, backup) == 8
        live.executescript("UPDATE t SET x=2; PRAGMA user_version=9;")
        assert database_version(db) == 9
    with closing(sqlite3.connect(backup)) as saved:
        assert saved.execute("SELECT x FROM t").fetchone() == (1,)
        assert database_version(backup) == 8


def test_readiness_rejects_stale_version_or_schema_despite_http_200():
    paths = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            paths.append(self.path)
            data = {"/health": {"status": "ok", "database": "ok", "schema_version": 14},
                    "/version": {"version": SHA}}.get(self.path, "content")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for version, schema in [(SHA, 15), ("dev", 14)]:
                with pytest.raises(ValueError, match="Unexpected health"):
                    verify(url, version, schema, attempts=1)
            verify(url, SHA, 14, attempts=1)
            assert paths[-4:] == ["/m1/booking", "/m2/login", "/m3/report", "/assets/styles.css"]
        finally:
            server.shutdown()
            thread.join()
