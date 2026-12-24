"""import_apple_health.py: units, times, and counting each moment once."""
from __future__ import annotations

import random
import unittest
import zipfile

from common import TempDirTest

from baseline.ingest import import_apple_health as iah


def samples(*rows) -> iah.Samples:
    s = iah.Samples()
    for row in rows:
        s.add(*row)
    return s


class Units(unittest.TestCase):
    def test_convert(self):
        for field, value, unit, want in (
            ("distanceMeters", 2, "km", 2000), ("distanceMeters", 1, "mi", 1609.344), ("distanceMeters", 5, None, 5),
            ("weightKg", 150, "lb", 68.0388555), ("weightKg", 10, "st", 63.5029318),
            ("activeCalories", 100, "kJ", 23.9006), ("restingCalories", 100, "kcal", 100),
            ("spo2", 0.97, "%", 97), ("spo2", 97, "", 97), ("bodyFatPercent", 0.2, "", 20),
            ("totalSteps", 0.5, "count", 0.5),
        ):
            with self.subTest(field=field, unit=unit):
                self.assertAlmostEqual(iah.convert(field, value, unit), want, places=4)

    def test_normalise(self):
        for value, unit, want in (
            (3, "km", (3000, "m")), (10, "lb", (4.5359237, "kg")), (500, "mg", (500, "mg")), (5, "g", (5, "g")),
            (98.6, "degF", (37, "°C")), (37, "degC", (37, "°C")), (36, "km/hr", (10, "m/s")), (10, "mph", (4.4704, "m/s")),
            (0.25, "%", (25, "%")), (7, "count", (7, "count")), (7, None, (7, "")),
        ):
            with self.subTest(unit=unit):
                got = iah.normalise(value, unit)
                self.assertAlmostEqual(got[0], want[0], places=6)
                self.assertEqual(got[1], want[1])

    def test_parse_quantity(self):
        for text, want in (("2500 cm", 25), ("1.5 km", 1500), ("212 degF", 100), ("-5 degC", -5), ("42", 42),
                           ("", None), (None, None), ("warm", None)):
            with self.subTest(text=text):
                got = iah.parse_quantity(text)
                self.assertEqual(got is None, want is None)
                if want is not None:
                    self.assertAlmostEqual(got, want)

    def test_names(self):
        self.assertEqual(iah.short_name("HKQuantityTypeIdentifierStepCount"), "StepCount")
        self.assertEqual(iah.short_name("Custom"), "Custom")
        self.assertEqual(iah.label_of("WalkingDoubleSupportPercentage"), "Walking Double Support Percentage")
        self.assertEqual(iah.label_of("UVExposure"), "UV Exposure")
        for raw, want in (("HKWorkoutActivityTypeRunning", "running"), ("HKWorkoutActivityTypePickleball", "pickleball"),
                          ("HKWorkoutActivityType", "other"), ("", "other"), (None, "other")):
            self.assertEqual(iah.nice_type(raw), want)


class Times(unittest.TestCase):
    def test_epoch_of(self):
        want = 1772323200.0                                  # 2026-03-01 00:00 UTC
        for stamp in ("2026-03-01 00:00:00 +0000", "2026-03-01 09:00:00 +0900", "2026-02-28 20:30:00 -0330",
                      "2026-03-01 05:45:00 +0545"):
            self.assertEqual(iah.epoch_of(stamp), want, stamp)
        for bad in (None, "", "2026-03-01", "2026-03-01 00:00:00", "not a date at all, really"):
            self.assertIsNone(iah.epoch_of(bad), bad)
        self.assertEqual(iah.iso_utc("2026-03-01 09:00:00 +0900"), "2026-03-01T00:00:00+00:00")
        self.assertIsNone(iah.iso_utc("nope"))
        self.assertEqual(iah.seconds_between("2026-03-01 01:00:00 +0100", "2026-03-01 00:00:30 +0000"), 30)
        self.assertEqual(iah.seconds_between("", "2026-03-01 00:00:30 +0000"), 0)

    def test_offset_of(self):
        self.assertEqual(iah.offset_of("2026-03-01 00:00:00 +0530"), 19800)
        self.assertEqual(iah.offset_of("2026-03-01 00:00:00 -0330"), -12600)
        for bad in (None, "", "x", "2026-03-01 00:00:00", "2026-03-01 +ab12"):
            self.assertIsNone(iah.offset_of(bad), bad)

    def test_day_and_night(self):
        self.assertEqual(iah.day_of("2026-03-01 23:59:00 +0900"), "2026-03-01")
        self.assertIsNone(iah.day_of("soon"))
        for end, night in (("2026-12-31 17:59:59 +0000", "2026-12-31"), ("2026-12-31 18:00:00 +0000", "2027-01-01"),
                           ("2028-02-28 23:40:00 +0000", "2028-02-29"), ("2026-03-01", "2026-03-01"), (None, None)):
            self.assertEqual(iah.night_of(end), night, end)

    def test_hours_keep_the_total_in_any_time_zone(self):
        rng = random.Random(1)
        for _ in range(300):
            start, length = rng.uniform(1.7e9, 1.8e9), rng.choice([0, 1, 59, 3600, rng.uniform(1, 200000)])
            value, offset, out = rng.uniform(0.1, 5000), rng.choice([0, 32400, 19800, 20700, -12600, -39600]), {}
            iah.spread_hours(start, start + length, value, offset, out)
            self.assertAlmostEqual(sum(out.values()), value, places=5)
            self.assertTrue(all(0 <= hour < 24 for _, hour in out))


class CountingOnce(unittest.TestCase):
    def test_matches_a_second_by_second_count(self):
        """Random overlapping samples from three devices, checked against the obvious slow way."""
        rng = random.Random(7)
        for case in range(400):
            rows = []
            for _ in range(rng.randint(1, 12)):
                start = rng.randint(0, 60)
                rows.append((start, start + rng.randint(1, 30), rng.randint(1, 500), rng.randint(0, 2)))
            covered, want = set(), 0.0
            # Stable sort, as in the app: best device first, then earliest.
            for start, end, value, _ in sorted(rows, key=lambda r: (r[3], r[0])):
                secs = set(range(start, end))
                want += value * len(secs - covered) / len(secs)
                covered |= secs
            parts: list = []
            got = iah.dedup_total(samples(*rows), parts)
            self.assertAlmostEqual(got, want, places=6, msg=f"case {case}: {rows}")
            self.assertAlmostEqual(sum(p[2] for p in parts), want, places=6)

    def test_samples_without_times_always_count(self):
        self.assertEqual(iah.dedup_total(samples((None, None, 5, 0), (0, 10, 7, 0), (None, 10, 2, 2))), 14)
        self.assertEqual(iah.dedup_total(samples()), 0)

    def test_device_order(self):
        for attrs, rank in (
            ({"device": "<<HKDevice>, model:Watch>", "sourceName": "iPhone"}, 0),
            ({"device": "<<HKDevice>, model:iPhone>", "sourceName": "Watch"}, 1),
            ({"sourceName": "My Apple Watch"}, 0), ({"sourceName": "My iPhone"}, 1), ({"sourceName": "Strava"}, 2), ({}, 2),
        ):
            self.assertEqual(iah.rank_of(attrs), rank, attrs)


class Files(TempDirTest):
    def test_workout_ids_are_stable_and_never_clash_with_garmin(self):
        ids = {iah.activity_id(f"2026-03-01 07:00:{i:02d} +0000|Running") for i in range(60)}
        self.assertEqual(len(ids), 60)
        self.assertTrue(all(i < 0 for i in ids))
        # Changing this number would store every workout again under a new id.
        self.assertEqual(iah.activity_id("2026-03-01 07:00:00 +0000|HKWorkoutActivityTypeRunning"), -52365622704)

    def test_zip_without_an_export_is_explained(self):
        path = self.tmp / "holiday.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("photo.jpg", "x")
            z.writestr("apple_health_export/export_cda.xml", "x")
        with self.assertRaises(SystemExit) as e:
            iah.open_export(path)
        self.assertIn("No export.xml", str(e.exception.code))

    def test_missing_file_is_explained(self):
        with self.assertRaises(SystemExit) as e:
            iah.main([str(self.tmp / "gone.zip"), "--db", str(self.db)])
        self.assertIn("Not found", str(e.exception.code))
        self.assertFalse(self.db.exists())


if __name__ == "__main__":
    unittest.main()
