"""The real server running real jobs: syncs, imports, the daily sync and restoring."""
from __future__ import annotations

import contextlib
import http.client
import json
import re
import shutil
import sqlite3
import time
import unittest
from datetime import date, datetime, timedelta, timezone

from common import CommandTest, ServerTest
from fake_garmin import KEY, FakeGarmin

import fit_writer
from baseline.ingest import pull

EXPORT = (b'<?xml version="1.0"?><HealthData><ExportDate value="2026-03-02 10:00:00 +0000"/>'
          b'<Record type="HKQuantityTypeIdentifierStepCount" sourceName="w" unit="count" value="%d" '
          b'startDate="2026-03-01 09:00:00 +0000" endDate="2026-03-01 10:00:00 +0000"/></HealthData>')


class FirstSyncState(ServerTest):
    def test_status_stays_available_while_the_database_is_being_initialised(self):
        self.serve()
        self.srv.db.touch()

        def assert_waiting():
            code, state = self.call("/api/state")
            self.assertEqual(code, 200, state)
            self.assertIsInstance(state["sync"]["running"], bool)
            self.assertEqual(state["summary"], {"exists": False})

        with self.subTest("database file exists before any tables"):
            assert_waiting()
        with contextlib.closing(sqlite3.connect(self.srv.db)) as conn:
            conn.executescript(pull.SCHEMA + pull.routes.ROUTES_SCHEMA)
        with self.subTest("base tables exist before migration columns"):
            assert_waiting()
        with contextlib.closing(pull.init_db(self.srv.db)):
            code, state = self.call("/api/state")
        self.assertEqual(code, 200, state)
        self.assertIsInstance(state["sync"]["running"], bool)
        self.assertTrue(state["summary"]["exists"])


class OlderWorkouts(ServerTest):
    """A pool swim synced before the app could read one, then updated from the Sources page."""

    def setUp(self):
        self.garmin = FakeGarmin()
        self.addCleanup(self.garmin.stop)
        self.garmin.file = fit_writer.pool_swim([(25, 18, fit_writer.FREESTYLE)] * 8)
        self.serve(**self.garmin.env, SYNC_COOLDOWN_SECONDS="0")
        self.assertEqual(self.call("/api/redo-workouts", {})[1]["message"], "Every Garmin workout is already up to date.")
        self.assertEqual(self.call("/api/sync", {"days": 1})[0], 200)
        self.assertEqual(self.finished()["exit_code"], 0)

    def swim(self):
        return (self.call("/api/workout?id=101")[1]["analysis"] or {}).get("swim")

    def downloads(self):
        return len(self.garmin.paths("/download-service/"))

    def test_only_when_asked_and_with_a_backup(self):
        self.assertEqual((self.swim()["pool"]["group"], self.call("/api/state")[1]["redo"]["garmin"]), ("25 m", 0))
        with contextlib.closing(sqlite3.connect(self.srv.db)) as db:         # as an earlier version left it
            db.execute("DROP TABLE activity_analysis")
            db.commit()
        for file in (self.srv.tmp / "fit").iterdir():
            file.unlink()
        before = self.downloads()
        self.assertIsNone(self.swim())
        self.assertEqual(self.call("/api/sync", {"days": 1})[0], 200)
        self.assertEqual(self.finished()["exit_code"], 0)
        self.assertEqual((self.downloads(), self.call("/api/state")[1]["redo"]["garmin"]), (before, 1), "a sync never does it by itself")

        self.assertEqual(self.call("/api/redo-workouts", {}, token=False)[0], 403)
        self.assertEqual(self.call("/api/redo-workouts", {}), (200, {"ok": True, "message": "started"}))
        job = self.finished()
        self.assertEqual((job["exit_code"], job["trigger"], self.downloads()), (0, "redo", before + 1), job["lines"][-5:])
        self.assertEqual((self.swim()["best"], self.call("/api/state")[1]["redo"]["garmin"]), ({"freestyle": {"50": 50, "100": 100, "200": 200}}, 0))
        self.assertIn("redo", {b["reason"] for b in self.call("/api/state")[1]["backups"]["latest"]})
        self.assertEqual([p.name for p in (self.srv.tmp / "fit").iterdir()], ["101.fit"])

    def test_a_kept_file_needs_no_download(self):
        with contextlib.closing(sqlite3.connect(self.srv.db)) as db:
            db.execute("UPDATE activity_analysis SET calc_version = 0, swim = NULL")
            db.commit()
        before = self.downloads()
        self.assertEqual(self.call("/api/state")[1]["redo"]["kept"], 1)
        self.call("/api/redo-workouts", {})
        self.assertEqual(self.finished()["exit_code"], 0)
        self.assertEqual((self.swim()["lengths"], self.downloads()), (8, before))

    def test_no_backup_means_no_changes(self):
        with contextlib.closing(sqlite3.connect(self.srv.db)) as db:
            db.execute("UPDATE activity_analysis SET calc_version = 0")
            db.commit()
        shutil.rmtree(self.srv.tmp / "backups", ignore_errors=True)
        (self.srv.tmp / "backups").write_text("in the way")
        code, reply = self.call("/api/redo-workouts", {})
        self.assertEqual((code, reply["ok"]), (500, False))
        self.assertIn("Nothing was changed", reply["message"])
        self.assertEqual(self.call("/api/state")[1]["redo"]["garmin"], 1)


class OlderData(ServerTest):
    def setUp(self):
        self.garmin = FakeGarmin()
        self.addCleanup(self.garmin.stop)
        self.serve(**self.garmin.env, SYNC_COOLDOWN_SECONDS="0")
        self.end = date.fromisoformat(self.call("/api/older")[1]["end"])

    def back(self, days):
        return (self.end - timedelta(days=days - 1)).isoformat()

    def left(self, days):
        return self.call("/api/older?start=" + self.back(days))[1]

    def test_before_anything_is_synced(self):
        got = self.call("/api/older")[1]
        self.assertEqual((date.fromisoformat(got["end"]) - date.fromisoformat(got["start"])).days, 364)
        # Nine a day, and thirteen for each block of up to 28 days.
        self.assertEqual((got["requests"], got["workouts"]), (365 * 9 + 14 * 13, 0))

    def test_bad_dates_are_explained(self):
        for bad in ("soon", "1999-01-01", "2099-01-01", "2026-02-30"):
            with self.subTest(bad=bad):
                self.assertEqual(self.call("/api/older?start=" + bad)[0], 400)
                code, reply = self.call("/api/older", {"start": bad})
                self.assertEqual((code, reply["ok"]), (400, False))
                self.assertIn("Choose a date from 2000-01-01", reply["message"])
        self.assertEqual(self.call("/api/older", {"start": self.back(1)}, token=False)[0], 403)
        self.assertEqual(self.garmin.requests, [])

    def test_stopped_then_carried_on_to_the_end(self):
        whole = self.left(3)["requests"]
        self.assertEqual(whole, 3 * 9 + 13)
        self.call("/api/sync", {"days": 1})
        self.assertEqual(self.finished()["exit_code"], 0)
        self.garmin.requests.clear()

        self.garmin.hold.clear()
        self.assertEqual(self.call("/api/older", {"start": self.back(3)}), (200, {"ok": True, "message": "started"}))
        self.wait("it to reach Garmin", lambda: self.garmin.requests)
        self.assertEqual(self.call("/api/older", {"start": self.back(3)})[0], 409)
        self.assertEqual(self.job()["trigger"], "older")
        self.assertEqual(self.call("/api/cancel", {}), (200, {"ok": True}))
        self.assertEqual(self.finished()["exit_code"], -15, "the page shows this as stopped, not failed")
        self.assertIn("older", {b["reason"] for b in self.call("/api/state")[1]["backups"]["latest"]})
        self.garmin.hold.set()

        self.call("/api/older", {"start": self.back(3)})
        job = self.finished()
        self.assertEqual(job["exit_code"], 0, job["lines"][-5:])
        self.assertIn(f"older data: {whole} of {whole} requests done", "\n".join(job["lines"]))
        asked = [d for path, query in self.garmin.requests for d in re.findall(r"\d{4}-\d\d-\d\d", path + str(query.get("date", "")))]
        self.assertTrue(asked and all(self.back(3) <= d <= self.end.isoformat() for d in asked), "only the dates asked for")
        self.assertEqual((self.left(3)["requests"], self.left(3)["workouts"]), (0, 0))
        self.assertEqual(self.call("/api/older", {"start": self.back(3)})[1]["message"], "There's nothing left to fetch for those dates.")

    def test_a_sync_never_does_it_by_itself(self):
        self.call("/api/sync", {})
        self.assertEqual(self.finished()["exit_code"], 0)
        days = {p.split("/")[-2] for p in self.garmin.paths("/stats/steps/daily/")}
        self.assertEqual(days, {(self.end + timedelta(days=1)).isoformat(), (self.end + timedelta(days=29)).isoformat()})
        self.assertGreater(self.left(3)["requests"], 0)

    def test_no_backup_means_no_changes(self):
        self.call("/api/sync", {"days": 1})
        self.finished()
        shutil.rmtree(self.srv.tmp / "backups", ignore_errors=True)
        (self.srv.tmp / "backups").write_text("in the way")
        self.garmin.requests.clear()
        code, reply = self.call("/api/older", {"start": self.back(3)})
        self.assertEqual((code, reply["ok"]), (500, False))
        self.assertIn("Nothing was changed", reply["message"])
        self.assertEqual(self.garmin.requests, [])


class NoKey(ServerTest):
    def test_updating_needs_a_garmin_key(self):
        self.serve()
        for path in ("/api/redo-workouts", "/api/older"):
            self.assertEqual(self.call(path, {}), (409, {"ok": False, "message": "Add your Garmin key first."}))


class FirstRun(ServerTest):
    def test_every_page_works_with_no_database(self):
        self.serve()
        code, state = self.call("/api/state")
        self.assertEqual((code, state["summary"]["exists"], state["key_present"]), (200, False, False))
        for path in ("metric?name=steps", "activities", "catalog", "day", "sleep", "load", "week", "group", "workout?id=1"):
            self.assertEqual(self.call("/api/" + path), (200, {"error": "no database yet"}), path)
        code, reply = self.call("/api/backup", {})
        self.assertEqual((code, reply["ok"]), (200, False))
        self.assertFalse(self.srv.db.exists(), "looking mustn't create a database")


class Syncing(ServerTest):
    def setUp(self):
        self.garmin = FakeGarmin()
        self.addCleanup(self.garmin.stop)

    def test_sync_from_the_button(self):
        self.serve(**self.garmin.env)
        code, reply = self.call("/api/sync", {"days": "auto"})
        self.assertEqual((code, reply["ok"]), (200, True), reply)
        self.assertIn("first sync", reply["window"])
        job = self.finished()
        self.assertEqual((job["exit_code"], job["trigger"]), (0, "manual"), job["lines"][-5:])
        self.assertNotIn(KEY, json.dumps(job), "the key must never reach the page")
        state = self.call("/api/state")[1]
        self.assertEqual(state["summary"]["counts"]["activities"], 1)
        self.assertEqual(self.call("/api/workout?id=101")[1]["route"]["n_points"], 31)
        self.assertEqual(state["next_window"]["why"], "from where the last sync left off")
        self.assertTrue((self.srv.tmp / "csv" / "daily_wide.csv").is_file())

        code, reply = self.call("/api/sync", {})               # the cooldown
        self.assertEqual((code, reply["ok"]), (429, False))
        self.assertTrue(0 < reply["retry_after"] <= 60)

    def test_one_job_at_a_time_and_cancelling(self):
        self.garmin.hold.clear()
        self.serve(**self.garmin.env, SYNC_COOLDOWN_SECONDS="0")
        self.assertEqual(self.call("/api/cancel", {}), (200, {"ok": False}), "nothing to cancel yet")
        self.assertEqual(self.call("/api/sync", {"days": 1})[0], 200)
        self.wait("the sync to reach Garmin", lambda: self.garmin.requests)
        for path, body in (("/api/sync", {"days": 1}), ("/api/backup", {}), ("/api/upload", EXPORT % 1)):
            self.assertEqual(self.call(path, body)[0], 409, path)
        self.assertEqual(self.call("/api/cancel", {}), (200, {"ok": True}))
        self.assertNotEqual(self.finished()["exit_code"], 0)
        self.garmin.hold.set()
        self.assertEqual(self.call("/api/sync", {"days": 1})[0], 200, "a new sync can start after cancelling")
        self.assertEqual(self.finished()["exit_code"], 0)

    def test_a_failed_sync_says_so(self):
        self.garmin.refuse_key = True
        self.serve(**self.garmin.env)
        self.call("/api/sync", {"days": 1})
        job = self.finished()
        self.assertEqual(job["exit_code"], 1)
        self.assertIn("Could not exchange the API key", "\n".join(job["lines"]))

    def test_the_log_can_be_read_in_parts(self):
        self.serve(**self.garmin.env)
        self.call("/api/sync", {"days": 1})
        job = self.finished()
        half = job["total_lines"] // 2
        rest = self.call(f"/api/state?since={half}")[1]["sync"]
        self.assertEqual(rest["lines"], job["lines"][half:])
        self.assertEqual(self.call(f"/api/state?since={job['total_lines']}")[1]["sync"]["lines"], [])


class DailySync(ServerTest):
    def setUp(self):
        self.garmin = FakeGarmin()
        self.addCleanup(self.garmin.stop)

    def serve_on_schedule(self):
        return self.serve(**self.garmin.env, AUTO_SYNC="1", AUTO_SYNC_POLL_SECONDS="0.2")

    def test_catches_up_by_itself_then_waits(self):
        self.serve_on_schedule()
        job = self.finished()
        self.assertEqual((job["exit_code"], job["trigger"]), (0, "auto"))
        auto = self.wait("the result to be saved", lambda: (a := self.call("/api/state")[1]["auto_sync"])["last_result"] and a)
        self.assertEqual(auto["last_result"], {"ok": True, "exit_code": 0})
        self.assertEqual(auto["status"], "tried recently")
        self.assertGreater(datetime.fromisoformat(auto["next"]), datetime.now(timezone.utc) - timedelta(minutes=2))

    def test_off_means_off(self):
        self.serve(**self.garmin.env, AUTO_SYNC="0", AUTO_SYNC_POLL_SECONDS="0.1")
        time.sleep(1)
        self.assertEqual((self.garmin.requests, self.job()["started_at"]), ([], None))


class Importing(ServerTest):
    def load(self, steps: int) -> str:
        code, up = self.call("/api/upload", EXPORT % steps)
        self.assertEqual(code, 200, up)
        code, reply = self.call("/api/import", {"file": up["name"]})
        self.assertEqual(code, 200, reply)
        self.assertEqual(self.finished()["exit_code"], 0)
        return up["name"]

    def steps(self):
        return self.call("/api/metric?name=steps&days=0")[1]["points"][0]["value"]

    def test_upload_import_then_undo_with_the_backup(self):
        self.serve()
        first = self.load(1000)
        self.assertEqual(self.steps(), 1000)
        self.wait("a new second, so the next upload gets its own name",
                  lambda: datetime.now().strftime("%Y%m%d-%H%M%S") not in first)
        self.load(9)                                          # a bad import
        self.assertEqual(self.steps(), 9)
        uploads = [p.name for p in self.srv.tmp.glob("export-upload-*")]
        self.assertEqual(len(uploads), 1, "only the latest upload is kept")
        self.assertNotIn(first, uploads)

        saved = next(b["name"] for b in self.call("/api/state")[1]["backups"]["latest"] if b["reason"].startswith("import"))
        undo = CommandTest()
        undo.setUp()
        self.addCleanup(undo.doCleanups)
        undo.run_app("backup.py", "--db", str(self.srv.db), "--restore", saved)
        self.assertEqual(self.steps(), 1000, "the running app shows the restored data")

    def test_choices_survive_an_import_and_come_back_with_a_backup(self):
        """Marked efforts and maximum heart rates are in the database, not in a file that backups miss."""
        export = (b'<?xml version="1.0"?><HealthData><ExportDate value="2026-03-02 10:00:00 +0000"/>'
                  b'<Workout workoutActivityType="HKWorkoutActivityTypeRunning" sourceName="w" duration="30" durationUnit="min" '
                  b'startDate="2026-03-01 09:00:00 +0000" endDate="2026-03-01 09:30:00 +0000"/></HealthData>')
        self.serve()

        def load_export():
            code, up = self.call("/api/upload", export)
            self.assertEqual(code, 200, up)
            self.assertEqual([e["name"] for e in self.call("/api/state")[1]["imports"]], [up["name"]],
                             "a test must only ever see its own export")
            self.assertEqual(self.call("/api/import", {"file": up["name"]})[0], 200)
            self.assertEqual(self.finished()["exit_code"], 0)

        self.assertEqual(self.call("/api/training-settings", {"units": "metric"})[0], 409, "nothing to save it in yet")
        load_export()
        run = self.call("/api/activities?days=0")[1]["items"][0]["id"]
        self.assertEqual(self.call("/api/activity-note", {"id": run, "effort": "race"})[0], 200)
        self.assertEqual(self.call("/api/training-settings", {"max_hr": {"running": 191}})[0], 200)

        def kept():
            return (self.call(f"/api/workout?id={run}")[1]["note"] or {}).get("effort"), self.call("/api/training-settings")[1]["max_hr_chosen"]

        load_export()
        self.assertEqual(kept(), ("race", {"running": 191}), "the same workout keeps its id")
        self.assertTrue(self.call("/api/backup", {})[1]["ok"])
        saved = self.call("/api/state")[1]["backups"]["latest"][0]["name"]
        self.call("/api/activity-note", {"id": run, "effort": None})
        self.call("/api/training-settings", {"max_hr": {"running": None}})
        self.assertEqual(kept(), (None, {}))
        undo = CommandTest()
        undo.setUp()
        self.addCleanup(undo.doCleanups)
        undo.run_app("backup.py", "--db", str(self.srv.db), "--restore", saved)
        self.assertEqual(kept(), ("race", {"running": 191}))

    def test_only_listed_files_can_be_imported(self):
        self.serve()
        for name in ("../../etc/passwd", "/etc/passwd", "server.py", "", None):
            self.assertEqual(self.call("/api/import", {"file": name})[0], 400, name)

    def test_upload_limits(self):
        self.serve(BASELINE_MAX_UPLOAD="50")
        self.assertEqual(self.call("/api/upload", EXPORT % 1)[0], 413)
        self.assertEqual(self.call("/api/upload", b"")[0], 411)

    def test_an_interrupted_upload_leaves_nothing(self):
        self.serve()
        conn = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=10)
        conn.putrequest("POST", "/api/upload")
        conn.putheader("X-Sync-Token", self.srv.token)
        conn.putheader("Content-Length", "100000")
        conn.endheaders()
        conn.send(b"<?xml half an export")
        conn.sock.shutdown(1)                                 # the phone loses signal
        reply = conn.getresponse()
        self.assertEqual((reply.status, b"cut short" in reply.read()), (400, True))
        conn.close()
        self.assertEqual([p.name for p in self.srv.tmp.iterdir() if "upload" in p.name], [])


if __name__ == "__main__":
    unittest.main()
