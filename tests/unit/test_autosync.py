"""autosync.py: when the daily sync runs, around midnight, time zones and clock changes."""
from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta, timezone

from common import TempDirTest

from baseline.dashboard import autosync

UTC = timezone.utc


def settings(**changes) -> dict:
    return {**autosync.DEFAULTS, "auto_sync": True, "auto_sync_time": "06:30", "timezone": "UTC", **changes}


class Schedule(unittest.TestCase):
    def test_uses_your_time_zone(self):
        # 22:30 UTC is already tomorrow morning in Tokyo.
        now = datetime(2026, 3, 1, 22, 30, tzinfo=UTC)
        at = autosync.scheduled_today(now, settings(timezone="Asia/Tokyo"))
        self.assertEqual(at.isoformat(), "2026-03-02T06:30:00+09:00")
        self.assertEqual(autosync.scheduled_today(now, settings()).isoformat(), "2026-03-01T06:30:00+00:00")

    def test_stays_at_the_same_local_time_when_clocks_change(self):
        london = settings(timezone="Europe/London")
        before = autosync.scheduled_today(datetime(2026, 3, 28, 12, tzinfo=UTC), london)
        after = autosync.scheduled_today(datetime(2026, 3, 29, 12, tzinfo=UTC), london)
        self.assertEqual([d.astimezone(UTC).hour for d in (before, after)], [6, 5])

    def test_next_run(self):
        at = datetime(2026, 3, 1, 6, 30, tzinfo=UTC)
        for now, last, want in (
            (at - timedelta(hours=1), None, at),
            (at + timedelta(hours=1), None, at + timedelta(hours=1)),                     # late: as soon as it can
            (at + timedelta(hours=1), at, at + timedelta(days=1)),
            (at - timedelta(hours=1), at - timedelta(hours=2), at + timedelta(days=1)),   # 04:30 counts as today's
            (at - timedelta(hours=1), at - timedelta(hours=2, seconds=1), at),
        ):
            with self.subTest(now=now, last=last):
                self.assertEqual(autosync.next_run(now, settings(), last), want)

    def test_every_limit_at_its_exact_edge(self):
        now = datetime(2026, 3, 1, 12, tzinfo=UTC)

        def decide(**kw):
            inputs = dict(has_key=True, running=False, last_sync=now - timedelta(hours=8), last_attempt=None)
            return autosync.decide(now, settings(), **{**inputs, **kw})

        self.assertEqual(decide(), (True, "scheduled"))
        for attempt, want in ((timedelta(minutes=59, seconds=59), "tried recently"), (timedelta(hours=1), "scheduled")):
            self.assertEqual(decide(last_attempt=now - attempt)[1], want)
        for fails, want in ((2, "scheduled"), (3, "failed 3 times today"), (99, "failed 3 times today")):
            self.assertEqual(decide(failures_today=fails)[1], want)
        early = datetime(2026, 3, 1, 1, tzinfo=UTC)
        for age, want in ((timedelta(hours=19, minutes=59), "not yet"), (timedelta(hours=20), "catch-up")):
            self.assertEqual(autosync.decide(early, settings(), has_key=True, running=False, last_sync=early - age,
                                             last_attempt=None)[1], want)


class Settings(TempDirTest):
    def test_missing_or_damaged_file_means_defaults(self):
        self.assertEqual(autosync.load(self.db), autosync.DEFAULTS)
        autosync.settings_path(self.db).write_text("{half")
        self.assertEqual(autosync.load(self.db), autosync.DEFAULTS)

    def test_unknown_settings_arent_kept(self):
        autosync.save(self.db, {"auto_sync": 0, "surprise": 1})
        saved = json.loads(autosync.settings_path(self.db).read_text())
        self.assertIs(saved["auto_sync"], False)
        self.assertNotIn("surprise", saved)
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["settings.json"], "no temporary file left")

    def test_bad_values_leave_the_file_alone(self):
        autosync.save(self.db, {"auto_sync_time": "07:15"})
        for bad in ({"auto_sync_time": "24:00"}, {"auto_sync_time": "7"}, {"auto_sync_time": "a:b"},
                    {"timezone": "Mars/Base"}, {"timezone": "../../etc/passwd"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                autosync.save(self.db, bad)
        self.assertEqual(autosync.load(self.db)["auto_sync_time"], "07:15")


if __name__ == "__main__":
    unittest.main()
