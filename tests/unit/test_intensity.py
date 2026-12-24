"""Weekly running intensity and the saved running reference."""

from __future__ import annotations

import unittest
from datetime import date

from common import DatabaseTest
from baseline.dashboard import server
from baseline.ingest import pull
from baseline.storage.preferences import UserPreferences
from baseline.training import intensity, metrics

FLOORS = (100, 120.5, 140, 160, 180)
TODAY = date(2026, 3, 25)
SEEN = "2026-03-24T12:00:00+00:00"


def run(activity_id, day, hist=None, seconds=60, included=True):
    return {"id": activity_id, "start": f"{day} 08:00:00", "hist": hist, "seconds": seconds, "included": included}


class WeeklyIntensity(unittest.TestCase):
    def test_coverage_and_shares_use_different_denominators(self):
        eligible = run(1, "2026-03-23", {"100": 30, "121": 30})
        under_half = run(2, "2026-03-24", {"180": 30})
        no_duration = run(3, "2026-03-25", seconds=None)
        grids = {
            1: {"secs": [15, 15, 15, 15, 0], "hr": [99, 120.5, 160, None, 190], "speed": [2, 4, None, 20, 50]},
            2: {"secs": [15, 15, 15, 15], "hr": [210, 120, 0, 120], "speed": [3, None, 4, -1]},
        }

        got = intensity.summarise_week([eligible, under_half, no_duration], FLOORS, grids.__getitem__)

        self.assertEqual(got["time_parts_s"], [0, 30, 30, 0, 0, 30])
        self.assertEqual(got["time_share_pct"], [0, 33.3, 33.3, 0, 0, 33.3])
        self.assertEqual((got["hr_runs"], got["time_s"]), (2, 90))
        self.assertEqual(got["distance_parts_m"], [30, 0, 60, 0, 0, 0])
        self.assertEqual(got["distance_share_pct"], [33.3, 0, 66.7, 0, 0, 0])
        self.assertEqual((got["distance_runs"], got["distance_sample_s"], got["distance_m"]), (1, 30, 90))

    def test_weeks_distinguish_missing_samples_no_runs_and_stationary_samples(self):
        ctx = metrics.Context(
            "running",
            [run(1, "2026-03-09"), run(2, "2026-03-23", {"150": 60}),
             run(3, "2026-03-24", {"150": 60}, included=False), run(4, "2026-03-26", {"150": 60})],
            TODAY, zones=(FLOORS, 200, "Synthetic Garmin profile"),
            grid=lambda aid: {"secs": [15, 15], "hr": [150, 155], "speed": [0, 0]} if aid == 2 else None,
        )

        graph = metrics.detail(metrics.find("zones", "running"), ctx, "week", None)
        unknown, empty, stationary = graph["points"]

        self.assertIsNone(graph["reference"])
        self.assertEqual(graph["current_floors"], list(FLOORS))
        self.assertEqual((unknown["n"], unknown["hr_runs"], unknown["distance_runs"]), (1, 0, 0))
        for field in ("parts", "value", "time_s", "time_parts_s", "time_share_pct", "distance_m", "distance_parts_m", "distance_share_pct"):
            self.assertIsNone(unknown[field], field)
        self.assertEqual((empty["n"], empty["time_s"], empty["time_parts_s"]), (0, 0, [0] * 6))
        self.assertIsNone(empty["distance_m"])
        self.assertIsNone(empty["time_share_pct"])
        self.assertEqual((stationary["n"], stationary["so_far"], stationary["time_s"]), (1, True, 60))
        self.assertEqual((stationary["distance_m"], stationary["distance_parts_m"]), (0, [0] * 6))
        self.assertIsNone(stationary["distance_share_pct"])
        self.assertEqual((stationary["distance_runs"], stationary["distance_sample_s"]), (1, 30))


class RunningZoneReference(DatabaseTest):
    def test_valid_floors_and_saved_reference_validation(self):
        expected = {"floors": list(FLOORS), "source": "Synthetic profile", "saved_at": SEEN}
        self.assertEqual(intensity.ZoneReference.from_saved(expected).as_dict(), expected)
        for malformed in (None, [], FLOORS[:4], (100, 100, 140, 160, 180), ("100", *FLOORS[1:]),
                          (True, *FLOORS[1:]), (0, *FLOORS[1:]), (*FLOORS[:4], float("inf"))):
            with self.subTest(malformed=malformed):
                self.assertIsNone(intensity.ZoneReference.from_saved({**expected, "floors": malformed}))
        self.assertIsNone(intensity.ZoneReference.from_saved({**expected, "saved_at": None}))

    def test_settings_only_accept_the_save_action_and_need_available_floors(self):
        key = intensity.REFERENCE_KEY
        with self.assertRaisesRegex(ValueError, "save_current"):
            server.training_setting_changes(self.conn, {key: {"floors": list(FLOORS)}})
        with self.assertRaisesRegex(ValueError, "No running zones"):
            server.training_setting_changes(self.conn, {key: "save_current", "units": "imperial"})
        self.assertEqual(UserPreferences(self.conn).settings(), {})
        self.assertIsNone(server.training_settings(self.conn)[key])

    def test_pinning_preserves_thresholds_when_garmin_updates(self):
        key = intensity.REFERENCE_KEY
        prefs = UserPreferences(self.conn)
        profile = {"sport": "running", "maxHeartRateUsed": 200}
        profile.update({f"zone{index}Floor": floor for index, floor in enumerate(FLOORS, 1)})
        pull.upsert_raw(self.conn, "heart_rate_zones", "static", [profile], SEEN)
        prefs.save_settings(server.training_setting_changes(self.conn, {key: "save_current", "units": "imperial"}))
        saved = prefs.settings()[key]
        self.assertEqual(saved["floors"], list(FLOORS))
        self.assertEqual(prefs.settings()["units"], "imperial")

        profile["zone2Floor"] = 125
        pull.upsert_raw(self.conn, "heart_rate_zones", "static", [profile], "2026-03-25T12:00:00+00:00")
        ctx = server.training_context(self.conn, "running", scored=[])
        self.assertEqual(ctx.zones[0][1], 125)
        self.assertEqual(ctx.running_zone_reference.floors, FLOORS)
        self.assertEqual(server.training_settings(self.conn)[key], saved)
        self.assertIsNone(server.training_context(self.conn, "cycling", scored=[]).running_zone_reference)
        ctx.today = TODAY
        ctx.sessions = [run(1, "2026-03-24", {"121": 60})]
        mix = metrics.detail(metrics.find("zones", "running"), ctx, "week", None)
        self.assertEqual((mix["reference"], mix["floors"][1], mix["current_floors"][1]), (saved, 120.5, 125))
        self.assertEqual(mix["points"][0]["time_parts_s"], [0, 0, 60, 0, 0, 0])

        prefs.save_settings(server.training_setting_changes(self.conn, {key: "save_current"}))
        self.assertEqual(prefs.settings()[key]["floors"][1], 125)
        self.assertEqual(prefs.settings()["units"], "imperial")
