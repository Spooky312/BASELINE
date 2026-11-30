"""The real sync command and Garmin's real SDK, against a stand-in Garmin."""
from __future__ import annotations

import stat
import unittest

from common import CommandTest
from fake_garmin import KEY, FakeGarmin

DAYS = ("--start", "2026-01-01", "--end", "2026-03-01")


class SyncTest(CommandTest):
    def setUp(self):
        super().setUp()
        self.garmin = FakeGarmin()
        self.addCleanup(self.garmin.stop)

    def sync(self, *args, ok=True, **env) -> str:
        out = self.run_app("pull.py", "--db", str(self.db), *args, env={**self.garmin.env, **env}, ok=ok)
        self.assertNotIn(KEY, out, "the key must never be printed")
        return out

    def test_everything_end_to_end(self):
        self.sync(*DAYS, "--csv-dir", "csv")
        self.assertEqual(self.garmin.unauthorised, [], "every request needs the token")

        steps = self.rows("SELECT date_key, value_num FROM daily_metrics WHERE metric = 'steps' AND field = 'totalSteps' ORDER BY 1")
        self.assertEqual((len(steps), steps[0][0], steps[-1][0]), (60, "2026-01-01", "2026-03-01"))
        self.assertEqual([p.split("/")[-2:] for p in self.garmin.paths("/steps/daily/")],
                         [["2026-01-01", "2026-01-28"], ["2026-01-29", "2026-02-25"], ["2026-02-26", "2026-03-01"]])

        # The workout, heart rate filled in from its detail, and its map.
        self.assertEqual(self.rows("SELECT activity_id, name, avg_hr, max_hr FROM activities"), [(101, "Morning Run", 152, 181)])
        (points, metres, seconds), = self.rows("SELECT n_points, distance_m, elapsed_s FROM routes")
        self.assertEqual((points, seconds), (31, 300))
        self.assertAlmostEqual(metres, 900, delta=2)

        self.assertEqual(self.rows("SELECT DISTINCT status FROM fetch_log ORDER BY 1"), [("empty",), ("ok",)])
        self.assertEqual(sorted(p.name for p in (self.tmp / "csv").iterdir()),
                         ["activities.csv", "daily_metrics.csv", "daily_wide.csv", "fetch_log.csv"])

    def test_syncing_again_updates_without_duplicates(self):
        self.sync(*DAYS)
        before = self.rows("SELECT COUNT(*) FROM daily_metrics")
        self.garmin.steps = 9000
        self.sync(*DAYS)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM daily_metrics"), before)
        self.assertEqual(self.rows("SELECT MIN(value_num) FROM daily_metrics WHERE field = 'totalSteps'"), [(9000,)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM activities"), [(1,)])
        self.assertEqual(len(self.garmin.paths("/download-service/")), 1, "a map that's stored isn't downloaded again")

    def test_one_failing_data_set_doesnt_stop_the_others(self):
        self.garmin.fail = {"/stats/stress/": [400, 400, 400], "/download-service/": [404]}
        self.sync(*DAYS)
        self.assertEqual(self.rows("SELECT DISTINCT status FROM fetch_log WHERE metric = 'stress'"), [("http_400",)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM daily_metrics WHERE field = 'totalSteps'"), [(60,)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM routes"), [(0,)])
        self.sync(*DAYS)                                      # the map is tried again next time
        self.assertEqual(self.rows("SELECT n_points FROM routes"), [(31,)])

    def test_slows_down_when_garmin_says_too_many(self):
        self.garmin.fail = {"/stats/steps/": [429]}
        out = self.sync("--start", "2026-03-01", "--end", "2026-03-01", "--metrics", "steps", "--no-activities")
        self.assertIn("rate halved", out)
        self.assertEqual(len(self.garmin.paths("/steps/")), 2)
        self.assertEqual(self.rows("SELECT slow_until > updated, hour_count FROM rate_limit"), [(1, 2)])

    def test_choosing_what_to_fetch(self):
        self.sync(*DAYS, "--metrics", "steps,stress", "--skip-metrics", "stress", "--no-activities")
        self.assertEqual(self.rows("SELECT DISTINCT metric FROM fetch_log"), [("steps",)])
        self.assertEqual(self.garmin.paths("stress") + self.garmin.paths("activit"), [])

    def test_refused_key(self):
        self.garmin.refuse_key = True
        out = self.sync(*DAYS, ok=False)
        self.assertIn("Could not exchange the API key", out)
        self.assertNotIn("Traceback", out)
        self.assertFalse(self.db.exists())

    def test_saved_token_is_private_and_reused(self):
        day = ("--days", "1", "--metrics", "steps", "--no-activities")
        self.sync(*day)
        saved, = (self.tmp / ".config" / "garmin").iterdir()
        self.assertEqual(stat.S_IMODE(saved.stat().st_mode), 0o600)
        self.garmin.refuse_key = True                         # so a new token can't be issued
        self.sync(*day)


if __name__ == "__main__":
    unittest.main()
