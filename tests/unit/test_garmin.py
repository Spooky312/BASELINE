"""garmin.py: Garmin's own data by topic, with made-up replies in Garmin's documented shapes."""
from __future__ import annotations

import json
import sys
import unittest
from datetime import date
from unittest import mock

from common import ROOT, DatabaseTest

sys.path.insert(0, str(ROOT / "tests"))
import garmin_samples as gs  # noqa: E402

from baseline.dashboard import garmin  # noqa: E402
from baseline.ingest import pull  # noqa: E402
from baseline.dashboard import server  # noqa: E402

TODAY = date(2026, 3, 31)


class FieldList(unittest.TestCase):
    def test_every_data_set_the_app_fetches_is_described(self):
        fetched = {m.name for m in pull.METRICS} | {"activity_detail", "activity_workouts", "activities"}
        self.assertEqual(set(garmin.FIELDS) | {"activity_types"}, fetched)
        self.assertEqual(sum(map(len, garmin.FIELDS.values())), 1852)

    def test_units_and_labels(self):
        for metric, field, want in (
                ("sleep", "dailySleepDTO.napTimeSeconds", ("Nap time", "s", 1)),          # a wrapper the docs leave out
                ("body_battery", "bodyBatteryActivityEvent[3].durationInMilliseconds", ("Body battery activity event: duration", "s", 0.001)),
                ("spo2", "averageSpO2", ("Average SpO₂", "%", 1)),
                ("hrv", "hrvSummary.lastNight5MinHigh", ("Last night 5-minute high", "", 1)),
                ("food_logs", "dailyNutritionContent.protein", ("Protein", "g", 1)),
                ("hydration", "valueInML", ("Value", "ml", 1)),
                ("weight_goals", "userGoalRanges[0].lowWeightGoalInGrams", ("Low weight goal", "kg", 0.001)),
                ("activities", "summarizedExerciseSets[0].maxWeight", ("Maximum weight", "kg", 0.001)),
                ("user_summary", "moderateIntensityMinutes", ("Moderate intensity minutes", "min", 1)),
                ("sleep", "dailySleepDTO.sleepScores.overall.value", ("Overall", "", 1))):        # not documented
            with self.subTest(field=field):
                got = garmin.describe(metric, field)
                self.assertEqual((got["label"], got["unit"], got["scale"]), want)

    def test_it_goes_into_the_docker_image(self):
        """The image only copied *.py, so the field list was left out."""
        copied = [line for line in (ROOT / "Dockerfile").read_text().splitlines() if line.startswith("COPY")]
        self.assertIn("COPY baseline/ ./baseline/", copied)
        self.assertNotIn("garmin_fields.json", (ROOT / ".dockerignore").read_text())

    def test_labels_read_well(self):
        bad = [(m, f, v[0]) for m, d in garmin.FIELDS.items() for f, v in d.items()
               if not v[0] or "  " in v[0] or v[0][0].islower() or " x" in v[0] or "sp o" in v[0].lower()]
        self.assertEqual(bad, [])

    def test_text_is_shown_as_words(self):
        self.assertEqual([garmin.pretty(x) for x in ("GOOD", "NO_CHANGE_BALANCED", "Porridge")], ["Good", "No change balanced", "Porridge"])
        self.assertEqual([garmin.fmt(v, u) for v, u in ((1500.0, "s"), (5400, "s"), (2.5, "kg"), (True, ""), (1200, ""))],
                         ["25:00", "1:30:00", "2.5 kg", "yes", "1,200"])


class Topics(DatabaseTest):
    def setUp(self):
        super().setUp()
        gs.store_days(lambda m, k, p: pull.store(self.conn, m, k, p), TODAY, 40)
        self.conn.commit()

    def topic(self, name):
        return garmin.topic_detail(self.conn, name, TODAY)

    def cards(self, name):
        return {c["label"]: c for c in self.topic(name)["cards"]}

    def test_sleep(self):
        cards = self.cards("sleep")
        self.assertEqual(list(cards)[:4], ["Sleep score", "Sleep", "Sleep need", "Usual sleep need"])
        self.assertEqual((cards["Sleep"]["latest"], cards["Sleep"]["unit"]), (27000 + 39 * 60, "s"))
        self.assertEqual((cards["Sleep score"]["latest"], cards["Sleep score"]["days"]), (79, 40))
        self.assertEqual((cards["Sleep need"]["latest"], cards["Sleep need"]["unit"]), ((470 + 39 % 20) * 60, "s"), "shown in hours")
        self.assertFalse([c for c in cards if "optimal" in c.lower()], "Garmin's target band isn't a measurement")
        self.assertEqual(cards["Sleep score: deep sleep"]["latest"], 20)
        states = {s["label"]: s for s in self.topic("sleep")["states"]}
        self.assertEqual(states["Sleep score rating"]["latest"], "Fair", "the last night's")
        self.assertEqual({r["value"]: r["days"] for r in states["Sleep score rating"]["recent"]}, {"Good": 20, "Fair": 11})
        self.assertIn("Sleep score: deep sleep rating", states)
        self.assertEqual(states["Breathing disruption severity"]["latest"], "None")
        naps, = [t for t in self.topic("sleep")["lists"] if t["title"].startswith("Daily nap")]
        self.assertEqual((naps["date"], naps["rows"]), (TODAY.isoformat(), [["20:00", "Ideal timing ideal duration", "0"]]))

    def test_nothing_private_or_bookkeeping(self):
        text = json.dumps([self.topic(t) for t in garmin.TOPICS])
        for hidden in ("a private note", "example.test", "calendarDate", "Calendar date", "Timestamp"):
            self.assertNotIn(hidden, text)

    def test_milliseconds_become_seconds(self):
        events, = self.topic("stress")["lists"]
        self.assertEqual(events["columns"][:3], ["Event type", "Duration", "Body battery impact"])
        self.assertEqual(events["rows"][0][:3], ["Sleep", "7:30:00", "60"])

    def test_stress_and_body_battery(self):
        cards = self.cards("stress")
        self.assertEqual((cards["High stress"]["latest"], cards["High stress"]["unit"]), (1800, "s"))
        self.assertEqual(cards["Body Battery charged"]["latest"], 99)

    def test_everything_else_with_data_gets_a_card(self):
        self.assertEqual(set(self.cards("fitness")), {"Fitness age", "Achievable fitness age", "Age", "Previous fitness age"})
        self.assertEqual(set(self.cards("food")) >= {"Energy eaten", "Protein", "Water", "Water goal", "Sweat loss"}, True)
        self.assertEqual(self.cards("cycle")["Usual cycle length"]["latest"], 28)
        self.assertEqual(self.cards("breathing")["Lowest SpO₂"]["unit"], "%")

    def test_hourly_readings(self):
        """Garmin's real SpO₂ reply had no daily figures, only hourly rows and a list naming their columns."""
        page = self.topic("breathing")
        cards = {c["label"]: c for c in page["cards"]}
        spo2 = cards["SpO₂, daily average"]
        self.assertEqual((spo2["latest"], spo2["unit"], spo2["days"], spo2["better"]), (95, "%", 40, "higher"))
        self.assertTrue(spo2["field"].startswith("reading:"), "no page of its own")
        self.assertIn("Acclimation level, daily average", cards)
        self.assertEqual(spo2["note"], "Averaged over each day's readings in Hourly SpO₂.")
        hourly, = [t for t in page["lists"] if t["title"] == "Hourly SpO₂"]
        self.assertEqual(hourly["columns"], ["Time", "Acclimation level", "SpO₂"], "named by the column list, time first")
        self.assertEqual([r[0] for r in hourly["rows"]], ["01:00", "02:00", "03:00"], "local time")
        self.assertEqual(hourly["rows"][0][2], "95 %")
        self.conn.execute("DELETE FROM daily_metrics WHERE field LIKE 'startTimestamp%'")
        hourly, = [t for t in self.topic("breathing")["lists"] if t["title"] == "Hourly SpO₂"]
        self.assertEqual((hourly["columns"][0], hourly["rows"][0][0]), ("Time (UTC)", "17:00"), "no local clock to go by")

    def test_a_reading_garmin_leaves_empty(self):
        """Real hourly SpO₂ rows came with no SpO₂ in them, only the time and acclimation level."""
        self.conn.execute("DELETE FROM daily_metrics WHERE field LIKE 'spO2HourlyAverages[%][2]'")
        page = self.topic("breathing")
        hourly, = [t for t in page["lists"] if t["title"] == "Hourly SpO₂"]
        self.assertEqual(hourly["columns"], ["Time", "Acclimation level"])
        self.assertNotIn("SpO₂, daily average", [c["label"] for c in page["cards"]])

    def test_readings_cut_to_a_count_are_left_out(self):
        """Over 200 readings, a day keeps only the count. Averaging the other days would be part-days alone."""
        self.conn.execute("DELETE FROM daily_metrics WHERE date_key = ? AND field LIKE 'spO2HourlyAverages[%'", (TODAY.isoformat(),))
        self.conn.execute("INSERT INTO daily_metrics (metric, date_key, field, value_num) VALUES ('spo2', ?, 'spO2HourlyAverages[len]', 480)",
                          (TODAY.isoformat(),))
        page = self.topic("breathing")
        self.assertFalse([c for c in page["cards"] if c["field"].startswith("reading:")])
        self.assertNotIn("Hourly SpO₂", [t["title"] for t in page["lists"]])

    def test_column_lists_are_not_tables(self):
        titles = [t["title"] for name in garmin.TOPICS for t in self.topic(name)["lists"]]
        self.assertFalse([t for t in titles if "escriptor" in t], titles)

    def test_a_change_is_only_judged_where_better_is_clear(self):
        gs.store_days(lambda m, k, p: pull.store(self.conn, m, k, p), TODAY, 130)    # enough to compare with the 90 days before
        cards = self.cards("sleep")
        self.assertIsNotNone(cards["Sleep score"]["change"])
        self.assertIsNone(cards["Sleep"]["change"]["favourable"], "more sleep isn't always better")

    def test_settings(self):
        snap = {s["title"]: {r["label"]: r["value"] for r in s["rows"]} for s in self.topic("settings")["snapshot"]}
        self.assertEqual(snap["Heart-rate zones"]["Zone 5 floor"], "171")
        self.assertEqual(snap["Profile"]["Measurement system"], "metric")
        goals = {r["label"]: r["value"] for r in self.topic("body")["snapshot"][0]["rows"]}
        self.assertEqual(goals["Low weight goal"], "68 kg", "Garmin sends grams")

    def test_only_topics_with_data_are_listed(self):
        names = [t["name"] for t in garmin.topic_summary(self.conn)]
        self.assertEqual(names, ["garmin.sleep", "garmin.stress", "garmin.breathing", "garmin.fitness", "garmin.body",
                                 "garmin.food", "garmin.cycle", "garmin.settings"])
        self.conn.execute("DELETE FROM daily_metrics WHERE metric = 'menstrual_cycle_summary'")
        self.assertNotIn("garmin.cycle", [t["name"] for t in garmin.topic_summary(self.conn)])
        # Garmin sends each day's food reply even when nothing was logged: its date and clocks only.
        self.conn.execute("DELETE FROM daily_metrics WHERE metric IN ('food_logs', 'hydration')"
                          " AND field NOT IN ('mealDate', 'dayStartTime')")
        self.assertNotIn("garmin.food", [t["name"] for t in garmin.topic_summary(self.conn)])
        self.assertIsNone(garmin.topic_detail(self.conn, "nonsense", TODAY))

    def test_on_the_server(self):
        with mock.patch.object(server, "local_today", lambda: TODAY):
            self.assertEqual(server.group_detail(self.conn, "garmin.sleep")["title"], "Sleep")
            self.assertEqual(server.group_detail(self.conn, "garmin.nonsense"), {"error": "unknown group"})
            self.assertIn({"name": "garmin.sleep", "title": "Sleep", "icon": "moon", "color": "var(--c-blue)", "days": 40},
                          server.group_summary(self.conn)["garmin"])
            page = server.metric_detail(self.conn, None, None, field="dailySleepDTO.sleepScores.overall.value")
            self.assertEqual((page["label"], page["points"][-1]["value"]), ("Sleep score", 79))
            nap = server.metric_detail(self.conn, None, None, field="dailySleepDTO.napTimeSeconds")
            self.assertEqual((nap["label"], nap["unit"]), ("Naps", "s"), "as on its card")

    def test_the_data_page_uses_the_same_names(self):
        labels = {f["field"]: (f["label"], f["unit"]) for g in server.catalog(self.conn)["groups"] for f in g["fields"]}
        self.assertEqual(labels["dailySleepDTO.napTimeSeconds"], ("Naps", "s"))
        self.assertEqual(labels["values.highStressDuration"], ("High stress", "s"))
        self.assertEqual(labels["dailySleepDTO.awakeCount"], ("Times awake", ""))


class AppleOnly(unittest.TestCase):
    def test_a_database_without_garmin_tables(self):
        import sqlite3
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE daily_metrics (metric, date_key, field, value_num, value_text)")
        self.assertEqual(garmin.topic_summary(conn), [])
        self.assertEqual(garmin.topic_detail(conn, "sleep", TODAY)["cards"], [])


class Workouts(DatabaseTest):
    def setUp(self):
        super().setUp()
        for n in range(3):
            a = dict(gs.ACTIVITY, activityId=501 + n, startTimeLocal=f"2026-03-0{1 + n // 2} 0{8 + n}:00:00",
                     activityTrainingLoad=50.0 + n)
            pull.store_activity(self.conn, a)
        pull.upsert_raw(self.conn, "activity_detail", "501", gs.DETAIL, "2026-03-01")
        pull.upsert_raw(self.conn, "activity_workouts", "501", gs.WORKOUTS, "2026-03-01")

    def test_each_days_scores(self):
        cards = {c["label"]: c for c in garmin.topic_detail(self.conn, "workouts", TODAY)["cards"]}
        load = cards["Garmin training load"]
        self.assertEqual([p["value"] for p in load["points"]], [101.0, 52.0], "added up for each day")
        self.assertEqual(cards["Aerobic training effect"]["latest"], 2.4)
        self.assertEqual(cards["Water lost (estimate)"]["unit"], "ml")
        self.assertTrue(load["field"].startswith("workout:"), "so the page doesn't link to a field page")

    def test_a_workouts_own_page(self):
        w = server.workout_detail(self.conn, 501)
        garmin_rows = {r["label"]: r["value"] for r in w["record"] if r["group"] == "Garmin"}
        self.assertEqual((garmin_rows["Aerobic training effect"], garmin_rows["Training effect label"]), ("2.4", "Aerobic base"))
        self.assertEqual(garmin_rows["Elapsed duration"], "41:00")
        tables = {t["title"]: t for t in w["garmin_lists"]}
        self.assertEqual(set(tables), {"Splits", "Strength sets", "Legs"})
        self.assertEqual(tables["Splits"]["rows"][0][:2], ["Interval active", "3"])
        self.assertEqual(tables["Legs"]["rows"][1][:2], ["2", "Active"])
        self.assertIn("Squat", tables["Strength sets"]["rows"][0])

    def test_apple_workouts_are_left_alone(self):
        pull.upsert_activity(self.conn, -1, {"type": "running", "start_time_local": "2026-03-01 08:00:00",
                                             "source": "apple_health", "source_name": "Watch", "payload": "{}"}, "2026-03-02")
        self.assertNotIn("garmin_lists", server.workout_detail(self.conn, -1))

    def test_no_workouts_no_cards(self):
        self.conn.execute("DELETE FROM activities")
        self.assertEqual(garmin.topic_detail(self.conn, "workouts", TODAY)["cards"], [])
        self.assertNotIn("garmin.workouts", [t["name"] for t in garmin.topic_summary(self.conn)])


if __name__ == "__main__":
    unittest.main()
