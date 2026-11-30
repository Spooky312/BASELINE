"""Shared by the integration tests: real commands and a real server, on throwaway data."""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support import ROOT, LiveServer, fixture_dir  # noqa: E402, F401


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.db = self.tmp / "garmin.db"

    def run_app(self, script: str, *args: str, env: dict | None = None, ok: bool = True) -> str:
        """Run one of the app's scripts as its own process. Returns everything it printed."""
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("GARMIN_", "BACKUP_"))}
        r = subprocess.run([sys.executable, str(ROOT / script), *args], cwd=self.tmp, text=True, timeout=120,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           env={**clean, "HOME": str(self.tmp), **(env or {})})
        self.assertEqual(r.returncode == 0, ok, r.stdout)
        return r.stdout

    def rows(self, sql: str, *args) -> list[tuple]:
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            return c.execute(sql, args).fetchall()


class ServerTest(unittest.TestCase):
    def serve(self, fixture: Path | None = None, **env: str) -> LiveServer:
        self.srv = LiveServer(fixture, **env)
        self.addCleanup(self.srv.stop)
        return self.srv

    def call(self, path: str, body: object = None, *, token: bool = True, headers: dict | None = None) -> tuple[int, dict]:
        """GET, or POST when there's a body."""
        h = {"X-Sync-Token": self.srv.token} if token and body is not None else {}
        data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(self.srv.base + path, data, {**h, **(headers or {})}),
                                        timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def wait(self, what: str, check, timeout: float = 30):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            got = check()
            if got:
                return got
            time.sleep(0.1)
        self.fail(f"waited {timeout:g}s for {what}\n{self.srv.log.read_text()[-2000:]}")

    def job(self) -> dict:
        return self.call("/api/state")[1]["sync"]

    def finished(self) -> dict:
        return self.wait("the job to finish", lambda: (j := self.job())["finished_at"] and not j["running"] and j)
