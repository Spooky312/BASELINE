"""Start the real server on a private copy of a fixture database."""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PHONE_ORIGIN = "https://mac.test-tailnet.ts.net"


def fixture_dir() -> Path | None:
    d = Path(os.environ.get("FIXTURE_DIR", ""))
    return d if (d / "garmin.db").is_file() else None


class LiveServer:
    def __init__(self, fixture: Path | None, *, legacy: bool = False, **extra_env: str):
        """With no fixture, the app starts with no database, as on first run."""
        self.tmp = Path(tempfile.mkdtemp())
        self.db = self.tmp / "garmin.db"
        if fixture:
            shutil.copy(fixture / "garmin.db", self.db)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.base = f"http://127.0.0.1:{self.port}"
        env = {**os.environ, "GARMIN_DB": str(self.tmp / "garmin.db"), "PORT": str(self.port), "HOST": "127.0.0.1",
               "NO_BROWSER": "1", "GARMIN_PERSONAL_API_KEY": "", "HOME": str(self.tmp),
               "GARMIN_KEY_FILE": str(self.tmp / "no-key"), "GARMIN_CSV_DIR": str(self.tmp / "csv"),
               "ALLOWED_ORIGINS": PHONE_ORIGIN, "AUTO_SYNC": "0", **extra_env}
        # A file, because a full pipe that nothing reads would freeze the server.
        self.log = self.tmp / "server.log"
        self.log_file = self.log.open("wb")
        args = [str(ROOT / "server.py")] if legacy else ["-m", "baseline.dashboard.server"]
        self.proc = subprocess.Popen([sys.executable, *args], cwd=self.tmp if legacy else ROOT, env=env,
                                     stdout=self.log_file, stderr=subprocess.STDOUT)
        for _ in range(150):
            try:
                urllib.request.urlopen(self.base + "/api/state", timeout=2).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            self.stop()
            raise RuntimeError("server didn't start")
        page = urllib.request.urlopen(self.base + "/", timeout=5).read().decode()
        self.token = re.search(r'__SYNC_TOKEN__ = "([^"]+)"', page).group(1)

    def stop(self) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.log_file.close()
        shutil.rmtree(self.tmp, ignore_errors=True)
