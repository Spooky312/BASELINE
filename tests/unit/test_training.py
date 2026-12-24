"""training.py: every rule on its own, at its limits, with answers worked out by hand."""
from __future__ import annotations

import math
import unittest
from datetime import date, timedelta

from common import ROOT  # noqa: F401 - keeps tests away from real data

from baseline.training import rules as t

MAX = {s: {"bpm": 200} for s in t.SPORTS}         # zones start at 100, 120, 140, 160 and 180


def session(sid, start="2026-03-01 08:00:00", minutes=60, kind="running", **extra):
    return {"id": sid, "type": kind, "start": start, "seconds": minutes * 60, **extra}


def scored(*sessions, choices=None, max_hr=MAX):
    return {s["id"]: s for s in t.score(list(sessions), max_hr, choices)}


class Sports(unittest.TestCase):
    def test_each_type_belongs_to_exactly_one_sport(self):
        for kind, want in (("running", "running"), ("treadmill_running", "running"), ("ultra_run", "running"), ("TRAIL_RUNNING", "running"),
                           ("road_biking", "cycling"), ("virtual_ride", "cycling"), ("hand_cycling", "cycling"), ("e_bike_fitness", "cycling"),
                           ("lap_swimming", "swimming"), ("open_water_swimming", "swimming"),
                           ("walking", "other"), ("hiking", "other"), ("strength_training", "other"), ("motorcycling_v2", "other"),
                           ("wheelchair_push_run", "other"), ("multi_sport", "other"), ("swimToBikeTransition_v2", "other"),
                           ("something_new", "other"), ("", "other"), (None, "other")):
            self.assertEqual(t.sport_of(kind), want, kind)
        types = [kind for group in t.SPORT_TYPES.values() for kind in group]
        self.assertEqual(len(types), len(set(types)))
        for special in (t.TOTALS_ONLY, t.INDOOR_DISTANCE):
            self.assertLessEqual(special, set(types))


class Effort(unittest.TestCase):
    def test_fixed_zones_at_their_edges(self):
        floors = t.effort_floors(200)
        for bpm, zone in ((99.9, 0), (100, 1), (119.9, 1), (120, 2), (140, 3), (160, 4), (179.9, 4), (180, 5), (230, 5)):
            self.assertEqual(t.zone_of(bpm, floors), zone, bpm)
        self.assertIsNone(t.effort_floors(None))

    def test_points(self):
        floors = t.effort_floors(200)
        self.assertEqual(t.session_effort({"90": 600, "130": 600, "185": 60}, 1, 1, floors), (25.0, "samples"))
        self.assertEqual(t.session_effort({}, 150, 3600, floors), (180.0, "average"))
        for nothing in ((None, None, 3600, floors), (None, 150, None, floors), ({"150": 60}, 150, 60, None)):
            self.assertEqual(t.session_effort(*nothing), (None, None))

    def test_people_with_very_different_maximums(self):
        """80 % of maximum is the same effort for an older beginner and a young professional."""
        for max_hr in (150, 175, 205):
            self.assertEqual(t.session_effort({str(max_hr * .8): 600}, None, None, t.effort_floors(max_hr))[0], 40)


class MaximumHeartRate(unittest.TestCase):
    def test_a_peak_must_be_held(self):
        self.assertEqual(t.held_peak({"230": 9.9, "185": 5, "180": 60}), 185)
        self.assertEqual(t.held_peak({"230": 10}), 230)
        for none in ({"150": 9}, {}, None):
            self.assertIsNone(t.held_peak(none))

    def test_one_bad_reading_is_ignored(self):
        self.assertEqual(t.reliable_peak([{"max_hr": m} for m in (231, 188, 183, 150)]), 188)
        self.assertEqual(t.reliable_peak([{"hist": {"190": 20}, "max_hr": 240}, {"max_hr": 185}]), 190)
        self.assertIsNone(t.reliable_peak([{"max_hr": 190}, {"max_hr": 184.9}]))
        self.assertIsNone(t.reliable_peak([{"max_hr": 190}]), "one workout isn't enough")
        self.assertIsNone(t.reliable_peak([{}, {"max_hr": None}]))

    def test_the_order_they_are_used_in(self):
        sessions = [{"max_hr": 180}, {"max_hr": 178}]
        both = t.max_hr_by_sport({"running": 190, "general": 188}, {"running": 1, "cycling": 185, "general": 1}, sessions)
        self.assertEqual([both[s]["bpm"] for s in t.SPORTS], [190, 185, 188, 188])
        self.assertEqual([both[s]["for_sport"] for s in t.SPORTS], [True, True, False, False])
        garmin = t.max_hr_by_sport({}, {"general": 187}, sessions)
        self.assertEqual({v["bpm"] for v in garmin.values()}, {187})
        only_run = t.max_hr_by_sport({}, {"running": 191}, sessions)
        self.assertEqual((only_run["swimming"]["bpm"], only_run["swimming"]["source"]), (191, "Garmin Connect (running)"))
        seen = t.max_hr_by_sport({}, {}, sessions)["cycling"]
        self.assertEqual((seen["bpm"], seen["estimated"]), (180, True))

    def test_nothing_known_means_nothing_guessed(self):
        none = t.max_hr_by_sport({}, {}, [{"max_hr": 180}])
        self.assertEqual({(v["bpm"], v["source"], v["estimated"]) for v in none.values()}, {(None, None, False)})


class LikelyMistakes(unittest.TestCase):
    def check(self, s, *others):
        return t.check_session(s, [s, *others])

    def test_left_running_at_the_gym(self):
        gym = {"kind": "strength_training", "avg_hr": 121}
        self.assertIsNone(self.check(session(1, minutes=240, **gym)), "exactly 4 hours is allowed")
        self.assertTrue(self.check(session(1, minutes=240.1, **gym))["left_out"])
        self.assertTrue(self.check(session(1, minutes=600, kind="yoga"))["left_out"], "with no heart rate at all, too")

    def test_long_training_is_never_punished(self):
        for s in (session(1, minutes=14 * 60, kind="ultra_run", meters=100_000, avg_hr=130),
                  session(1, minutes=13 * 60, kind="road_biking", meters=300_000),
                  session(1, minutes=24 * 60, kind="hiking")):
            with self.subTest(kind=s["type"]):
                self.assertFalse(self.check(s)["left_out"], "flagged, but still counted")
        self.assertIsNone(self.check(session(1, minutes=12 * 60, kind="hiking")), "exactly 12 hours")
        self.assertIsNone(self.check(session(1, minutes=14 * 60, kind="ultra_run", hist={"130": 50_000})))
        self.assertIsNone(self.check(session(1, minutes=8 * 60, kind="resort_skiing")))
        self.assertIsNone(self.check(session(1, minutes=300, kind="strength_training", hist={"100": 18_000})))

    def test_another_sport_during_it(self):
        climb, run = session(1, minutes=300, kind="mountaineering"), session(2, "2026-03-01 09:00:00", 30)
        self.assertTrue(self.check(climb, run)["left_out"])
        self.assertIsNone(self.check(climb, session(2, "2026-03-01 13:00:00", 30)), "starts as it ends")
        self.assertIsNone(self.check({**climb, "meters": 9000}, run), "it covered ground")
        self.assertIsNone(self.check(climb, session(2, "2026-03-01 09:00:00", 30, kind="mountaineering")))

    def test_a_multisport_is_counted_as_its_parts(self):
        tri = session(1, minutes=120, kind="multi_sport")
        swim, ride = session(2, minutes=30, kind="open_water_swimming"), session(3, "2026-03-01 08:32:00", 80, "cycling")
        self.assertTrue(self.check(tri, swim, ride)["left_out"])
        self.assertIsNone(self.check(tri), "only the parent was synced")
        self.assertIsNone(self.check(tri, session(4, "2026-03-01 12:00:00", 30)), "a different session that day")
        got = scored({**tri, "hist": {"150": 7200}}, {**swim, "hist": {"150": 1800}}, {**ride, "hist": {"150": 4800}})
        self.assertEqual((got[1]["points"], got[2]["points"], got[3]["points"]), (None, 90, 240))

    def test_unreadable_times(self):
        for bad in (session(1, start=None), session(1, start="soon"), session(1, minutes=0), {"id": 1, "type": None, "start": "2026-03-01 08:00:00"}):
            self.assertIsNone(self.check(bad))


class EachMinuteOnce(unittest.TestCase):
    def test_the_gym_session_left_running(self):
        """A 10-hour session with a run inside it added 1,200 points."""
        got = scored(session(1, "2026-03-01 18:56:10", 600, "strength_training", avg_hr=121),
                     session(2, "2026-03-01 20:23:10", 54, hist={"145": 3240}))
        self.assertEqual((got[1]["points"], got[1]["how"], got[1]["counted_s"]), (None, "left out", 0))
        self.assertEqual((got[2]["points"], got[2]["counted_s"]), (162, 3240))

    def test_the_gym_session_borrows_no_heart_rate_from_the_run_inside_it(self):
        """Reading samples for workouts without GPS would have brought the 10-hour bug back."""
        run = session(2, "2026-03-01 20:23:10", 54, hist={"145": 3240})
        for hist in ({"145": 3240}, {"145": 3240, "80": 30_000}):           # only during the run, or all along
            got = scored(session(1, "2026-03-01 18:56:10", 600, "strength_training", avg_hr=121, hist=hist), run)
            self.assertEqual((got[1]["how"], got[2]["points"]), ("left out", 162))

    def test_samples_must_cover_half_the_session(self):
        half, less = ({"150": secs} for secs in (1800, 1799))
        self.assertEqual((lambda s: (s["how"], s["points"]))(scored(session(1, hist=half, avg_hr=130))[1]), ("samples", 90))
        self.assertEqual((lambda s: (s["how"], s["points"]))(scored(session(1, hist=less, avg_hr=130))[1]), ("average", 120))
        self.assertEqual(scored(session(1, hist=less))[1]["how"], "no heart rate")
        long = session(1, minutes=600, kind="yoga", hist={"150": 3600})
        self.assertEqual(scored(long)[1]["how"], "left out", "a few samples don't make it look real")

    def test_the_person_has_the_last_word(self):
        gym = session(1, minutes=600, kind="strength_training", avg_hr=121)
        self.assertEqual(scored(gym, choices={1: "include"})[1]["points"], 1200)
        run = session(2, hist={"150": 3600})
        self.assertEqual(scored(run, choices={2: "exclude"})[2]["how"], "left out")
        self.assertEqual(scored(run, choices={})[2]["points"], 180)

    def test_part_of_one_overlaps(self):
        got = scored(session(1, minutes=60, kind="other", avg_hr=150), session(2, "2026-03-01 08:45:00", 30, hist={"150": 1800}))
        self.assertEqual((got[1]["counted_s"], got[1]["points"], got[2]["points"]), (2700, 135, 90))

    def test_without_samples_the_shorter_one_comes_first(self):
        got = scored(session(1, minutes=60, avg_hr=150), session(2, "2026-03-01 08:20:00", 10, "cycling", avg_hr=170))
        self.assertEqual((got[1]["counted_s"], got[2]["counted_s"]), (3000, 600))

    def test_three_at_once_and_identical_ones(self):
        got = scored(session(1, minutes=60), session(2, "2026-03-01 08:30:00", 60), session(3, "2026-03-01 08:15:00", 60))
        self.assertEqual(sum(s["counted_s"] for s in got.values()), 90 * 60)
        same = scored(session(1), session(2))
        self.assertEqual(sorted(s["counted_s"] for s in same.values()), [0, 3600])

    def test_over_midnight_and_back_to_back(self):
        got = scored(session(1, "2026-03-01 23:30:00", 60), session(2, "2026-03-02 00:00:00", 60))
        self.assertEqual(sum(s["counted_s"] for s in got.values()), 90 * 60)
        got = scored(session(1, minutes=60), session(2, "2026-03-01 09:00:00", 60))
        self.assertEqual([s["counted_s"] for s in got.values()], [3600, 3600])

    def test_a_long_session_is_compared_with_everything_during_it(self):
        ultra = session(1, minutes=20 * 60, kind="ultra_run", meters=150_000)
        got = scored(ultra, session(2, "2026-03-02 02:00:00", 60, "walking", hist={"110": 3600}))
        self.assertEqual((got[1]["counted_s"], got[2]["counted_s"]), (19 * 3600, 3600))

    def test_missing_times_dont_stop_it(self):
        got = scored(session(1, start=None, minutes=10, hist={"150": 600}), {"id": 2, "type": "running", "start": "2026-03-01 08:00:00"})
        self.assertEqual((got[1]["points"], got[2]["how"]), (30, "no heart rate"))
        self.assertEqual(t.score([], MAX), [])

    def test_a_sports_own_maximum_is_used(self):
        max_hr = {**MAX, "swimming": {"bpm": 160}}
        got = scored(session(1, minutes=10, kind="lap_swimming", hist={"144": 600}),
                     session(2, "2026-03-02 08:00:00", 10, hist={"144": 600}), max_hr=max_hr)
        self.assertEqual((got[1]["points"], got[2]["points"], got[1]["max_hr_used"]), (50, 30, 160))
        unknown = scored(session(1, hist={"150": 600}), max_hr={"running": {"bpm": None}})
        self.assertEqual((unknown[1]["points"], unknown[1]["how"], unknown[1]["counted_s"]), (None, "no heart rate", 3600))


class Load(unittest.TestCase):
    END = date(2026, 3, 10)

    def test_by_hand(self):
        a, b, c = t.load_series({"running": {"2026-03-08": 84}}, self.END)
        self.assertEqual((a["fitness"], a["fatigue"], a["form"], a["load"]), (2, 12, 0, 84))
        self.assertEqual((b["fitness"], b["fatigue"], b["form"]), (round(2 * 41 / 42, 2), round(12 * 6 / 7, 2), -10))
        self.assertAlmostEqual(c["form"], 2 * 41 / 42 - 12 * 6 / 7, places=2)

    def test_balance_is_from_before_todays_training(self):
        quiet, hard = (t.load_series({"running": {"2026-03-01": 100, "2026-03-10": pts}}, self.END)[-1] for pts in (0, 500))
        self.assertEqual(quiet["form"], hard["form"])
        self.assertGreater(hard["fatigue"], quiet["fatigue"])

    def test_sports_add_up_to_the_total_every_day(self):
        points = {s: {(date(2026, 1, 1) + timedelta(days=i)).isoformat(): (i * 37 + k * 53) % 290 / 3
                      for i in range(k, 60, k + 2)} for k, s in enumerate(t.SPORTS)}
        for day in t.load_series(points, self.END):
            for key in ("load", "fitness", "fatigue"):
                self.assertAlmostEqual(sum(v[key] for v in day["by_sport"].values()), day[key], delta=.21 if key == "load" else .03)

    def test_one_sport_matches_its_part_of_the_total(self):
        points = {"running": {"2026-02-01": 90}, "cycling": {"2026-01-20": 200}}
        alone = t.load_series(points, self.END, ("running",))
        self.assertEqual(alone[0]["date"], "2026-02-01")
        self.assertEqual(alone[-1]["fitness"], t.load_series(points, self.END)[-1]["by_sport"]["running"]["fitness"])

    def test_eighty_four_days_holds_most_of_a_steady_load(self):
        days = {(date(2026, 1, 1) + timedelta(days=i)).isoformat(): 100 for i in range(84)}
        self.assertAlmostEqual(t.load_series({"running": days}, date(2026, 3, 25))[-1]["fitness"], 100 * (1 - (41 / 42) ** 84), places=2)

    def test_nothing_yet(self):
        self.assertEqual(t.load_series({}, self.END), [])
        self.assertEqual(t.load_series(t.daily_points([]), self.END), [])

    def test_daily_points(self):
        got = t.daily_points(list(scored(session(1, minutes=10, hist={"150": 600}), session(2, "2026-03-01 19:00:00", 10, hist={"150": 600}),
                                         session(3, "2026-03-02 08:00:00", kind="walking")).values()))
        self.assertEqual((dict(got["running"]), dict(got["other"])), ({"2026-03-01": 60}, {}))


class Acwr(unittest.TestCase):
    END = date(2026, 3, 28)

    def day(self, ago):
        return (self.END - timedelta(days=ago)).isoformat()

    def points(self, amounts, unknown=(), first=27):
        return t.acwr({self.day(ago): v for ago, v in amounts.items()}, {self.day(ago) for ago in unknown}, self.day(first), self.END)

    def test_by_hand(self):
        point, = self.points({0: 10, 6: 5, 7: 12, 27: 18})
        self.assertEqual(point, {"date": "2026-03-28", "value": 1.5, "week": 15, "usual": 10})

    def test_the_two_periods_never_overlap(self):
        for ago, week, usual in ((0, 110, 10), (6, 110, 10), (7, 10, 43.3), (27, 10, 43.3)):
            amounts = {0: 10, 7: 30}
            amounts[ago] = amounts.get(ago, 0) + 100
            point, = self.points(amounts)
            self.assertEqual((point["week"], point["usual"]), (week, usual), ago)

    def test_it_needs_twenty_eight_days(self):
        for first, shown in ((27, 1), (26, 0)):
            self.assertEqual(len(self.points({0: 10, 10: 10}, first=first)), shown)
        self.assertEqual(len(self.points({ago: 10 for ago in range(40)}, first=39)), 13, "one for each full day since")

    def test_nothing_in_the_earlier_weeks_cant_be_divided_by(self):
        self.assertEqual(self.points({0: 10, 6: 10}), [])
        self.assertEqual(self.points({7: 10})[0]["value"], 0, "but a week off is a real 0")

    def test_a_workout_with_no_value_means_unknown(self):
        for ago in (0, 27):
            self.assertEqual(self.points({0: 10, 10: 10}, unknown=[ago]), [], ago)
        self.assertEqual(len(self.points({0: 10, 10: 10}, unknown=[28], first=28)), 1, "older ones don't matter: only the 28 days do")

    def test_any_amount_of_training_uses_the_same_sum(self):
        for scale in (.1, 1, 50):
            self.assertEqual(self.points({0: 10 * scale, 10: 30 * scale})[0]["value"], 1)


class StillBuilding(unittest.TestCase):
    @staticmethod
    def rows(*days):
        return [{"start": d, "points": p, "how": "samples" if p is not None else "no heart rate"} for d, p in days]

    def test_the_first_eighty_four_days(self):
        self.assertEqual(t.building(self.rows(("2026-01-01", 50), ("2026-01-05", 0))), [{"from": "2026-01-01", "until": "2026-03-25"}])
        self.assertEqual(t.building(self.rows(("2026-01-01", None))), [])

    def test_a_real_break_isnt_missing_data(self):
        self.assertEqual(len(t.building(self.rows(("2026-01-01", 50), ("2026-04-01", 50)))), 1)

    def test_six_weeks_of_workouts_without_heart_rate_starts_again(self):
        def starts(back):
            return [b["from"] for b in t.building(self.rows(("2026-01-01", 50), ("2026-01-20", None), (back, 50)))]

        self.assertEqual(starts("2026-02-11"), ["2026-01-01"])                       # 41 days
        self.assertEqual(starts("2026-02-12"), ["2026-01-01", "2026-02-12"])         # 42 days

    def test_coverage_counts_every_session_once(self):
        got = t.coverage(list(scored(session(1, minutes=10, hist={"150": 600}), session(2, "2026-03-02 08:00:00", avg_hr=150), session(3, "2026-03-03 08:00:00"),
                                     session(4, "2026-03-04 08:00:00", 600, "yoga")).values()))
        self.assertEqual(got, {"sessions": 4, "samples": 1, "average": 1, "none": 1, "left_out": 1})


class WhatPeopleTellUs(unittest.TestCase):
    def test_notes(self):
        self.assertEqual(t.clean_note({"effort": "race", "counting": "auto", "other": 1}), {"effort": "race", "counting": None})
        self.assertEqual(t.clean_note({"effort": None}), {"effort": None})
        self.assertEqual(t.clean_note({"official_distance_m": 5000, "official_seconds": 1500}),
                         {"official_distance_m": 5000, "official_seconds": 1500})
        self.assertEqual(t.clean_note({"official_distance_m": None, "official_seconds": None}),
                         {"official_distance_m": None, "official_seconds": None})

    def test_bad_notes_are_explained(self):
        for bad in ({}, {"effort": "fast"}, {"effort": ["race"]}, {"counting": None}, {"official_distance_m": 5000},
                    {"official_distance_m": 5000, "official_seconds": None}, {"official_seconds": 60},
                    *({"official_distance_m": d, "official_seconds": 1500} for d in (24.9, 1_000_001, "5000", True, math.nan, math.inf, -1, [])),
                    *({"official_distance_m": 5000, "official_seconds": s} for s in (4.9, 0, 14 * 86400 + 1))):
            with self.subTest(body=str(bad)), self.assertRaises(ValueError) as e:
                t.clean_note(bad)
            self.assertTrue(str(e.exception))

    def test_settings(self):
        self.assertEqual(t.clean_settings({"units": "imperial", "max_hr": {"swimming": 80, "running": 250, "general": None}}),
                         {"units": "imperial", "max_hr.swimming": 80, "max_hr.running": 250, "max_hr.general": None})
        for bad in ({}, {"units": "stone"}, {"max_hr": {}}, {"max_hr": 190}, {"max_hr": {"rowing": 190}}, {"max_hr": {"running": 79}},
                    {"max_hr": {"running": 251}}, {"max_hr": {"running": "190"}}, {"max_hr": {"running": False}}):
            with self.subTest(body=str(bad)), self.assertRaises(ValueError):
                t.clean_settings(bad)


if __name__ == "__main__":
    unittest.main()
