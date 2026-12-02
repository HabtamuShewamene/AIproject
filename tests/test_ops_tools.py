"""Tests for operational backup/restore and deployment smoke-check tooling."""
from __future__ import annotations

import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from tools.backup_db import create_backup, restore_backup, verify_sqlite_integrity
from tools.smoke_check import run_smoke_checks


def test_backup_creates_verified_snapshot_and_prunes(tmp_path):
    db_file = tmp_path / "x_intelligence.db"
    backup_dir = tmp_path / "backups"

    conn = sqlite3.connect(str(db_file))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, note TEXT);")
    conn.execute("INSERT INTO items (note) VALUES ('enterprise-record-1');")
    conn.commit()
    conn.close()

    snap1 = create_backup(db_file, backup_dir, keep=2)
    snap2 = create_backup(db_file, backup_dir, keep=2)
    snap3 = create_backup(db_file, backup_dir, keep=2)

    assert snap3.exists()
    assert verify_sqlite_integrity(snap3) == "ok"
    retained = list(backup_dir.glob("x_intelligence_*.db"))
    assert len(retained) == 2, f"Expected retention pruning to leave 2 backups, got {retained}"

    # Mutate live DB, restore snapshot, and confirm row state returns cleanly
    conn = sqlite3.connect(str(db_file))
    conn.execute("DELETE FROM items;")
    conn.commit()
    conn.close()

    with pytest.raises(FileExistsError):
        restore_backup(snap3, db_file, force=False)

    restore_backup(snap3, db_file, force=True)
    conn = sqlite3.connect(str(db_file))
    notes = [r[0] for r in conn.execute("SELECT note FROM items;").fetchall()]
    conn.close()
    assert notes == ["enterprise-record-1"]
    assert snap1 or snap2  # kept unused names clear


def test_smoke_check_verifies_api_and_frontend_contract():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path == "/health/live":
                body = b'{"status":"alive"}'
                ct = "application/json"
            elif self.path == "/health/ready":
                body = b'{"status":"ready","model_loaded":true}'
                ct = "application/json"
            elif self.path == "/openapi.json":
                body = b'{"paths":{"/api/v1/predict/explain":{}}}'
                ct = "application/json"
            elif self.path == "/api/v1/workspace/summary":
                body = b'{"total_analyses":5,"open_alerts":1}'
                ct = "application/json"
            elif self.path == "/":
                body = b"<html><title>X Intelligence</title></html>"
                ct = "text/html"
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            if self.path == "/api/v1/predict/explain":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"sentiment":"positive","confidence":0.95}')
                return
            self.send_response(404)
            self.end_headers()

        def log_message(self, _format, *_args):  # silence stdlib server logs
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        report = run_smoke_checks(base, frontend_url=base, require_model=True)
        assert report["ok"] is True
        assert report["checks"]["health_ready"]["model_loaded"] is True
        assert report["checks"]["predict_explain"]["sentiment"] == "positive"
        assert report["checks"]["frontend_root"]["status"] == 200
    finally:
        server.shutdown()
        server.server_close()
