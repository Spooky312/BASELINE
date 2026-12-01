"""Fixed bugs that need a running server or sync to show. Each test failed before its fix."""
from __future__ import annotations

import http.client
import json
import unittest

from common import CommandTest, ServerTest, fixture_dir
from fake_garmin import FakeGarmin
from test_import import WATCH, ImportTest, Q, at, rec
from test_sync import DAYS

HUGE = "99999999999"
BAD_GETS = [
    "/api/state?since=abc", "/api/day?date=2026-99-99", "/api/week?start=9999-12-31", "/api/week?start=0001-01-01",
    *(f"/api/{page}{sep}days={days}" for days in (HUGE, "-" + HUGE)
      for page, sep in (("metric?name=steps", "&"), ("sleep", "?"), ("load", "?"), ("activities", "?"), ("rhythm?name=steps", "&"))),
    "/api/workout?id=" + "9" * 30,
]


class BadRequests(ServerTest):
    """Requests like these crashed, and the connection closed with no reply."""

    def setUp(self):
        if not fixture_dir():
            self.skipTest("needs FIXTURE_DIR")
        self.serve(fixture_dir())

    def raw(self, method: str, path: str, body: bytes | None = None, **headers) -> int:
        conn = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=20)
        self.addCleanup(conn.close)
        token = {} if body is None and method == "GET" else {"X-Sync-Token": self.srv.token}
        try:
            conn.request(method, path, body, {**token, **{k.replace("_", "-"): v for k, v in headers.items()}})
            r = conn.getresponse()
            r.read()
            return r.status
        except (http.client.HTTPException, OSError) as e:
            return type(e).__name__

    def tearDown(self):
        self.assertEqual(self.call("/api/state")[0], 200, "the server must still work")
        self.assertNotIn("Traceback", self.srv.log.read_text())

    def test_reads(self):
        for path in BAD_GETS:
            with self.subTest(path=path):
                self.assertEqual(self.raw("GET", path), 200)

    def test_impossible_values_are_explained(self):
        for path in ("/api/day?date=2026-99-99", "/api/day?date=2026-02-30", "/api/week?start=9999-12-31",
                     "/api/week?start=0001-01-01"):
            self.assertEqual(self.call(path), (200, {"error": "bad date"}), path)
        self.assertEqual(self.call("/api/workout?id=" + "9" * 30), (200, {"error": "no such workout"}))

    def test_a_huge_number_of_days_means_everything(self):
        everything = self.call("/api/metric?name=steps&days=0")[1]["points"]
        self.assertEqual(self.call(f"/api/metric?name=steps&days={HUGE}")[1]["points"], everything)

    def test_bodies_that_arent_settings(self):
        for body in (b"[]", b"null", b'"x"', b"7", b"{bad", b"\xff\xfe", b""):
            with self.subTest(body=body):
                self.assertEqual(self.raw("POST", "/api/import", body), 400)
                self.assertEqual(self.raw("POST", "/api/settings", body), 200)
        self.assertEqual(self.raw("POST", "/api/settings", None, Content_Length="abc"), 200)

    def test_malformed_headers_are_refused(self):
        for header, value in (("Host", "[::1"), ("Origin", "http://[::1"), ("X_Sync_Token", "caf\xe9")):
            with self.subTest(header=header):
                self.assertEqual(self.raw("POST", "/api/backup", b"{}", **{header: value}), 403)


class DamagedDatabase(ServerTest):
    """Any unexpected error dropped the connection, with no reply."""

    def test_is_explained_without_revealing_details(self):
        self.serve()
        self.srv.db.write_bytes(b"this is not a database" * 100)
        code, reply = self.call("/api/metric?name=steps")
        self.assertEqual(code, 500)
        self.assertIn("app's log", reply["error"])
        self.assertNotIn("Traceback", reply["error"])
        self.assertIn("file is not a database", self.srv.log.read_text())


class BrokenConnections(CommandTest):
    """One dropped connection or unreadable reply stopped the whole sync."""

    def setUp(self):
        super().setUp()
        self.garmin = FakeGarmin()
        self.addCleanup(self.garmin.stop)

    def sync(self, ok=True):
        out = self.run_app("pull.py", "--db", str(self.db), *DAYS, env=self.garmin.env, ok=ok)
        self.assertNotIn("Traceback", out)
        return out

    def test_a_brief_problem_is_retried_so_nothing_is_missed(self):
        self.garmin.fail = {"/stats/steps/": ["drop"], "/stats/stress/": ["garbage"]}
        self.sync()
        self.assertEqual(self.rows("SELECT DISTINCT status FROM fetch_log ORDER BY 1"), [("empty",), ("ok",)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM daily_metrics WHERE field = 'totalSteps'"), [(60,)])
        self.assertEqual(self.rows("SELECT n_points FROM routes"), [(31,)])

    def test_if_its_gone_for_good_stop_so_the_next_sync_fills_the_gap(self):
        # Steps are fetched in three parts. The second fails every time it's tried.
        self.garmin.fail = {"/stats/steps/daily/2026-01-29/": ["drop"] * 3}
        out = self.sync(ok=False)
        self.assertIn("Lost the connection to Garmin", out)
        self.assertEqual(self.rows("SELECT MAX(date_key) FROM daily_metrics WHERE field = 'totalSteps'"), [("2026-01-28",)],
                         "what arrived is kept, and nothing after the gap is marked as done")
        self.assertEqual(self.garmin.paths("search/activities"), [])
        self.sync()
        self.assertEqual(self.rows("SELECT COUNT(*) FROM daily_metrics WHERE field = 'totalSteps'"), [(60,)])

    def test_no_connection_at_all(self):
        self.garmin.env["GARMIN_PERSONAL_API_BASE_URL"] = "http://127.0.0.1:9"
        self.assertIn("Could not reach Garmin", self.sync(ok=False))


class MissedData(CommandTest):
    """Data that syncs used to miss, with the real command and Garmin's real SDK."""

    def setUp(self):
        super().setUp()
        self.garmin = FakeGarmin()
        self.addCleanup(self.garmin.stop)

    def sync(self, *args):
        return self.run_app("pull.py", "--db", str(self.db), *(args or DAYS), env=self.garmin.env)

    def test_the_next_sync_fills_in_a_day_that_failed(self):
        self.garmin.fail = {"/hrv-service/hrv/2026-02-27": [400]}
        self.sync("--start", "2026-02-26", "--end", "2026-03-01")
        self.assertEqual(len(self.garmin.paths("/hrv-service/hrv/2026-02-27")), 1)
        self.sync("--start", "2026-03-01", "--end", "2026-03-01")
        self.assertEqual(len(self.garmin.paths("/hrv-service/hrv/2026-02-27")), 2)
        self.sync("--start", "2026-03-01", "--end", "2026-03-01")
        self.assertEqual(len(self.garmin.paths("/hrv-service/hrv/2026-02-27")), 2, "once it works, it's finished")

    def test_details_that_failed_arrive_next_time(self):
        self.garmin.fail = {"/activity-service/activity/101": [400]}
        self.sync()
        self.assertEqual(self.rows("SELECT max_hr FROM activities"), [(None,)])
        self.sync()
        self.assertEqual(self.rows("SELECT max_hr FROM activities"), [(181,)])
        self.assertEqual(len(self.garmin.paths("/download-service/")), 1)

    def test_triathlon_legs_arrive(self):
        self.garmin.legs = [{"activityId": 102, "parentId": 101, "activityType": {"typeKey": "cycling"},
                             "startTimeLocal": "2026-03-01 07:01:00", "duration": 60.0}]
        self.sync()
        self.assertEqual(self.rows("SELECT activity_id, type FROM activities ORDER BY 1"), [(101, "running"), (102, "cycling")])


class OddImportValues(ImportTest):
    """A malformed number in one workout stopped the whole import."""

    def test_the_rest_of_the_export_still_arrives(self):
        self.load(self.export(
            f'<Workout workoutActivityType="HKWorkoutActivityTypeRunning" {WATCH} duration="10" durationUnit="min" '
            f'startDate="{at("2026-03-05 07:00")}" endDate="{at("2026-03-05 07:10")}">'
            '<MetadataEntry key="HKElevationAscended" value="1.2.3 m"/>'
            '<MetadataEntry key="HKWeatherTemperature" value="50 degF"/></Workout>'))
        self.assertEqual(self.rows("SELECT duration_s, elevation_gain_m FROM activities"), [(600, None)])


class SportsFromARealImport(ImportTest):
    """Found while auditing the numbers: run through the real importer, start to finish."""

    @staticmethod
    def sport(kind, start, end, route=None, source="Watch"):
        ref = f'<WorkoutRoute><FileReference path="/workout-routes/{route}"/></WorkoutRoute>' if route else ""
        return (f'<Workout workoutActivityType="HKWorkoutActivityType{kind}" sourceName="{source}" duration="10" '
                f'durationUnit="min" startDate="{at(start)}" endDate="{at(end)}">{ref}</Workout>')

    def test_steps_taken_during_a_ride_arent_its_cadence(self):
        """Apple step counts were stored as a bike's cadence."""
        # 07:00 in +0530 is 01:30 UTC, when good.gpx starts. A step sample every minute.
        steps = [rec(Q + "StepCount", f"2026-03-05 07:{m:02d}", f"2026-03-05 07:{m + 1:02d}", 160) for m in range(10)]
        for kind, want in (("Running", True), ("Cycling", False)):
            with self.subTest(kind=kind):
                self.db.unlink(missing_ok=True)
                self.load(self.export(*steps, self.sport(kind, "2026-03-05 07:00", "2026-03-05 07:10", "good.gpx")))
                (sensors, points), = self.rows("SELECT sensors, n_points FROM routes")
                self.assertEqual((points, "cadence" in json.loads(sensors)), (60, want))

    def test_one_session_saved_as_two_sports_counts_once(self):
        """A watch's "other" and an app's strength session were both counted."""
        self.load(self.export(self.sport("Other", "2026-03-05 18:00", "2026-03-05 18:10"),
                              self.sport("TraditionalStrengthTraining", "2026-03-05 18:00", "2026-03-05 18:10", source="Gym app")))
        self.assertEqual(self.rows("SELECT type FROM activities WHERE duplicate_of IS NULL"), [("strength_training",)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM activities"), [(2,)], "nothing is deleted")


# Imported to build exports, not to run their tests again here.
del ImportTest


if __name__ == "__main__":
    unittest.main()
