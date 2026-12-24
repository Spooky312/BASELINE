"""End-to-end API checks: start the real server on a synthetic database and
exercise every endpoint, the write guards, uploads and backups.

    python tests/make_fixture.py --out /tmp/fx
    FIXTURE_DIR=/tmp/fx python -m unittest tests/test_api.py -v
"""
from __future__ import annotations

import csv
import io
import json
import sqlite3
import sys
import time
import unittest
import urllib.error
import urllib.request
from contextlib import closing
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from support import PHONE_ORIGIN, LiveServer, fixture_dir  # noqa: E402


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = fixture_dir()
        if not fx:
            raise unittest.SkipTest("set FIXTURE_DIR to a folder made by tests/make_fixture.py")
        cls.srv = LiveServer(fx)
        cls.base, cls.token = cls.srv.base, cls.srv.token

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    # -- helpers -------------------------------------------------------------
    def get(self, path: str, *, base: str | None = None) -> dict:
        with urllib.request.urlopen((base or self.base) + path, timeout=30) as r:
            self.assertEqual(r.status, 200, path)
            d = json.loads(r.read())
        if isinstance(d, dict):
            self.assertNotIn("error", d, f"{path}: {d.get('error')}")
        return d

    def post(self, path: str, body: bytes = b"{}", token: bool = True, headers: dict | None = None,
             *, server: LiveServer | None = None) -> tuple[int, dict]:
        target = server or self.srv
        h = {"Content-Type": "application/json", **(headers or {})}
        if token:
            h["X-Sync-Token"] = target.token
        req = urllib.request.Request(target.base + path, data=body, method="POST", headers=h)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read() or b"{}")

    # -- reads ---------------------------------------------------------------
    def test_page_and_assets(self):
        for p in ("/", "/static/lib.js", "/static/views.js", "/static/running-trends.js", "/static/recovery.js", "/static/training.js",
                  "/static/pages.js", "/static/app.js"):
            with urllib.request.urlopen(self.base + p, timeout=5) as r:
                self.assertEqual(r.status, 200, p)
                self.assertGreater(len(r.read()), 500, p)

    def test_full_health_csv(self):
        # The full export retains every saved health record and calculated trends,
        # including data older than the default periods on the dashboard.
        with urllib.request.urlopen(self.base + "/api/export.csv", timeout=60) as response:
            self.assertEqual(response.status, 200)
            self.assertIn("text/csv", response.headers["Content-Type"])
            self.assertIn('attachment; filename="baseline-export-', response.headers["Content-Disposition"])
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            csv.field_size_limit(sys.maxsize)
            rows = list(csv.DictReader(io.TextIOWrapper(response, encoding="utf-8", newline="")))
        by_kind = {}
        for row in rows:
            by_kind.setdefault(row["record_type"], []).append(row)
        conn = sqlite3.connect(f"file:{self.srv.db}?mode=ro", uri=True)
        try:
            for table in ("daily_metrics", "hourly_metrics", "sleep_intervals", "activities", "routes",
                          "activity_analysis", "raw_json", "field_info"):
                self.assertEqual(len(by_kind[table]), conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], table)
            expected = conn.execute("SELECT activity_id, distance_m FROM activities WHERE distance_m > 0 LIMIT 1").fetchone()
        finally:
            conn.close()
        workout = next(r for r in by_kind["activities"] if r["activity_id"] == str(expected[0]))
        self.assertEqual(json.loads(workout["details_json"])["distance_m"], expected[1])
        measurement = next(r for r in by_kind["workout_measurement"]
                           if r["activity_id"] == str(expected[0]) and r["field"] == "distance_m")
        self.assertEqual((float(measurement["value"]), measurement["unit"]), (expected[1], "m"))
        self.assertTrue(any(json.loads(r["details_json"])["track"] for r in by_kind["routes"]))
        self.assertTrue(any(json.loads(r["details_json"])["payload"] for r in by_kind["raw_json"]))
        for kind in ("daily_trend", "health_metric_summary", "sleep_night", "sleep_stages", "sleep_summary",
                     "sport_trend", "sport_metric_summary", "workout_effort", "training_load"):
            self.assertTrue(by_kind[kind], kind)
        self.assertNotIn("fetch_log", by_kind)
        self.assertNotIn("rate_limit", by_kind)
        self.assertTrue(any(r["field"] == "steps" and r["unit"] == "steps" for r in by_kind["daily_trend"]))

    def test_csv_with_no_database(self):
        empty = LiveServer(None)
        try:
            with urllib.request.urlopen(empty.base + "/api/export.csv", timeout=5) as r:
                reader = csv.DictReader(io.TextIOWrapper(r, encoding="utf-8", newline=""))
                self.assertIn("record_type", reader.fieldnames)
                self.assertEqual(list(reader), [])
            self.assertFalse(empty.db.exists())
        finally:
            empty.stop()

    def test_state_summary(self):
        s = self.get("/api/state")
        self.assertTrue(s["summary"]["exists"])
        self.assertGreater(s["summary"]["counts"]["activities"], 20)
        self.assertIn("backups", s)
        w = s["next_window"]
        self.assertLessEqual(w["start"], w["end"])
        sources = {x["source"] for x in s["summary"]["sources"]}
        self.assertEqual(sources, {"apple_health", "garmin"})

    def test_every_metric(self):
        from baseline.dashboard.server import SERIES  # noqa: PLC0415
        for name in SERIES:
            for days in (30, 365, 0):
                d = self.get(f"/api/metric?name={name}&days={days}")
                self.assertIn("found", d, name)
        self.assertGreater(len(self.get("/api/metric?name=hrv&days=0").get("weekly", [])), 4)

    def test_field_pages_and_references(self):
        d = self.get("/api/metric?field=hk.WalkingSpeed&days=0")
        self.assertTrue(d["found"])
        self.assertTrue(d.get("refs"), "walking speed reference lines")
        d = self.get("/api/metric?field=hk.HeartRateRecoveryOneMinute&days=0")
        self.assertEqual(d["unit"], "bpm")
        self.assertTrue(d.get("facts"))

    def test_catalog_groups_correlate(self):
        self.assertTrue(self.get("/api/catalog"))
        groups = self.get("/api/group")["groups"]
        self.assertGreater(groups["mobility"], 0)
        self.assertGreater(groups["nutrition"], 0)
        self.assertGreater(groups["hearing"], 0)
        for g in groups:
            self.assertTrue(self.get(f"/api/group?name={g}")["cards"], g)
        self.assertIn("rho", json.dumps(self.get("/api/correlate?a=sleep_seconds&b=hrv&lag=1")))

    def test_workouts_and_run_detail(self):
        lst = self.get("/api/activities?type=all&days=0")
        items = lst.get("activities") or lst.get("items") or []
        self.assertTrue(items)
        run = next(a for a in items if a.get("type") == "running")
        w = self.get(f"/api/workout?id={run['id']}")
        blob = json.dumps(w)
        for key in ("splits", "efforts", "zones"):
            self.assertIn(key, blob, key)

    def test_garmin_watch_zones_and_csv_provenance(self):
        from make_fixture import SUMMARY_ZONE_WORKOUT_ID, WATCH_ZONE_WORKOUT_ID, add_watch_zone_workouts  # noqa: PLC0415

        watch_server = LiveServer(None)
        self.addCleanup(watch_server.stop)
        add_watch_zone_workouts(watch_server.db)
        base = watch_server.base
        workout = self.get(f"/api/workout?id={WATCH_ZONE_WORKOUT_ID}", base=base)["zones"]
        self.assertEqual((workout["origin"], workout["total_s"], workout["method"]), ("garmin_watch", 240, "Lactate threshold"))
        zone = next(z for z in workout["zones"] if z["zone"] == 2)
        self.assertEqual((zone["from"], zone["to"], zone["seconds"]), (118, 142, 60))
        metrics = zone["cross_engineered"]
        self.assertEqual((metrics["distance_m"], metrics["distance_sample_s"], metrics["avg_power_w"]), (210, 60, 0))
        profile, = self.get("/api/training-settings", base=base)["garmin_zones"]
        self.assertEqual((profile["sport"], profile["floors"], profile["method"]),
                         ("running", [105, 120, 145, 165, 185], "Maximum heart rate"))

        summary = self.get(f"/api/workout?id={SUMMARY_ZONE_WORKOUT_ID}", base=base)["zones"]
        self.assertEqual(summary["origin"], "garmin_summary")
        self.assertEqual([z["seconds"] for z in summary["zones"]], [0, 60, 60, 120, 0])
        self.assertTrue(all(z["from"] is None and z["to"] is None and z["cross_engineered"] is None for z in summary["zones"]))

        with urllib.request.urlopen(base + "/api/export.csv", timeout=60) as response:
            rows = [(row, json.loads(row["details_json"]))
                    for row in csv.DictReader(io.TextIOWrapper(response, encoding="utf-8", newline=""))
                    if row["dataset"] == "heart_rate_zone" and row["activity_id"] == str(WATCH_ZONE_WORKOUT_ID)]
        rows = {row["field"]: (row, details) for row, details in rows if details["zone"] == 2}
        native, native_details = rows["zone_time_s"]
        self.assertEqual((native["record_type"], float(native["value"]), native["unit"]), ("workout_zone", 60, "s"))
        self.assertEqual((native_details["from_bpm"], native_details["to_bpm"], native_details["origin"]), (118, 142, "garmin_watch"))
        distance, details = rows["distance_m"]
        self.assertEqual((distance["record_type"], float(distance["value"]), distance["unit"]), ("cross_engineered", 210, "m"))
        self.assertEqual((details["sample_s"], details["distance_sample_s"], details["method"]), (60, 60, "Lactate threshold"))

    def test_running_trends_reference_and_csv(self):
        from make_fixture import WATCH_ZONE_WORKOUT_ID, add_watch_zone_workouts  # noqa: PLC0415

        watch_server = LiveServer(None)
        self.addCleanup(watch_server.stop)
        add_watch_zone_workouts(watch_server.db)
        base = watch_server.base

        def metric(name):
            return self.get(f"/api/derived?name={name}&sport=running&by=week", base=base)

        ref_url = "/api/training-settings"
        save_current = b'{"running_zone_reference":"save_current"}'
        preview = metric("zones")
        self.assertIsNone(preview["reference"])
        self.assertEqual(preview["floors"], [105, 120, 145, 165, 185])
        watched, summary = preview["points"][:2]
        self.assertEqual((watched["n"], watched["hr_runs"], watched["time_s"], watched["distance_runs"]), (1, 1, 240, 1))
        self.assertGreater(watched["distance_m"], 800)
        self.assertEqual((summary["n"], summary["hr_runs"], summary["distance_runs"]), (1, 0, 0))
        self.assertIsNone(summary["time_s"])
        self.assertIsNone(summary["distance_m"])
        self.assertTrue(preview["points"][-1]["so_far"])

        structure = metric("week_structure")["points"][0]
        self.assertEqual((structure["date"], structure["end"], structure["so_far"]), ("2026-02-23", "2026-03-01", False))
        self.assertEqual((structure["value"], structure["n"], structure["seconds"], structure["gap_days"]), (1, 1, 240, 6))
        self.assertEqual((structure["outdoor_distance_m"], structure["indoor_distance_m"]), (0, 840))
        self.assertEqual(structure["days"], [False, False, False, False, False, False, True])

        self.assertEqual(self.post(ref_url, save_current, token=False, server=watch_server)[0], 403)
        self.assertEqual(self.post(ref_url, b'{"running_zone_reference":[100,120,140,160,180]}', server=watch_server)[0], 400)
        status, saved = self.post(ref_url, save_current, server=watch_server)
        self.assertEqual(status, 200)
        reference = saved["running_zone_reference"]
        self.assertEqual(reference["floors"], preview["floors"])

        # A sync can bring revised Garmin floors. The saved comparison is stable.
        with closing(sqlite3.connect(watch_server.db)) as conn, conn:
            conn.execute("UPDATE raw_json SET payload = json_set(payload, '$[0].zone1Floor', 135, '$[0].zone2Floor', 150,"
                         " '$[0].zone3Floor', 160, '$[0].zone4Floor', 180, '$[0].zone5Floor', 195)"
                         " WHERE metric = 'heart_rate_zones'")
        pinned = metric("zones")
        self.assertEqual(pinned["current_floors"], [135, 150, 160, 180, 195])
        self.assertEqual(pinned["reference"], reference)
        self.assertEqual(pinned["points"], preview["points"])
        self.assertEqual(self.get(ref_url, base=base)["running_zone_reference"], reference)
        self.assertEqual(self.post(ref_url, save_current, server=watch_server)[0], 200)
        replaced = metric("zones")
        self.assertEqual(replaced["floors"], pinned["current_floors"])
        self.assertEqual(replaced["points"][0]["time_parts_s"][0], 60)
        workout = self.get(f"/api/workout?id={WATCH_ZONE_WORKOUT_ID}", base=base)["zones"]
        self.assertEqual((workout["origin"], workout["total_s"]), ("garmin_watch", 240))

        with urllib.request.urlopen(base + "/api/export.csv", timeout=60) as response:
            csv.field_size_limit(sys.maxsize)
            rows = [(row, json.loads(row["details_json"])) for row in
                    csv.DictReader(io.TextIOWrapper(response, encoding="utf-8", newline=""))
                    if row["dataset"] in ("running_week_structure", "running_intensity_mix")]
        self.assertTrue(rows)
        self.assertTrue(all(row["record_type"] == "cross_engineered" for row, _ in rows))
        indoor, week = next((row, d) for row, d in rows if row["field"] == "indoor_distance_m"
                            and row["date"] == structure["date"])
        self.assertEqual((float(indoor["value"]), indoor["unit"], week["run_days"]), (840, "m", structure["days"]))
        zone, provenance = next((row, d) for row, d in rows if row["field"] == "zone_time_s"
                                and row["date"] == watched["date"] and d["zone"] == 0)
        self.assertEqual((float(zone["value"]), zone["unit"]), (60, "s"))
        self.assertEqual((provenance["to_bpm_exclusive"], provenance["reference"]["floors"]), (135, replaced["floors"]))
        missing, _ = next((row, d) for row, d in rows if row["field"] == "zone_distance_m"
                          and row["date"] == summary["date"] and d["zone"] == 0)
        self.assertEqual(missing["value"], "")

    def test_metric_guide_reads_optional_profile_without_creating_storage(self):
        from recovery_samples import add_recovery_days  # noqa: PLC0415

        srv = LiveServer(None)
        self.addCleanup(srv.stop)
        path = "/api/metric-guide"
        empty = self.get(path, base=srv.base)
        self.assertFalse(srv.db.exists(), "reading the guide should not create a database")
        self.assertNotIn("BMI of", empty["health"]["weight"]["reference"])
        self.assertIn("7–9 hours", empty["health"]["sleep_seconds"]["reference"])
        self.assertEqual(empty["fields"]["hk.WalkingSpeed"], ["walking_speed", "m/s"])
        self.assertIn("method", empty["sport"]["running/pace"])
        score = self.get("/api/metric?field=dailySleepDTO.sleepScores.overall.value")
        self.assertEqual(score["latest_source"], "garmin")

        status, saved = self.post("/api/recovery", b'{"age": 65, "height_cm": 180}', server=srv)
        self.assertEqual(status, 200, saved)
        add_recovery_days(srv.db, date.fromisoformat(saved["today"]))
        guide = self.get(path, base=srv.base)
        self.assertIn("7–8 hours", guide["health"]["sleep_seconds"]["reference"])
        self.assertIn("BMI of 22.2", guide["health"]["weight"]["reference"])
        self.assertEqual(guide["health"]["hydration"], self.get("/api/recovery", base=srv.base)["explanations"]["hydration"])

    def test_recovery_empty_settings_readings_and_csv(self):
        from recovery_samples import add_recovery_days  # noqa: PLC0415

        srv = LiveServer(None)
        self.addCleanup(srv.stop)
        path = "/api/recovery"
        empty = self.get(path, base=srv.base)
        self.assertFalse(srv.db.exists(), "reading Recovery should not create a database")
        self.assertEqual(empty["timer"]["state"], "missing")
        self.assertIsNone(empty["intensity"]["weighted_minutes"])
        self.assertIsNone(empty["hydration"]["value_ml"])
        self.assertTrue(all(row is None for row in empty["readings"].values()))

        def save(body, **kwargs):
            return self.post(path, json.dumps(body).encode(), server=srv, **kwargs)

        self.assertEqual(save({"timer_hours": 12}, token=False)[0], 403)
        self.assertEqual(save({"timer_hours": 12}, headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(save({"weekly_intensity_goal": 150, "age": True})[0], 400)
        self.assertFalse(srv.db.exists(), "invalid settings should leave first-run storage untouched")
        status, saved = save({"weekly_intensity_goal": 160, "timer_hours": 12, "age": 65, "height_cm": 180})
        self.assertEqual(status, 200, saved)
        self.assertEqual(saved["settings"], {"weekly_intensity_goal": 160, "age": 65, "height_cm": 180})
        self.assertTrue(43190 <= saved["timer"]["seconds_left"] <= 43200)
        self.assertIn("sync", self.get("/api/state", base=srv.base))

        add_recovery_days(srv.db, date.fromisoformat(saved["today"]))
        data = self.get(path, base=srv.base)
        self.assertEqual((data["intensity"]["weighted_minutes"], data["intensity"]["goal_minutes"]), (50, 160))
        self.assertEqual((data["hydration"]["value_ml"], data["hydration"]["goal_ml"], data["hydration"]["source"]),
                         (2000, 2500, "garmin"))
        self.assertEqual(data["readings"]["weight"]["value"], 72)
        self.assertEqual(data["readings"]["hrv"]["usual"]["days"], 7)
        self.assertEqual(data["readings"]["sleep_seconds"]["value"], 27000)
        self.assertIn("7–8 hours", data["explanations"]["sleep_seconds"]["reference"])
        self.assertIn("BMI of 22.2", data["explanations"]["weight"]["reference"])
        self.assertEqual(set(data["explanations"]), {"timer", "intensity", "hydration", *data["readings"]})
        self.assertEqual(save({"weekly_intensity_goal": 200, "height_cm": -1})[0], 400)
        self.assertEqual(self.get(path, base=srv.base)["settings"]["weekly_intensity_goal"], 160)

        with urllib.request.urlopen(srv.base + "/api/export.csv", timeout=30) as response:
            rows = [r for r in csv.DictReader(io.TextIOWrapper(response, encoding="utf-8", newline=""))
                    if r["dataset"].startswith("recovery_")]
        weighted = [r for r in rows if r["dataset"] == "recovery_intensity" and r["field"] == "weighted_minutes"]
        self.assertEqual({float(r["value"]) for r in weighted}, {30, 50})
        self.assertTrue(all(r["record_type"] == "cross_engineered" for r in rows))
        bmi = next(r for r in rows if r["dataset"] == "recovery_screening" and r["field"] == "bmi")
        self.assertAlmostEqual(float(bmi["value"]), 22.2, places=1)
        timer = next(r for r in rows if r["dataset"] == "recovery_timer")
        self.assertEqual(json.loads(timer["details_json"])["basis"], "Watch estimate entered by user")

        status, ended = save({"timer_hours": 0})
        self.assertEqual((status, ended["timer"]["state"], ended["timer"]["seconds_left"]), (200, "ended", 0))
        status, cleared = save({"timer_hours": None})
        self.assertEqual((status, cleared["timer"]["state"]), (200, "missing"))
        self.assertEqual(cleared["settings"], data["settings"])

    def test_day_week_sleep_load(self):
        s = self.get("/api/state")
        last = s["summary"]["date_range"]["last"]
        self.assertTrue(self.get(f"/api/day?date={last}")["hourly"])
        w = self.get("/api/week")
        self.assertTrue(w["metrics"])
        self.assertTrue(w["workouts"])
        self.assertTrue(self.get(f"/api/week?start={w['prev']}")["metrics"])
        sl = self.get("/api/sleep?days=0")
        self.assertTrue(sl["found"])
        self.assertGreater(len(sl["stage_nights"]), 20)
        self.assertTrue(any(n["segments"] for n in sl["stage_nights"]))
        self.assertTrue(any(n["source"] == "Garmin" for n in sl["stage_nights"]))
        long = [n["night"] for n in sl["nights"] if n["wake"] - n["bed"] > 16 * 60]
        self.assertEqual(long, [], "a night that runs over 16 h has swallowed part of another")
        if w.get("sleep"):
            self.assertLess(w["sleep"]["wake"] - w["sleep"]["bed"], 16 * 60)
        self.assertTrue(self.get("/api/load?days=180")["found"])
        self.get("/api/efficiency")
        self.get("/api/rhythm?name=steps&days=180")

    # -- writes --------------------------------------------------------------
    def test_writes_need_the_token(self):
        for path in ("/api/sync", "/api/import", "/api/backup", "/api/upload", "/api/cancel", "/api/settings",
                     "/api/activity-note", "/api/training-settings"):
            code, _ = self.post(path, token=False)
            self.assertEqual(code, 403, path)

    def test_cross_origin_refused(self):
        for origin in ("https://evil.example", "http://localhost.evil.com", "https://localhost:1"):
            code, _ = self.post("/api/backup", headers={"Origin": origin})
            self.assertEqual(code, 403, origin)

    def test_unknown_host_refused(self):
        # A DNS-rebinding page arrives with its own name in Host: no data for it.
        for path in ("/", "/api/state", "/api/metric?name=steps", "/api/export.csv"):
            req = urllib.request.Request(self.base + path, headers={"Host": "evil.example"})
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(req, timeout=5)
            self.assertEqual(e.exception.code, 403, path)
            e.exception.close()

    def test_phone_origin_allowed(self):
        host = PHONE_ORIGIN.split("//")[1]
        req = urllib.request.Request(self.base + "/api/state", headers={"Host": host})
        with urllib.request.urlopen(req, timeout=5) as r:
            self.assertEqual(r.status, 200)
        code, d = self.post("/api/backup", headers={"Origin": PHONE_ORIGIN, "Host": host})
        self.assertEqual(code, 200, d)

    def test_install_on_home_screen(self):
        with urllib.request.urlopen(self.base + "/static/manifest.webmanifest", timeout=5) as r:
            self.assertIn("manifest+json", r.headers["Content-Type"])
            m = json.loads(r.read())
        self.assertEqual(m["display"], "standalone")
        for icon in m["icons"]:
            with urllib.request.urlopen(self.base + "/static/" + icon["src"].split("/static/")[-1], timeout=5) as r:
                self.assertEqual(r.status, 200, icon["src"])
        page = urllib.request.urlopen(self.base + "/", timeout=5).read().decode()
        self.assertIn('rel="manifest"', page)
        self.assertIn("apple-touch-icon", page)

    def test_auto_sync_settings(self):
        st = self.get("/api/state")["auto_sync"]
        self.assertEqual(st["status"], "no Garmin key")       # CI has no key: never syncs by itself
        code, d = self.post("/api/settings", json.dumps({"auto_sync": True, "auto_sync_time": "05:45",
                                                         "timezone": "Europe/London"}).encode())
        self.assertEqual(code, 200, d)
        self.assertEqual((d["auto_sync"]["time"], d["auto_sync"]["timezone"]), ("05:45", "Europe/London"))
        code, _ = self.post("/api/settings", json.dumps({"auto_sync_time": "25:99"}).encode())
        self.assertEqual(code, 400)
        code, _ = self.post("/api/settings", json.dumps({"timezone": "Nowhere/Land"}).encode())
        self.assertEqual(code, 400)

    def test_load_by_sport(self):
        total = self.get("/api/load?days=30")
        parts = [self.get(f"/api/load?days=30&sport={s}") for s in ("running", "cycling", "swimming", "other")]
        self.assertAlmostEqual(sum(p["series"][-1]["fitness"] for p in parts if p["found"]), total["series"][-1]["fitness"], delta=.1)
        self.assertEqual([p["found"] for p in parts], [True, False, False, True])
        day = next(p for p in reversed(total["series"]) if p["load"])
        self.assertAlmostEqual(self.get(f"/api/load/day?date={day['date']}")["points"], day["load"], delta=.2)
        for bad in ("/api/load?sport=rowing", "/api/load/day?date=2026-03-01&sport=steps", "/api/load/day", "/api/load/day?date=2026-99-99"):
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(self.base + bad, timeout=5)
            with e.exception as reply:
                self.assertEqual(reply.code, 400, bad)
                self.assertTrue(json.loads(reply.read())["error"], bad)

    def test_workout_notes(self):
        run = next(a["id"] for a in self.get("/api/activities?type=running&days=0")["items"])

        def note(**body):
            return self.post("/api/activity-note", json.dumps(body).encode())

        code, d = note(id=run, effort="race", official_distance_m=5000, official_seconds=1500, counting="exclude")
        self.assertEqual((code, d["note"]["official_seconds"]), (200, 1500))
        w = self.get(f"/api/workout?id={run}")
        self.assertEqual((w["note"]["effort"], w["effort"]["how"], w["sport"]), ("race", "left out", "running"))
        self.assertIn(run, [f["id"] for f in self.get("/api/load?days=3650")["flagged"]])
        self.assertEqual(note(id=run, effort=None, official_distance_m=None, official_seconds=None, counting="auto"), (200, {"ok": True, "note": None}))
        for status, body in ((400, {"id": run}), (400, {"id": run, "effort": "fast"}), (400, {"effort": "race"}), (400, {"id": "1", "effort": "race"}),
                             (400, {"id": True, "effort": "race"}), (400, {"id": 2 ** 70, "effort": "race"}), (404, {"id": 1, "effort": "race"}),
                             (400, {"id": run, "official_distance_m": -5, "official_seconds": 10})):
            with self.subTest(body=body):
                code, d = note(**body)
                self.assertEqual((code, d["ok"]), (status, False))
                self.assertTrue(d["message"])

    def test_training_settings(self):
        def save(**body):
            return self.post("/api/training-settings", json.dumps(body).encode())

        before = self.get("/api/state")["auto_sync"]["time"]
        code, d = save(units="imperial", max_hr={"swimming": 172})
        self.assertEqual((code, d["units"], d["max_hr"]["swimming"]["bpm"], d["max_hr"]["swimming"]["for_sport"]), (200, "imperial", 172, True))
        self.assertEqual(self.post("/api/settings", b'{"auto_sync": false}')[0], 200)
        self.assertEqual(self.get("/api/training-settings")["max_hr_chosen"], {"swimming": 172}, "saving other settings mustn't erase these")
        self.assertEqual(self.get("/api/state")["auto_sync"]["time"], before)
        for bad in ({}, {"max_hr": {"swimming": 20}}, {"max_hr": {"rowing": 190}}, {"units": "stone"}):
            self.assertEqual(save(**bad)[0], 400, bad)
        self.assertEqual(save(units=None, max_hr={"swimming": None})[1]["max_hr_chosen"], {})

    def test_backup_now(self):
        code, d = self.post("/api/backup")
        self.assertEqual(code, 200, d)
        self.assertTrue(d["ok"])
        self.assertGreaterEqual(d["backups"]["count"], 1)

    def test_upload_rejects_non_exports(self):
        code, d = self.post("/api/upload", body=b"definitely not a health export",
                            headers={"Content-Type": "application/octet-stream"})
        self.assertEqual(code, 400, d)

    def test_upload_and_import(self):
        xml = (b'<?xml version="1.0"?><HealthData><ExportDate value="2020-01-02 10:00:00 +0000"/>'
               b'<Record type="HKQuantityTypeIdentifierStepCount" sourceName="w" unit="count" '
               b'startDate="2020-01-01 09:00:00 +0000" endDate="2020-01-01 10:00:00 +0000" value="1234"/></HealthData>')
        code, d = self.post("/api/upload", body=xml, headers={"Content-Type": "application/octet-stream"})
        self.assertEqual(code, 200, d)
        code, d = self.post("/api/import", body=json.dumps({"file": d["name"]}).encode())
        self.assertEqual(code, 200, d)
        self.assertIn("Backed up", d["message"])
        for _ in range(150):
            if not self.get("/api/state")["sync"]["running"]:
                break
            time.sleep(0.2)
        snap = self.get("/api/state")["sync"]
        self.assertEqual(snap.get("exit_code"), 0, snap)
        steps = self.get("/api/metric?name=steps&days=0")
        self.assertEqual(steps["first_date"], "2020-01-01")


if __name__ == "__main__":
    unittest.main()
