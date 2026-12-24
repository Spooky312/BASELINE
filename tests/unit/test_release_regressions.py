"""Storage boundary checks for the CSV, watch zones and Running Trends."""

from __future__ import annotations

import csv
import io
import sqlite3
import unittest
from datetime import date
from unittest.mock import Mock, patch

from common import DatabaseTest
from baseline.dashboard import server
from baseline.ingest import pull
from baseline.storage.preferences import UserPreferences
from baseline.training import analysis

DAY = "2026-03-18"
SEEN = f"{DAY}T12:00:00+00:00"


class HealthCsvSnapshot(DatabaseTest):
    def test_download_uses_one_read_only_snapshot_during_an_update(self):
        self.assertEqual(self.conn.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        pull.upsert_metric(self.conn, "user_summary", DAY, "totalSteps", 100, None, SEEN)
        self.conn.commit()

        def update_after_snapshot(conn, stream, today):
            self.assertTrue(conn.in_transaction)
            self.assertEqual(conn.execute("SELECT value_num FROM daily_metrics").fetchone(), (100,))
            with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
                conn.execute("UPDATE daily_metrics SET value_num = 150")

            self.conn.execute("UPDATE daily_metrics SET value_num = 200")
            self.conn.commit()
            export(conn, stream, today)

        handler = Mock(command="GET", wfile=io.BytesIO())
        export = server.export_health_csv
        with (patch.object(server, "DB_PATH", self.db),
              patch.object(server, "local_today", return_value=date.fromisoformat(DAY)),
              patch.object(server, "export_health_csv", side_effect=update_after_snapshot)):
            server.Handler._download_health_csv(handler)

        handler.send_response.assert_called_once_with(200)
        rows = list(csv.DictReader(io.StringIO(handler.wfile.getvalue().decode("utf-8"))))
        raw, = [row for row in rows if row["record_type"] == "daily_metrics"]
        reconciled, = [row for row in rows if row["record_type"] == "daily_trend" and row["field"] == "steps"]
        self.assertEqual((float(raw["value"]), float(reconciled["value"])), (100, 100))
        self.assertEqual(self.one("SELECT value_num FROM daily_metrics"), 200)


class IntensityCsvCoverage(DatabaseTest):
    def test_distance_keeps_measured_zero_distinct_from_missing_samples(self):
        prefs = UserPreferences(self.conn)
        prefs.save_settings({"max_hr.running": 200})
        for workout_id, day, speed in ((1, "2026-03-09", [0, 0]), (2, DAY, [None, None])):
            pull.upsert_activity(self.conn, workout_id, {
                "start_time_local": f"{day} 08:00:00", "type": "treadmill_running", "source": "garmin",
                "duration_s": 30, "distance_m": 0,
            }, SEEN)
            analysis.store(self.conn, workout_id, "garmin", None, {
                "info": {"sub_sport": "treadmill"}, "hr_hist": {"130": 30},
                "grid": {"secs": [15, 15], "hr": [130, 130], "speed": speed},
            }, SEEN)

        output = io.StringIO(newline="")
        with patch.object(server, "local_today", return_value=date.fromisoformat(DAY)):
            server.export_health_csv(self.conn, output, date.fromisoformat(DAY))
        output.seek(0)
        rows = {(row["date"], row["field"]): row for row in csv.DictReader(output)
                if row["record_type"] == "cross_engineered" and row["dataset"] == "running_intensity_mix"
                and row["field"] in ("distance_m", "distance_runs", "distance_sample_s")}
        numbers = {
            key: (float(row["value"]), row["unit"]) for key, row in rows.items() if row["value"] != ""
        }

        self.assertEqual(rows["2026-03-16", "distance_m"]["value"], "")
        self.assertEqual(numbers, {
            ("2026-03-09", "distance_m"): (0, "m"),
            ("2026-03-09", "distance_runs"): (1, "count"),
            ("2026-03-09", "distance_sample_s"): (30, "s"),
            ("2026-03-16", "distance_runs"): (0, "count"),
            ("2026-03-16", "distance_sample_s"): (0, "s"),
        })


class WeekStructureFromStorage(DatabaseTest):
    def test_the_week_uses_real_overlap_duplicate_and_exclusion_rules(self):
        for workout_id, start, kind, source, metres in (
            (1, "08:00:00", "running", "garmin", 3000),
            (-1, "08:00:00", "running", "apple_health", 3200),
            (2, "08:10:00", "treadmill_running", "garmin", 2500),
            (3, "12:00:00", "running", "garmin", 10_000),
        ):
            pull.upsert_activity(self.conn, workout_id, {
                "start_time_local": f"{DAY} {start}", "type": kind, "source": source,
                "duration_s": 1200, "distance_m": metres,
            }, SEEN)
        self.conn.execute("UPDATE activities SET duplicate_of = 1 WHERE activity_id = -1")
        UserPreferences(self.conn).save_note(3, {"counting": "exclude"})

        with patch.object(server, "local_today", return_value=date.fromisoformat(DAY)):
            result = server.derived(self.conn, "week_structure", "running", "week", days=14)

        point, = result["points"]
        self.assertEqual((point["n"], point["value"], point["seconds"]), (2, 1, 1800))
        self.assertEqual((point["outdoor_distance_m"], point["indoor_distance_m"]), (3000, 2500))
        self.assertEqual((point["longest_run_id"], point["longest_share_pct"]), (1, 100))
        self.assertEqual(point["days"], [False, False, True, None, None, None, None])


class WatchZoneSamples(unittest.TestCase):
    def test_above_zone_samples_only_use_available_distance(self):
        # GPS supplies the first interval and recorded speed the second.
        # The last interval still has heart-rate time but no distance source.
        points = [
            {"t": 0, "lat": 1.0, "lon": 1.0},
            {"t": 5, "lat": 1.0001, "lon": 1.0, "hr": 199},
            {"t": 10, "hr": 201, "speed": 3},
            {"t": 15, "hr": 204},
        ]
        samples = analysis.watch_zone_metrics(points, [0, 5, 10, 15], [100, 120, 140, 160, 180, 200])

        self.assertEqual(set(samples), {"5", "6"})
        self.assertEqual((samples["5"]["sample_s"], samples["5"]["distance_sample_s"]), (5, 5))
        self.assertAlmostEqual(samples["5"]["distance_m"], 11.1, places=1)
        above = samples["6"]
        self.assertEqual((above["sample_s"], above["distance_sample_s"], above["distance_m"]), (10, 5, 15))
        self.assertEqual((above["max_hr"], above["speed_mps"], above["pace_s_per_km"]), (204, 3, 333.3))
