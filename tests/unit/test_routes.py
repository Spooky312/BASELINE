"""routes.py: reading GPS files and the numbers worked out from them."""
from __future__ import annotations

import json
import math
import sys
import types
import unittest
from datetime import datetime, timezone
from unittest import mock

from common import DatabaseTest

from baseline.training import routes

METRE = 1 / 111195.0                                          # degrees of latitude


def straight(n=601, speed=3.0, step=5.0, **extra) -> list[dict]:
    """Due north at a steady speed, with a point every `step` seconds."""
    return [{"lat": 51 + i * speed * step * METRE, "lon": 0.0, "t": 1000.0 + i * step, "ele": 50.0, **extra} for i in range(n)]


class Gpx(unittest.TestCase):
    def test_reads_every_sensor_in_any_namespace(self):
        data = (b'<gpx xmlns="http://www.topografix.com/GPX/1/1" xmlns:x="urn:x"><trk><trkseg>'
                b'<trkpt lat="51.5" lon="-0.1"><ele>12.5</ele><time>2026-03-01T00:00:00Z</time><extensions>'
                b'<x:speed>2.5</x:speed><x:hr>140</x:hr><x:cad>85</x:cad><x:PowerInWatts>210</x:PowerInWatts>'
                b'</extensions></trkpt></trkseg></trk></gpx>')
        self.assertEqual(routes.parse_gpx(data), [{"lat": 51.5, "lon": -0.1, "ele": 12.5, "t": 1772323200.0, "speed": 2.5,
                                                   "hr": 140.0, "cadence": 85.0, "power": 210.0}])

    def test_bad_points_and_values_are_skipped(self):
        data = (b'<gpx><trkpt lon="1"/><trkpt lat="x" lon="1"/><trkpt lat="1" lon="2"><ele>high</ele>'
                b'<time>noon</time><hr></hr></trkpt><wpt lat="9" lon="9"/></gpx>')
        points = routes.parse_gpx(data)
        self.assertEqual([(p["lat"], p["lon"], p["ele"], p["t"], p["hr"]) for p in points], [(1, 2, None, None, None)])


class Fit(unittest.TestCase):
    """Real FIT files are binary, so this stands in for the decoder, not for our code."""

    def parse(self, sport, *records):
        class Message:
            def __init__(self, name, **fields):
                self.name, self.fields = name, fields

            def has_field(self, name):
                return name in self.fields

            def get_value(self, name):
                return self.fields[name]

        class Reader(list):
            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

        frames = [object(), Message("session", sport=sport), *(Message("record", **r) for r in records)]
        fake = types.SimpleNamespace(FitReader=lambda _: Reader(frames), FitDataMessage=Message)
        with mock.patch.dict(sys.modules, fitdecode=fake):
            return routes.parse_fit(b"")

    def test_units(self):
        when = datetime(2026, 3, 1, tzinfo=timezone.utc)
        p, = self.parse("cycling", dict(position_lat=2**30, position_long=-(2**30), timestamp=when, altitude=10,
                                        enhanced_altitude=12, speed=3, heart_rate=150, cadence=80, fractional_cadence=0.5,
                                        power=250, step_length=1100, stance_time=240, vertical_oscillation=85))
        self.assertEqual(p, {"lat": 90.0, "lon": -90.0, "ele": 12, "t": 1772323200.0, "speed": 3, "hr": 150, "cadence": 80.5,
                             "power": 250, "stride": 1.1, "gct": 240, "vosc": 8.5})

    def test_running_cadence_counts_both_feet(self):
        self.assertEqual([p["cadence"] for p in self.parse("running", {"cadence": 85}, {})], [170, None])

    def test_treadmill_has_no_position(self):
        p, = self.parse("running", {"heart_rate": 150})
        self.assertIsNone(p["lat"])
        self.assertIsNone(routes.process_track([p, p]))


class Maths(unittest.TestCase):
    def test_distance(self):
        degree = math.pi * 6371008.8 / 180
        self.assertAlmostEqual(routes._haversine((0, 0), (1, 0)), degree, places=3)
        self.assertAlmostEqual(routes._haversine((0, 179.5), (0, -179.5)), degree, places=3)   # across the date line
        self.assertEqual(routes._haversine((51, 0), (51, 0)), 0)

    def test_smooth_and_sample(self):
        self.assertEqual(routes._smooth([1, None, 3], 3), [1, 2, 3])
        self.assertEqual(routes._smooth([None, None], 3), [None, None])
        self.assertEqual(routes._sample(3, 10), [0, 1, 2])
        picked = routes._sample(5000, 240)
        self.assertEqual((picked[0], picked[-1], len(picked)), (0, 4999, 240))

    def test_grade_cost(self):
        self.assertEqual(routes.grade_cost(0), 1)
        self.assertGreater(routes.grade_cost(.2), routes.grade_cost(.1))
        self.assertLess(routes.grade_cost(-.1), 1)
        self.assertEqual(routes.grade_cost(5), routes.grade_cost(.45))   # no wilder than the study measured

    def test_best_effort_finds_the_fast_part(self):
        dist, t = [0.0], [0.0]
        for i in range(400):
            dist.append(dist[-1] + 10)
            t.append(t[-1] + (2 if 100 <= i < 200 else 4))
        efforts = {e["name"]: e for e in routes.best_efforts(dist, t)}
        self.assertEqual((efforts["1K"]["seconds"], efforts["1K"]["start_m"], efforts["1K"]["end_m"]), (200, 1000, 2000))
        self.assertNotIn("5K", efforts)
        self.assertEqual(routes.best_efforts([0, 100], [0, 10]), [])


class Tracks(unittest.TestCase):
    def test_nothing_to_draw(self):
        for points in ([], straight(1), [{"lat": None, "lon": 1}, {"lat": 91, "lon": 0}, {"lat": 0, "lon": 181}]):
            self.assertIsNone(routes.process_track(points))

    def test_steady_run(self):
        r = routes.process_track(straight(hr=150.0))
        self.assertAlmostEqual(r["distance_m"], 9000, delta=5)
        self.assertEqual((r["elapsed_s"], r["moving_s"], r["gain_m"], r["has_hr"]), (3000, 3000, 0, 1))
        self.assertAlmostEqual(sum(s["metres"] for s in r["splits"]), r["distance_m"], delta=1)
        self.assertAlmostEqual(sum(s["seconds"] for s in r["splits"]), 3000, delta=1)
        for s in r["splits"]:
            self.assertAlmostEqual(s["pace"], 333.3, delta=1)
            self.assertAlmostEqual(s["gap"], s["pace"], delta=.5)
            self.assertEqual(s["hr"], 150)
        self.assertEqual(r["hr_hist"], {"150": 3000.0})

    def test_output_stays_small_and_keeps_both_ends(self):
        points = straight(6000)
        r = routes.process_track(points)
        self.assertEqual(r["n_points"], 6000)
        for key, limit in (("track", routes.MAX_TRACK_POINTS), ("thumb", routes.THUMB_POINTS), ("series", routes.SERIES_POINTS)):
            self.assertLessEqual(len(r[key]), limit, key)
        for i in (0, -1):
            self.assertAlmostEqual(r["track"][i][0], points[i]["lat"], places=5)
        (south, west), (north, east) = r["bounds"]
        self.assertTrue(all(south - 1e-6 <= p[0] <= north + 1e-6 and west <= p[1] <= east for p in r["track"]))
        json.dumps(r)

    def test_points_out_of_order_are_sorted(self):
        points = straight(100)
        self.assertEqual(routes.process_track(points[::-1])["distance_m"], routes.process_track(points)["distance_m"])

    def test_without_times_theres_a_map_but_no_pace(self):
        r = routes.process_track([{**p, "t": None} for p in straight(200)])
        self.assertGreater(r["distance_m"], 2000)
        self.assertEqual((r["elapsed_s"], r["moving_s"], r["splits"], r["efforts"], r["gap_pace"]), (None, None, [], [], None))

    def test_altitude_jitter_isnt_climbing(self):
        points = straight(300)
        for i, p in enumerate(points):
            p["ele"] = 50 + (0.8 if i % 2 else -0.8)
        r = routes.process_track(points)
        self.assertEqual((r["gain_m"], r["loss_m"]), (0, 0))

    def test_sensors_need_ten_readings(self):
        points = straight(50)
        for p in points[:9]:
            p["power"] = 200
        for p in points[:10]:
            p["cadence"] = 170
        sensors = routes.process_track(points)["sensors"]
        self.assertEqual(list(sensors), ["cadence"])
        self.assertEqual((sensors["cadence"]["avg"], sensors["cadence"]["coverage"]), (170, 20))


class StoringRoutes(DatabaseTest):
    def test_empty_marker_then_a_real_track(self):
        track = routes.process_track(straight(50))
        self.assertTrue(routes.store_route(self.conn, 1, "garmin", None, None, "2026-01-02"))
        self.assertFalse(routes.store_route(self.conn, 1, "garmin", None, None, "2026-01-03"))
        self.assertTrue(routes.store_route(self.conn, 1, "garmin", "a.fit", track, "2026-01-03"))
        self.assertFalse(routes.store_route(self.conn, 1, "garmin", "old.fit", track, "2026-01-01"))
        self.assertEqual(self.one("SELECT file, n_points FROM routes"), ("a.fit", 50))

    def test_old_table_gains_columns(self):
        self.conn.executescript("DROP TABLE routes; CREATE TABLE routes (activity_id INTEGER PRIMARY KEY);")
        routes.migrate(self.conn)
        routes.migrate(self.conn)
        self.assertIn("gap_pace", {r[1] for r in self.conn.execute("PRAGMA table_info(routes)")})


if __name__ == "__main__":
    unittest.main()
