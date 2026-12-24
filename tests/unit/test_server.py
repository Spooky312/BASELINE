"""server.py: who may connect, and the numbers it works out."""
from __future__ import annotations

import csv
import io
import json
import sqlite3
import os
import unittest
from datetime import date, timedelta
from unittest import mock

from common import SAFE, DatabaseTest

from baseline.storage.preferences import UserPreferences
from baseline.ingest import pull
from baseline.dashboard import server

SEEN = "2026-01-01T00:00:00+00:00"


class Access(unittest.TestCase):
    def test_hosts(self):
        for host in ("localhost", "LOCALHOST:8765", "127.0.0.1:8765", "[::1]:8765", "mac.test-tailnet.ts.net", "nas.local:1", None, ""):
            self.assertTrue(server.host_allowed(host), host)
        for host in ("evil.example", "localhost.evil.example", "evil-localhost", "127.0.0.1.evil.example", "0.0.0.0",
                     "localhost@evil.example", "mac.test-tailnet.ts.net.evil.example", "mac.test-tailnet.ts.net."):
            self.assertFalse(server.host_allowed(host), host)

    def test_origins(self):
        for origin in ("http://localhost:1", "http://127.0.0.1", "http://[::1]:8765", "https://MAC.test-tailnet.ts.net/", None):
            self.assertTrue(server.origin_allowed(origin), origin)
        for origin in ("null", "https://localhost", "http://localhost.evil.example", "http://localhost@evil.example",
                       "http://mac.test-tailnet.ts.net", "https://mac.test-tailnet.ts.net:444", "file://localhost", "http://"):
            self.assertFalse(server.origin_allowed(origin), origin)

    def test_tests_use_a_throwaway_database(self):
        self.assertIn(SAFE, server.DB_PATH.parents)
        self.assertFalse(server.has_garmin_key())


class HealthCsv(DatabaseTest):
    def test_export_preserves_zero_and_source_values_and_private_settings(self):
        day = "2026-01-01"
        pull.upsert_metric(self.conn, "apple_health", day, "totalSteps", 0, None, SEEN)
        pull.upsert_metric(self.conn, "user_summary", day, "totalSteps", 100, None, SEEN)
        pull.upsert_metric(self.conn, "user_summary", day, "status", None, "=sample", SEEN)
        pull.upsert_raw(self.conn, "sleep", day, {"nested": [0, {"value": "synthetic"}]}, SEEN)
        pull.upsert_raw(self.conn, pull.DETAIL, "1", {"splits": []}, SEEN)
        pull.upsert_raw(self.conn, "apple_profile", "profile", {"test": True}, SEEN)
        pull.upsert_activity(self.conn, 1, {"name": "=synthetic workout", "type": "running",
                                          "start_time_local": day + "T08:00:00", "source": "garmin",
                                          "distance_m": 0, "duration_s": 600}, SEEN)
        pull.upsert_activity(self.conn, -2, {"type": "running", "start_time_local": day + "T08:00:00",
                                           "source": "apple_health"}, SEEN)
        self.conn.execute("UPDATE activities SET duplicate_of=1 WHERE activity_id=-2")
        UserPreferences(self.conn).save_settings({"units": "metric"})
        UserPreferences(self.conn).save_note(1, {"effort": "race"})
        output = io.StringIO(newline="")
        server.export_health_csv(self.conn, output, date.fromisoformat(day))
        rows = list(csv.DictReader(io.StringIO(output.getvalue())))
        zero = next(r for r in rows if r["record_type"] == "daily_metrics" and r["source"] == "apple_health")
        self.assertEqual(float(zero["value"]), 0)
        self.assertEqual(json.loads(zero["details_json"])["value_num"], 0)
        trend = next(r for r in rows if r["record_type"] == "daily_trend" and r["field"] == "steps")
        self.assertEqual(float(trend["value"]), 100)
        self.assertTrue(json.loads(trend["details_json"])["so_far"])
        text = next(r for r in rows if r["field"] == "status")
        self.assertEqual(text["value"], "'=sample")
        self.assertEqual(json.loads(text["details_json"])["value_text"], "=sample")
        raw = next(r for r in rows if r["record_type"] == "raw_json" and r["dataset"] == "sleep")
        self.assertEqual(json.loads(raw["details_json"])["payload"]["nested"][0], 0)
        detail = next(r for r in rows if r["dataset"] == pull.DETAIL)
        self.assertEqual((detail["activity_id"], detail["date"]), ("1", day))
        profile = next(r for r in rows if r["dataset"] == "apple_profile")
        self.assertEqual(profile["source"], "apple_health")
        duplicate = next(r for r in rows if r["record_type"] == "activities" and r["activity_id"] == "-2")
        self.assertEqual(json.loads(duplicate["details_json"])["duplicate_of"], 1)
        self.assertEqual(len([r for r in rows if r["record_type"] == "workout_effort"]), 1)
        self.assertTrue(any(r["record_type"] == "user_settings" for r in rows))
        self.assertTrue(any(r["record_type"] == "user_notes" and r["activity_id"] == "1" for r in rows))

    def test_export_handles_new_database_without_schema(self):
        with sqlite3.connect(":memory:") as conn:
            output = io.StringIO(newline="")
            server.export_health_csv(conn, output, date(2026, 1, 1))
            self.assertEqual(output.getvalue().splitlines(), [",".join(server.CSV_COLUMNS)])


class Baselines(unittest.TestCase):
    def rows(self, values):
        first = date(2026, 3, 1) - timedelta(days=len(values))
        return [((first + timedelta(days=i)).isoformat(), v) for i, v in enumerate(values)]

    def test_needs_a_week_and_leaves_out_the_day_itself(self):
        self.assertIsNone(server.baseline(self.rows([50] * 6), "2026-03-01"))
        base = server.baseline([*self.rows([10, 20] * 4), ("2026-03-01", 9999)], "2026-03-01")
        self.assertEqual((base["mean"], base["days"]), (15, 8))
        self.assertAlmostEqual(base["sd"], 5.345, places=3)

    def test_only_the_last_thirty_days(self):
        self.assertEqual(server.baseline(self.rows([1000] * 20 + [50] * 30), "2026-03-01")["mean"], 50)

    def test_place(self):
        base = {"mean": 50, "sd": 5, "low": 45, "high": 55}
        for value, lower_better, want in (
            (50, False, ("usual", None)), (45, False, ("usual", None)), (55, True, ("usual", None)),
            (56, False, ("higher", True)), (56, True, ("higher", False)),
            (44, False, ("lower", False)), (44, True, ("lower", True)),
        ):
            with self.subTest(value=value, lower_better=lower_better):
                got = server.place(value, base, lower_better)
                self.assertEqual((got["status"], got["favourable"]), want)
        self.assertEqual(server.place(60, {**base, "sd": 0}, False), {"status": "usual", "z": 0, "favourable": None})
        self.assertIsNone(server.place(None, base, False))
        self.assertIsNone(server.place(50, None, False))


class Workouts(DatabaseTest):
    def test_titles(self):
        for hour, part in ((0, "Night"), (4, "Night"), (5, "Morning"), (11, "Morning"), (12, "Afternoon"), (16, "Afternoon"),
                           (17, "Evening"), (20, "Evening"), (21, "Night")):
            w = {"start": f"2026-03-01 {hour:02d}:00:00", "type": "running"}
            self.assertEqual(server.workout_title(w), f"{part} Run")
        self.assertEqual(server.workout_title({"start": None, "type": None}), "Afternoon Workout")
        self.assertEqual(server.workout_title({"type": "core_training"}), "Afternoon Core Training")
        self.assertEqual(server.workout_title({"source": "garmin", "name": "Parkrun"}), "Parkrun")

    def test_route_quality(self):
        def quality(size_deg, metres, elapsed, seconds):
            return server.route_quality({"bounds": [[51, 0], [51 + size_deg, 0]], "distance_m": metres, "elapsed_s": elapsed},
                                        seconds, metres)

        self.assertIsNone(server.route_quality(None, 1, 1))
        self.assertEqual(quality(.0005, 5000, 1800, 1800)["kind"], "stationary")   # a treadmill
        self.assertEqual(quality(.0005, 500, 600, 600)["kind"], "ok")              # a short walk
        self.assertEqual(quality(.02, 5000, 1000, 1800)["kind"], "partial")
        self.assertEqual(quality(.02, 5000, 1440, 1800)["kind"], "ok")             # exactly 80 %
        self.assertIsNone(quality(.02, 5000, None, 1800)["coverage"])

    def test_zones_and_effort(self):
        floors = [100, 120, 140, 160, 180]
        self.assertEqual([server.zone_of(b, floors) for b in (99, 100, 119.9, 140, 180, 250)], [0, 1, 1, 3, 5, 5])
        self.assertEqual(server.session_effort({"90": 600, "125": 600, "185": 60}, 150, 9999, floors), (25.0, "samples"))
        self.assertEqual(server.session_effort({}, 150, 3600, floors), (180.0, "average"))
        self.assertEqual(server.session_effort({}, None, 3600, floors), (None, None))
        self.assertEqual(server.session_effort({"150": 60}, 150, 60, None), (None, None))

    def test_where_zones_come_from(self):
        self.assertEqual(server.zone_floors(self.conn), (None, None, None))
        self.assertIsNone(server.hr_zones(self.conn, {"150": 60}))
        self.conn.execute("INSERT INTO activities (activity_id, max_hr, duplicate_of) VALUES (1, 200, NULL), (2, 250, 1)")
        self.assertEqual(server.zone_floors(self.conn), (None, None, None), "one workout alone could be a bad reading")
        self.conn.execute("INSERT INTO activities (activity_id, max_hr) VALUES (3, 196)")
        self.assertEqual(server.zone_floors(self.conn)[:2], ([100, 120, 140, 160, 180], 200))
        zones = server.hr_zones(self.conn, {"90": 30, "150": 60, "190": 30})
        self.assertEqual([(z["zone"], z["seconds"]) for z in zones["zones"]], [(0, 30), (1, 0), (2, 0), (3, 60), (4, 0), (5, 30)])
        self.assertAlmostEqual(sum(z["pct"] for z in zones["zones"]), 100)
        garmin = {f"zone{i}Floor": 90 + 10 * i for i in range(1, 6)} | {"maxHeartRateUsed": 195}
        pull.upsert_raw(self.conn, "heart_rate_zones", "static", [{"sport": "DEFAULT", "zone1Floor": 1},
                                                                  {**garmin, "sport": "RUNNING"}], SEEN)
        self.assertEqual(server.zone_floors(self.conn), ([100, 110, 120, 130, 140], 195, "Your Garmin Connect heart-rate zones"))
        self.conn.execute("UPDATE raw_json SET payload = 'damaged'")
        self.assertEqual(server.zone_floors(self.conn)[1], 200, "unreadable zones fall back to your own maximum")


class Trends(DatabaseTest):
    def test_smoothing_allows_for_gaps(self):
        daily = server._ewma([("2026-01-01", 100), ("2026-01-02", 100), ("2026-01-03", 100), ("2026-01-04", 0)], .1)
        self.assertEqual([p["value"] for p in daily], [100, 100, 100, 90])
        gap = server._ewma([("2026-01-01", 100), ("2026-01-03", 0)], .1)
        self.assertAlmostEqual(gap[-1]["value"], 81)
        self.assertEqual(server._ewma([], .1), [])

    def fill(self, field, values):
        for i, v in enumerate(values):
            day = (date(2026, 1, 1) + timedelta(days=i)).isoformat()
            pull.upsert_metric(self.conn, "garmin_test", day, field, v, None, SEEN)

    def test_correlation(self):
        steps, sleep = server.SERIES["steps"]["fields"][0], server.SERIES["sleep_seconds"]["fields"][0]
        self.fill(steps, [1000 + i * 10 for i in range(9)])
        self.fill(sleep, [20000 + i for i in range(9)])
        self.assertEqual((lambda r: (r["n"], r["rho"], r["strength"]))(server.correlate(self.conn, "steps", "sleep_seconds", 0)),
                         (9, None, None), "nine days is too few to say anything")
        self.fill(steps, [1000 + i * 10 for i in range(20)])
        self.fill(sleep, [20000 - i ** 2 for i in range(20)])
        r = server.correlate(self.conn, "steps", "sleep_seconds", 0)
        self.assertEqual((r["n"], r["rho"], r["strength"]), (20, -1, "a strong"))
        self.assertEqual(server.correlate(self.conn, "steps", "sleep_seconds", 2)["n"], 18)
        self.fill(sleep, [20000] * 20)
        self.assertIsNone(server.correlate(self.conn, "steps", "sleep_seconds", 0)["rho"], "a flat line has no correlation")
        self.assertIn("error", server.correlate(self.conn, "steps", "nonsense", 0))

    def test_garmin_wins_over_apple(self):
        spec = {"fields": ["first", "second"]}
        for metric, day, field, value in (
            ("apple_health", "2026-01-01", "first", 1), ("sleep", "2026-01-01", "second", 2),
            ("apple_health", "2026-01-02", "first", 3), ("sleep", "2026-01-02", "first", 0),
            ("sleep", "2026-01-03", "first", 5), ("sleep", "2026-01-03", "second", 6),
            ("sleep", "static", "first", 9),
        ):
            pull.upsert_metric(self.conn, metric, day, field, value, None, SEEN)
        self.assertEqual(server._combined(self.conn, spec), [
            ("2026-01-01", 2, "garmin", "second"), ("2026-01-02", 3, "apple", "first"), ("2026-01-03", 5, "garmin", "first")])
        self.assertEqual(server._combined(self.conn, {**spec, "combine": "max"})[2][1], 6)


class Sleep(unittest.TestCase):
    def test_overlaps_count_once(self):
        def covered(*pairs):
            return server._covered([{"from": a, "to": b} for a, b in pairs])

        self.assertEqual(covered(), 0)
        self.assertEqual(covered((0, 60), (30, 90)), 90)
        self.assertEqual(covered((0, 100), (10, 20), (100, 110)), 110)
        self.assertEqual(covered((50, 60), (0, 10)), 20)

    def test_regularity(self):
        def nights(shift):
            return [{"night": f"2026-03-{d:02d}", "segments": [{"from": 300 + (d % 2) * shift, "to": 780 + (d % 2) * shift}]}
                    for d in range(1, 8)]

        self.assertEqual(server.sleep_regularity(nights(0)), {"sri": 100.0, "pairs": 6})
        self.assertAlmostEqual(server.sleep_regularity(nights(60))["sri"], 100 - 200 * 120 / 1440, places=1)
        self.assertIsNone(server.sleep_regularity(nights(0)[:5]))
        self.assertIsNone(server.sleep_regularity(nights(0)[::2]), "only back-to-back nights can be compared")

    def test_garmin_time_zone(self):
        def offset(local, gmt):
            return server._garmin_offset({"startTimestampLocal": local, "startTimestampGMT": gmt})

        self.assertEqual(offset("2026-03-01T09:00:00.0", "2026-03-01T00:00:00.0"), 32400)
        self.assertEqual(offset("2026-02-28T20:30:00.0", "2026-03-01T00:00:00.0"), -12600)
        self.assertEqual(offset("soon", "later"), 0)
        self.assertEqual(server._garmin_offset({}), 0)

    def test_weeks_start_on_monday(self):
        self.assertEqual(server._week_of(date(2026, 3, 1)), date(2026, 2, 23))
        self.assertEqual(server._week_of(date(2026, 3, 2)), date(2026, 3, 2))
        self.assertIsNone(server._week_value([1, 2], "per_day"))
        self.assertEqual((server._week_value([1, 2], "mean"), server._week_value([1, 2, 3], "per_day")), (1.5, 2))


class StartingASync(unittest.TestCase):
    def args(self, body):
        with mock.patch.object(server.JOB, "start", return_value=(True, "started")) as start, \
                mock.patch.dict(server._last_sync, started=0), mock.patch.dict(os.environ, GARMIN_CSV_DIR="out"):
            _, _, args, _ = server.start_sync(body)
        self.assertEqual(start.call_args.args[0][:3], ["pull.py", "--db", str(server.DB_PATH)])
        return args

    def test_options(self):
        for body, want in (
            ({"days": 7, "csv": False}, ["--days", "7"]),
            ({"days": 0, "csv": False}, ["--days", "1"]),
            ({"days": 10**9, "csv": False}, ["--days", "3650"]),
            ({"days": "many", "csv": False}, ["--days", "30"]),
            ({"days": [1], "csv": False}, ["--days", "30"]),
            ({"start": "2026-01-01", "end": "2026-01-02", "csv": False}, ["--start", "2026-01-01", "--end", "2026-01-02"]),
            ({"days": 1, "include_activities": False, "metrics": "steps"},
             ["--days", "1", "--no-activities", "--csv-dir", "out", "--metrics", "steps"]),
        ):
            with self.subTest(body=json.dumps(body)):
                self.assertEqual(self.args(body), want)

    def test_never_synced_fetches_the_last_thirty_days(self):
        args = self.args({"csv": False})
        start, end = date.fromisoformat(args[1]), date.fromisoformat(args[3])
        self.assertEqual((end - start).days, server.SYNC_MAX_AUTO_DAYS - 1)


if __name__ == "__main__":
    unittest.main()
