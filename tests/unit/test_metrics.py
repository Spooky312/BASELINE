"""metrics.py: what's shown for each sport, and how it's worked out."""
from __future__ import annotations

import unittest
from datetime import date, timedelta

from common import ROOT  # noqa: F401 - keeps tests away from real data

from baseline.training import metrics as m
from baseline.training import rules as training

TODAY = date(2026, 3, 18)          # a Wednesday
HEALTH = ("steps", "sleep_seconds", "hrv", "resting_hr", "walking_hr", "weight", "vo2max", "stress", "body_battery", "floors", "spo2",
          "respiration", "active_energy", "total_energy", "exercise_minutes")


def session(ago=0, minutes=30, metres=5000.0, kind="running", **extra):
    return {"id": extra.pop("id", 1000 - ago), "type": kind, "sport": training.sport_of(kind), "seconds": minutes * 60, "meters": metres,
            "start": f"{TODAY - timedelta(days=ago)} 08:00:00", "included": True, "counted_s": minutes * 60, "calories": None, "hist": None,
            "avg_hr": None, "points": None, "how": "no heart rate", "indoor": False, "open_water": False, "climb": None, "swim": None,
            "power": None, "note": None, "gps": None, "efforts": [], "sensors": {}, "hill_efforts": {}, "source": "garmin", "analysed": True, **extra}


def context(*sessions, sport="running", **extra):
    return m.Context(sport=sport, sessions=sorted(sessions, key=lambda s: s["start"]), today=TODAY, **extra)


def graph(name, ctx, by=None, days=None):
    metric = m.find(name, ctx.sport)
    return m.detail(metric, ctx, by or metric.by[0], days)


def values(name, ctx, by=None, days=None):
    return [p["value"] for p in graph(name, ctx, by, days)["points"]]


class TheList(unittest.TestCase):
    def test_every_metric_explains_itself(self):
        for metric in m.METRICS:
            with self.subTest(metric.name):
                self.assertIn(metric.section, m.SECTIONS)
                self.assertTrue(metric.sports and set(metric.sports) <= set(training.SPORTS))
                self.assertTrue(set(metric.by) <= {"week", "session", "day"})
                for text in (metric.label, metric.what, metric.how, metric.studied):
                    self.assertGreater(len(text), 3)
                self.assertTrue(metric.what.endswith("."))
                self.assertTrue(all(url.startswith("https://") for _, url in metric.sources))

    def test_one_definition_for_each_sport(self):
        pairs = [(metric.name, sport) for metric in m.METRICS for sport in metric.sports]
        self.assertEqual(len(pairs), len(set(pairs)))

    def test_whole_day_health_is_never_a_sport_metric(self):
        for name in HEALTH:
            for sport in training.SPORTS:
                self.assertIsNone(m.find(name, sport), f"{name} / {sport}")

    def test_metrics_only_apply_where_they_make_sense(self):
        for name, sports in (("pace", {"running"}), ("speed", {"cycling"}), ("swim_pace", {"swimming"}), ("climb", {"running", "cycling"}),
                             ("distance", {"running", "cycling"}), ("calories", {"other"}), ("zones", {"running", "cycling", "swimming"})):
            self.assertEqual({s for s in training.SPORTS if m.find(name, s)}, sports, name)

    def test_nothing_gives_a_verdict_or_a_target(self):
        text = " ".join(f"{x.label} {x.what} {x.how} {x.limits}" for x in m.METRICS).lower()
        for word in ("beginner", "amateur", "elite level", "good score", "bad score", "180 spm", "180 steps", "you should", "80/20", "sweet spot"):
            self.assertNotIn(word, text)


class Weeks(unittest.TestCase):
    def test_from_the_first_session_to_this_unfinished_week(self):
        got = graph("distance", context(session(0), session(1), session(16, metres=8000)))["points"]
        self.assertEqual([(p["date"], p["value"], p["n"], p["so_far"]) for p in got],
                         [("2026-03-02", 8000, 1, False), ("2026-03-09", 0, 0, False), ("2026-03-16", 10000, 2, True)])

    def test_a_week_with_unknown_values_isnt_zero(self):
        for name, known, unknown in (("effort", {"points": 50, "how": "samples"}, {}),
                                     ("climb", {"climb": 30}, {}), ("distance", {}, {"metres": None})):
            with self.subTest(name):
                ctx = context(session(14, **known), session(0, **unknown))
                self.assertEqual([p["date"] for p in graph(name, ctx)["points"]], ["2026-03-02", "2026-03-09"],
                                 "last week had no workouts, so it's 0, but this week isn't known")
        for sport, kind in (("cycling", "road_biking"), ("swimming", "lap_swimming")):
            with self.subTest(sport):
                ctx = context(session(14, kind=kind, hist={"150": 60}), session(0, kind=kind, avg_hr=150),
                              sport=sport, zones=([100, 120, 140, 160, 180], 200, "Garmin"))
                self.assertEqual([p["date"] for p in graph("zones", ctx)["points"]], ["2026-03-02", "2026-03-09"])

    def test_sunday_and_monday(self):
        got = graph("sessions", context(session(2, id=1), session(3, id=2)))["points"]
        self.assertEqual([(p["date"], p["value"]) for p in got], [("2026-03-09", 1), ("2026-03-16", 1)])

    def test_the_period_never_changes_a_value(self):
        ctx = context(*(session(ago, metres=1000.0 * ago + 1000) for ago in range(0, 150, 3)))
        for name, by in (("distance", "week"), ("pace", "session"), ("time", "week")):
            every = {p["date"]: p["value"] for p in graph(name, ctx, by)["points"]}
            for days in (30, 98):
                shown = graph(name, ctx, by, days)["points"]
                self.assertLess(len(shown), len(every))
                self.assertEqual({p["date"]: p["value"] for p in shown}, {d: v for d, v in every.items() if d >= shown[0]["date"]})

    def test_a_period_with_nothing_in_it(self):
        got = graph("pace", context(session(60)), "session", 30)
        self.assertEqual((got["state"], got["points"], got["total"]), ("no_period", [], 1))


class WeekStructure(unittest.TestCase):
    def test_current_week_counts_dates_separately_from_runs(self):
        ctx = context(session(0, 30, 8000, id=1), session(0, 30, 2000, id=2, counted_s=900),
                      session(2, 15, 3000, indoor=True), session(1, included=False), session(-1))
        point, = graph("week_structure", ctx)["points"]
        self.assertEqual(point, {
            "date": "2026-03-16", "end": "2026-03-22", "so_far": True,
            "value": 2, "n": 3, "days": [True, False, True, None, None, None, None], "gap_days": 1,
            "seconds": 3600, "outdoor_distance_m": 10000, "indoor_distance_m": 3000,
            "longest_run_m": 8000, "longest_run_id": 1, "longest_share_pct": 80,
        })

    def test_incomplete_week_totals_stay_unknown_independently(self):
        ctx = context(session(0, metres=None), session(1, metres=2500, indoor=True, seconds=0, counted_s=0),
                      session(2, metres=6000))
        point, = graph("week_structure", ctx)["points"]
        self.assertEqual((point["n"], point["value"], point["gap_days"]), (3, 3, 0))
        self.assertEqual(point["indoor_distance_m"], 2500)
        for key in ("seconds", "outdoor_distance_m", "longest_run_m", "longest_run_id", "longest_share_pct"):
            self.assertIsNone(point[key], key)

    def test_recorded_zero_and_missing_indoor_distance(self):
        ctx = context(session(0, metres=0, id=1), session(1, indoor=True, metres=None))
        point, = graph("week_structure", ctx)["points"]
        self.assertEqual((point["outdoor_distance_m"], point["longest_run_m"], point["longest_run_id"]), (0, 0, 1))
        self.assertIsNone(point["longest_share_pct"])
        self.assertIsNone(point["indoor_distance_m"])

    def test_gap_week_and_previous_finished_week(self):
        ctx = context(session(16), session(0))
        first, empty, latest = graph("week_structure", ctx)["points"]
        self.assertEqual((first["date"], first["gap_days"], first["so_far"]), ("2026-03-02", 6, False))
        self.assertEqual(empty, {
            "date": "2026-03-09", "end": "2026-03-15", "so_far": False,
            "value": 0, "n": 0, "days": [False] * 7, "gap_days": 7,
            "seconds": 0, "outdoor_distance_m": 0, "indoor_distance_m": 0,
            "longest_run_m": None, "longest_run_id": None, "longest_share_pct": None,
        })
        card = m.card(m.find("week_structure", "running"), ctx)
        self.assertEqual((card["latest"], card["previous"]), (latest, empty))
        self.assertIsNone(graph("week_structure", context()))
        self.assertIsNone(m.find("week_structure", "cycling"))


class Overview(unittest.TestCase):
    def test_pace_is_total_time_over_total_distance(self):
        ctx = context(session(0, 10, 2000.0), session(1, 60, 10_000.0))
        self.assertEqual(values("pace", ctx, "week"), [350])
        self.assertEqual(values("pace", ctx, "session"), [360, 300])

    def test_a_week_without_running_has_no_pace_but_has_zero_distance(self):
        ctx = context(session(0), session(14))
        self.assertEqual((len(values("pace", ctx, "week")), values("distance", ctx)), (2, [5000, 0, 5000]))

    def test_indoor_distance_is_never_added_to_outdoor(self):
        ctx = context(session(0), session(1, kind="treadmill_running", metres=9000.0, indoor=True))
        self.assertEqual((values("distance", ctx), values("indoor_distance", ctx)), ([5000], [9000]))
        self.assertEqual(values("pace", ctx, "session"), [360])
        self.assertIsNone(graph("indoor_distance", context(session())))
        self.assertIsNone(graph("distance", context(session(indoor=True))))

    def test_sessions_left_out_dont_add_distance_or_time(self):
        ctx = context(session(0), session(1, included=False, counted_s=0))
        self.assertEqual((values("distance", ctx), values("time", ctx), values("sessions", ctx)), ([5000], [1800], [2]))

    def test_motors_and_gravity_dont_count_as_speed(self):
        rides = [session(i, kind=kind) for i, kind in enumerate(("e_bike_fitness", "downhill_biking", "road_biking"))]
        ctx = context(*rides, sport="cycling")
        self.assertEqual((values("distance", ctx), len(values("speed", ctx, "session"))), ([15_000], 1))
        self.assertIsNone(graph("speed", context(rides[0], sport="cycling")))

    def test_handcycles_and_recumbents_have_their_own_speed(self):
        ctx = context(session(0, kind="road_biking"), session(1, kind="hand_cycling", metres=2500.0), session(2, kind="recumbent_cycling"),
                      sport="cycling")
        for by in ("session", "week"):
            got = graph("speed", ctx, by)
            self.assertEqual(set(got["groups"]), {"Cycling", "Handcycling", "Recumbent"}, by)
            self.assertEqual({p["value"] for p in got["points"] if p["group"] == "Handcycling"}, {1.389}
                             if by == "session" else {round(2500 / 1800, 4)})
        self.assertEqual(graph("speed", ctx, "session")["groups"][0], "Cycling", "the latest comes first")

    def test_climb_thats_missing_isnt_zero(self):
        self.assertIsNone(graph("climb", context(session())))
        self.assertEqual(values("climb", context(session(0, climb=0), session(1))), [0])

    def test_no_distance_or_time(self):
        ctx = context(session(minutes=0, metres=None))
        self.assertEqual([graph(name, ctx) for name in ("distance", "pace", "indoor_distance", "climb")], [None] * 4)


class Swimming(unittest.TestCase):
    @staticmethod
    def pool(group, unit, pace):
        return {"pool": {"group": group, "unit": unit}, "pace_100": pace}

    def test_pools_and_open_water_are_separate(self):
        swims = [session(3, kind="lap_swimming", swim=self.pool("25 yd", "yd", 95)), session(2, kind="lap_swimming", swim=self.pool("50 m", "m", 110)),
                 session(1, 30, 1500.0, "open_water_swimming", open_water=True), session(0, 30, 1000.0, "swimming")]
        got = graph("swim_pace", context(*swims, sport="swimming"))
        self.assertEqual([(p["group"], p["unit"], p["value"]) for p in got["points"]],
                         [("25 yd", "yd", 95), ("50 m", "m", 110), ("open water", "m", 120), ("total time, with rests", "m", 180)])
        self.assertEqual(got["groups"], ["total time, with rests", "open water", "50 m", "25 yd"])
        card = m.card(m.find("swim_pace", "swimming"), context(*swims, sport="swimming"))
        self.assertEqual({p["group"] for p in card["recent"]}, {"total time, with rests"}, "a card never mixes groups")


class TrainingLoad(unittest.TestCase):
    def test_effort_says_what_is_missing(self):
        self.assertIn("enough heart rate", graph("effort", context(session()))["reason"])
        unknown = graph("effort", context(session(avg_hr=150), max_hr={"bpm": None}))
        self.assertEqual(unknown["state"], "not_enough")
        self.assertIn("maximum heart rate", unknown["reason"])

    def test_effort_adds_up(self):
        ctx = context(session(0, points=100, how="samples"), session(1, points=50.5, how="average"), session(2))
        self.assertEqual((values("effort", ctx), values("effort", ctx, "session")), ([150.5], [50.5, 100]))
        self.assertEqual(graph("effort", ctx)["coverage"]["none"], 1)

    def test_zones(self):
        hist = {"90": 60, "100": 120, "119": 60, "120": 60, "185": 30}
        got = graph("zones", context(session(hist=hist), zones=([100, 120, 140, 160, 180], 200, "Garmin")))
        self.assertEqual((got["points"][0]["parts"], got["points"][0]["value"], got["zones_from"]), ([1, 3, 1, 0, 0, .5], 5.5, "Garmin"))
        self.assertEqual(graph("zones", context(session(hist=hist)))["state"], "not_enough")
        self.assertIsNone(graph("zones", context(session(avg_hr=150))), "an average can't be split into zones")


class Acwr(unittest.TestCase):
    KINDS = {"running": "running", "cycling": "road_biking", "swimming": "lap_swimming"}

    def month(self, sport="running", first=28, **extra):
        return context(*(session(ago, kind=self.KINDS[sport], **extra) for ago in range(1, first + 1)), sport=sport)

    def test_the_warning_is_always_there(self):
        for sport in self.KINDS:
            for ctx in (self.month(sport), self.month(sport, 10)):
                for got in (graph("acwr", ctx), m.card(m.find("acwr", sport), ctx)):
                    self.assertTrue(got["warning"].startswith("Not an injury predictor."), (sport, got["state"]))
                    for words in ("5,205 runners", "went with fewer injuries", "Don't use it to decide whether it's safe to train",
                                  "talk to a health professional"):
                        self.assertIn(words, got["warning"])
                    self.assertEqual("not this sport" in got["warning"], sport != "running")

    def test_both_totals_come_with_the_number(self):
        for sport, fmt, amount in (("running", "distance", 5000), ("cycling", "duration", 1800), ("swimming", "distance_m", 5000)):
            got = graph("acwr", self.month(sport))
            point, = got["points"]
            self.assertEqual((point["value"], point["week"], point["usual"], got["amount_fmt"]), (1, amount * 7, amount * 7, fmt))

    def test_today_isnt_included(self):
        ctx = context(*self.month().sessions, session(0, metres=99_999.0))
        self.assertEqual([(p["date"], p["value"]) for p in graph("acwr", ctx)["points"]], [((TODAY - timedelta(days=1)).isoformat(), 1)])

    def test_day_twenty_seven_and_twenty_eight(self):
        self.assertEqual(graph("acwr", self.month(first=28))["state"], "ok")
        got = graph("acwr", self.month(first=27))
        self.assertEqual((got["state"], got["progress"], got["points"]), ("not_enough", {"have": 27, "need": 28}, []))

    def test_after_a_break_or_with_a_missing_distance(self):
        for ctx in (context(session(100), session(2)), context(*self.month().sessions, session(5, metres=None))):
            got = graph("acwr", ctx)
            self.assertEqual((got["state"], got["points"], got["progress"]), ("not_enough", [], None))

    def test_which_workouts_count(self):
        treadmill = context(*self.month().sessions, session(3, metres=9000.0, indoor=True), session(4, included=False))
        self.assertEqual(graph("acwr", treadmill)["points"][0]["value"], 1)
        indoor = context(*self.month("cycling").sessions, session(3, kind="virtual_ride", indoor=True), sport="cycling")
        self.assertGreater(graph("acwr", indoor)["points"][0]["value"], 1)
        self.assertIsNone(graph("acwr", context(session(indoor=True))))
        self.assertIsNone(m.find("acwr", "other"))

    def test_no_zones_colours_or_advice(self):
        for sport in self.KINDS:
            metric = m.find("acwr", sport)
            got = graph("acwr", self.month(sport))
            self.assertEqual((metric.section, metric.fmt, got.get("refs"), got.get("rows")), ("Advanced", "times", None, None))
            text = str(m.describe(metric)).lower()
            for words in ("0.8", "1.3", "sweet spot", "optimal", "danger", "high risk", "low risk"):
                self.assertNotIn(words, text.replace("high-risk-running-sessio", ""))


class Pages(unittest.TestCase):
    def test_sections_in_order_without_empty_ones(self):
        got = m.page(context(session(points=90, how="samples")))
        self.assertEqual([s["section"] for s in got], [s for s in m.SECTIONS if s in {x["section"] for x in got}])
        self.assertTrue(all(s["cards"] for s in got))
        self.assertEqual(m.page(context(sport="cycling")), [])

    def test_a_card_shows_this_week_and_last(self):
        card = m.card(m.find("distance", "running"), context(session(0), session(7, metres=9000.0)))
        self.assertEqual((card["latest"]["value"], card["previous"]["value"], card["latest"]["so_far"]), (5000, 9000, True))


if __name__ == "__main__":
    unittest.main()
