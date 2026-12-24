"""analysis.py, and the real FIT decoder on made-up files. Answers are worked out by hand."""
from __future__ import annotations

import io
import json
import sys
import unittest
import zipfile
from collections import Counter
from unittest import mock

from common import ROOT, DatabaseTest

sys.path.insert(0, str(ROOT / "tests"))
import fit_writer as fw  # noqa: E402

from baseline.storage.preferences import UserPreferences
from baseline.training import analysis  # noqa: E402
from baseline.ingest import import_apple_health as apple  # noqa: E402
from baseline.ingest import pull  # noqa: E402
from baseline.training import routes  # noqa: E402
from baseline.dashboard import server  # noqa: E402


def points(n, every=1, **fields):
    return [{"t": float(i * every), **{k: v(i) if callable(v) else v for k, v in fields.items()}} for i in range(n)]


def power(pts, pauses=None, meter=None):
    return analysis.power_summary(pts, analysis.timer_times(pts, pauses), meter)


def read(data: bytes):
    f = routes.read_fit(data)
    return f, analysis.analyse(f["points"], pauses=f["pauses"], lengths=f["lengths"], session=f["session"], meter=f["meter"],
                               sports=f["sports"])


class RealFitFiles(unittest.TestCase):
    def test_treadmill_run_keeps_its_heart_rate(self):
        """Anything without GPS lost all its sensor data."""
        f, got = read(fw.fit(*fw.records(601, heart_rate=150, cadence=85, speed=3.0, distance=lambda i: i * 3.0),
                             fw.session(fw.RUNNING, fw.TREADMILL)))
        self.assertIsNone(routes.process_track(f["points"], f["pauses"]), "no made-up map")
        self.assertEqual((got["hr_hist"], got["info"]["gps"], got["info"]["sub_sport"]), ({"150": 600.0}, False, "treadmill"))
        self.assertEqual((got["grid"]["speed"][0], got["grid"]["cadence"][0], "gap" in got["grid"]), (3.0, 170, False))

    def test_indoor_ride_with_coasting_a_pause_and_a_power_meter(self):
        ride = [fw.event(fw.TIMER_START, fw.START), *fw.records(600, power=lambda i: 200 if i % 2 else 0, heart_rate=140, cadence=90),
                fw.event(fw.TIMER_STOP, fw.START + 600), fw.event(fw.TIMER_START, fw.START + 900),
                *fw.records(600, fw.START + 900, power=100, heart_rate=140, cadence=90), fw.session(fw.CYCLING, fw.INDOOR_CYCLING)]

        def meter(serial):
            return "device_info", {"timestamp": fw.START, "device_type": fw.BIKE_POWER, "manufacturer": 1, "serial_number": serial,
                                   "source_type": fw.ANT_PLUS}

        f, got = read(fw.fit(*ride, meter(12345)))
        self.assertEqual(f["pauses"], [(fw.START + 600, fw.START + 900)])
        self.assertAlmostEqual(got["power"]["avg"], 100, delta=.2)
        self.assertEqual((got["info"]["timer_s"], got["info"]["elapsed_s"]), (1199, 1499))
        self.assertNotIn("1200", got["power"]["best"], "a best effort can't include a pause")
        self.assertNotIn("12345", str(got), "the serial number isn't kept")
        self.assertEqual(got["power"]["meter"], read(fw.fit(*ride, meter(12345)))[1]["power"]["meter"])
        self.assertNotEqual(got["power"]["meter"], read(fw.fit(*ride, meter(999)))[1]["power"]["meter"])
        self.assertIsNone(read(fw.fit(*ride))[1]["power"]["meter"])

    def test_outdoor_ride_has_a_map_and_power(self):
        f, got = read(fw.fit(*fw.records(300, position_lat=lambda i: 51 + i * 5e-5, position_long=-.16, altitude=20, power=180),
                             fw.session(fw.CYCLING)))
        self.assertEqual((routes.process_track(f["points"])["n_points"], got["info"]["gps"], got["power"]["avg"]), (300, True, 180))

    def test_pool_swims_in_metres_and_yards(self):
        plan = [(25, 18, fw.FREESTYLE)] * 8 + [(30,)] + [(30, 20, fw.BACKSTROKE)] * 2 + [(40, 0, fw.DRILL)] * 2
        for yards, group in ((False, "25 m"), (True, "25 yd")):
            with self.subTest(group=group):
                swim = read(fw.pool_swim(plan, 25, yards))[1]["swim"]
                self.assertEqual((swim["pool"]["group"], swim["lengths"], swim["distance"], swim["rest_s"], swim["swim_s"]),
                                 (group, 12, 300, 30, 340))
                self.assertEqual(swim["pace_100"], 113.3, "resting isn't swimming")
                self.assertEqual(swim["best"], {"freestyle": {"50": 50, "100": 100, "200": 200}, "backstroke": {"50": 60}})
                self.assertEqual(swim["strokes"]["freestyle"], {"lengths": 8, "seconds": 200, "strokes": 144, "rate": 43.2,
                                                                "per_stroke": 1.39, "swolf": 43})
                self.assertNotIn("drill", swim["strokes"])

    def test_open_water_has_no_lengths(self):
        f, got = read(fw.fit(*fw.records(200, position_lat=lambda i: 51 + i * 1e-5, position_long=0, heart_rate=145),
                             fw.session(fw.SWIMMING, fw.OPEN_WATER)))
        self.assertEqual((got["swim"], got["info"]["sub_sport"], bool(got["hr_hist"])), (None, "open_water", True))

    def test_several_sports_in_one_file_arent_mixed_together(self):
        data = fw.fit(*fw.records(100, heart_rate=150), fw.session(fw.SWIMMING), fw.session(fw.CYCLING))
        self.assertEqual(read(data), (mock.ANY, None))

    def test_missing_values_arent_zero(self):
        f, got = read(fw.fit(*fw.records(100, heart_rate=None, power=None, cadence=None), fw.session(fw.CYCLING)))
        self.assertEqual((f["points"][0]["hr"], f["points"][0]["power"]), (None, None))
        self.assertIsNone(got)


class Power(unittest.TestCase):
    def test_average_counts_zeros_but_not_gaps(self):
        self.assertEqual(power(points(100, power=lambda i: 200 if i % 2 else 0))["avg"], 100)
        self.assertEqual(power(points(100, power=lambda i: 200 if i % 2 else None))["avg"], 200)
        self.assertIsNone(power(points(100, power=0)), "a meter that only says 0 isn't working")
        self.assertIsNone(power(points(9, power=200)))

    def test_readings_count_for_as_long_as_they_last(self):
        got = power([{"t": t, "power": w} for t, w in [(i * 1.0, 100) for i in range(10)] + [(10.0 + i * 5, 300) for i in range(5)]])
        self.assertAlmostEqual(got["avg"], (10 * 100 + 21 * 300) / 31, places=1)

    def test_a_reading_is_held_for_ten_seconds_at_most(self):
        for gap, stretches in ((10, 1), (10.5, 2)):
            pts = [{"t": float(t), "power": 200} for t in range(20)] + [{"t": 19 + gap + t, "power": 200} for t in range(20)]
            self.assertEqual(len(analysis.power_seconds(pts, analysis.timer_times(pts))), stretches, gap)

    def test_bests(self):
        best = power(points(400, power=lambda i: 400 if 100 <= i < 160 else 100))["best"]
        self.assertEqual((best["5"], best["60"], best["120"], "1200" in best), (400, 400, 250, False))
        self.assertEqual(power(points(300, power=100))["best"]["300"], 100, "exactly long enough")
        self.assertNotIn("300", power(points(299, power=100))["best"])
        self.assertEqual(list(power(points(40, every=5, power=100))["best"]), ["60", "120"], "too few readings for a 5-second best")

    def test_weighted(self):
        self.assertEqual(power(points(600, power=200))["weighted"], 200)
        self.assertIsNone(power(points(599, power=200))["weighted"])
        hard = power(points(1200, power=lambda i: 300 if i // 300 % 2 else 100))
        self.assertEqual(hard["avg"], 200)
        self.assertGreater(hard["weighted"], 245)

    def test_no_stretch_crosses_a_pause(self):
        pts = [{**p, "t": p["t"] + (5 if p["t"] >= 50 else 0)} for p in points(100, power=150)]
        for pauses, want in (([(49.0, 55.0)], [50, 50]), ([], [105])):
            self.assertEqual([len(run) for run in analysis.power_seconds(pts, analysis.timer_times(pts, pauses))], want)


class Timeline(unittest.TestCase):
    def grid(self, pts, pauses=None):
        return analysis.timeline(pts, analysis.timer_times(pts, pauses))

    def test_steps_average_what_was_recorded(self):
        g = self.grid(points(31, hr=lambda i: 100 if i <= 15 else 160, dist=lambda i: i * 4.0, cadence=lambda i: 0 if i < 16 else 170))
        self.assertEqual((g["secs"], g["hr"], g["speed"], g["cadence"]), ([15, 15], [100, 160], [4, 4], [None, 170]))

    def test_less_than_half_a_step_is_missing(self):
        g = self.grid(points(16, hr=lambda i: 150 if i > 8 else None, dist=0.0, power=lambda i: 100 if i > 7 else None))
        self.assertEqual(("hr" in g, g["power"]), (False, [100]))

    def test_a_pause_takes_no_time(self):
        pts = points(16, hr=150) + [{"t": 600.0 + i, "hr": 150} for i in range(16)]
        self.assertEqual(sum(self.grid(pts, [(15.0, 600.0)])["secs"]), 30)
        self.assertEqual(self.grid(pts)["secs"][0], 15)
        self.assertEqual(sum(analysis.hr_histogram(pts, analysis.timer_times(pts)).values()), 30, "a 9-minute gap isn't counted")

    def test_hills_change_adjusted_speed_only(self):
        def run(rise):
            return self.grid([{"t": float(i), "lat": 51 + i * 3 / 111195, "lon": 0.0, "ele": i * 3 * rise} for i in range(300)])

        flat, up, down = run(0), run(.05), run(-.05)
        self.assertAlmostEqual(flat["gap"][10], flat["speed"][10], places=2)
        self.assertGreater(up["gap"][10], up["speed"][10] * 1.2)
        self.assertLess(down["gap"][10], down["speed"][10])
        self.assertAlmostEqual(up["speed"][10], flat["speed"][10], places=2)
        self.assertNotIn("gap", self.grid([{"t": float(i), "lat": 51 + i * 1e-5, "lon": 0.0, "ele": None} for i in range(60)]))

    def test_nothing_to_show(self):
        for pts in ([], points(1, hr=150), [{"t": 5.0, "hr": 1}, {"t": 5.0, "hr": 1}]):
            self.assertIsNone(self.grid(pts))
        self.assertIsNone(analysis.analyse([{"hr": 150}, {"t": None}]))
        self.assertIsNone(analysis.analyse(points(100)))


class HillAdjustedEfforts(unittest.TestCase):
    @staticmethod
    def track(rise=0.0, n=600, speed=3.0):
        return [{"t": float(i), "lat": 51 + i * speed / 111195, "lon": 0.0, "ele": 20 + i * speed * rise} for i in range(n)]

    def test_on_the_flat_its_just_distance_and_time(self):
        got = analysis.hill_adjusted_efforts(self.track())
        self.assertEqual(set(got), {"400", "800"})
        self.assertAlmostEqual(got["400"], 400 / 3, delta=.3)
        self.assertAlmostEqual(got["800"], 800 / 3, delta=.5)

    def test_the_same_time_uphill_is_a_faster_effort(self):
        flat, up, down = (analysis.hill_adjusted_efforts(self.track(rise))["800"] for rise in (0, .05, -.05))
        self.assertLess(up, flat * .85)
        self.assertGreater(down, flat * 1.1)

    def test_it_needs_gps_and_altitude_throughout(self):
        for key in ("lat", "ele"):
            pts = self.track()
            pts[300][key] = None
            self.assertEqual(analysis.hill_adjusted_efforts(pts), {}, key)
        self.assertEqual(analysis.hill_adjusted_efforts(self.track(n=1)), {})

    def test_its_saved_with_the_workout(self):
        self.assertEqual(set(analysis.analyse([{**p, "hr": 150} for p in self.track()])["info"]["hill_efforts"]), {"400", "800"})


class Swimming(unittest.TestCase):
    def length(self, seconds=30.0, stroke="freestyle", start=None, active=True):
        return {"seconds": seconds, "stroke": stroke, "start": start, "active": active, "strokes": 20}

    def test_pools(self):
        for metres, unit, group in ((25, "metric", "25 m"), (50, "metric", "50 m"), (22.86, "statute", "25 yd"),
                                    (33.33, "metric", "other (33.33 m)"), (45.72, "statute", "other (50 yd)")):
            self.assertEqual(analysis.pool_of({"pool_length": metres, "pool_length_unit": unit})["group"], group)
        for none in ({}, {"pool_length": 0}, {"pool_length": None}):
            self.assertIsNone(analysis.pool_of(none))
            self.assertIsNone(analysis.swim_summary([self.length()], none))

    def best(self, *lengths, pool=25):
        return analysis.best_swims(list(lengths), pool)

    def test_a_rest_or_drill_ends_a_swim(self):
        a, rest, drill = self.length(), self.length(active=False), self.length(stroke="drill")
        self.assertIn("100", self.best(a, a, a, a)["freestyle"])
        for between in (rest, drill):
            self.assertNotIn("100", self.best(a, a, between, a, a)["freestyle"])

    def test_a_three_second_gap_is_still_one_swim(self):
        for gap, joined in ((3, True), (3.1, False)):
            got = self.best(self.length(start=0.0), self.length(start=30.0 + gap))
            self.assertEqual("50" in got.get("freestyle", {}), joined, gap)

    def test_changing_stroke_is_its_own_group(self):
        a, b = self.length(), self.length(stroke="backstroke")
        self.assertEqual(self.best(a, b), {"mixed": {"50": 60}})
        self.assertEqual(list(self.best(*[self.length(stroke=None)] * 2)), ["mixed"])
        self.assertEqual(list(self.best(*[self.length(stroke="im")] * 2)), ["mixed"])

    def test_only_distances_the_pool_can_measure(self):
        self.assertEqual(list(self.best(*[self.length()] * 4, pool=50)["freestyle"]), ["50", "100", "200"])
        self.assertEqual(list(self.best(*[self.length()] * 6, pool=33.33)["freestyle"]), ["100", "200"])
        self.assertEqual(self.best(), {})

    def test_a_whole_swim_is_exactly_that_long(self):
        def whole(*lengths):
            return analysis.best_swims(list(lengths), 25, whole=True)

        a, rest = self.length(), self.length(active=False)
        self.assertEqual(whole(*[a] * 8), {"freestyle": {"200": 240}}, "the 50 and 100 inside it weren't swum on their own")
        self.assertEqual(whole(*[a] * 4, rest, *[a] * 2), {"freestyle": {"100": 120, "50": 60}})
        self.assertEqual(whole(*[a] * 5), {}, "125 m isn't one of the distances")
        self.assertEqual(whole(*[self.length(28)] * 4, rest, *[a] * 4), {"freestyle": {"100": 112}}, "the faster of two")

    def test_the_fastest_part_of_a_longer_swim(self):
        self.assertEqual(self.best(*[self.length(s) for s in (30, 25, 24, 40)])["freestyle"]["50"], 49)


class Storing(DatabaseTest):
    RESULT = {"info": {"points": 1}, "hr_hist": {"150": 60.0}, "power": None, "swim": None, "grid": None}

    def test_newer_results_win_and_empty_ones_never_replace_them(self):
        self.assertIsNone(analysis.load(self.conn, 1), "works before the table exists")
        analysis.store(self.conn, 1, "garmin", None, None)
        self.assertIsNone(analysis.load(self.conn, 1))
        analysis.store(self.conn, 1, "garmin", "a.fit", self.RESULT, "2099-01-02")
        self.assertFalse(analysis.store(self.conn, 1, "garmin", "old.fit", {**self.RESULT, "hr_hist": {"1": 1}}, "2099-01-01"))
        analysis.store(self.conn, 1, "garmin", None, None, "2099-01-03")
        got = analysis.load(self.conn, 1)
        self.assertEqual((got["hr_hist"], got["power"], got["calc_version"]), ({"150": 60}, None, analysis.CALC_VERSION))


class WatchZones(DatabaseTest):
    TIMES = (5, 80, 90, 30, 0, 7, 2)
    HIGH = (100, 120, 140, 158, 184, 200)

    def fit(self, *, ref=18, high=HIGH, times=TIMES, extra=()):
        return fw.fit(*fw.records(40, heart_rate=150), fw.session(fw.RUNNING),
                      ("time_in_zone", {"reference_mesg": ref, "time_in_hr_zone": times,
                                        "hr_zone_high_boundary": high, "hr_calc_type": 3}), *extra)

    def workout(self, payload=None):
        pull.upsert_activity(self.conn, 41, {"source": "garmin", "type": "running", "name": "Synthetic run",
                                            "start_time_local": "2026-03-01 07:00:00", "duration_s": 214,
                                            "payload": json.dumps(payload or {})}, pull.now_iso())

    def test_kept_fit_preserves_the_watch_zones_after_connect_changes(self):
        self.workout({f"hrTimeInZone_{i}": i for i in range(1, 6)})
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("synthetic.fit", self.fit())
        pull.keep_original(self.conn, 41, archive.getvalue())
        pull.upsert_raw(self.conn, "heart_rate_zones", "static", [{"sport": "RUNNING", "maxHeartRateUsed": 200,
                        **{f"zone{i}Floor": 100 + i * 5 for i in range(1, 6)}}], pull.now_iso())
        zones = server.workout_detail(self.conn, 41)["zones"]
        self.assertEqual(zones["origin"], "garmin_watch")
        self.assertEqual(zones["method"], "Lactate threshold")
        self.assertEqual([z["seconds"] for z in zones["zones"]], list(self.TIMES))
        self.assertEqual([(z["from"], z["to"]) for z in zones["zones"]],
                         [(None, 100), (100, 120), (120, 140), (140, 158), (158, 184), (184, 200), (200, None)])
        self.assertEqual(server.zone_floors(self.conn)[0], [105, 110, 115, 120, 125])

    def test_new_fit_keeps_session_zone_metadata_in_analysis(self):
        _, result, _ = pull.read_download(41, self.fit())
        self.assertEqual(result["info"]["watch_hr_zones"]["seconds"], list(self.TIMES))
        self.assertEqual(result["info"]["watch_hr_zones"]["high"], list(self.HIGH))
        for data in (self.fit(ref=19), self.fit(high=(100, 120, 120, 158, 184, 200)),
                     self.fit(times=(0, 0, 0, 0, 0, 0, 0)), self.fit(extra=(fw.session(fw.CYCLING),))):
            self.assertIsNone(routes.read_fit(data)["session"].get("watch_hr_zones"))

    def test_sample_metrics_use_paired_intervals_and_preserve_zero_watts(self):
        pts = [{"t": t, "hr": hr, "dist": metres, "power": watts} for t, hr, metres, watts in (
            (0, 110, 0, 100), (5, 110, 20, 100), (10, 150, 45, 200), (60, 200, 10000, 400),
            (65, None, 10025, 200), (70, 110, 10025, 0), (75, 200, 10050, 300),
        )]
        clock = analysis.timer_times(pts, [(10, 60)])
        zones = analysis.watch_zone_metrics(pts, clock, list(self.HIGH))
        self.assertEqual(set(zones), {"1", "3", "5"})
        easy = zones["1"]
        self.assertEqual((easy["sample_s"], easy["distance_m"], easy["speed_mps"], easy["pace_s_per_km"]), (10, 20, 2, 500))
        self.assertEqual((easy["avg_power_w"], easy["work_kj"], easy["watts_per_bpm"]), (50, 0.5, 0.455))
        self.assertEqual((easy["distance_share_pct"], easy["metres_per_beat"]), (28.6, 1.091))
        self.assertEqual(sum(z["distance_m"] for z in zones.values()), 70)
        self.assertNotIn("gain_m", easy)

    def test_compact_samples_cannot_show_peak_heart_rate_or_total_work(self):
        got = analysis.grid_zone_metrics({"secs": [15, 15, 0], "hr": [120, None, 160], "speed": [3, 4, 5],
                                          "power": [0, 250, 500]}, [100, 120, 140, 160, 180])
        self.assertEqual(set(got), {"2"})
        self.assertEqual((got["2"]["distance_m"], got["2"]["avg_power_w"]), (45, 0))
        self.assertNotIn("max_hr", got["2"])
        self.assertNotIn("work_kj", got["2"])

    def test_garmin_summary_shows_native_times_without_guessed_limits(self):
        self.workout({f"hrTimeInZone_{i}": i * 10 for i in range(1, 6)})
        zones = server.workout_detail(self.conn, 41)["zones"]
        self.assertEqual(zones["origin"], "garmin_summary")
        self.assertEqual([z["seconds"] for z in zones["zones"]], [10, 20, 30, 40, 50])
        self.assertTrue(all(z["from"] is None and z["to"] is None for z in zones["zones"]))
        self.workout({"hrTimeInZone_1": 0, "hrTimeInZone_2": 0})
        self.assertIsNone(server.workout_detail(self.conn, 41)["zones"])


class RedoingOldWorkouts(DatabaseTest):
    def setUp(self):
        super().setUp()
        for aid in (1, 2, 3, -4):
            self.conn.execute("INSERT INTO activities (activity_id, type, start_time_local) VALUES (?, 'treadmill_running', ?)",
                              (aid, f"2026-03-0{abs(aid)} 08:00:00"))
        self.client, self.counts = mock.Mock(), Counter()
        self.fit = fw.fit(*fw.records(100, heart_rate=150), fw.session(fw.RUNNING, fw.TREADMILL))

    def redo(self):
        with mock.patch.object(pull.time, "sleep"):
            pull.redo_workouts(self.conn, self.client, pull.Throttle(), self.counts)

    def test_a_batch_at_a_time_then_nothing_left(self):
        self.assertEqual(pull.to_redo(self.conn), [3, 2, 1], "newest first, and never Apple's")
        self.client.download_activity.return_value = self.fit
        with mock.patch.object(pull, "MAX_ROUTE_DOWNLOADS", 2):
            self.redo()
            self.assertEqual((pull.to_redo(self.conn), self.counts["workouts:still to do"]), ([1], 1))
            self.redo()
            self.redo()
        self.assertEqual((pull.to_redo(self.conn), self.client.download_activity.call_count), ([], 3))

    def test_kept_files_arent_downloaded_again(self):
        zipped = io.BytesIO()
        with zipfile.ZipFile(zipped, "w") as z:
            z.writestr("3.fit", self.fit)
        pull.keep_original(self.conn, 3, zipped.getvalue())
        pull.keep_original(self.conn, 2, self.fit)
        self.assertEqual(sorted(p.name for p in (self.tmp / "fit").iterdir()), ["2.fit", "3.zip"])
        self.client.download_activity.return_value = self.fit
        self.redo()
        self.client.download_activity.assert_called_once_with(1)
        with mock.patch.object(analysis, "CALC_VERSION", analysis.CALC_VERSION + 1):
            self.assertEqual(len(pull.to_redo(self.conn)), 3, "a better calculation makes them all out of date")
            self.redo()
        self.client.download_activity.assert_called_once()

    def test_a_failed_download_keeps_old_values_and_is_tried_again(self):
        analysis.store(self.conn, 3, "garmin", "old", Storing.RESULT)
        self.conn.execute("UPDATE activity_analysis SET calc_version = 0")
        self.client.download_activity.side_effect = pull.GarminPersonalApiError("gone")
        with self.assertLogs(pull.LOG, "WARNING"):
            self.redo()
        self.assertEqual((analysis.load(self.conn, 3)["hr_hist"], pull.to_redo(self.conn)), ({"150": 60}, [3, 2, 1]))

    def test_damaged_files_are_logged_and_not_kept(self):
        with self.assertLogs(pull.LOG, "WARNING"):
            self.assertFalse(pull.save_download(self.conn, 1, b"not a FIT file", self.counts))
        self.assertFalse((self.tmp / "fit").exists())

    def test_a_full_disk_doesnt_stop_the_sync(self):
        with mock.patch.object(pull.Path, "write_bytes", side_effect=OSError("full")), self.assertLogs(pull.LOG, "WARNING"):
            self.assertTrue(pull.save_download(self.conn, 1, self.fit, self.counts))
        self.assertIsNotNone(analysis.load(self.conn, 1))


class OnTheServer(DatabaseTest):
    def test_a_treadmill_run_has_zones_and_effort(self):
        UserPreferences(self.conn).save_settings({"max_hr.general": 200})
        self.conn.execute("INSERT INTO activities (activity_id, type, start_time_local, duration_s) VALUES (1, 'treadmill_running', '2026-03-01 08:00:00', 600)")
        self.assertIsNone(server.workout_detail(self.conn, 1)["zones"])
        pull.save_download(self.conn, 1, fw.fit(*fw.records(601, heart_rate=150), fw.session(fw.RUNNING, fw.TREADMILL)), Counter())
        w = server.workout_detail(self.conn, 1)
        self.assertEqual((w["route"], w["zones"]["total_s"], w["effort"]["points"], w["effort"]["how"]), (None, 600, 30, "samples"))
        self.assertNotIn("grid", w["analysis"])

    def test_a_rides_power_is_shown_once_its_recalculated(self):
        self.conn.execute("INSERT INTO activities (activity_id, type, start_time_local, duration_s, distance_m) VALUES (1, 'road_biking', '2026-03-01 08:00:00', 300, 1660)")
        ride = fw.fit(*fw.records(300, position_lat=lambda i: 51 + i * 5e-5, position_long=0, altitude=20, cadence=90,
                                  power=lambda i: 200 if i % 2 else 0), fw.session(fw.CYCLING))
        pull.save_download(self.conn, 1, ride, Counter())
        sensors = server.workout_detail(self.conn, 1)["route"]["sensors"]
        self.assertEqual((sensors["power"]["avg"], sensors["cadence"]["unit"]), (100, "rpm"))


class AppleWithoutGps(unittest.TestCase):
    def points(self, sport="cycling", seconds=600, end=600.0, **streams):
        data = {"power": ([], [], []), "bike_cadence": ([], [], []), "cadence": ([], [], []), **streams}
        w = {"type": sport, "start_epoch": 0.0, "end_epoch": end, "seconds": seconds}
        return apple.sensor_points(w, ([-5.0, 0.0, 600.0, 1200.0, 1205.0], [1, 100, 120, 130, 140]), data)

    def test_readings_inside_the_workout(self):
        self.assertEqual(self.points(), [{"t": 0, "hr": 100}, {"t": 600, "hr": 120}])
        got = self.points(power=([0.0, 5.0], [1.0, 6.0], [150, 160]), bike_cadence=([5.0], [6.0], [90]), cadence=([5.0], [6.0], [99]))
        self.assertEqual(got[:2], [{"t": 0, "hr": 100, "power": 150}, {"t": 5, "power": 160, "cadence": 90}])
        self.assertEqual(len(self.points("running", power=([0.0], [1.0], [150]), bike_cadence=([5.0], [6.0], [90]))), 2)

    def test_a_workout_that_was_never_ended(self):
        self.assertEqual([p["t"] for p in self.points(end=99999.0)], [0, 600, 1200])
        for w in ({"type": "running"}, {"type": "running", "start_epoch": 0, "end_epoch": 5, "seconds": None}):
            self.assertEqual(apple.sensor_points(w, ([], []), {}), [])


if __name__ == "__main__":
    unittest.main()
