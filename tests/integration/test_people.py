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
                        self.assertTrue(all(p["value"] is not None for p in got["points"]), where)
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
