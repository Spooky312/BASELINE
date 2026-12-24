"""Private notes, downloaded data and backups must never be staged."""
from __future__ import annotations

import tempfile
import subprocess
import sys
import unittest
from pathlib import Path

import common  # noqa: F401 - keeps the unit suite isolated from real data and the network
from tools.check_private_paths import bad_paths, private_path


class PrivacyTest(unittest.TestCase):
    def test_private_paths(self):
        for path in (".codex-context/README.md", "AGENTS.md", "HANDOVER.md", "research/notes.md", "TODO.md",
                     "backups/renamed", "data/export.zip", "baseline-export-2026-01-01.csv", "renamed.CSV",
                     "other/archive.sqlite3-wal", "garmin.db-shm", ".env.local", "key.key", "raw.GPX", "old.fit",
                     "record.tcx", "exports/export_health.zip", "connect-personal-api-key", "old-bearer-token"):
            self.assertTrue(private_path(path), path)
        for path in ("README.md", "server.py", "web/pages.js", ".env.example", "tests/test_api.py", "garmin_fields.json"):
            self.assertFalse(private_path(path), path)
        self.assertEqual(bad_paths("README.md\0backups/example\0baseline.csv\0"), {"backups/example", "baseline.csv"})

    def test_guard_refuses_a_private_file_even_if_removed_from_later_commit(self):
        script = Path(__file__).resolve().parents[2] / "tools/check_private_paths.py"
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=repo, text=True, stderr=subprocess.STDOUT).strip()

            def check(*args, input=None):
                return subprocess.run([sys.executable, str(script), *args], cwd=repo, text=True,
                                      input=input, capture_output=True, check=False)

            git("init", "-q")
            git("config", "user.name", "Synthetic test")
            git("config", "user.email", "test@example.invalid")
            (repo / "README.md").write_text("Public test data")
            git("add", "README.md")
            git("commit", "-qm", "initial")
            initial = git("rev-parse", "HEAD")
            self.assertEqual(check().returncode, 0)
            (repo / "test.csv").write_text("synthetic only")
            git("add", "test.csv")
            self.assertEqual(check().returncode, 1)
            git("commit", "-qm", "simulated force-add")
            git("rm", "test.csv")
            git("commit", "-qm", "remove file")
            tip = git("rev-parse", "HEAD")
            self.assertEqual(check().returncode, 0)
            outgoing = f"refs/heads/test {tip} refs/heads/test {initial}\n"
            result = check("--push", "origin", input=outgoing)
            self.assertEqual(result.returncode, 1)
            self.assertIn("test.csv", result.stderr)
            new_ref = f"refs/heads/test {tip} refs/heads/test {'0' * 40}\n"
            self.assertEqual(check("--push", "origin", input=new_ref).returncode, 1)
            clean = f"refs/heads/test {initial} refs/heads/test {'0' * 40}\n"
            self.assertEqual(check("--push", "origin", input=clean).returncode, 0)
