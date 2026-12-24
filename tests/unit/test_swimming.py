"""swimming.py: best swims, critical swim speed and technique, at each limit."""
from __future__ import annotations

import unittest
from datetime import timedelta

from common import ROOT  # noqa: F401 - keeps tests away from real data
from test_metrics import TODAY, context, graph, session

from baseline.training import metrics
from baseline.training import swimming as sw


def swim(ago=0, best=None, whole=None, pool="25 m", stroke="freestyle", strokes=None, **extra):
    """Times are {distance: seconds}. Without `best`, the whole swims are the bests too."""
    unit = pool.rstrip(")").split()[-1]
    best = whole if best is None else best
    data = {"pool": {"group": pool, "unit": unit}, "pace_100": 120, "strokes": strokes or {},
            **{part: {stroke: {str(d): t for d, t in (found or {}).items()}} for part, found in (("best", best), ("whole", whole))}}
    return session(ago, 30, 1000.0, "lap_swimming", **{"swim": data, **extra})


def marked(ago=10, effort="all_out", **times):
    return swim(ago, whole={int(d[1:]): t for d, t in times.items()}, note={"effort": effort})


def css(*swims):
    return sw.critical_speeds(list(swims), TODAY)[0]


class CriticalSwimSpeed(unittest.TestCase):
    def test_the_worked_example(self):
        got = css(swim(5, {200: 200, 400: 420}))                       # 3:20 and 7:00
        self.assertEqual((got["value"], got["state"], got["target"]), (110, "rough", "Freestyle · 25 m pool"))       # 1:50 per 100
        self.assertIn("may not have been all-out", got["reason"])

    def test_new_and_elite_swimmers_use_the_same_rule(self):
        for t200, t400, pace in ((360, 760, 200), (110, 232, 61)):
            self.assertEqual(css(swim(5, {200: t200, 400: t400}))["value"], pace)

    def test_three_marked_all_out_swims_are_more_reliable(self):
        got = css(marked(20, d200=130), marked(15, d400=275), marked(10, d800=570))
        self.assertEqual((got["state"], [u["distance"] for u in got["used"]]), ("reliable", [200, 400, 800]))
        self.assertEqual(got["value"], 73.4)           # slope 137,000 / 100,550 = 1.3625 m/s
        for effort, state in (("race", "reliable"), ("test", "reliable"), (None, "rough")):
            swims = marked(20, d200=130), marked(15, d400=275), marked(10, effort, d800=570)
            self.assertEqual(css(*swims)["state"], state, effort)

    def test_the_fit_by_hand(self):
        points = [{"distance": d, "seconds": t} for d, t in ((200, 130), (400, 275), (800, 570))]
        t, d = 325, 1400 / 3
        want = sum((p["seconds"] - t) * (p["distance"] - d) for p in points) / ((130 - t) ** 2 + (275 - t) ** 2 + (570 - t) ** 2)
        self.assertAlmostEqual(sw.slope(points), want)
        self.assertEqual(sw.slope(points[:2]), 200 / 145, "two swims: just the difference")
        self.assertEqual(sw.slope(points[::-1]), sw.slope(points), "in any order")

    def test_marked_200_and_400_are_used_but_stay_rough(self):
        got = css(marked(20, d200=130), marked(15, d400=275), swim(5, {200: 125, 400: 262}))
        self.assertEqual((got["state"], got["value"]), ("rough", 72.5))
        self.assertIn("usually makes it too fast", got["reason"])

    def test_part_of_an_all_out_800_isnt_an_all_out_200(self):
        long = swim(10, best={200: 140, 400: 284, 800: 570}, whole={800: 570}, note={"effort": "all_out"})
        got = css(long)
        self.assertEqual((got["state"], {u["marked"] for u in got["used"]}), ("rough", {False}))
        self.assertIn("normal swims", got["reason"])

    def test_a_longer_swim_must_be_slower(self):
        for t400, ok in ((400.1, True), (400, False), (390, False)):
            got = css(swim(5, {200: 200, 400: t400}))
            self.assertEqual((got["state"] == "rough", got["value"] is not None), (ok, ok), t400)
        bad = css(marked(20, d200=130), marked(15, d400=275), marked(10, d800=550))
        self.assertEqual((bad["state"], bad["value"], "wasn't slower" in bad["reason"]), ("not_enough", None, True))

    def test_yards_stay_rough(self):
        got = css(*(swim(10, whole={d: t}, pool="25 yd", note={"effort": "test"}) for d, t in ((200, 130), (400, 275), (800, 570))))
        self.assertEqual((got["state"], got["unit"], len(got["used"])), ("rough", "yd", 3))
        self.assertIn("the studies used metres", got["reason"])

    def test_pools_and_strokes_are_never_combined(self):
        for other in ({"pool": "50 m"}, {"stroke": "backstroke"}):
            got = sw.critical_speeds([swim(5, {200: 200}), swim(4, {200: 210, 400: 440}, **other)], TODAY)
            self.assertEqual([r["state"] for r in got], ["rough", "not_enough"], other)
        mixed = sw.critical_speeds([swim(5, {200: 200, 400: 420}, stroke="mixed")], TODAY)
        self.assertEqual([r["state"] for r in mixed], ["not_enough"])

    def test_sixteen_weeks(self):
        for ago, state in ((112, "rough"), (113, "not_enough")):
            self.assertEqual(css(swim(ago, {200: 200, 400: 420}))["state"], state, ago)
        got = css(swim(100, {200: 200}), swim(5, {200: 205, 400: 425}))
        self.assertEqual(got["expires"], (TODAY + timedelta(days=12)).isoformat(), "when the first swim it uses gets too old")
        self.assertEqual(css()["state"], "not_enough")

    def test_the_newest_marked_swim_at_each_distance(self):
        got = css(marked(60, d200=125), marked(20, d200=130), marked(15, d400=275), marked(10, d800=570))
        self.assertEqual(got["used"][0]["seconds"], 130)

    def test_history_only_changes_when_the_estimate_does(self):
        swims = [swim(60, {200: 200, 400: 420}), swim(50, {200: 210, 400: 440}), swim(40, {200: 190, 400: 400})]
        points = sw.critical_speed_history(swims, TODAY)
        self.assertEqual([p["value"] for p in points], [110, 105])
        self.assertEqual(points[-1]["value"], css(*swims)["value"])


class BestSwims(unittest.TestCase):
    def test_one_record_for_each_pool_stroke_and_distance(self):
        rows, points, order = sw.best_swims([
            swim(200, {100: 80, 50: 38}), swim(5, {100: 85}), swim(3, {100: 95}, stroke="backstroke"),
            swim(1, {100: 70}, pool="25 yd")], TODAY)
        self.assertEqual([(r["target"], r["seconds"], (r["recent"] or {}).get("seconds")) for r in rows], [
            ("100 yd · Freestyle · 25 yd pool", 70, 70), ("100 m · Backstroke · 25 m pool", 95, 95),
            ("50 m · Freestyle · 25 m pool", 38, None), ("100 m · Freestyle · 25 m pool", 80, 85)])
        self.assertEqual((len(points), order), (5, [r["target"] for r in rows]))

    def test_names(self):
        for group, want in (("25 m", "25 m pool"), ("other (33.33 m)", "33.33 m pool")):
            self.assertEqual(sw.pool_name({"pool": {"group": group}}), want)
        self.assertEqual([sw.stroke_name(s) for s in ("freestyle", "mixed")], ["Freestyle", "Mixed strokes"])

    def test_only_pool_swims_that_count(self):
        for s in (session(kind="open_water_swimming", open_water=True), swim(0, {100: 80}, included=False)):
            self.assertEqual(sw.best_swims([s], TODAY)[0], [])


class Technique(unittest.TestCase):
    FOUND = {"rate": 30.0, "per_stroke": 1.4, "swolf": 45.0}

    def test_each_stroke_pool_and_brand_is_separate(self):
        both = {"freestyle": {"lengths": 8, **self.FOUND}, "backstroke": {"lengths": 4, **self.FOUND}}
        points = sw.technique([swim(2, strokes=both), swim(1, strokes=both, source="apple"), swim(0, strokes=both, pool="50 m")], "swolf")
        self.assertEqual((len(points), len({p["group"] for p in points})), (6, 6))
        self.assertIn("Freestyle · 25 m pool · Apple", {p["group"] for p in points})

    def test_it_needs_four_lengths(self):
        for lengths, shown in ((4, 1), (3, 0)):
            self.assertEqual(len(sw.technique([swim(strokes={"freestyle": {"lengths": lengths, **self.FOUND}})], "rate")), shown)

    def test_rate_and_distance_per_stroke_go_together(self):
        point, = sw.technique([swim(strokes={"freestyle": {"lengths": 8, **self.FOUND}})], "rate")
        self.assertEqual((point["value"], point["rate"], point["per_stroke"], point["unit"]), (30, 30, 1.4, "m"))


class OnTheSwimmingPage(unittest.TestCase):
    POOL_ONLY = ("best_swims", "critical_swim_speed", "stroke_rate", "stroke_distance", "swolf")

    def test_open_water_hides_everything_that_needs_lengths(self):
        ctx = context(session(kind="open_water_swimming", open_water=True), sport="swimming")
        for name in self.POOL_ONLY:
            self.assertIsNone(graph(name, ctx), name)
        self.assertEqual({c["name"] for s in metrics.page(ctx) for c in s["cards"]} & set(self.POOL_ONLY), set())

    def test_a_first_pool_swim_says_what_critical_speed_needs(self):
        got = graph("critical_swim_speed", context(swim(0, {50: 60, 100: 130}), sport="swimming"))
        self.assertEqual((got["state"], got["points"], got["rows"][0]["state"]), ("ok", [], "not_enough"))
        self.assertIn("200 and 400", got["rows"][0]["reason"])

    def test_sections(self):
        found = {"freestyle": {"lengths": 8, **Technique.FOUND}}
        ctx = context(swim(1, {200: 200, 400: 420}, strokes=found), sport="swimming")
        self.assertEqual({s["section"]: [c["name"] for c in s["cards"] if c["name"] in self.POOL_ONLY] for s in metrics.page(ctx)
                          if s["section"] != "Overview" and s["section"] != "Training load"},
                         {"Performance": ["best_swims", "critical_swim_speed"], "Technique": ["stroke_rate", "stroke_distance"],
                          "Advanced": ["swolf"]})

    def test_they_only_apply_to_swimming(self):
        for name in self.POOL_ONLY:
            for sport in ("running", "cycling", "other"):
                self.assertIsNone(metrics.find(name, sport))
        self.assertIsNone(metrics.find("race_times", "swimming"))

    def test_the_explanations_dont_claim_too_much(self):
        def how(name):
            return str(metrics.describe(metrics.find(name, "swimming")))

        for words in ("isn't a lactate threshold", "no study of new adult swimmers", "doesn't mean they were accurate"):
            self.assertIn(words, how("critical_swim_speed"))
        self.assertIn("A lower score isn't always better", how("swolf"))
        self.assertIn("no single best rate", how("stroke_rate"))


if __name__ == "__main__":
    unittest.main()
