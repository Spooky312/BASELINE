"""Bugs that were fixed and mustn't come back. Each test failed before its fix.
The page's are in tests/test_regressions.py; the ones that need a running
server or sync are in tests/integration/test_fixed_bugs.py."""
from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from common import TempDirTest

import autosync
import import_apple_health
import server


class DailySyncLimit(TempDirTest):
    """The failure count was never saved, so a bad key was retried hourly, all day."""

    def setUp(self):
        super().setUp()
        self.now = datetime(2026, 3, 1, 7, tzinfo=timezone.utc)
        test = self

        class Now(datetime):
            @classmethod
            def now(cls, tz=None):
                return test.now.astimezone(tz)

        for target, name, value in ((server, "DB_PATH", self.db), (server, "datetime", Now),
                                    (server, "has_garmin_key", lambda: True),
                                    (server, "last_garmin_sync", lambda: None)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        autosync.save(self.db, {"timezone": "UTC"})

    def tick(self, exit_code: int) -> bool:
        """One check of the schedule. If it starts a sync, that sync ends with `exit_code`."""
        def start(*_args, on_finish, **_kwargs):
            on_finish(exit_code)
            return True, "started", [], None

        with mock.patch.object(server, "start_sync", start), mock.patch("builtins.print"):
            return server.auto_sync_tick(self.now)[0]

    def test_three_failures_a_day_then_again_tomorrow(self):
        ran = []
        for _ in range(17):                                   # 07:00 to 23:00, as often as it may retry
            ran.append(self.tick(1))
            self.now += timedelta(hours=1)
        self.assertEqual((sum(ran), ran[:3]), (3, [True] * 3))
        self.assertEqual(server.auto_sync_state()["status"], "failed 3 times today" if self.now.day == 1 else "catch-up")
        self.now = datetime(2026, 3, 2, 0, 30, tzinfo=timezone.utc)
        self.assertTrue(self.tick(1), "a new day starts again from zero")

    def test_successes_arent_counted_as_failures(self):
        for _ in range(5):
            self.assertTrue(self.tick(0))
            self.now += timedelta(hours=1)


class LongSyncLog(unittest.TestCase):
    """After 2,000 lines the page stopped getting new ones, so a long sync looked frozen."""

    def test_a_page_that_keeps_up_gets_every_line(self):
        job, seen, got = server.SyncJob(), 0, []
        for i in range(server.MAX_LOG_LINES * 2 + 500):
            job._append(str(i))
            if i % 700 == 0:
                snap = job.snapshot(seen)
                got += snap["lines"]
                seen = snap["total_lines"]
        got += job.snapshot(seen)["lines"]
        self.assertEqual(got, [str(i) for i in range(server.MAX_LOG_LINES * 2 + 500)])
        self.assertEqual(len(job._lines), server.MAX_LOG_LINES, "memory use stays limited")

    def test_a_late_page_gets_what_is_kept(self):
        job = server.SyncJob()
        for i in range(server.MAX_LOG_LINES + 10):
            job._append(str(i))
        for since in (0, 5, -5):
            lines = job.snapshot(since)["lines"]
            self.assertEqual((lines[0], len(lines)), ("10", server.MAX_LOG_LINES), since)
        self.assertEqual(job.snapshot(10**9)["lines"], [])

    def test_the_next_job_starts_from_zero(self):
        job = server.SyncJob()
        for i in range(server.MAX_LOG_LINES + 10):
            job._append(str(i))
        with mock.patch.object(server.threading, "Thread"):
            job.start([])
        job._append("first line")
        snap = job.snapshot(0)
        self.assertEqual((snap["lines"], snap["total_lines"]), (["first line"], 1))


class OddImportValues(unittest.TestCase):
    """A malformed number in a workout's details stopped the whole import."""

    def test_unreadable_quantities_are_skipped(self):
        for text in ("1.2.3 m", ". m", "..", "-. km", "-"):
            self.assertIsNone(import_apple_health.parse_quantity(text), text)


if __name__ == "__main__":
    unittest.main()
