"""cycling.py: power, thresholds and cadence, at each limit."""
from __future__ import annotations

import unittest
from datetime import timedelta

from common import ROOT  # noqa: F401 - keeps tests away from real data
from test_metrics import TODAY, context, graph, session

from baseline.training import cycling as c
from baseline.training import metrics


def ride(ago=0, watts=200, kind="road_biking", meter="a", best=None, minutes=60, **extra):
    power = {"avg": watts, "weighted": watts + 10, "seconds": int(minutes * 60), "meter": meter,
             "best": {"5": watts * 3, "60": watts * 2, "300": watts * 1.2, "1200": watts} if best is None else best}
    return session(ago, minutes, 30_000.0, kind, **{"power": power, **extra})


def cycle(*rides, **extra):
    return context(*rides, sport="cycling", **extra)


def first(*rides):
    return c.thresholds(list(rides), TODAY)[0]


class WithoutAPowerMeter(unittest.TestCase):
    def test_every_power_metric_is_hidden(self):
        for rides in ([session(kind="road_biking")], [ride(kind="e_bike_fitness")], [ride(kind="downhill_biking")], [ride(included=False)]):
            for name in ("avg_power", "weighted_power", "best_power", "threshold", "weight_power"):
                self.assertIsNone(graph(name, cycle(*rides)), f"{name}: {rides[0]['type']}")
        page = metrics.page(cycle(session(kind="road_biking")))
        self.assertNotIn("Performance", [s["section"] for s in page], "speed isn't used to judge fitness")

    def test_power_and_race_times_stay_in_their_sport(self):
        for name in ("avg_power", "best_power", "threshold", "weight_power"):
            for sport in ("running", "swimming", "other"):
                self.assertIsNone(metrics.find(name, sport))
        self.assertIsNone(metrics.find("race_times", "cycling"))


class ComparingPower(unittest.TestCase):
    def test_each_meter_is_separate_and_keeps_its_name(self):
        rides = [ride(30, meter="first"), ride(20, meter="second"), ride(10, meter="first")]
        got = graph("avg_power", cycle(*rides))
        self.assertEqual([p["group"] for p in got["points"]], ["Power meter 1", "Power meter 2", "Power meter 1"])
        self.assertEqual(got["groups"], ["Power meter 1", "Power meter 2"])
        later = graph("avg_power", cycle(*rides, ride(0, meter="third")))
        self.assertEqual([p["group"] for p in later["points"][:3]], [p["group"] for p in got["points"]], "a new meter doesn't rename the others")

    def test_a_meter_is_the_same_whichever_device_records_it(self):
        self.assertEqual(len(graph("avg_power", cycle(ride(1), ride(0, source="apple")))["groups"]), 1)
        unknown = graph("avg_power", cycle(ride(1, meter=None), ride(0, meter=None, source="apple")))
        self.assertEqual(set(unknown["groups"]), {"Unidentified power meter (Garmin)", "Unidentified power meter (Apple)"})

    def test_handcycles_and_recumbents_are_separate(self):
        got = graph("avg_power", cycle(ride(2), ride(1, 90, "hand_cycling", "b"), ride(0, 150, "recumbent_cycling", "c")))
        self.assertEqual(got["groups"], ["Recumbent · Power meter 1", "Handcycling · Power meter 1", "Power meter 1"])

    def test_the_same_meter_indoors_and_out_is_compared(self):
        self.assertEqual(graph("avg_power", cycle(ride(1), ride(0, kind="virtual_ride", indoor=True)))["groups"], ["Power meter 1"])

    def test_an_average_needs_half_the_ride(self):
        for seconds, shown in ((1800, True), (1799, False)):
            r = ride(0)
            r["power"]["seconds"] = seconds
            for name in ("avg_power", "weighted_power"):
                self.assertEqual(graph(name, cycle(r)) is not None, shown, (name, seconds))
            self.assertIsNotNone(graph("best_power", cycle(r)), "a best effort doesn't need the rest of the ride")
        short = ride()
        short["power"]["weighted"] = None
        self.assertIsNone(graph("weighted_power", cycle(short)))


class BestPower(unittest.TestCase):
    def test_ever_and_recently(self):
        rows, points, order = c.best_power([ride(200, 300), ride(5, 250)], TODAY)
        self.assertEqual(order, ["5 seconds", "1 minute", "5 minutes", "20 minutes"])
        self.assertEqual([(r["target"], r["value"], r["recent"]["value"]) for r in rows][-1], ("20 minutes", 300, 250))
        self.assertEqual(len(points), 8)
        self.assertIsNone(c.best_power([ride(113)], TODAY)[0][0]["recent"])
        self.assertIsNotNone(c.best_power([ride(112)], TODAY)[0][0]["recent"])

    def test_two_meters_never_share_a_record(self):
        rows, _, order = c.best_power([ride(10, 400, meter="a"), ride(1, 250, meter="b")], TODAY)
        self.assertEqual([(r["target"], r["value"]) for r in rows if r["target"].startswith("20")],
                         [("20 minutes · Power meter 2", 250), ("20 minutes · Power meter 1", 400)])
        self.assertTrue(order[0].endswith("Power meter 2"), "the meter used last comes first")


class Threshold(unittest.TestCase):
    def test_riders_of_every_strength(self):
        for watts, want in ((90, 86), (200, 190), (400, 380)):
            got = first(ride(5, watts))
            self.assertEqual((got["state"], got["value"]), ("rough", want))

    def test_only_a_marked_effort_is_more_reliable(self):
        for effort, state in (("test", "reliable"), ("all_out", "reliable"), ("race", "rough"), (None, "rough")):
            self.assertEqual(first(ride(5, note={"effort": effort}))["state"], state, effort)

    def test_a_marked_test_is_used_before_a_higher_normal_ride(self):
        test = ride(20, 250, note={"effort": "test"})
        self.assertEqual(first(test, ride(30, 300))["value"], 238)
        self.assertNotIn("hint", first(test, ride(30, 300)))
        self.assertNotIn("hint", first(test, ride(5, 250)))
        newer = first(test, ride(5, 251))
        self.assertEqual((newer["value"], newer["state"], "more power for 20 minutes" in newer["hint"]), (238, "reliable", True))
        self.assertEqual(first(test, ride(10, 240, note={"effort": "test"}))["value"], 228, "the newest test")

    def test_sixteen_weeks(self):
        for ago, state in ((112, "rough"), (113, "not_enough")):
            got = first(ride(ago))
            self.assertEqual((got["state"], got["value"] is None), (state, state == "not_enough"), ago)
        self.assertEqual(first(ride(100))["expires"], (TODAY + timedelta(days=12)).isoformat())

    def test_it_needs_twenty_unbroken_minutes(self):
        got = first(ride(1, best={"300": 250}))
        self.assertEqual((got["state"], got["value"]), ("not_enough", None))
        self.assertIn("20 minutes of power", got["reason"])
        shown = graph("threshold", cycle(ride(1, best={"300": 250})))
        self.assertEqual((shown["state"], shown["points"], shown["rows"][0]["state"]), ("ok", [], "not_enough"))

    def test_each_meter_has_its_own(self):
        got = c.thresholds([ride(10, 300, meter="a", note={"effort": "test"}), ride(1, 200, meter="b"), ride(150, meter="c")], TODAY)
        self.assertEqual([(r["target"], r["state"], r["value"]) for r in got],
                         [("Power meter 3", "rough", 190), ("Power meter 2", "reliable", 285)], "c was first, but isn't recent")

    def test_history_only_changes_when_the_estimate_does(self):
        rides = [ride(60, 200), ride(50, 180), ride(40, 220, note={"effort": "test"}), ride(30, 210)]
        points = c.threshold_history(rides, TODAY)
        self.assertEqual([(p["value"], p["state"]) for p in points], [(190, "rough"), (209, "reliable")])
        self.assertEqual(points[-1]["value"], first(*rides)["value"])

    def test_it_never_claims_too_much(self):
        how = str(metrics.describe(metrics.find("threshold", "cycling")))
        for words in ("isn't power you can necessarily hold for an hour", "too low for recreational riders", "same as a lab test",
                      "none tested complete beginners"):
            self.assertIn(words, " ".join(how.replace('"', "'").split()))


class Weight(unittest.TestCase):
    def test_a_recent_weight_from_before_the_ride(self):
        ride_day = TODAY.isoformat()

        def weight(*pairs):
            return c.weight_on([((TODAY - timedelta(days=ago)).isoformat(), kg) for ago, kg in pairs], ride_day)

        for ago, want in ((0, 70), (30, 70), (31, None), (-1, None)):
            self.assertEqual(weight((ago, 70)), want, ago)
        self.assertEqual(weight((20, 72), (3, 70), (25, 74)), 70)
        self.assertIsNone(weight((1, 0)))
        self.assertIsNone(weight())

    def test_rides_without_one_are_left_out(self):
        ctx = cycle(ride(0, 280), ride(60, 300), weights=[((TODAY - timedelta(days=5)).isoformat(), 70.0)])
        self.assertEqual([p["value"] for p in graph("weight_power", ctx)["points"]], [4])
        self.assertIsNone(graph("weight_power", cycle(ride())))


class Cadence(unittest.TestCase):
    def test_only_while_pedalling(self):
        def grid(*values):
            return {"step": 15, "secs": [15] * len(values), "cadence": list(values)}

        self.assertEqual(c.cadence(grid(*[90, None] * 20)), 90)
        self.assertEqual(c.cadence(grid(*[80, 100] * 10)), 90)
        self.assertEqual((c.cadence(grid(*[90] * 20)), c.cadence(grid(*[90] * 19))), (90, None), "five minutes")
        for empty in (None, {"secs": [15]}):
            self.assertIsNone(c.cadence(empty))

    def test_no_power_meter_needed_and_no_target(self):
        ctx = cycle(session(1, kind="e_bike_fitness"), session(0, kind="hand_cycling"), grid=lambda _i: {"secs": [15] * 30, "cadence": [70] * 30})
        got = graph("cadence", ctx)
        self.assertEqual((got["groups"], got.get("refs")), (["Handcycling · Garmin", "Garmin"], None))
        self.assertEqual((got["fmt"], metrics.find("cadence", "running").fmt), ("rpm", "spm"), "each sport has its own cadence")


if __name__ == "__main__":
    unittest.main()
