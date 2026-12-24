"""running.py: every rule just below, exactly at and just above its limit."""
from __future__ import annotations

import unittest
from datetime import date, timedelta

from common import ROOT  # noqa: F401 - keeps tests away from real data
from test_metrics import TODAY, context, graph, session

from baseline.training import metrics
from baseline.training import running as r

OK = {"kind": "ok", "distance_off": False}
NAMES = [name for name, _ in r.TARGETS]


def race(ago=10, metres=5000.0, seconds=1500, effort="race", official=True, **extra):
    note = {"effort": effort, "official_distance_m": metres if official else None, "official_seconds": seconds if official else None}
    return session(ago, seconds / 60, metres, note=note, **{"gps": OK, **extra})


def training_run(ago=10, *efforts, **extra):
    return session(ago, 60, 10_000.0, **{"gps": OK, **extra},
                   efforts=[{"name": f"{m:g}", "metres": m, "seconds": s} for m, s in efforts])


def times(*sessions, today=TODAY):
    return {e["target"]: e for e in r.race_times(sorted(sessions, key=lambda s: s["start"]), today)}


class RaceTimes(unittest.TestCase):
    def test_the_worked_example(self):
        got = times(race())
        self.assertEqual([got[n]["state"] for n in NAMES], ["ok", "reliable", "rough", "not_enough"])
        self.assertEqual((got["5K"]["kind"], got["5K"]["seconds"]), ("result", 1500))
        self.assertEqual([got["10K"][k] for k in ("seconds", "low", "high")], [3149, 3106, 3171])              # 52:29, 51:46-52:51
        self.assertEqual([got["Half marathon"][k] for k in ("seconds", "low", "high")], [7000, 6802, 7102])    # 1:56:40
        self.assertIsNone(got["Marathon"]["seconds"], "never a number when there isn't enough data")
        self.assertEqual(got["Marathon"]["needs_m"], 9377)

    def test_people_at_every_speed(self):
        for seconds, want in ((780, 1638), (1500, 3149), (2700, 5668)):              # about 13:00, 25:00 and 45:00 for 5K
            self.assertEqual(times(race(seconds=seconds))["10K"]["seconds"], want)
        slow = times(race(metres=10_000.0, seconds=6000))
        self.assertEqual((slow["Half marathon"]["state"], "longer than this formula" in slow["Half marathon"]["reason"]), ("reliable", False))
        slower = times(race(metres=10_000.0, seconds=6300))["Half marathon"]
        self.assertEqual((slower["state"], "longer than this formula" in slower["reason"]), ("rough", True))

    def test_the_marathon_is_never_more_than_rough(self):
        got = times(race(metres=21_097.5, seconds=5400))["Marathon"]
        self.assertEqual(got["state"], "rough")
        self.assertIn("10:09", got["reason"])
        self.assertEqual(times(race(metres=42_195.0, seconds=11_000))["Marathon"]["kind"], "result", "unless it's a real result")

    def test_how_far_an_effort_reaches(self):
        for target, name in ((10_000.0, "10K"), (21_097.5, "Half marathon"), (42_195.0, "Marathon")):
            for metres, enough in ((target / 4.5 + .01, True), (target / 4.5 - .01, False)):
                got = times(race(metres=metres, seconds=metres * .3))[name]
                self.assertEqual(got["state"] != "not_enough", enough, (name, metres))
        for metres, enough in ((5000 * 4.5 - .1, True), (5000 * 4.5 + .1, False)):
            self.assertEqual(times(race(metres=metres, seconds=6000))["5K"]["state"] != "not_enough", enough)

    def test_exactly_on_a_limit_is_inside_it(self):
        for metres, name in ((10_000 / 4.5, "10K"), (5000 * 4.5, "5K")):
            self.assertNotEqual(times(race(metres=metres, seconds=metres * .3))[name]["state"], "not_enough", metres)
        for metres in (10_000 / 2.2, 10_000 / .45):
            self.assertEqual(times(race(metres=metres, seconds=metres * .3))["10K"]["state"], "reliable", metres)

    def test_how_close_is_more_reliable(self):
        for metres, state in ((10_000 / 2.2 + .01, "reliable"), (10_000 / 2.2 - .01, "rough"),
                              (10_000 / .45 - .1, "reliable"), (10_000 / .45 + .1, "rough")):
            self.assertEqual(times(race(metres=metres, seconds=metres * .3))["10K"]["state"], state, metres)

    def test_the_shortest_and_longest_efforts(self):
        for metres, seconds, ok in ((1600, 400, True), (1599.9, 400, False), (1600, 210, True), (1600, 209.9, False),
                                    (20_000, 13_800, True), (20_000, 13_801, False), (None, 400, False), (5000, 0, False)):
            self.assertEqual(r.usable(metres, seconds), ok, (metres, seconds))

    def test_a_training_run_is_rough_however_close_it_is(self):
        got = times(training_run(10, (5000.0, 1600), (1609.34, 470), (1000.0, 200)))
        self.assertEqual([got[n]["state"] for n in NAMES], ["rough", "rough", "rough", "not_enough"])
        self.assertIn("you may be faster", got["5K"]["reason"])
        self.assertEqual(got["5K"]["seconds"], round(r.predict(470, 1609.34, 5000)), "the fastest suitable effort is used")

    def test_sixteen_weeks(self):
        for ago, used in ((112, True), (113, False)):
            self.assertEqual(times(race(ago))["10K"]["state"] != "not_enough", used, ago)
        self.assertEqual(times(race(100))["10K"]["expires"], (TODAY + timedelta(days=12)).isoformat())
        self.assertEqual(times(race(-1))["10K"]["state"], "not_enough", "nothing from the future")

    def test_a_marked_effort_comes_before_a_faster_training_run(self):
        mark, newer, older = race(20), training_run(5, (5000.0, 1400)), training_run(30, (5000.0, 1400))
        got = times(mark, newer)["10K"]
        self.assertEqual((got["seconds"], got["state"], got["hint"]), (3149, "reliable", "A newer training run suggests you could be faster now."))
        self.assertNotIn("hint", times(mark, older)["10K"])
        self.assertNotIn("hint", times(mark, training_run(5, (5000.0, 1500)))["10K"], "exactly as fast isn't faster")

    def test_the_closest_marked_effort_then_the_newest(self):
        five, fifteen = race(30, id=1), race(40, 15_000.0, 5000, id=2)
        self.assertEqual(times(five, fifteen)["10K"]["source"]["id"], 2)
        self.assertEqual(times(five, race(10, seconds=1600, id=3))["10K"]["source"]["id"], 3)
        self.assertEqual(times(race(10, 20_000.0, 6500, id=4), five)["10K"]["source"]["id"], 4,
                         "twice and half as far are equally close, so it's the newest")

    def test_a_result_within_one_percent_of_the_distance(self):
        for metres, kind in ((5050.0, "result"), (5051.0, "estimate"), (4950.0, "result"), (4949.0, "estimate")):
            self.assertEqual(times(race(metres=metres))["5K"]["kind"], kind, metres)
        self.assertEqual(times(race(20, seconds=1450), race(10))["5K"]["seconds"], 1450, "the best recent result")

    def test_what_gps_can_be_trusted(self):
        for extra, ok in (({}, True), ({"gps": None}, False), ({"gps": {"kind": "partial"}}, False), ({"gps": {**OK, "distance_off": True}}, False),
                          ({"indoor": True}, False), ({"kind": "canicross"}, False)):
            with self.subTest(**extra):
                self.assertEqual(times(race(official=False, **extra))["10K"]["state"] != "not_enough", ok)
                self.assertEqual(times(training_run(10, (5000.0, 1500), **extra))["10K"]["state"] != "not_enough", ok)
                self.assertEqual(times(race(**extra))["10K"]["state"], "reliable", "an official result doesn't need GPS")

    def test_marks(self):
        for effort, state in (("race", "reliable"), ("all_out", "reliable"), ("test", "reliable"), (None, "not_enough")):
            self.assertEqual(times(race(effort=effort))["10K"]["state"], state, effort)
        self.assertEqual(times(race(official=False, metres=None))["10K"]["state"], "not_enough")
        self.assertEqual(times(training_run(10, (5000.0, 1500), included=False))["10K"]["state"], "not_enough")

    def test_history_only_changes_when_the_estimate_does(self):
        runs = [training_run(60, (5000.0, 1600)), training_run(50, (5000.0, 1700)), race(40), training_run(5, (5000.0, 1650))]
        points = [p for p in r.race_time_history(runs, TODAY) if p["group"] == "10K"]
        self.assertEqual([(p["state"], p["value"]) for p in points], [("rough", round(r.predict(1600, 5000, 10_000))), ("reliable", 3149)])
        self.assertEqual(points[-1]["value"], times(*runs)["10K"]["seconds"])
        self.assertEqual(r.race_time_history([], TODAY), [])

    def test_every_runner_sees_it(self):
        got = graph("race_times", context(session()))
        self.assertEqual((got["state"], [e["state"] for e in got["rows"]], got["groups"]), ("ok", ["not_enough"] * 4, NAMES))
        self.assertTrue(all(e["reason"] and e["needs_m"] >= 1600 for e in got["rows"]))
        for sport in ("cycling", "swimming", "other"):
            self.assertIsNone(metrics.find("race_times", sport), "there's no reliable method for other sports")


class BestEfforts(unittest.TestCase):
    def test_fastest_ever_and_recently(self):
        rows, points = r.best_efforts([training_run(200, (5000.0, 1400)), training_run(10, (5000.0, 1500), (1000.0, 250)),
                                       training_run(5, (1000.0, 100), gps={**OK, "distance_off": True})], TODAY)
        self.assertEqual([(x["target"], x["seconds"], x["recent"]["seconds"]) for x in rows], [("1000", 250, 250), ("5000", 1400, 1500)])
        self.assertEqual(len(points), 3, "GPS that measured long isn't a record")
        self.assertIsNone(r.best_efforts([training_run(200, (5000.0, 1400))], TODAY)[0][0]["recent"])
        self.assertIsNone(graph("best_efforts", context(session())))


class CriticalSpeed(unittest.TestCase):
    @staticmethod
    def fast(ago=10, **efforts):
        return session(ago, 30, 6000.0, gps=OK, hill_efforts={k[1:]: v for k, v in efforts.items()})

    def speed(self, *runs):
        return r.critical_speed(list(runs), TODAY)

    def test_by_hand(self):
        # 400 in 1:30, 800 in 3:15 and 5,000 in 25:00
        t, d = (90 + 195 + 1500) / 3, 6200 / 3
        pairs = [(90, 400), (195, 800), (1500, 5000)]
        want = sum((x - t) * (y - d) for x, y in pairs) / sum((x - t) ** 2 for x, _ in pairs)
        got = self.speed(self.fast(d400=90, d800=195, d5000=1500))
        self.assertEqual((got["value"], got["state"]), (round(1000 / want, 1), "rough"))
        self.assertEqual(got["value"], 308.3)          # slope 4,003,000 / 1,234,050 = 3.244 m/s

    def test_it_is_never_more_than_rough(self):
        runs = [self.fast(20, d400=90), self.fast(15, d800=195), self.fast(10, d5000=1500)]
        for s in runs:
            s["note"] = {"effort": "all_out"}
        got = self.speed(*runs)
        self.assertEqual((got["state"], [u["distance"] for u in got["used"]]), ("rough", [400, 800, 5000]))
        self.assertIn("experimental", got["reason"])

    def test_it_needs_all_three_and_the_fastest_is_used(self):
        for missing in ("d400", "d800", "d5000"):
            efforts = {k: v for k, v in {"d400": 90, "d800": 195, "d5000": 1500}.items() if k != missing}
            self.assertEqual(self.speed(self.fast(**efforts))["state"], "not_enough", missing)
        got = self.speed(self.fast(20, d400=90, d800=195, d5000=1500), self.fast(5, d400=100, d800=190, d5000=1600))
        self.assertEqual([u["seconds"] for u in got["used"]], [90, 190, 1500])

    def test_a_longer_effort_must_be_slower(self):
        steady = self.speed(self.fast(d400=120, d800=240, d5000=1500))
        self.assertEqual((steady["state"], steady["value"]), ("not_enough", None), "every training run at one pace")

    def test_what_can_be_used(self):
        good = dict(d400=90, d800=195, d5000=1500)
        for ago, state in ((112, "rough"), (113, "not_enough")):
            self.assertEqual(self.speed(self.fast(ago, **good))["state"], state, ago)
        for bad in ({"indoor": True}, {"gps": {**OK, "distance_off": True}}, {"included": False}, {"type": "canicross"}):
            self.assertEqual(self.speed({**self.fast(**good), **bad})["state"], "not_enough", bad)

    def test_on_the_page(self):
        got = graph("critical_speed", context(self.fast(30, d400=95, d800=200, d5000=1600), self.fast(d400=90, d800=195, d5000=1500)))
        self.assertEqual((len(got["points"]), got["rows"][0]["value"], got["section"]), (2, got["points"][-1]["value"], "Advanced"))
        self.assertIsNone(graph("critical_speed", context(session(indoor=True))))
        how = str(metrics.describe(metrics.find("critical_speed", "running")))
        for words in ("experimental", "always rough", "isn't used to predict your race times", "couldn't check that study's exact hill"):
            self.assertIn(words, " ".join(how.split()))
        self.assertIsNone(metrics.find("critical_power", "cycling"), "its method couldn't be checked, so it isn't included")


class LongRuns(unittest.TestCase):
    def value(self, *runs):
        got = r.long_runs(list(runs))
        return got[-1]["value"] if got and got[-1]["date"] == TODAY.isoformat() else None

    def test_compared_with_the_longest_of_the_thirty_days_before(self):
        start = session(60, metres=20_000.0)
        self.assertEqual(self.value(start, session(20, metres=8000.0), session(10, metres=10_000.0), session(0, metres=11_000.0)), 10)
        self.assertEqual(self.value(start, session(10, metres=10_000.0), session(0, metres=5000.0)), -50)
        self.assertEqual(self.value(start, session(30, metres=10_000.0), session(0, metres=11_001.0)), 10)
        self.assertIsNone(self.value(start, session(31, metres=10_000.0), session(0)), "day 31 is too long ago")

    def test_it_needs_thirty_days_of_history(self):
        for ago, ok in ((30, True), (29, False)):
            self.assertEqual(self.value(session(ago, metres=5000.0), session(0, metres=6000.0)), 20 if ok else None)

    def test_a_missing_distance_means_unknown(self):
        self.assertIsNone(self.value(session(40), session(10), session(5, metres=None), session(0)))
        self.assertIsNone(self.value(session(40), session(10), session(0, metres=None)))

    def test_an_earlier_run_the_same_day_counts(self):
        morning = session(0, metres=10_000.0, id=1)
        evening = {**session(0, metres=12_000.0, id=2), "start": f"{TODAY} 18:00:00"}
        self.assertEqual([p["value"] for p in r.long_runs([evening, session(40), session(10, metres=8000.0), morning])], [60, 25, 20])

    def test_what_a_new_runner_sees(self):
        got = graph("long_run", context(session(12)))
        self.assertEqual((got["state"], got["progress"]), ("not_enough", {"have": 12, "need": 30}))
        self.assertIsNone(graph("long_run", context(session(40, metres=None))))
        self.assertIn("30 days before", graph("long_run", context(session(80)))["reason"], "coming back after a break")

    def test_it_isnt_presented_as_an_injury_prediction(self):
        how = metrics.describe(metrics.find("long_run", "running"))["how"]
        self.assertIn("isn't an injury prediction", how["limits"])
        self.assertEqual(graph("long_run", context(session(40), session(10), session(0)))["refs"][0]["value"], 10)


def grid(minutes, hr=150, gap=3.0, cadence=170, speed=None, secs=15):
    """A run's timeline. Each value can be a function of the minute."""
    n = int(minutes * 60 / secs)

    def column(v):
        return [v(i * secs / 60) if callable(v) else v for i in range(n)]

    return {"step": 15, "secs": [secs] * n, "hr": column(hr), "gap": column(gap), "speed": column(speed if speed is not None else gap),
            "cadence": column(cadence)}


class PaceAgainstHeartRate(unittest.TestCase):
    def test_grade_adjusted_pace_is_while_moving(self):
        self.assertEqual(r.adjusted_pace(grid(10, gap=4.0)), 250)
        self.assertEqual(r.adjusted_pace(grid(10, gap=lambda m: 4.0 if m < 5 else 0.0)), 250)
        self.assertIsNone(r.adjusted_pace(None))
        self.assertIsNone(r.adjusted_pace(grid(10, gap=lambda _: None, speed=3.0)))

    def test_bands_include_their_bottom_but_not_their_top(self):
        for hr, band in ((139.9, "60–70 %"), (140, "70–80 %"), (159.9, "70–80 %"), (160, "80–90 %"), (180, None), (119.9, None)):
            self.assertEqual([b for b in sorted(r.BANDS) if r.pace_in_band(grid(20, hr=hr), 200, b)], [band] if band else [], hr)

    def test_five_minutes_after_a_ten_minute_warm_up(self):
        for minutes, ok in ((15, True), (14.75, False)):
            self.assertEqual(r.pace_in_band(grid(minutes), 200, "70–80 %") is not None, ok, minutes)
        fast_start = grid(20, gap=lambda m: 5.0 if m < 10 else 3.0)
        self.assertAlmostEqual(r.pace_in_band(fast_start, 200, "70–80 %"), 333.3, places=1)

    def test_every_band_is_worked_out_for_the_whole_graph(self):
        runs = [session(i, gps=OK, avg_hr=150, id=i) for i in range(3)]
        ctx = context(*runs, max_hr={"bpm": 200}, grid=lambda i: grid(30, hr=130 + i * 20))
        got = graph("steady_pace", ctx)
        self.assertEqual((got["groups"], sorted(p["group"] for p in got["points"])), (list(r.BANDS), sorted(r.BANDS)))
        self.assertIn("maximum heart rate", graph("steady_pace", context(*runs, max_hr={}))["reason"])
        self.assertIsNone(graph("steady_pace", context(session(gps=OK), max_hr={"bpm": 200})), "no heart rate at all")

    def test_efficiency(self):
        self.assertEqual(r.efficiency(grid(30, hr=150, gap=3.0)), 1.2)
        self.assertIsNone(r.efficiency(grid(29.75)))
        self.assertEqual(r.efficiency(grid(40, hr=lambda m: 100 if m < 10 else 150)), 1.2, "the warm-up isn't used")

    def test_decoupling_by_hand(self):
        drift = grid(40, hr=lambda m: 150 if m < 25 else 165)
        self.assertEqual(r.decoupling(drift), 9.1)
        self.assertEqual(r.decoupling(grid(40)), 0)
        self.assertIsNone(r.decoupling(grid(39.75)), "it needs 30 minutes after the warm-up")

    def test_only_steady_runs(self):
        def alternate(low, high):
            return grid(50, gap=lambda m: low if int(m) % 2 else high)

        self.assertIsNotNone(r.decoupling(alternate(2.8, 3.2)))
        self.assertIsNone(r.decoupling(alternate(2.5, 3.5)), "intervals")
        self.assertIsNone(r.decoupling(grid(50, gap=lambda m: 0.0 if 20 <= m < 24 else 3.0)), "a long stop")
        self.assertIsNone(r.decoupling(grid(50, hr=lambda m: None if 20 <= m < 21 else 150)), "missing heart rate")
        rows = [{"secs": 15, "gap": g} for g in (2.0,) * 4 + (3.0,) * 4]
        self.assertFalse(r.is_steady(rows))
        self.assertFalse(r.is_steady(rows[:4]), "one minute can't show whether it's steady")

    def test_old_runs_say_how_to_update_them(self):
        got = graph("gap", context(session(0, gps=OK, analysed=False), session(1, gps=OK, analysed=False)))
        self.assertEqual(got["state"], "not_enough")
        self.assertIn("2 of your runs need updating first", got["reason"])
        self.assertNotIn("updating", graph("gap", context(session(gps=OK)))["reason"])
        for bad in ({"indoor": True, "gps": OK}, {"gps": {"kind": "stationary"}}, {}):
            for name in ("gap", "efficiency", "decoupling"):
                self.assertIsNone(graph(name, context(session(**bad))), f"{name}: treadmill and poor GPS are never used")


class Technique(unittest.TestCase):
    def test_walking_breaks_arent_in_cadence(self):
        walk_run = grid(20, cadence=lambda m: 160 if int(m) % 2 else 110, speed=lambda m: 3.0 if int(m) % 2 else 1.5)
        self.assertEqual(r.cadence(walk_run), (160, 333.3))
        self.assertIsNone(r.cadence(grid(30, cadence=110)), "a walk")
        for minutes, want in ((5, True), (4.75, False)):
            self.assertEqual(r.cadence(grid(minutes)) is not None, want)
        for spm, want in ((130, True), (129.9, False)):
            self.assertEqual(r.cadence(grid(10, cadence=spm)) is not None, want)
        self.assertEqual(r.cadence(grid(10, speed=lambda _: None)), (170, None), "no speed, but cadence still counts")

    def test_cadence_works_on_a_treadmill_and_has_no_target(self):
        got = graph("cadence", context(session(indoor=True), grid=lambda _i: grid(10)))
        self.assertEqual((got["points"][0]["value"], got["points"][0]["pace"], got.get("refs")), (170, 333.3, None))
        how = metrics.describe(metrics.find("cadence", "running"))
        self.assertNotIn("180", str(how))
        self.assertIsNone(graph("cadence", context(session(), grid=lambda _i: None)))

    def test_form_needs_five_runs_from_one_brand(self):
        def runs(garmin, apple=0):
            return context(*(session(i, sensors={"gct": {"avg": 250 + i}}) for i in range(garmin)),
                           *(session(20 + i, sensors={"gct": {"avg": 300}}, source="apple") for i in range(apple)))

        self.assertEqual(graph("ground_contact", runs(4, 3))["progress"], {"have": 4, "need": 5})
        self.assertEqual(graph("ground_contact", runs(5))["groups"], ["Garmin"])
        self.assertEqual({p["group"] for p in graph("ground_contact", runs(5, 3))["points"]}, {"Garmin"}, "Apple doesn't have enough yet")
        self.assertEqual(graph("ground_contact", runs(5, 5))["groups"], ["Garmin", "Apple"])
        for name in ("ground_contact", "vertical_oscillation", "stride", "run_power"):
            self.assertIsNone(graph(name, context(session())), "hidden when it's never been recorded")


class Dates(unittest.TestCase):
    def test_a_leap_day_counts(self):
        today = date(2028, 3, 1)
        runs = [{**session(), "id": i, "start": f"{d} 08:00:00", "meters": m}
                for i, (d, m) in enumerate((("2028-01-01", 5000), ("2028-01-31", 10_000), ("2028-03-01", 5000)))]
        self.assertEqual([p["value"] for p in r.long_runs(runs)], [100, -50], "31 January is exactly 30 days before 1 March")
        self.assertEqual(r.race_times([], today)[0]["state"], "not_enough")


if __name__ == "__main__":
    unittest.main()
