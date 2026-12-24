"""Bugs that were fixed and mustn't come back. Each test failed before its fix.
The page's are in tests/test_regressions.py; the ones that need a running
server or sync are in tests/integration/test_fixed_bugs.py."""
from __future__ import annotations

import json
import math
import statistics
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

from common import ROOT, DatabaseTest, TempDirTest

from baseline.storage.preferences import NOTE_FIELDS, UserPreferences
from baseline.training import analysis
from baseline.dashboard import autosync, jobs, server
from baseline.ingest import import_apple_health
from baseline.ingest import pull
from baseline.training import routes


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
        job, seen, got = jobs.SyncJob(sys.executable, ROOT), 0, []
        for i in range(jobs.MAX_LOG_LINES * 2 + 500):
            job._append(str(i))
            if i % 700 == 0:
                snap = job.snapshot(seen)
                got += snap["lines"]
                seen = snap["total_lines"]
        got += job.snapshot(seen)["lines"]
        self.assertEqual(got, [str(i) for i in range(jobs.MAX_LOG_LINES * 2 + 500)])
        self.assertEqual(len(job._lines), jobs.MAX_LOG_LINES, "memory use stays limited")

    def test_a_late_page_gets_what_is_kept(self):
        job = jobs.SyncJob(sys.executable, ROOT)
        for i in range(jobs.MAX_LOG_LINES + 10):
            job._append(str(i))
        for since in (0, 5, -5):
            lines = job.snapshot(since)["lines"]
            self.assertEqual((lines[0], len(lines)), ("10", jobs.MAX_LOG_LINES), since)
        self.assertEqual(job.snapshot(10**9)["lines"], [])

    def test_the_next_job_starts_from_zero(self):
        job = jobs.SyncJob(sys.executable, ROOT)
        for i in range(jobs.MAX_LOG_LINES + 10):
            job._append(str(i))
        with mock.patch.object(jobs.threading, "Thread"):
            job.start([])
        job._append("first line")
        snap = job.snapshot(0)
        self.assertEqual((snap["lines"], snap["total_lines"]), (["first line"], 1))


class OddImportValues(unittest.TestCase):
    """A malformed number in a workout's details stopped the whole import."""

    def test_unreadable_quantities_are_skipped(self):
        for text in ("1.2.3 m", ". m", "..", "-. km", "-"):
            self.assertIsNone(import_apple_health.parse_quantity(text), text)


SEEN = "2026-01-01T00:00:00+00:00"
TODAY = date(2026, 3, 18)                      # a Wednesday


class OnAFixedDay(DatabaseTest):
    """An empty database, on a day the test chooses."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(server, "local_today", lambda: TODAY)
        p.start()
        self.addCleanup(p.stop)

    def put(self, field, ago, value, source="garmin_test"):
        pull.upsert_metric(self.conn, source, (TODAY - timedelta(days=ago)).isoformat(), field, value, None, SEEN)

    def workout(self, aid, start, seconds=1800, kind="running", app="Apple Watch", metres=5000.0, source="apple_health", **extra):
        row = {"activity_id": aid, "type": kind, "start_time_local": start, "duration_s": seconds, "distance_m": metres,
               "source": source, "source_name": app, **extra}
        self.conn.execute(f"INSERT INTO activities ({','.join(row)}) VALUES ({','.join('?' * len(row))})", [*row.values()])


class WhatDayIsIt(OnAFixedDay):
    """The container's clock is UTC. From midnight to 08:00 in UTC+8 the app
    used yesterday as today; in the Americas it used tomorrow every evening."""

    def test_every_page_uses_your_day_not_the_servers(self):
        self.workout(1, "2026-03-18 00:20:00")
        training = server.build_training(self.conn)
        self.assertEqual((training["streak"], training["last_7"]["sessions"]), (1, 1))
        self.assertEqual(training["weeks"][-1]["start"], "2026-03-16")
        self.put("totalSteps", 0, 500)
        self.assertEqual(server.pick_series(self.conn, server.SERIES["steps"])["stale_days"], 0)
        self.assertEqual(server.build_rings(self.conn)["today"]["date"], "2026-03-18")
        self.assertEqual(server.week_detail(self.conn, None)["start"], "2026-03-09")


class OneDeviceAtATime(OnAFixedDay):
    """Changing watch looked like a change in you: Apple's HRV (SDNN) is
    typically about double Garmin's (RMSSD), or far lower, depending on the person."""

    def setUp(self):
        super().setUp()
        for ago in range(40, 3, -1):
            self.put("lastNightAvg", ago, 20, "apple_health")
        for ago in (3, 2, 1, 0):
            self.put("hrvSummary.lastNightAvg", ago, 70, "hrv")

    def test_a_tile_doesnt_compare_two_devices(self):
        tile = server.pick_series(self.conn, server.SERIES["hrv"])
        self.assertEqual((tile["week_avg"], tile["prev_week_avg"]), (70, None))

    def test_a_week_of_hrv_comes_from_one_device(self):
        rows = server._combined(self.conn, server.SERIES["hrv"])
        weekly = server.metric_insights("hrv", rows, [{"date": r[0]} for r in rows])["weekly"]
        self.assertEqual({(w["src"], w["mean"]) for w in weekly}, {("apple", 20.0), ("garmin", 70.0)})
        self.assertEqual(len({w["week"] for w in weekly}), len(weekly), "one row a week")

    def test_the_hrv_trend_line_breaks_where_the_device_changes(self):
        """The 7-day line ran straight from Apple's readings into Garmin's."""
        rows = server._combined(self.conn, server.SERIES["hrv"])
        trend = server.metric_insights("hrv", rows, [{"date": r[0]} for r in rows])["trend"]
        for part in ("points", "band"):
            self.assertEqual({(q["src"], q["date"] >= "2026-03-15") for q in trend[part]} - {("garmin", True)}, {("apple", False)})
        self.assertIn("garmin", {q["src"] for q in trend["points"]})

    def test_relationships_use_one_device(self):
        for ago in range(40, -1, -1):
            self.put("dailySleepDTO.sleepTimeSeconds", ago, 25000 + ago * 10, "sleep")
        r = server.correlate(self.conn, "sleep_seconds", "hrv", 0)
        self.assertEqual({p["b"] for p in r["pairs"]}, {20})
        self.assertEqual((r["n"], r["b_source"]), (37, "apple"))


class RelationshipsAdmitUncertainty(OnAFixedDay):
    def test_a_link_that_could_be_chance_is_never_called_strong(self):
        """Ten pairs were enough for "a strong relationship"."""
        a, b = server.SERIES["sleep_seconds"]["fields"][0], server.SERIES["resting_hr"]["fields"][0]
        for i, v in enumerate((1, 9, 2, 8, 3, 7, 10, 4, 6, 5)):
            self.put(a, i, 20000 + i, "sleep")
            self.put(b, i, 50 + v, "heart_rate")
        r = server.correlate(self.conn, "sleep_seconds", "resting_hr", 0)
        self.assertLess(r["ci"][0], 0)
        self.assertGreater(r["ci"][1], 0)
        self.assertEqual(r["strength"], "no clear")


class UnfinishedDays(OnAFixedDay):
    """This morning's 500 steps were compared with whole days."""

    def test_todays_count_so_far_isnt_compared(self):
        for ago in range(1, 41):
            self.put("totalSteps", ago, 10000)
        self.put("totalSteps", 0, 500)
        tile = server.pick_series(self.conn, server.SERIES["steps"])
        self.assertEqual((tile["latest"], tile["week_avg"], tile["prev_week_avg"], tile["position"]), (500, 10000, 10000, None))
        detail = server.metric_detail(self.conn, "steps", 30)
        self.assertEqual((detail["worst"]["value"], detail["stats"]["mean"], detail["points"][-1]["value"]), (10000, 10000, 500))

    def test_body_battery_now_isnt_compared_with_past_evenings(self):
        for ago in range(1, 20):
            self.put("bodyBattery.latestValue", ago, 20 + ago % 3)
        self.put("bodyBattery.latestValue", 0, 95)
        self.assertIsNone(server.pick_series(self.conn, server.SERIES["body_battery"])["position"])

    def test_an_overnight_reading_is_final_so_it_still_counts(self):
        for ago in range(20):
            self.put("hrvSummary.lastNightAvg", ago, 60 + ago % 3, "hrv")
        tile = server.pick_series(self.conn, server.SERIES["hrv"])
        self.assertIsNotNone(tile["position"])

    def test_this_week_is_compared_with_the_same_days_last_week(self):
        """Wednesday's total was compared with all seven days of last week."""
        self.workout(1, "2026-03-09 18:00:00", 600)       # last Monday
        self.workout(2, "2026-03-11 18:00:00", 600)       # last Wednesday
        self.workout(3, "2026-03-14 18:00:00", 6000)      # last Saturday
        t = server.build_training(self.conn)
        self.assertEqual((t["last_week"]["seconds"], t["last_week_so_far"]["seconds"]), (7200, 1200))


class StartingOut(OnAFixedDay):
    def test_weeks_before_someone_started_arent_in_their_average(self):
        """A new athlete's 13 empty weeks before their first workout dragged their average down."""
        self.workout(1, "2026-03-04 08:00:00")
        self.workout(2, "2026-03-17 08:00:00")
        self.assertEqual([w["start"] for w in server.build_training(self.conn)["weeks"]], ["2026-03-02", "2026-03-09", "2026-03-16"])
        self.conn.execute("DELETE FROM activities")
        self.assertEqual(server.build_training(self.conn)["weeks"], [])

    def test_energy_nobody_recorded_isnt_zero(self):
        self.workout(1, "2026-03-17 08:00:00")
        self.assertIsNone(server.build_training(self.conn)["this_week"]["calories"])
        self.workout(2, "2026-03-17 18:00:00", calories=300)
        self.assertEqual(server.build_training(self.conn)["this_week"]["calories"], 300)


class SameWorkoutTwoSports(OnAFixedDay):
    """A strength session that a watch recorded as "other" counted twice."""

    def hidden(self):
        pull.mark_duplicates(self.conn)
        return dict(self.conn.execute("SELECT activity_id, duplicate_of FROM activities WHERE duplicate_of IS NOT NULL"))

    def test_other_is_a_copy_of_the_named_sport(self):
        self.workout(1, "2026-03-01 18:00:00", 1800, "other", "Apple Watch")
        self.workout(2, "2026-03-01 18:00:03", 1900, "strength_training", "Hevy")
        self.assertEqual(self.hidden(), {1: 2}, "keep the one that says which sport it was")

    def test_different_sessions_are_kept(self):
        self.workout(1, "2026-03-01 18:00:00", 1800, "other", "Apple Watch")
        self.workout(2, "2026-03-01 18:00:03", 1900, "strength_training", "Apple Watch")    # same app
        self.workout(3, "2026-03-02 18:00:00", 1800, "other", "Apple Watch")
        self.workout(4, "2026-03-02 18:00:00", 7200, "running", "Strava")                   # barely overlap
        self.workout(5, "2026-03-03 18:00:00", 1800, "running", "Apple Watch")
        self.workout(6, "2026-03-03 18:00:00", 1800, "cycling", "Strava")                   # neither is "other"
        self.assertEqual(self.hidden(), {})


class PoorGps(OnAFixedDay):
    """A treadmill run's drifting GPS gave an efficiency of half its real value,
    an impossible hill-adjusted pace, and best efforts."""

    def run_with_gps(self, aid, start, spread, gps_m, metres=5000.0):
        self.workout(aid, start, 1800, metres=metres, avg_hr=150)
        series = [{"t": i * 60, "pace": 360, "hr": 150} for i in range(31)]
        self.conn.execute(
            "INSERT INTO routes (activity_id, source, n_points, gain_m, loss_m, distance_m, elapsed_s, moving_s, bounds, thumb, track, series,"
            " splits, efforts, hr_hist, gap_pace, sensors) VALUES (?,'garmin',1800,0,0,?,1800,1800,?,'[]','[]',?,?,?,'{}',300,'{}')",
            (aid, gps_m, json.dumps([[51, 0], [51 + spread, 0]]), json.dumps(series),
             json.dumps([{"km": 1, "metres": 1000, "seconds": 360, "pace": 360, "gap": 300}]),
             json.dumps([{"name": "1K", "metres": 1000, "seconds": 200 if spread < .01 else 360, "start_m": 0, "end_m": 1000}])))
        steps = 160
        analysis.store(self.conn, aid, "garmin", "a.fit", {"info": {"points": 1}, "hr_hist": {}, "power": None, "swim": None, "grid": {
            "step": 15, "secs": [15] * steps, "hr": [150] * steps, "speed": [2.8] * steps, "gap": [2.8] * steps}})

    def setUp(self):
        super().setUp()
        self.conn.executescript(routes.ROUTES_SCHEMA)
        self.run_with_gps(1, "2026-03-01 08:00:00", .02, 5000)
        self.run_with_gps(2, "2026-03-02 08:00:00", .0005, 600)       # treadmill
        self.run_with_gps(3, "2026-03-03 08:00:00", .02, 5150)        # 3 % long

    def test_treadmill_gps_isnt_used_for_pace(self):
        # Run 3's GPS measured 3 % long, so since phase 6 it isn't used either.
        self.assertEqual([(r["id"], r["ef"], r["decoupling"]) for r in server.efficiency_trend(self.conn)], [(1, 1.12, 0)])
        self.assertEqual(server.workout_detail(self.conn, 1)["efficiency"], {"ef": 1.12, "decoupling": 0})
        self.assertIsNone(server.workout_detail(self.conn, 3).get("efficiency"))
        w = server.workout_detail(self.conn, 2)
        self.assertEqual((w.get("best_efforts"), w.get("efficiency"), w["route"]["gap_pace"]), ([], None, None))
        self.assertNotIn("gap", w["route"]["splits"][0])
        self.assertEqual(server.workout_detail(self.conn, 1)["best_efforts"][0]["rank"], 1,
                         "the treadmill's false 1K must not outrank a real one")

    def test_gps_that_disagrees_with_the_watch_is_flagged(self):
        for aid, off in ((1, False), (3, True)):
            self.assertEqual(server.workout_detail(self.conn, aid)["route_quality"]["distance_off"], off)


class BikeSensors(OnAFixedDay):
    def ride(self, **power):
        pts = [{"lat": 51 + i * 5e-5, "lon": 0.0, "ele": 10.0, "t": float(i), "speed": 5.5, "hr": 140,
                "power": power.get("odd", 200) if i % 2 else power.get("even", 0)} for i in range(1200)]
        return routes.process_track(pts)

    def test_coasting_counts_as_zero_watts(self):
        """Zeros were dropped, so half coasting and half 200 W averaged 200 W."""
        out = self.ride()
        self.assertEqual((out["sensors"]["power"]["avg"], out["sensors"]["power"]["min"]), (100, 0))
        self.assertAlmostEqual(out["splits"][0]["power"], 100, delta=1)

    def test_a_missing_reading_still_isnt_zero(self):
        self.assertEqual(self.ride(even=None)["sensors"]["power"]["avg"], 200)

    def test_steps_arent_pedalling(self):
        """Apple step counts were shown as a bike's cadence, at about 30 a minute."""
        self.conn.executescript(routes.ROUTES_SCHEMA)
        for aid, kind in ((1, "cycling"), (2, "running")):
            self.workout(aid, f"2026-03-0{aid} 08:00:00", 1200, kind)
            self.conn.execute(
                "INSERT INTO routes (activity_id, source, n_points, gain_m, loss_m, distance_m, elapsed_s, bounds, series, splits, efforts, hr_hist, sensors)"
                " VALUES (?,'apple_health',1200,0,0,6000,1200,'[[51,0],[51.05,0]]',?,?,'[]','{}',?)",
                (aid, json.dumps([{"t": 0, "cadence": 30}]), json.dumps([{"km": 1, "cadence": 30}]),
                 json.dumps({"cadence": {"label": "Cadence", "unit": "spm", "avg": 30, "min": 1, "max": 60, "samples": 9, "coverage": 9}})))
        ride, run = server.workout_detail(self.conn, 1)["route"], server.workout_detail(self.conn, 2)["route"]
        self.assertEqual((ride["sensors"], "cadence" in ride["series"][0], "cadence" in ride["splits"][0]), ({}, False, False))
        self.assertIn("cadence", run["sensors"])
        self.assertEqual(import_apple_health.streams_for("cycling"), {"power", "bike_cadence"})
        self.assertIn("cadence", import_apple_health.streams_for("running"))

    def test_old_power_averages_are_hidden_until_recalculated(self):
        self.conn.executescript(routes.ROUTES_SCHEMA)
        for aid, extra in ((1, {}), (2, {"zeros": True})):
            self.workout(aid, f"2026-03-0{aid} 08:00:00", 1200, "road_biking", source="garmin")
            self.conn.execute(
                "INSERT INTO routes (activity_id, source, n_points, gain_m, loss_m, distance_m, elapsed_s, bounds, series, splits, efforts, hr_hist, sensors)"
                " VALUES (?,'garmin',1200,0,0,6000,1200,'[[51,0],[51.05,0]]','[]','[]','[]','{}',?)",
                (aid, json.dumps({"power": {"label": "Power", "unit": "W", "avg": 200, "min": 1, "max": 300, "samples": 9,
                                            "coverage": 9, **extra}})))
        self.assertNotIn("power", server.workout_detail(self.conn, 1)["route"]["sensors"])
        self.assertIn("power", server.workout_detail(self.conn, 2)["route"]["sensors"])


class SleepRegularityIsAboutSleep(unittest.TestCase):
    @staticmethod
    def nights(*stages):
        return [{"night": f"2026-03-{d:02d}", "segments": [{"stage": st, "from": a + (off if d % 2 else 0), "to": b}
                                                           for st, a, b, off in stages]} for d in range(1, 8)]

    def test_lying_awake_isnt_sleep(self):
        """Time in bed counted as sleep, so when you fell asleep made no difference."""
        got = server.sleep_regularity(self.nights(("InBed", 240, 780, 0), ("Awake", 240, 300, 0), ("AsleepCore", 300, 780, 120)))
        self.assertAlmostEqual(got["sri"], 100 - 200 * 120 / 1440, places=1)
        self.assertNotIn("basis", got)

    def test_nights_with_only_time_in_bed_say_so(self):
        self.assertEqual(server.sleep_regularity(self.nights(("InBed", 240, 780, 0)))["basis"], "in bed")

    def test_the_two_kinds_are_never_compared(self):
        mixed = self.nights(("InBed", 240, 780, 0))[:3] + self.nights(("AsleepCore", 300, 780, 0))[3:]
        self.assertIsNone(server.sleep_regularity(mixed), "only 2 + 3 comparable pairs")


class SmallerFixes(OnAFixedDay):
    def test_twelve_is_abnormal_too(self):
        """Cole 1999 says 12 bpm or less; the code said less than 12."""
        rows = [(f"2026-03-{d:02d}", v, "apple", "f") for d, v in ((1, 12), (2, 13), (3, 20))]
        facts = " ".join(server.metric_insights("field:hk.HeartRateRecoveryOneMinute", rows, [])["facts"])
        self.assertIn("1 of 3 readings were 12 bpm or less", facts)

    def test_small_samples_use_the_sample_spread(self):
        """The population formula made three readings look steadier than they are."""
        xs = [math.log(v) for v in (20, 80, 40)]
        wk = server.hrv_weekly([("2026-03-02", 20), ("2026-03-03", 80), ("2026-03-04", 40)])
        self.assertAlmostEqual(wk[0]["cv"], statistics.stdev(xs) / (sum(xs) / 3) * 100, places=1)

    def test_active_minutes_from_two_brands_arent_one_usual_range(self):
        rows = [("2026-03-01", 10, "apple", "a"), ("2026-03-02", 90, "garmin", "g")]
        self.assertEqual(server.same_source(rows, server.SERIES["exercise_minutes"]), rows[1:])
        self.assertEqual(server.same_source(rows, server.SERIES["steps"]), rows)


class LoadAddsUp(OnAFixedDay):
    """Load rose without matching effort. See training.py for each rule."""

    def setUp(self):
        super().setUp()
        self.conn.executescript(routes.ROUTES_SCHEMA)
        self.zones(200)

    def zones(self, max_hr, floors=None, sport="RUNNING"):
        floors = floors or [max_hr * f for f in (.5, .6, .7, .8, .9)]
        self.conn.execute("DELETE FROM raw_json")
        pull.upsert_raw(self.conn, "heart_rate_zones", "static", [
            {"sport": sport, "maxHeartRateUsed": max_hr, **{f"zone{i + 1}Floor": f for i, f in enumerate(floors)}}], SEEN)

    def samples(self, aid, hist):
        self.conn.execute("INSERT INTO routes (activity_id, n_points, hr_hist) VALUES (?, 1, ?)", (aid, json.dumps(hist)))

    def test_a_session_left_running_doesnt_add_load_or_time(self):
        """One 10-hour strength session added 1,200 points, and the run during it counted twice."""
        self.workout(1, "2026-03-17 18:56:10", 36000, "strength_training", metres=None, avg_hr=121)
        self.workout(2, "2026-03-17 20:23:10", 3000, avg_hr=145)
        self.samples(2, {"145": 3000})
        self.assertEqual(server.training_load(self.conn)["series"][0]["load"], 150)
        week = server.build_training(self.conn)["weeks"][-1]
        self.assertEqual((week["effort"], week["seconds"], week["sessions"]), (150, 3000, 2))

    def test_balance_doesnt_include_todays_workout(self):
        self.workout(1, "2026-03-01 08:00:00", 3600, avg_hr=150)
        before = server.training_load(self.conn)["series"][-1]["form"]
        self.workout(2, "2026-03-18 08:00:00", 7200, avg_hr=185)
        self.assertEqual(server.training_load(self.conn)["series"][-1]["form"], before)

    def test_editing_garmin_zones_doesnt_change_past_load(self):
        self.workout(1, "2026-03-17 08:00:00", 3600, avg_hr=150)
        before = server.training_load(self.conn)["series"][-1]["fitness"]
        self.zones(200, [60, 70, 80, 90, 100])
        self.assertEqual(server.training_load(self.conn)["series"][-1]["fitness"], before)

    def test_one_bad_reading_doesnt_set_every_zone(self):
        self.conn.execute("DELETE FROM raw_json")
        for aid, peak in ((1, 240), (2, 190), (3, 188)):
            self.workout(aid, f"2026-03-0{aid} 08:00:00", 600, max_hr=peak)
        self.assertEqual(server.zone_floors(self.conn)[1], 190)

    def test_a_sport_uses_its_own_zones(self):
        """Running's zones were used for every sport."""
        pull.upsert_raw(self.conn, "heart_rate_zones", "static", [
            {"sport": sport, "maxHeartRateUsed": top, **{f"zone{i}Floor": top - 100 + 20 * (i - 1) for i in range(1, 6)}}
            for sport, top in (("RUNNING", 200), ("SWIMMING", 180), ("DEFAULT", 190))], "2026-02-01T00:00:00+00:00")
        self.assertEqual([server.zone_floors(self.conn, sport)[1] for sport in ("running", "swimming", "cycling")], [200, 180, 190])
        self.workout(1, "2026-03-17 08:00:00", 600, "lap_swimming")
        self.conn.execute("INSERT INTO routes (activity_id, source, n_points, gain_m, loss_m, distance_m, elapsed_s, bounds, hr_hist, sensors)"
                          " VALUES (1,'garmin',9,0,0,400,600,'[[51,0],[51.05,0]]','{\"162\": 60}','{}')")
        zones = server.workout_detail(self.conn, 1)["zones"]["zones"]
        self.assertEqual(next(z["zone"] for z in zones if z["seconds"]), 5)


class LoadFromTheDatabase(OnAFixedDay):
    def setUp(self):
        super().setUp()
        self.conn.executescript(routes.ROUTES_SCHEMA)
        UserPreferences(self.conn).save_settings({"max_hr.general": 200})
        for aid, day, kind in ((1, "14", "running"), (2, "15", "road_biking"), (3, "16", "lap_swimming"), (4, "17", "walking")):
            self.workout(aid, f"2026-03-{day} 08:00:00", 3600, kind, avg_hr=150)

    def test_sports_and_their_total(self):
        total = server.training_load(self.conn)
        parts = [server.training_load(self.conn, sport=s)["series"][-1]["fitness"] for s in ("running", "cycling", "swimming", "other")]
        self.assertAlmostEqual(sum(parts), total["series"][-1]["fitness"], delta=.1)
        self.assertEqual((total["other_types"], total["coverage"]["average"]), ([{"type": "walking", "points": 180}], 4))
        self.assertEqual(list(server.training_load(self.conn, sport="cycling")["max_hr"]), ["cycling"])
        self.assertFalse(server.training_load(self.conn, sport="cycling")["max_hr"]["cycling"]["for_sport"])

    def test_the_period_never_changes_a_days_value(self):
        year, week = server.training_load(self.conn, 365)["series"], server.training_load(self.conn, 2)["series"]
        self.assertEqual(week, year[-2:])

    def test_a_day_shows_its_working(self):
        self.workout(5, "2026-03-17 08:30:00", 1800, "strength_training", metres=None)
        day = server.load_day(self.conn, "2026-03-17")
        self.assertEqual([(s["id"], s["how"], s["points"], s["overlap_s"]) for s in day["sessions"]],
                         [(4, "average", 90, 1800), (5, "no heart rate", None, 0)])
        self.assertEqual((day["points"], server.load_day(self.conn, "2026-03-17", "running")["sessions"]), (90, []))

    def test_heart_rate_from_a_copy_of_the_same_session(self):
        self.workout(6, "2026-03-13 08:00:00", 600, "running")
        self.workout(7, "2026-03-13 08:00:00", 600, "running", "Strava", avg_hr=165, duplicate_of=6)
        self.conn.execute("INSERT INTO routes (activity_id, n_points, hr_hist) VALUES (7, 1, '{\"185\": 600}')")
        self.assertEqual([(s["id"], s["points"], s["how"]) for s in server.load_day(self.conn, "2026-03-13")["sessions"]],
                         [(6, 50, "samples")])

    def test_notes_change_only_what_was_sent(self):
        UserPreferences(self.conn).save_note(1, {"effort": "race", "official_distance_m": 5000.0, "official_seconds": 1500.0})
        UserPreferences(self.conn).save_note(1, {"counting": "exclude"})
        self.assertEqual(UserPreferences(self.conn).notes()[1], {"effort": "race", "official_distance_m": 5000, "official_seconds": 1500,
                                                           "counting": "exclude"})
        self.assertEqual(server.load_day(self.conn, "2026-03-14")["sessions"][0]["how"], "left out")
        UserPreferences(self.conn).save_note(1, dict.fromkeys(NOTE_FIELDS))
        self.assertEqual(UserPreferences(self.conn).notes(), {})
        with self.assertRaises(LookupError):
            UserPreferences(self.conn).save_note(999, {"effort": "race"})

    def test_settings(self):
        self.assertEqual(server.training_settings(self.conn)["units"], "metric")
        pull.upsert_raw(self.conn, "profile_settings", "static", {"userData": {"measurementSystem": "statute_us"}}, SEEN)
        self.assertEqual((lambda s: (s["units"], s["units_chosen"]))(server.training_settings(self.conn)), ("imperial", False))
        UserPreferences(self.conn).save_settings({"units": "metric", "max_hr.general": None, "max_hr.swimming": 170})
        got = server.training_settings(self.conn)
        self.assertEqual((got["units"], got["units_chosen"], got["max_hr_chosen"]), ("metric", True, {"swimming": 170}))
        self.assertEqual((got["max_hr"]["swimming"]["bpm"], got["max_hr"]["running"]["bpm"]), (170, None))
        self.conn.execute("UPDATE raw_json SET payload = '[1]'")
        UserPreferences(self.conn).save_settings({"units": None})
        self.assertEqual(server.training_settings(self.conn)["units"], "metric", "an unreadable profile isn't a problem")

    def test_no_heart_rate_at_all(self):
        UserPreferences(self.conn).save_settings({"max_hr.general": None})
        got = server.training_load(self.conn)
        self.assertEqual((got["found"], got["coverage"]["none"]), (False, 4))
        self.assertEqual(server.build_training(self.conn)["weeks"][-1]["seconds"], 7200, "time still counts")


class ExportsBelongToTheirDatabase(TempDirTest):
    """With its database somewhere else, the app still listed exports in the
    project's own folders, so a test server could import someone's real one."""

    def names(self, db):
        with mock.patch.object(server, "PROJECT_DIR", self.tmp / "project"), mock.patch.object(server, "DB_PATH", db):
            return {e["name"] for e in server.find_exports()}

    def test_only_folders_that_go_with_the_database_are_searched(self):
        for path in ("project/export.zip", "project/data/export-real.zip", "elsewhere/export-mine.zip"):
            f = self.tmp / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"x")
        self.assertEqual(self.names(self.tmp / "elsewhere" / "garmin.db"), {"export-mine.zip"})
        for inside in ("project/garmin.db", "project/data/garmin.db"):          # how the app is normally run
            self.assertEqual(self.names(self.tmp / inside), {"export.zip", "export-real.zip"}, inside)

if __name__ == "__main__":
    unittest.main()
