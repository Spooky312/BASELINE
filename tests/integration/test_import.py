"""A small, hand-written Apple Health export through the real importer, checked
number by number. Times are +0530, because a half-hour offset finds mistakes
that whole hours hide."""
from __future__ import annotations

import contextlib
import json
import sqlite3
import unittest
import zipfile

from common import CommandTest

TZ = "+0530"
WATCH = 'sourceName="Watch" device="&lt;&lt;HKDevice&gt;, model:Watch&gt;"'
PHONE = 'sourceName="Phone" device="&lt;&lt;HKDevice&gt;, model:iPhone&gt;"'
Q, C = "HKQuantityTypeIdentifier", "HKCategoryTypeIdentifier"


def at(stamp: str) -> str:
    return f"{stamp}:00 {TZ}"


def rec(kind, start, end, value, unit="count", device=WATCH):
    return (f'<Record type="{kind}" {device} unit="{unit}" startDate="{at(start)}" '
            f'endDate="{at(end)}" value="{value}"/>')


def workout(start, end, route=None, source="Watch", extra=""):
    ref = f'<WorkoutRoute><FileReference path="/workout-routes/{route}"/></WorkoutRoute>' if route else ""
    return (f'<Workout workoutActivityType="HKWorkoutActivityTypeRunning" sourceName="{source}" duration="10" '
            f'durationUnit="min" startDate="{at(start)}" endDate="{at(end)}">{extra}{ref}</Workout>')


def gpx(hour_utc: str) -> str:
    """Ten minutes due north at 3 m/s, starting at half past the hour."""
    return "<gpx>" + "".join(f'<trkpt lat="{51.5 + i * 30 / 111195:.6f}" lon="-0.16"><ele>20</ele>'
                             f"<time>2026-03-05T{hour_utc}:{30 + i // 6}:{i % 6 * 10:02d}Z</time></trkpt>"
                             for i in range(60)) + "</gpx>"


RECORDS = [
    # 10:00 was counted by both devices. Only the phone saw 12:00.
    rec(Q + "StepCount", "2026-03-01 10:00", "2026-03-01 11:00", 1000),
    rec(Q + "StepCount", "2026-03-01 10:00", "2026-03-01 11:00", 900, device=PHONE),
    rec(Q + "StepCount", "2026-03-01 12:00", "2026-03-01 12:30", 300, device=PHONE),
    # Two minutes before midnight to two after: kept on the day it started.
    rec(Q + "StepCount", "2026-03-02 23:58", "2026-03-03 00:02", 40),
    rec(Q + "DistanceWalkingRunning", "2026-03-01 10:00", "2026-03-01 11:00", 1, "mi"),
    rec(Q + "ActiveEnergyBurned", "2026-03-01 10:00", "2026-03-01 11:00", 1000, "kJ"),
    rec(Q + "BasalEnergyBurned", "2026-03-01 10:00", "2026-03-01 11:00", 1500, "kcal"),
    rec(Q + "BodyMass", "2026-03-01 08:00", "2026-03-01 08:00", 150, "lb"),
    rec(Q + "OxygenSaturation", "2026-03-01 08:00", "2026-03-01 08:00", 0.97, "%"),
    # Ten quiet minutes twice, then one minute at 180.
    rec(Q + "HeartRate", "2026-03-01 08:00", "2026-03-01 08:00", 60, "count/min"),
    rec(Q + "HeartRate", "2026-03-01 08:10", "2026-03-01 08:10", 60, "count/min"),
    rec(Q + "HeartRate", "2026-03-01 08:20", "2026-03-01 08:20", 180, "count/min"),
    rec(Q + "WalkingSpeed", "2026-03-01 08:00", "2026-03-01 08:00", 3.6, "km/hr"),
    rec(Q + "WalkingSpeed", "2026-03-01 09:00", "2026-03-01 09:00", 7.2, "km/hr"),
    rec(Q + "DietaryProtein", "2026-03-01 09:00", "2026-03-01 09:00", 30, "g"),
    rec(Q + "DietaryProtein", "2026-03-01 19:00", "2026-03-01 19:01", 40, "g"),
    rec(Q + "HeadphoneAudioExposure", "2026-03-01 09:00", "2026-03-01 13:00", 90, "dBASPL"),
    # One night across midnight. The phone's time in bed isn't sleep.
    rec(C + "SleepAnalysis", "2026-03-01 22:30", "2026-03-01 23:30", "HKCategoryValueSleepAnalysisAsleepCore"),
    rec(C + "SleepAnalysis", "2026-03-01 23:30", "2026-03-02 00:00", "HKCategoryValueSleepAnalysisAwake"),
    rec(C + "SleepAnalysis", "2026-03-02 00:00", "2026-03-02 06:00", "HKCategoryValueSleepAnalysisAsleepDeep"),
    rec(C + "SleepAnalysis", "2026-03-01 22:00", "2026-03-02 07:00", "HKCategoryValueSleepAnalysisInBed", device=PHONE),
    rec(C + "AppleStandHour", "2026-03-01 09:00", "2026-03-01 10:00", "HKCategoryValueAppleStandHourStood"),
    rec(C + "AppleStandHour", "2026-03-01 10:00", "2026-03-01 11:00", "HKCategoryValueAppleStandHourIdle"),
    rec(C + "MindfulSession", "2026-03-01 09:00", "2026-03-01 09:10", "HKCategoryValueNotApplicable"),
    rec(Q + "HeartRate", "2026-03-05 07:00", "2026-03-05 07:00", 150, "count/min"),
    # Damaged records, all skipped.
    rec(Q + "StepCount", "2026-03-01 14:00", "2026-03-01 15:00", "lots"),
    rec(Q + "HeartRate", "2026-03-01 14:00", "2026-03-01 14:00", ""),
    rec(Q + "Mystery", "2026-03-01 14:00", "2026-03-01 14:00", "n/a"),
    f'<Record type="{Q}StepCount" value="5"/>', "<Record/>",
    '<ActivitySummary dateComponents="2026-03-01" activeEnergyBurned="400" activeEnergyBurnedGoal="500" '
    'activeEnergyBurnedUnit="kcal" appleExerciseTime="x" appleExerciseTimeGoal="30" appleStandHours="9" appleStandHoursGoal="0"/>',
    '<Me HKCharacteristicTypeIdentifierBiologicalSex="HKBiologicalSexNotSet"/>',
]
WORKOUTS = [
    # The same run twice. The watch's recording wins and takes the copy's map.
    workout("2026-03-05 07:00", "2026-03-05 07:10", "good.gpx", source="Strava"),
    workout("2026-03-05 07:00", "2026-03-05 07:10", extra=(
        '<WorkoutStatistics type="HKQuantityTypeIdentifierDistanceWalkingRunning" sum="1.8" unit="km"/>'
        '<WorkoutStatistics type="HKQuantityTypeIdentifierHeartRate" average="150" maximum="170" unit="count/min"/>'
        '<MetadataEntry key="HKElevationAscended" value="1234 cm"/><MetadataEntry key="HKWeatherTemperature" value="50 degF"/>')),
    workout("2026-03-05 12:00", "2026-03-05 12:10", "wrong-time.gpx"),
    workout("2026-03-05 15:00", "2026-03-05 15:10", "not-in-the-zip.gpx"),
    workout("2026-03-05 18:00", "2026-03-05 18:10", "damaged.gpx"),
]


class ImportTest(CommandTest):
    def export(self, *items, taken="2026-03-06 09:00", name="export.zip", routes=True):
        xml = ('<?xml version="1.0"?><HealthData>' + (f'<ExportDate value="{at(taken)}"/>' if taken else "")
               + "".join(items) + "</HealthData>")
        path = self.tmp / name
        if name.endswith(".xml"):
            path.write_text(xml)
            return path
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("apple_health_export/export_cda.xml", "<not>even valid")
            z.writestr("apple_health_export/export.xml", xml)
            if routes:
                for file, text in (("good.gpx", gpx("01")), ("wrong-time.gpx", gpx("20")), ("damaged.gpx", "<gpx><oops")):
                    z.writestr("apple_health_export/workout-routes/" + file, text)
        return path

    def load(self, path, *args, ok=True) -> str:
        return self.run_app("import_apple_health.py", str(path), "--db", str(self.db), *args, ok=ok)

    def value(self, field, day="2026-03-01"):
        rows = self.rows("SELECT value_num FROM daily_metrics WHERE field = ? AND date_key = ?", field, day)
        return rows[0][0] if rows else None

    def snapshot(self) -> dict:
        """Everything stored, except when it was stored."""
        tables = {"daily_metrics": "*", "hourly_metrics": "*", "sleep_intervals": "*", "field_info": "*",
                  "activities": "activity_id, type, start_time_local, distance_m, duplicate_of, observed_at",
                  "routes": "activity_id, file, n_points, distance_m, observed_at"}
        return {t: sorted(self.rows(f"SELECT {cols} FROM {t}"), key=repr) for t, cols in tables.items()}


class Values(ImportTest):
    def setUp(self):
        super().setUp()
        self.out = self.load(self.export(*RECORDS, *WORKOUTS))

    def test_daily_values(self):
        for field, want in (
            ("totalSteps", 1300), ("distanceMeters", 1609.344), ("activeCalories", 239.006), ("totalKilocalories", 1739.006),
            ("weightKg", 68.039), ("spo2", 97), ("heartRateAvg", 65.714), ("heartRateAvg.min", 60), ("heartRateAvg.max", 180),
            ("hk.WalkingSpeed", 1.5), ("hk.WalkingSpeed.min", 1), ("hk.WalkingSpeed.max", 2), ("hk.DietaryProtein", 70),
            ("hk.HeadphoneAudioExposure.hours", 4), ("hk.HeadphoneAudioExposure.dose", 100),
            ("hk.AppleStandHour.count", 1), ("hk.MindfulSession.minutes", 10),
            ("ring.move", 400), ("ring.moveGoal", 500), ("ring.exercise", 0), ("ring.exerciseGoal", 30), ("ring.stand", 9),
        ):
            with self.subTest(field=field):
                got = self.value(field)
                self.assertIsNotNone(got)
                self.assertAlmostEqual(got, want, places=2)
        self.assertIsNone(self.value("ring.standGoal"), "a goal of 0 means it isn't set")
        self.assertIn("900 counted twice", self.out)

    def test_hours_are_local_and_add_up(self):
        def hours(day):
            return self.rows("SELECT hour, value FROM hourly_metrics WHERE field = 'totalSteps' AND date_key = ? ORDER BY 1", day)

        self.assertEqual(hours("2026-03-01"), [(10, 1000), (12, 300)])
        self.assertEqual(hours("2026-03-02") + hours("2026-03-03"), [(23, 20), (0, 20)])
        self.assertEqual(self.value("totalSteps", "2026-03-02"), 40)
        self.assertEqual(self.rows("SELECT hour, value FROM hourly_metrics WHERE field = 'heartRate.max' AND date_key = '2026-03-01'"),
                         [(8, 180)])

    def test_sleep_belongs_to_the_morning_after(self):
        self.assertEqual(self.value("sleepTimeSeconds", "2026-03-02"), 7 * 3600)
        self.assertIsNone(self.value("sleepTimeSeconds", "2026-03-01"))
        self.assertEqual(self.rows("SELECT night, stage, (end_epoch - start_epoch) / 60, tz_offset FROM sleep_intervals"
                                   " ORDER BY start_epoch"),
                         [("2026-03-02", "AsleepCore", 60, 19800), ("2026-03-02", "Awake", 30, 19800),
                          ("2026-03-02", "AsleepDeep", 360, 19800)], "only the watch's intervals are drawn")

    def test_workouts_and_maps(self):
        found = self.rows("SELECT start_time_local, source_name, distance_m, duration_s, avg_hr, max_hr, elevation_gain_m"
                          " FROM activities ORDER BY 1")
        self.assertEqual(found[0], ("2026-03-05 07:00:00", "Watch", 1800, 600, 150, 170, 12.34))
        self.assertEqual(len(found), 4, "the copy isn't a second workout")
        payload, = self.rows("SELECT payload FROM activities WHERE start_time_local LIKE '%07:00:00'")[0]
        self.assertEqual(json.loads(payload)["temp_c"], 10)

        maps = self.rows("SELECT a.start_time_local, r.file, r.n_points, r.has_hr FROM routes r"
                         " JOIN activities a USING (activity_id) ORDER BY 1")
        self.assertEqual(maps, [("2026-03-05 07:00:00", "good.gpx", 60, 1), ("2026-03-05 18:00:00", "damaged.gpx", 0, None)])
        for part in ("1 referenced but not in the zip", "1 without usable GPS", "1 rejected"):
            self.assertIn(part, self.out)

    def test_every_value_has_a_label(self):
        missing = self.rows("SELECT DISTINCT field FROM daily_metrics WHERE field NOT IN (SELECT field FROM field_info)")
        self.assertEqual(missing, [])


class OlderExports(ImportTest):
    def test_totals_kept_as_attributes(self):
        def old(start, attrs):
            return (f'<Workout workoutActivityType="HKWorkoutActivityTypeCycling" {WATCH} startDate="{at(start)}" '
                    f'endDate="{at(start[:-2] + "30")}" {attrs}/>')

        self.load(self.export(
            old("2018-05-01 07:00", 'duration="1.5" durationUnit="hr" totalDistance="10" totalDistanceUnit="mi" '
                                    'totalEnergyBurned="1000" totalEnergyBurnedUnit="kJ"'),
            old("2018-05-02 07:00", ""),                      # no duration: start to end
            old("2018-05-03 07:00", 'duration="?" totalDistance="far" totalEnergyBurned="lots"')))
        rows = self.rows("SELECT duration_s, distance_m, calories FROM activities ORDER BY start_time_local")
        self.assertEqual(rows[0][0], 5400)
        self.assertAlmostEqual(rows[0][1], 16093.44, places=2)
        self.assertAlmostEqual(rows[0][2], 239.006, places=3)
        self.assertEqual(rows[1:], [(1800, None, None)] * 2)

    def test_first_recording_wins_unless_a_better_device_made_one(self):
        for first, second in (("Watch", "Strava"), ("Strava", "Watch")):
            with self.subTest(first=first):
                self.db.unlink(missing_ok=True)
                self.load(self.export(workout("2026-03-05 07:00", "2026-03-05 07:10", source=first),
                                      workout("2026-03-05 07:00", "2026-03-05 07:10", "good.gpx", source=second)))
                self.assertEqual(self.rows("SELECT source_name, n_points FROM activities JOIN routes USING (activity_id)"),
                                 [("Watch", 60)])


class WorkoutsWithoutGps(ImportTest):
    """Only workouts with a map kept their heart rate and power."""

    def test_an_indoor_ride(self):
        ride = (f'<Workout workoutActivityType="HKWorkoutActivityTypeCycling" {WATCH} duration="20" durationUnit="min" '
                f'startDate="{at("2026-03-05 07:00")}" endDate="{at("2026-03-05 07:20")}"/>')

        def every_5s(kind, unit, value):
            return [(f'<Record type="{Q}{kind}" {WATCH} unit="{unit}" startDate="2026-03-05 07:{s // 60:02d}:{s % 60:02d} {TZ}" '
                     f'endDate="2026-03-05 07:{s // 60:02d}:{s % 60:02d} {TZ}" value="{value(s)}"/>') for s in range(0, 1200, 5)]

        path = self.export(ride, *every_5s("HeartRate", "count/min", lambda s: 140), *every_5s("CyclingCadence", "count/min", lambda s: 88),
                           *every_5s("CyclingPower", "W", lambda s: 200 if s % 10 else 0), *every_5s("StepCount", "count", lambda s: 1))
        for _ in range(2):                                   # importing it again changes nothing
            self.load(path)
            (info, hist, power, grid, routes), = self.rows(
                "SELECT info, hr_hist, power, grid, (SELECT COUNT(*) FROM routes) FROM activity_analysis")
            self.assertEqual((json.loads(info)["gps"], routes), (False, 0))
            self.assertEqual(json.loads(hist), {"140": 1195.0})
            self.assertAlmostEqual(json.loads(power)["avg"], 100, delta=1)
            self.assertEqual(set(json.loads(grid)["cadence"]), {88}, "pedalling, not steps")

    def test_a_workout_with_no_readings_is_only_looked_at_once(self):
        self.load(self.export(workout("2026-03-05 07:00", "2026-03-05 07:10")))
        self.assertEqual(self.rows("SELECT info, hr_hist, calc_version > 0 FROM activity_analysis"), [(None, None, 1)])


class Reimporting(ImportTest):
    def test_the_same_export_changes_nothing(self):
        path = self.export(*RECORDS, *WORKOUTS)
        self.load(path)
        before = self.snapshot()
        self.load(path)
        self.assertEqual(self.snapshot(), before)

    def test_an_older_export_fills_gaps_but_never_overwrites(self):
        def steps(day, n):
            return rec(Q + "StepCount", f"{day} 10:00", f"{day} 11:00", n)

        self.load(self.export(steps("2026-03-01", 500)))
        out = self.load(self.export(steps("2026-03-01", 100), steps("2026-02-20", 70), taken="2026-03-01 12:00", name="old.zip"))
        self.assertIn("older than data already stored", out)
        self.assertEqual((self.value("totalSteps"), self.value("totalSteps", "2026-02-20")), (500, 70))
        self.load(self.export(steps("2026-03-01", 800), taken="2026-03-09 12:00", name="new.zip"))
        self.assertEqual(self.value("totalSteps"), 800)

    def test_garmin_rows_are_untouched(self):
        self.load(self.export(*RECORDS))
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            c.execute("INSERT INTO daily_metrics (metric, date_key, field, value_num) VALUES ('steps', '2026-03-01', 'totalSteps', 1)")
            c.commit()
        self.load(self.export(*RECORDS, taken="2026-04-01 09:00"))
        self.assertEqual(self.rows("SELECT value_num FROM daily_metrics WHERE metric = 'steps'"), [(1,)])


class Options(ImportTest):
    def test_since(self):
        self.load(self.export(*RECORDS, *WORKOUTS), "--since", "2026-03-02")
        for table, col in (("daily_metrics", "date_key"), ("hourly_metrics", "date_key"), ("sleep_intervals", "night"),
                           ("activities", "substr(start_time_local, 1, 10)")):
            (first,), = self.rows(f"SELECT MIN({col}) FROM {table}")
            self.assertGreaterEqual(first, "2026-03-02", table)

    def test_no_workouts(self):
        self.load(self.export(*RECORDS, *WORKOUTS), "--no-workouts")
        self.assertEqual(self.rows("SELECT COUNT(*) FROM activities"), [(0,)])
        self.assertEqual(self.value("totalSteps"), 1300)

    def test_bare_xml_without_an_export_date(self):
        out = self.load(self.export(*RECORDS, *WORKOUTS, taken=None, name="export.xml"))
        self.assertIn("using its modified time", out)
        self.assertEqual(self.value("totalSteps"), 1300)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM activities"), [(4,)])

    def test_an_empty_export(self):
        self.load(self.export())
        self.assertEqual(self.rows("SELECT COUNT(*) FROM daily_metrics"), [(0,)])

    def test_a_cut_off_export_saves_nothing(self):
        path = self.export(*RECORDS, name="export.xml")
        path.write_text(path.read_text()[:-200])
        self.load(path, ok=False)
        self.assertFalse(self.db.exists())


if __name__ == "__main__":
    unittest.main()
