"""Every page for every made-up person (tests/people.py), on the real server.
The app should work just as well for a first run as for a professional."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from common import ServerTest

import people

FOLDER = Path(tempfile.mkdtemp())


def tearDownModule():
    shutil.rmtree(FOLDER, ignore_errors=True)


class PersonTest(ServerTest):
    def person(self, name: str):
        folder = FOLDER / name
        if not folder.exists():
            people.build(name, folder)
        return self.serve(folder)

    def get(self, path: str) -> dict:
        code, d = self.call(path)
        self.assertEqual(code, 200, f"{path}: {d}")
        return d

    def cards(self, sport: str) -> dict:
        return {c["name"]: c for s in self.get(f"/api/trends?sport={sport}")["sections"] for c in s["cards"]}

    def graph(self, sport: str, name: str, **query) -> dict:
        return self.get(f"/api/derived?sport={sport}&name={name}" + "".join(f"&{k}={v}" for k, v in query.items()))


class EveryoneGetsWorkingPages(PersonTest):
    def check(self, name):
        self.person(name)
        state = self.get("/api/state")["summary"]
        tabs = self.get("/api/trends")["tabs"]
        self.assertEqual(state["sports"], tabs)
        for sport in tabs:
            for card in self.cards(sport).values():
                where = f"{name} / {sport} / {card['name']}"
                self.assertIn(card["state"], ("ok", "not_enough", "rough", "reliable"), where)
                if card["state"] == "not_enough":
                    self.assertTrue(card["reason"], f"{where}: says what's missing")
                    self.assertNotIn("latest", card, f"{where}: no number is shown")
                for by in card["by"]:
                    for days in (30, 0):
                        got = self.graph(sport, card["name"], by=by, days=days)
                        unknown = [p for p in got["points"] if p["value"] is None]
                        if unknown:
                            self.assertEqual((sport, card["name"]), ("running", "zones"), where)
                            self.assertTrue(all(p["n"] > 0 and p["time_s"] is None and p["hr_runs"] == 0 for p in unknown), where)
                        if got["state"] == "not_enough":
                            self.assertEqual(got["points"], [], where)
            self.get(f"/api/load?sport={sport}")
        for path in ("/api/load", "/api/week", "/api/training-settings", "/api/efficiency"):
            self.get(path)
        self.assertNotIn("Traceback", self.srv.log.read_text(), name)


for _name in people.PEOPLE:
    setattr(EveryoneGetsWorkingPages, f"test_{_name}", lambda self, n=_name: self.check(n))


class WhatEachPersonSees(PersonTest):
    def test_a_new_runner_isnt_shown_zeros_or_a_verdict(self):
        self.person("new_runner")
        cards = self.cards("running")
        self.assertEqual((cards["effort"]["state"], "zones" in cards), ("not_enough", False))
        self.assertEqual(self.graph("running", "sessions", days=0)["points"][-1]["n"] >= 0, True)
        self.assertFalse(self.get("/api/load")["found"])

    def test_a_professional_isnt_flagged_for_training_hard(self):
        self.person("pro_runner")
        load = self.get("/api/load?days=90")
        self.assertEqual((load["flagged"], load["coverage"]["left_out"]), ([], 0))
        self.assertGreater(max(p["value"] for p in self.graph("running", "distance", days=0)["points"]), 150_000)

    def test_an_ultra_still_counts(self):
        self.person("ultra_runner")
        race, = self.get("/api/load")["flagged"]
        self.assertEqual((race["included"], race["flag"]["left_out"], race["counted_s"]), (True, False, 14 * 3600))

    def test_indoor_rides_keep_their_data_and_stay_separate(self):
        self.person("pro_cyclist")
        cards = self.cards("cycling")
        self.assertIn("indoor_distance", cards)
        self.assertEqual(self.cards("cycling")["zones"]["state"], "ok")
        total = sum(p["value"] for p in self.graph("cycling", "distance", days=0)["points"])
        outdoor = [a for a in self.get("/api/activities?type=road_biking&days=0")["items"]]
        self.assertAlmostEqual(total, sum(a["distance_m"] for a in outdoor), delta=len(outdoor))

    def test_adaptive_athletes_are_never_compared_unfairly(self):
        self.person("adaptive_athletes")
        self.assertEqual(self.get("/api/trends")["tabs"], ["cycling", "other"])
        self.assertEqual(self.graph("cycling", "speed", days=0)["groups"], ["Handcycling"], "and the e-bike has no speed graph")
        types = {t["type"]: t for t in self.get("/api/trends?sport=other")["types"]}
        self.assertEqual((types["wheelchair_push_run"]["sessions"], types["wheelchair_push_run"]["meters"]), (3, 12_000))

    def test_swims_use_the_pools_own_units(self):
        self.person("new_swimmer")
        got = self.graph("swimming", "swim_pace", days=0)
        self.assertEqual({(p["group"], p["unit"]) for p in got["points"]}, {("25 yd", "yd")})
        swum = 13 * 25 * .9144
        self.assertAlmostEqual(self.graph("swimming", "swim_distance", by="session", days=0)["points"][0]["value"], swum, delta=.2)

    def test_a_multisport_race_is_counted_once(self):
        self.person("triathlete")
        load = self.get("/api/load?days=3")
        parent, = [s for s in load["flagged"] if s["type"] == "multi_sport"]
        self.assertFalse(parent["included"])
        day = self.get(f"/api/load/day?date={parent['start'][:10]}")["sessions"]
        self.assertEqual(sum(s["counted_s"] for s in day), (15 + 3 + 70 + 41) * 60)
        self.assertEqual({k: v["bpm"] for k, v in self.get("/api/training-settings")["max_hr"].items() if k != "other"},
                         {"running": 190, "cycling": 184, "swimming": 172})

    def test_a_real_break_isnt_missing_data(self):
        self.person("coming_back")
        self.assertEqual(len(self.get("/api/load?days=3650")["building"]), 1)

    def test_an_older_athletes_own_maximum_is_used(self):
        self.person("older_athlete")
        self.assertEqual(self.graph("running", "zones", days=0)["floors"], [75, 90, 105, 120, 135])

    def test_units_can_be_changed(self):
        self.person("new_cyclist")
        self.assertEqual(self.call("/api/training-settings", {"units": "imperial"})[0], 200)
        self.assertEqual({self.get("/api/trends")["units"], self.get("/api/state")["summary"]["units"],
                          self.graph("cycling", "distance")["units"]}, {"imperial"})


class RunnersOfEveryLevel(PersonTest):
    """The same rules give each runner what their own data supports."""

    def times(self):
        return {r["target"]: r for r in self.graph("running", "race_times", days=0)["rows"]}

    def test_a_new_runner(self):
        self.person("new_runner")
        self.assertEqual({r["state"] for r in self.times().values()}, {"not_enough"}, "1.2 km walk-runs are too short")
        self.assertTrue(all(r["seconds"] is None and r["reason"] for r in self.times().values()))
        cards = self.cards("running")
        self.assertEqual((cards["long_run"]["progress"]["need"], cards["efficiency"]["state"]), (30, "not_enough"))
        self.assertNotIn("steady_pace", cards, "there's no heart rate to use")

    def test_an_amateur_with_a_marked_5k(self):
        self.person("amateur_runner")
        got = self.times()
        self.assertEqual([(got[n]["state"], got[n]["kind"]) for n in got],
                         [("ok", "result"), ("reliable", "estimate"), ("rough", "estimate"), ("rough", "estimate")])
        self.assertEqual((got["5K"]["seconds"], got["10K"]["seconds"], got["10K"]["source"]["official"]), (1500, 3149, True))
        self.assertEqual(got["Marathon"]["source"]["marked"], None, "a 5K can't reach a marathon, so a long training run is used")
        cards = self.cards("running")
        for name in ("gap", "efficiency", "steady_pace", "long_run", "cadence", "decoupling", "best_efforts"):
            self.assertEqual(cards[name]["state"], "ok", name)
        self.assertTrue(all(p["value"] == 164 or p["value"] == 166 for p in self.graph("running", "cadence", days=0)["points"]))

    def test_a_professional_with_an_official_10k(self):
        self.person("pro_runner")
        got = self.times()
        self.assertEqual((got["10K"]["kind"], got["10K"]["seconds"]), ("result", 1695))
        self.assertEqual((got["Half marathon"]["state"], got["5K"]["state"], got["Marathon"]["state"]), ("reliable", "reliable", "rough"))
        self.assertLess(got["5K"]["seconds"], 830)

    def test_coming_back_after_a_break(self):
        self.person("coming_back")
        self.assertEqual({r["state"] for r in self.times().values()}, {"rough", "not_enough"})
        last = self.graph("running", "long_run", days=0)["points"][-1]
        self.assertEqual((last["value"], last["longest"] > 2900), (0, True), "only compared with the run since the break")

    def test_marking_an_effort_changes_the_estimate_until_its_undone(self):
        self.person("older_athlete")
        before = self.times()["10K"]
        self.assertEqual((before["state"], before["source"]["marked"]), ("rough", None))
        run = before["source"]["id"]
        self.assertEqual(self.call("/api/activity-note", {"id": run, "effort": "race", "official_distance_m": 8000, "official_seconds": 2880})[0], 200)
        got = self.times()["10K"]
        self.assertEqual((got["state"], got["source"]["metres"], got["seconds"]), ("reliable", 8000, 3657))
        self.assertEqual(self.graph("running", "race_times", days=0)["points"][-1]["state"] in ("reliable", "rough", "ok"), True)
        self.call("/api/activity-note", {"id": run, "effort": None, "official_distance_m": None, "official_seconds": None})
        self.assertEqual(self.times()["10K"], before)


class CyclistsOfEveryKind(PersonTest):
    def test_a_new_cyclist_without_a_power_meter(self):
        self.person("new_cyclist")
        page = self.get("/api/trends?sport=cycling")
        self.assertEqual([s["section"] for s in page["sections"]], ["Overview", "Training load", "Technique", "Advanced"])
        self.assertEqual([c["name"] for c in page["sections"][-1]["cards"]], ["acwr"], "no power metrics")
        for name in ("avg_power", "threshold", "best_power", "weight_power"):
            self.assertEqual(self.graph("cycling", name)["state"], "hidden", name)

    def test_a_professional_with_two_power_meters(self):
        self.person("pro_cyclist")
        got = {r["target"]: r for r in self.graph("cycling", "threshold", days=0)["rows"]}
        self.assertEqual({k: (r["state"], r["value"]) for k, r in got.items()},
                         {"Power meter 1": ("reliable", 380), "Power meter 2": ("rough", 247)})
        average = [p["value"] for p in self.graph("cycling", "avg_power", days=0)["points"] if p["group"] == "Power meter 1"]
        self.assertLess(max(average), 310, "a tenth of each ride is spent coasting, and that counts")
        for p in self.graph("cycling", "weight_power", days=0)["points"]:
            self.assertTrue(3.5 < p["value"] < 6, p)
        self.assertEqual(self.graph("cycling", "cadence", days=0)["points"][0]["value"], 85)

    def test_motors_and_hands_arent_compared_with_legs(self):
        self.person("adaptive_athletes")
        for name in ("avg_power", "threshold", "best_power"):
            got = self.graph("cycling", name, days=0)
            self.assertTrue(all("Handcycling" in g for g in got["groups"]), (name, got["groups"]))
        self.assertEqual({r["value"] for r in self.graph("cycling", "threshold")["rows"]}, {86})

    def test_marking_a_test(self):
        self.person("triathlete")
        before, = self.graph("cycling", "threshold")["rows"]
        self.assertEqual((before["state"], before["value"]), ("rough", 180))
        self.call("/api/activity-note", {"id": before["source"]["id"], "effort": "test"})
        self.assertEqual(self.graph("cycling", "threshold")["rows"][0]["state"], "reliable")


class SwimmersOfEveryKind(PersonTest):
    def speeds(self):
        return {r["target"]: r for r in self.graph("swimming", "critical_swim_speed", days=0)["rows"]}

    def test_a_new_swimmer_in_a_yard_pool(self):
        self.person("new_swimmer")
        self.assertEqual({r["state"] for r in self.speeds().values()}, {"not_enough"})
        self.assertTrue(all(r["value"] is None for r in self.speeds().values()))
        best = self.graph("swimming", "best_swims", days=0)["rows"]
        self.assertEqual({r["target"].split(" · ", 1)[1] for r in best}, {"Freestyle · 25 yd pool"}, "drills aren't swims")
        self.assertIn("200 yd · Freestyle · 25 yd pool", {r["target"] for r in best})
        self.assertEqual(self.graph("swimming", "stroke_distance", days=0)["points"][0]["unit"], "yd")

    def test_a_competitive_swimmer(self):
        self.person("competitive_swimmer")
        free = self.speeds()["Freestyle · 25 m pool"]
        self.assertEqual((free["state"], [(u["distance"], u["seconds"]) for u in free["used"]]),
                         ("reliable", [(200, 128), (400, 272), (800, 560)]))
        self.assertEqual(free["value"], 72)
        groups = set(self.graph("swimming", "best_swims", days=0)["groups"])
        self.assertIn("100 m · Freestyle · 50 m pool", groups)
        self.assertIn("100 m · Backstroke · 25 m pool", groups)
        self.assertEqual({p["group"] for p in self.graph("swimming", "swolf", days=0)["points"]},
                         {"Freestyle · 25 m pool · Garmin", "Backstroke · 25 m pool · Garmin", "Freestyle · 50 m pool · Garmin"})

    def test_only_open_water(self):
        self.person("open_water_swimmer")
        cards = self.cards("swimming")
        self.assertEqual(self.graph("swimming", "swim_pace", days=0)["groups"], ["open water"])
        for name in ("best_swims", "critical_swim_speed", "stroke_rate", "stroke_distance", "swolf"):
            self.assertNotIn(name, cards)

    def test_marking_a_long_swim_doesnt_mark_the_shorter_ones_inside_it(self):
        self.person("triathlete")
        before = self.speeds()["Freestyle · 25 m pool"]
        self.assertEqual((before["state"], {u["marked"] for u in before["used"]}), ("not_enough", set()), "an even pace can't be all-out")
        swim = self.graph("swimming", "best_swims", days=0)["rows"][0]["id"]
        self.assertEqual(self.call("/api/activity-note", {"id": swim, "effort": "all_out"})[0], 200)
        self.assertEqual(self.speeds()["Freestyle · 25 m pool"]["state"], "not_enough")


class AdvancedMetrics(PersonTest):
    def test_acwr_never_comes_without_its_warning(self):
        for who in people.PEOPLE:
            self.person(who)
            for sport in self.get("/api/trends")["tabs"]:
                card = self.cards(sport).get("acwr")
                self.assertEqual(sport == "other" and card is not None, False, who)
                if card:
                    for got in (card, self.graph(sport, "acwr", days=0)):
                        with self.subTest(who=who, sport=sport, state=got["state"]):
                            self.assertIn("Not an injury predictor", got["warning"])
                            self.assertTrue(all({"week", "usual"} <= set(p) for p in got.get("points", [])))
            self.srv.stop()

    def test_acwr_for_different_people(self):
        for who, sport, state in (("new_runner", "running", "not_enough"), ("coming_back", "running", "not_enough"),
                                  ("pro_runner", "running", "ok"), ("pro_cyclist", "cycling", "ok"), ("competitive_swimmer", "swimming", "ok")):
            self.person(who)
            got = self.graph(sport, "acwr", days=0)
            self.assertEqual((got["state"], bool(got["points"])), (state, state == "ok"), who)
            self.srv.stop()

    def test_critical_speed_is_rough_or_not_shown(self):
        for who in ("new_runner", "amateur_runner", "pro_runner", "older_athlete"):
            self.person(who)
            row, = self.graph("running", "critical_speed", days=0)["rows"]
            self.assertIn(row["state"], ("rough", "not_enough"), who)
            self.assertEqual(row["value"] is None, row["state"] == "not_enough", who)
            self.srv.stop()

    def test_critical_speed_from_real_files(self):
        """Everyone else runs at a steady pace, so without this nobody would get a number."""
        self.person("pro_runner")
        got = self.graph("running", "critical_speed", days=0)
        row, = got["rows"]
        self.assertEqual([(u["distance"], u["seconds"]) for u in row["used"]], [(400, 56), (800, 124), (5000, 860)])
        self.assertEqual((row["state"], row["value"]), ("rough", 175.0))      # slope 2,272,267 / 397,578 = 5.715 m/s
        self.assertEqual([(p["value"], p["state"]) for p in got["points"]], [(175.0, "rough")])

    def test_critical_power_isnt_offered(self):
        self.person("pro_cyclist")
        self.assertEqual(self.call("/api/derived?sport=cycling&name=critical_power")[0], 400)


class WrongChoices(PersonTest):
    def test_metrics_that_dont_apply_are_refused(self):
        self.person("triathlete")
        for query in ("name=steps&sport=running", "name=hrv&sport=swimming", "name=pace&sport=cycling", "name=climb&sport=swimming",
                      "name=speed&sport=running", "name=distance&sport=other", "name=zones&sport=other", "name=distance",
                      "name=distance&sport=rowing", "name=time&sport=running&by=session", "name=pace&sport=running&by=month", ""):
            code, d = self.call("/api/derived?" + query)
            self.assertEqual((code, bool(d.get("error"))), (400, True), query)
        for sport in ("rowing", "health", "Running"):
            self.assertEqual(self.call("/api/trends?sport=" + sport)[0], 400, sport)


if __name__ == "__main__":
    unittest.main()
