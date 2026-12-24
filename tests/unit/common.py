"""Import this before the app's modules. It keeps unit tests away from your
real data and the network: a throwaway database, no Garmin key, no connections."""
from __future__ import annotations

import atexit
import os
import shutil
import socket
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

SAFE = Path(tempfile.mkdtemp(prefix="baseline-unit-"))
atexit.register(shutil.rmtree, SAFE, ignore_errors=True)
os.environ.update(GARMIN_DB=str(SAFE / "garmin.db"), GARMIN_KEY_FILE=str(SAFE / "no-key"), HOME=str(SAFE),
                  GARMIN_CSV_DIR=str(SAFE / "csv"), ALLOWED_ORIGINS="https://mac.test-tailnet.ts.net",
                  ALLOWED_HOSTS="nas.local")
for name in ("GARMIN_PERSONAL_API_KEY", "GARMIN_PERSONAL_API_BASE_URL", "BACKUP_MIRROR", "BACKUP_MIRROR_MOUNT"):
    os.environ.pop(name, None)


def _no_network(*_args, **_kwargs):
    raise AssertionError("a unit test tried to use the network")


socket.socket.connect = socket.socket.connect_ex = _no_network


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=SAFE))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.db = self.tmp / "garmin.db"


class DatabaseTest(TempDirTest):
    """A new, empty database with the app's real tables."""

    def setUp(self):
        super().setUp()
        from baseline.ingest import pull  # noqa: PLC0415 - after the safe settings above

        self.conn: sqlite3.Connection = pull.init_db(self.db)
        self.addCleanup(self.conn.close)

    def one(self, sql: str, *args):
        row = self.conn.execute(sql, args).fetchone()
        return row[0] if row and len(row) == 1 else row
