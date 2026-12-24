"""Synthetic Recovery inputs, coverage and preferences."""
from __future__ import annotations

import sqlite3
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

from common import DatabaseTest

from baseline.dashboard import recovery, server
from baseline.ingest import pull
from baseline.storage.preferences import UserPreferences


TODAY = date(2026, 12, 24)
NOW = datetime(2026, 12, 24, 4, 0, tzinfo=timezone.utc)
SEEN = NOW.isoformat()


class RecoverySettingsTest(unittest.TestCase):
    def test_defaults_and_partial_values(self):
        snapshot = server.recovery_snapshot(None, TODAY, NOW)
        self.assertEqual(snapshot["today"], TODAY.isoformat())
        self.assertEqual(snapshot["as_of"], SEEN)
        self.assertEqual(snapshot["units"], "metric")
        self.assertEqual(snapshot["settings"], {"weekly_intensity_goal": None, "age": None, "height_cm": None})
        self.assertEqual(snapshot["readings"], dict.fromkeys(recovery.READINGS))
        self.assertEqual(snapshot["timer"]["state"], "missing")
        self.assertEqual(snapshot["hydration"], {"value_ml": None, "goal_ml": None, "date": TODAY.isoformat(), "source": None})
        self.assertIsNone(snapshot["intensity"]["weighted_minutes"])
        self.assertEqual(recovery.settings_changes({"weekly_intensity_goal": 175}, NOW), {"recovery.weekly_intensity_goal": 175})
        self.assertEqual(recovery.settings_changes({"age": 45, "height_cm": 173.5}, NOW),
                         {"recovery.age": 45, "recovery.height_cm": 173.5})

    def test_bad_input_rejected(self):
        for body in ({}, {"new": 1}, {"age": 17}, {"age": 52.5}, {"age": 121}, {"height_cm": 0},
                     {"age": True}, {"height_cm": "180"}, {"weekly_intensity_goal": 0}, {"weekly_intensity_goal": True},
                     {"weekly_intensity_goal": 20161}, {"timer_hours": -1}, {"timer_hours": 97},
                     {"timer_hours": 10**1000}, {"age": 35, "height_cm": float("inf")},
                     {"timer_hours": float("nan")}, {"timer_hours": True}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                recovery.settings_changes(body, NOW)

    def test_countdown_and_expiry(self):
        stored = recovery.settings_changes({"timer_hours": 1.5}, NOW)
        before = recovery.timer_snapshot(stored, NOW - timedelta(seconds=5))
        self.assertEqual(before["seconds_left"], 5400)
        running = recovery.timer_snapshot(stored, NOW + timedelta(minutes=20, microseconds=20))
        self.assertEqual(running, {"state": "counting", "seconds_left": 4200, "duration_s": 5400,
                                   "entered_at": SEEN, "ends_at": "2026-12-24T05:30:00+00:00"})
        for later in (NOW + timedelta(minutes=90), NOW + timedelta(days=1)):
            expired = recovery.timer_snapshot(stored, later)
            self.assertEqual((expired["state"], expired["seconds_left"]), ("ended", 0))
        ends_now = recovery.timer_snapshot(recovery.settings_changes({"timer_hours": 0}, NOW), NOW)
        self.assertEqual((ends_now["state"], ends_now["seconds_left"], ends_now["ends_at"]), ("ended", 0, SEEN))

    def test_malformed_stored_timer_remains_missing(self):
        for timer in ({}, {"duration_s": -1, "entered_at": SEEN}, {"duration_s": 3600, "entered_at": "wrong"},
                      {"duration_s": 3600, "entered_at": "2026-12-24T04:00:00"}):
            with self.subTest(timer=timer):
                self.assertEqual(recovery.timer_snapshot({recovery.TIMER: timer}, NOW)["state"], "missing")


class RecoveryDataTest(DatabaseTest):
    def store(self, metric, day, payload):
        day = day.isoformat() if isinstance(day, date) else day
        pull.store(self.conn, metric, day, payload, SEEN)

    def test_writes_preserve_unrelated_settings_and_clear_singly(self):
        prefs = UserPreferences(self.conn)
        prefs.save_settings({"units": "imperial", "max_hr.running": 180})
        prefs.save_settings(recovery.settings_changes({"timer_hours": 2, "age": 61}, NOW))
        prefs.save_settings(recovery.settings_changes({"weekly_intensity_goal": 130, "age": None}, NOW))
        current = server.recovery_snapshot(self.conn, TODAY, NOW)
        self.assertEqual(current["units"], "imperial")
        self.assertEqual(current["settings"], {"weekly_intensity_goal": 130, "age": None, "height_cm": None})
        self.assertEqual(current["timer"]["seconds_left"], 7200)
        prefs.save_settings(recovery.settings_changes({"timer_hours": None}, NOW))
        self.assertEqual(prefs.settings(), {"units": "imperial", "max_hr.running": 180, "recovery.weekly_intensity_goal": 130})

    def test_intensity_prefers_complete_pair_counts_zero_and_excludes_future(self):
        self.store("daily_summaries", "2026-12-21", {"intensityMinutes": {"moderate": 34, "vigorous": 12}})
        self.store("user_summary", "2026-12-21", {"moderateIntensityMinutes": 80, "vigorousIntensityMinutes": 80})
        self.store("daily_summaries", "2026-12-22", {"intensityMinutes": {"moderate": 67}})
        self.store("user_summary", "2026-12-22", {"moderateIntensityMinutes": 0, "vigorousIntensityMinutes": 0})
        self.store("daily_summaries", "2026-12-23", {"intensityMinutes": {"moderate": 5}})
        self.store("user_summary", "2026-12-23", {"vigorousIntensityMinutes": 60})
        self.store("user_summary", TODAY, {"moderateIntensityMinutes": 10, "vigorousIntensityMinutes": 2})
        self.store("user_summary", "2026-12-25", {"moderateIntensityMinutes": 200, "vigorousIntensityMinutes": 200})
        self.store("user_summary", "2026-12-20", {"moderateIntensityMinutes": 4, "vigorousIntensityMinutes": 2})
        # Neither per-workout data nor Apple exercise minutes is a complete Garmin daily pair.
        self.store("apple_health", TODAY, {"exerciseMinutes": 52, "moderateIntensityMinutes": 100, "vigorousIntensityMinutes": 100})
        self.store("activities", TODAY, {"moderateIntensityMinutes": 100, "vigorousIntensityMinutes": 100})

        result = recovery.weekly_intensity(self.conn, TODAY, 180)
        expected = {"start": "2026-12-21", "end": "2026-12-27", "days": 3, "elapsed_days": 4,
                    "moderate_minutes": 44, "vigorous_minutes": 14, "weighted_minutes": 72}
        self.assertEqual(result, {"goal_minutes": 180, **expected})
        self.assertEqual(recovery.intensity_history(self.conn, TODAY),
                         [{"start": "2026-12-14", "end": "2026-12-20", "days": 1, "elapsed_days": 7,
                           "moderate_minutes": 4, "vigorous_minutes": 2, "weighted_minutes": 8}, expected])

    def test_zero_week_differs_from_missing_week(self):
        self.store("daily_summaries", TODAY, {"intensityMinutes": {"moderate": 0, "vigorous": 0}})
        self.assertEqual(recovery.weekly_intensity(self.conn, TODAY, 120)["weighted_minutes"], 0)
        following = recovery.weekly_intensity(self.conn, TODAY + timedelta(days=7), 120)
        self.assertIsNone(following["weighted_minutes"])
        self.assertEqual(following["days"], 0)

    def apple_water(self, name, value, unit):
        self.conn.execute("CREATE TABLE IF NOT EXISTS field_info (field TEXT PRIMARY KEY, unit TEXT)")
        self.conn.execute("INSERT INTO field_info VALUES (?,?)", (name, unit))
        self.store("apple_health", TODAY, {name: value})

    def test_garmin_hydration_wins_even_with_explicit_zero(self):
        self.apple_water("hk.DietaryWater", 1.2, "L")
        self.store("hydration", TODAY - timedelta(days=1), {"valueInML": 2000, "goalInML": 2750})
        self.store("hydration", TODAY, {"valueInML": 0, "goalInML": 2200})
        self.assertEqual(recovery.hydration(self.conn, TODAY),
                         {"source": "garmin", "date": TODAY.isoformat(), "value_ml": 0, "goal_ml": 2200})
        later = recovery.hydration(self.conn, TODAY + timedelta(days=1))
        self.assertIsNone(later["value_ml"])
        self.assertIsNone(later["goal_ml"])

    def test_apple_water_fallback_does_not_borrow_a_garmin_goal(self):
        self.apple_water("hk.DietaryWater", 1.2, "L")
        self.store("hydration", TODAY, {"goalInML": 2200})
        self.assertEqual(recovery.hydration(self.conn, TODAY),
                         {"source": "apple", "date": TODAY.isoformat(), "value_ml": 1200, "goal_ml": None})
        self.apple_water("hk.DietaryWater.mL", 700, "mL")
        self.assertIsNone(recovery.hydration(self.conn, TODAY)["value_ml"])

    def test_apple_water_ignores_unrecognised_unit(self):
        self.apple_water("hk.DietaryWater", 2, "mg")
        self.assertIsNone(recovery.hydration(self.conn, TODAY)["value_ml"])

    def test_readings_compare_hrv_against_same_source_without_current_or_future(self):
        for index in range(1, 8):
            day = TODAY - timedelta(days=index)
            self.store("apple_health", day, {"lastNightAvg": 32 if index % 2 else 34, "restingHeartRate": 52})
        self.store("hrv_summaries", TODAY - timedelta(days=10), {"lastNightAvg": 110})
        self.store("apple_health", TODAY, {"lastNightAvg": 22, "restingHeartRate": 55})
        self.store("hrv_summaries", TODAY + timedelta(days=1), {"lastNightAvg": 120})
        self.store("sleep_summaries", TODAY, {"sleepTimeSeconds": 25200})
        self.store("weight", TODAY - timedelta(days=3), {"latestWeight": {"weight": 72.2}})
        self.store("daily_summaries", TODAY, {"bodyBattery": {"latestValue": 0}, "stress": {"avgLevel": -1}})
        self.store("stress", TODAY, {"values": {"overallStressLevel": 0}})

        readings = server.recovery_snapshot(self.conn, TODAY, NOW)["readings"]
        self.assertEqual((readings["hrv"]["value"], readings["hrv"]["source"], readings["hrv"]["usual"]["days"]),
                         (22, "apple", 7))
        self.assertLess(readings["hrv"]["usual"]["high"], 35)
        self.assertEqual(readings["resting_hr"]["usual"], {"low": 52, "high": 52, "days": 7, "window": 30})
        self.assertEqual((readings["sleep_seconds"]["value"], readings["sleep_seconds"]["unit"]), (25200, "s"))
        self.assertEqual((readings["weight"]["value"], readings["weight"]["date"]), (72.2, "2026-12-21"))
        for name in ("body_battery", "stress"):
            self.assertEqual((readings[name]["value"], readings[name]["so_far"], readings[name]["source"]), (0, True, "garmin"))

    def test_uninitialised_database_can_be_read(self):
        with closing(sqlite3.connect(":memory:")) as db:
            self.assertEqual(server.recovery_snapshot(db, TODAY, NOW), server.recovery_snapshot(None, TODAY, NOW))
