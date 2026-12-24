"""Background ingestion subprocesses and their progress."""
from __future__ import annotations

import os
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path

MAX_LOG_LINES = 2000


class SyncJob:
    """Runs one ingestion command at a time and buffers its output."""

    def __init__(self, python: str, cwd: Path) -> None:
        self._python = python
        self._cwd = cwd
        self._lock = threading.Lock()
        self._lines: list[str] = []
        self._dropped = 0            # older lines no longer kept
        self._process: subprocess.Popen | None = None
        self.running = False
        self.started_at: str | None = None
        self.finished_at: str | None = None
        self.exit_code: int | None = None
        self.command: list[str] = []
        self.trigger = "manual"
        self._on_finish = None

    def snapshot(self, since: int = 0) -> dict:
        with self._lock:
            return {
                "running": self.running,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "exit_code": self.exit_code,
                "command": self.command,
                "trigger": self.trigger,
                # Counts every line written, not just those kept, so a page
                # asking for what's new still gets it once old lines go.
                "total_lines": self._dropped + len(self._lines),
                "lines": self._lines[max(0, since - self._dropped):],
            }

    def start(self, args: list[str], trigger: str = "manual", on_finish=None) -> tuple[bool, str]:
        with self._lock:
            if self.running:
                return False, "A sync is already running."
            self.trigger, self._on_finish = trigger, on_finish
            self._lines, self._dropped = [], 0
            self.running = True
            self.started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self.finished_at = None
            self.exit_code = None
            self.command = [self._python, "-u", *args]

        threading.Thread(target=self._run, daemon=True).start()
        return True, "started"

    def cancel(self) -> bool:
        with self._lock:
            process = self._process
        if process and process.poll() is None:
            process.terminate()
            return True
        return False

    def _append(self, text: str) -> None:
        with self._lock:
            self._lines.append(text)
            extra = len(self._lines) - MAX_LOG_LINES
            if extra > 0:
                del self._lines[:extra]
                self._dropped += extra

    def _run(self) -> None:
        self._append(f"$ {' '.join(self.command[1:])}")
        try:
            # A key variable that exists but is blank is an error for the SDK
            # rather than a fallback, so drop it and let the key file be found.
            env = dict(os.environ)
            if not (env.get("GARMIN_PERSONAL_API_KEY") or "").strip():
                env.pop("GARMIN_PERSONAL_API_KEY", None)

            process = subprocess.Popen(
                self.command,
                cwd=self._cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                env=env,
            )
            with self._lock:
                self._process = process

            assert process.stdout is not None
            for line in process.stdout:
                self._append(line.rstrip("\n"))
            code = process.wait()
        except Exception as exc:  # noqa: BLE001 - surfaced to the page
            self._append(f"FATAL {exc!r}")
            code = -1

        with self._lock:
            self._process = None
            self.running = False
            self.exit_code = code
            self.finished_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            done = self._on_finish
        self._append(f"--- finished, exit code {code} ---")
        if done:
            try:
                done(code)
            except Exception as exc:  # noqa: BLE001
                self._append(f"(could not record the result: {exc!r})")
