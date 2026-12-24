"""pull.py: reading Garmin's replies, storing them, retries and paging."""
from __future__ import annotations

import contextlib
import csv
import io
import json
import sqlite3
import unittest
import zipfile
from collections import Counter
from datetime import date
from unittest import mock

from common import DatabaseTest, TempDirTest

from baseline.ingest import pull

OLD, NEW = "2026-01-01T00:00:00+00:00", "2026-02-01T00:00:00+00:00"


def http_error(status: int) -> pull.HttpError:
    return pull.HttpError(status_code=status, method="GET", url="https://garmin.test/x", response_text="sorry")


class DatabaseInitialisation(TempDirTest):
    def test_failed_schema_creation_rolls_back_the_unfinished_database(self):
        path = self.tmp / "fresh.db"
        broken_routes = pull.routes.ROUTES_SCHEMA + "SELECT * FROM missing_for_test;"
        with mock.patch.object(pull.routes, "ROUTES_SCHEMA", broken_routes):
            with self.assertRaisesRegex(sqlite3.OperationalError, "missing_for_test"):
                pull.init_db(path)
        with contextlib.closing(sqlite3.connect(path)) as reader:
            self.assertEqual(reader.execute("SELECT name FROM sqlite_schema WHERE type = 'table'").fetchall(), [])
        with contextlib.closing(pull.init_db(path)) as conn:
            self.assertIsNotNone(conn.execute("SELECT duplicate_of FROM activities").description)


class ReadingReplies(unittest.TestCase):
    def test_flatten(self):
        self.assertEqual(pull.flatten({"a": {"b": 1}, "c": [{"d": 2}, 3], "e": None}),
                         {"a.b": 1, "c[0].d": 2, "c[1]": 3, "e": None})
        self.assertEqual(pull.flatten(5), {"value": 5})
        self.assertEqual(pull.flatten({}), {})

    def test_flatten_counts_long_lists_instead_of_expanding_them(self):
        at_limit, over = [0] * pull.MAX_LIST_FLATTEN, [0] * (pull.MAX_LIST_FLATTEN + 1)
        self.assertEqual(len(pull.flatten({"x": at_limit})), pull.MAX_LIST_FLATTEN)
        self.assertEqual(pull.flatten({"x": over}), {"x[len]": len(over)})
        self.assertEqual(pull.flatten(over), {"[len]": len(over)})

    def test_dig(self):
        self.assertEqual(pull.dig({"a": {"b": 0}}, "a.b"), 0)
        for data, path in (({"a": 1}, "a.b"), ({}, "a"), (None, "a"), ([1], "a")):
            self.assertIsNone(pull.dig(data, path))

    def test_guess_date(self):
        for record, want in (
            ({"calendarDate": "2026-03-04"}, "2026-03-04"),
            ({"startDate": "2026-03-04T10:00:00"}, "2026-03-04"),
            ({"date": 20260304}, None),
            ({"date": "yesterday"}, None),
            ({"generic": {"calendarDate": "2026-03-04"}}, "2026-03-04"),
            ({"calendarDate": None, "generic": {"calendarDate": "2026-03-04"}}, None),
            ({}, None),
        ):
            with self.subTest(record=record):
                self.assertEqual(pull.guess_date(record), want)

    def test_date_range_includes_both_ends(self):
        days = list(pull.date_range(date(2028, 2, 28), date(2028, 3, 1)))
        self.assertEqual([d.day for d in days], [28, 29, 1])
        self.assertEqual(list(pull.date_range(date(2026, 1, 2), date(2026, 1, 1))), [])

    def test_split_records(self):
        rng = "2026-03-01..2026-03-02"
        a, b = {"calendarDate": "2026-03-01", "v": 1}, {"calendarDate": "2026-03-02", "v": 2}
        each_day = [("2026-03-01", a), ("2026-03-02", b)]
        self.assertEqual(pull.split_records([a, b], rng), each_day)
        for wrapper in (*pull.WRAPPERS, "anUnknownEnvelope"):
            with self.subTest(wrapper=wrapper):
                self.assertEqual(pull.split_records({wrapper: [a, b]}, rng), each_day)
        self.assertEqual(pull.split_records([{"v": 1}, 7], rng), [(rng, {"v": 1}), (rng, 7)])
        day = {"readings": [a]}
        self.assertEqual(pull.split_records(day, "2026-03-05"), [("2026-03-05", day)])


class Storing(DatabaseTest):
    def value(self, field: str, day: str = "2026-03-01"):
        return self.one("SELECT value_num, value_text FROM daily_metrics WHERE field = ? AND date_key = ?", field, day)

    def test_types(self):
        rows = pull.store(self.conn, "m", "2026-03-01", {"n": 3, "f": 1.5, "yes": True, "no": False, "s": "hi", "none": None})
        self.assertEqual(rows, 5)
        self.assertEqual([self.value(f) for f in ("n", "f", "yes", "no", "s")],
                         [(3.0, None), (1.5, None), (1.0, None), (0.0, None), (None, "hi")])
        self.assertIsNone(self.value("none"))

    def test_derived_fields_need_every_part(self):
        for target, parts in pull.DERIVED_FIELDS.items():
            with self.subTest(target=target):
                pull.store(self.conn, "whole", "2026-03-01", dict.fromkeys(parts, 10))
                self.assertEqual(self.value(target), (10.0 * len(parts), None))
                pull.store(self.conn, "part", "2026-03-02", {parts[0]: 10})
                self.assertIsNone(self.value(target, "2026-03-02"))

    def test_older_data_never_replaces_newer(self):
        pull.store(self.conn, "m", "2026-03-01", {"v": 2}, NEW)
        self.assertEqual(pull.store(self.conn, "m", "2026-03-01", {"v": 1}, OLD), 0)
        self.assertEqual(self.value("v"), (2.0, None))
        self.assertEqual(json.loads(self.one("SELECT payload FROM raw_json")), {"v": 2})

    def test_activity_refresh_keeps_fields_the_new_record_lacks(self):
        base = {"activityId": 5, "activityName": "Run", "activityType": {"typeKey": "running"}, "averageHR": 150}
        pull.store_activity(self.conn, base, OLD)
        pull.store_activity(self.conn, {**base, "activityName": "Long run", "averageHR": None}, NEW)
        self.assertEqual(self.one("SELECT name, type, avg_hr, source FROM activities"), ("Long run", "running", 150.0, "garmin"))
        pull.store_activity(self.conn, {**base, "activityName": "Stale"}, OLD)
        self.assertEqual(self.one("SELECT name FROM activities"), "Long run")

    def test_activity_without_an_id_is_ignored(self):
        pull.store_activity(self.conn, {"activityName": "?"})
        self.assertEqual(self.one("SELECT COUNT(*) FROM activities"), 0)

    def test_enrich_fills_only_gaps(self):
        pull.enrich_activity(self.conn, 1)                    # no detail: nothing to do
        pull.store_activity(self.conn, {"activityId": 1, "averageHR": 140})
        pull.upsert_raw(self.conn, "activity_detail", "1",
                        {"summaryDTO": {"averageHR": 999, "maxHR": 180, "elevationGain": "n/a", "calories": 300}}, NEW)
        pull.enrich_activity(self.conn, 1)
        self.assertEqual(self.one("SELECT avg_hr, max_hr, elevation_gain_m, calories FROM activities"), (140, 180, None, 300))

    def test_refile_skips_unreadable_rows(self):
        self.conn.execute("INSERT INTO raw_json VALUES ('m', '2026-03-01..2026-03-02', 'not json', 'x', ?)", (OLD,))
        pull.upsert_metric(self.conn, "m", "2026-03-01..2026-03-02", "v", 1, None, OLD)
        self.assertEqual(pull.refile_range_rows(self.conn), 0)
        self.assertEqual(self.one("SELECT COUNT(*) FROM daily_metrics"), 1)


class Upgrading(TempDirTest):
    def test_old_database_gains_columns_and_keeps_its_rows(self):
        old = sqlite3.connect(self.db)
        old.executescript(pull.SCHEMA)
        old.execute("INSERT INTO daily_metrics (metric, date_key, field, value_num) VALUES ('m', '2026-03-01', 'v', 4)")
        old.commit()
        old.close()
        for _ in range(2):                                    # the second open must change nothing
            conn = pull.init_db(self.db)
            self.addCleanup(conn.close)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(activities)")}
            self.assertLessEqual({"source_name", "duplicate_of", "observed_at"}, cols)
            self.assertEqual(conn.execute("SELECT value_num, observed_at FROM daily_metrics").fetchall(), [(4.0, None)])
        # A row from before observed_at existed can still be refreshed.
        self.assertTrue(pull.upsert_metric(conn, "m", "2026-03-01", "v", 5, None, OLD))


class Duplicates(DatabaseTest):
    def add(self, aid, start, source_name, kind="running", seconds=1800.0, source="apple_health"):
        self.conn.execute("INSERT INTO activities (activity_id, type, start_time_local, duration_s, source, source_name)"
                          " VALUES (?,?,?,?,?,?)", (aid, kind, f"2026-03-01 {start}", seconds, source, source_name))

    def hidden(self) -> dict:
        pull.mark_duplicates(self.conn)
        return dict(self.conn.execute("SELECT activity_id, duplicate_of FROM activities"
                                      " WHERE duplicate_of IS NOT NULL").fetchall())

    def test_the_device_beats_copies(self):
        self.add(1, "07:00:00", "Strava", seconds=9999)
        self.add(2, "07:03:00", "Someone's Apple Watch")
        self.add(3, "07:05:00", "iPhone")
        self.assertEqual(self.hidden(), {1: 2, 3: 2})
        self.assertEqual(self.hidden(), {1: 2, 3: 2}, "running it again changes nothing")
        self.assertEqual(self.one("SELECT COUNT(*) FROM activities"), 3, "nothing is deleted")

    def test_longest_wins_between_equal_sources(self):
        self.add(1, "07:00:00", "Garmin Connect", seconds=600, source="garmin")
        self.add(2, "07:00:30", "Apple Watch", seconds=1200)
        self.assertEqual(self.hidden(), {1: 2})

    def test_different_sessions_are_left_alone(self):
        self.add(1, "07:00:00", "Apple Watch")
        self.add(2, "07:05:00", "Apple Watch")                   # same app: back to back
        self.add(3, "07:02:00", "Strava", kind="cycling")        # another sport
        self.add(4, "07:20:01", "Strava")                        # more than 15 minutes after either
        self.assertEqual(self.hidden(), {})

    def test_the_window_includes_exactly_fifteen_minutes(self):
        self.add(1, "07:00:00", "Apple Watch")
        self.add(2, "07:15:00", "Strava")
        self.assertEqual(self.hidden(), {2: 1})


class Retrying(unittest.TestCase):
    def setUp(self):
        self.slept = []
        p = mock.patch.object(pull.time, "sleep", self.slept.append)
        p.start()
        self.addCleanup(p.stop)
        pull.LOG.disabled = True
        self.addCleanup(setattr, pull.LOG, "disabled", False)

    def test_retries_then_succeeds(self):
        for status in pull.Throttle.RETRYABLE:
            with self.subTest(status=status):
                self.slept.clear()
                fn, limiter = mock.Mock(side_effect=[http_error(status), http_error(status), "ok"]), mock.Mock()
                limiter.rate.return_value = 1.0
                t = pull.Throttle(limiter=limiter)
                self.assertEqual(t.call(fn), "ok")
                self.assertEqual(self.slept, [5.0, 10.0])
                self.assertEqual((t.backoffs, limiter.penalize.call_count, limiter.acquire.call_count), (2, 2, 3))

    def test_gives_up_after_six_tries(self):
        fn = mock.Mock(side_effect=http_error(429))
        with self.assertRaises(pull.HttpError):
            pull.Throttle().call(fn)
        self.assertEqual(fn.call_count, 6)
        self.assertEqual(self.slept, [5.0, 10.0, 20.0, 40.0, 80.0])

    def test_never_retries_a_refusal(self):
        for status in (400, 401, 403, 404):
            fn = mock.Mock(side_effect=http_error(status))
            with self.assertRaises(pull.HttpError):
                pull.Throttle().call(fn)
            self.assertEqual(fn.call_count, 1, status)
        self.assertEqual(self.slept, [])

    def test_lost_connection(self):
        timeout = pull.requests.Timeout("https://garmin.test/private")
        fn = mock.Mock(side_effect=[timeout, pull.requests.ConnectionError(), "ok"])
        self.assertEqual(pull.Throttle().call(fn), "ok")
        fn = mock.Mock(side_effect=timeout)
        with self.assertRaises(pull.ConnectionLost) as e:
            pull.Throttle().call(fn)
        self.assertEqual((fn.call_count, str(e.exception)), (3, "Timeout"), "the address isn't repeated")
        # Nothing may mistake this for one bad day and carry on past the gap.
        self.assertNotIsInstance(e.exception, pull.GarminPersonalApiError)

    def test_a_reply_that_never_makes_sense_is_skipped(self):
        fn = mock.Mock(side_effect=pull.requests.JSONDecodeError("no", "<html>", 0))
        with self.assertRaisesRegex(pull.GarminPersonalApiError, "couldn't be read"):
            pull.Throttle().call(fn)
        self.assertEqual(fn.call_count, 3)

    def test_slows_down_without_a_limiter(self):
        t = pull.Throttle()
        t.call(mock.Mock(side_effect=[http_error(500), "ok"]))
        self.assertEqual(t.pause, 0.5)
        t.wait()
        self.assertEqual(self.slept, [5.0, 0.5])


class Pulling(DatabaseTest):
    def setUp(self):
        super().setUp()
        self.counts = Counter()
        pull.LOG.disabled = True
        self.addCleanup(setattr, pull.LOG, "disabled", False)

    def pull(self, fn, kind="range", start=date(2026, 1, 1), end=date(2026, 3, 1), max_days=28):
        pull.pull_metric(self.conn, None, pull.Metric("m", kind, fn, True, max_days), start, end, "run",
                         pull.Throttle(), self.counts)
        return self.conn.execute("SELECT date_key, status FROM fetch_log").fetchall()

    def test_ranges_cover_every_day_once(self):
        for max_days in (1, 7, 28, 365):
            with self.subTest(max_days=max_days):
                asked = []
                self.pull(lambda c, s, e, asked=asked: asked.append((s, e)), max_days=max_days)
                days = [d for s, e in asked for d in pull.date_range(date.fromisoformat(s), date.fromisoformat(e))]
                self.assertEqual(days, list(pull.date_range(date(2026, 1, 1), date(2026, 3, 1))))
                self.assertTrue(all((date.fromisoformat(e) - date.fromisoformat(s)).days < max_days for s, e in asked))

    def test_every_metric_is_usable(self):
        names = [m.name for m in pull.METRICS]
        self.assertEqual(len(names), len(set(names)), "a metric is listed twice")
        for m in pull.METRICS:
            with self.subTest(metric=m.name):
                self.assertIn(m.kind, ("range", "daily", "once"))
                args = {"range": ("2026-03-01", "2026-03-02"), "daily": ("2026-03-01",), "once": ()}[m.kind]
                # Built from the SDK's real client, so a method it no longer has fails here.
                client = mock.create_autospec(pull.GarminPersonalApiClient, instance=True)
                m.fn(client, *args)
                self.assertEqual(len(client.method_calls), 1)

    def test_one_bad_day_doesnt_stop_the_rest(self):
        def fetch(_client, day):
            if day.endswith("-02"):
                raise http_error(404)
            if day.endswith("-03"):
                raise pull.GarminPersonalApiError("bad reply")
            return {} if day.endswith("-04") else {"v": 1}

        log = self.pull(fetch, kind="daily", end=date(2026, 1, 5))
        self.assertEqual([s for _, s in log], ["ok", "http_404", "error", "empty", "ok"])
        self.assertEqual(self.counts, {"m:ok": 2, "m:error": 2, "m:empty": 1})

    def test_once(self):
        self.assertEqual(self.pull(lambda c: {"maxHr": 190}, kind="once"), [("static", "ok")])

    def activities(self, pages, cap=500):
        client = mock.Mock()
        client.get.side_effect = pages
        pull.pull_activities(self.conn, client, date(2026, 1, 1), date(2026, 1, 2), "run", cap, pull.Throttle(), self.counts)
        asked = [c.kwargs["params"] for c in client.get.call_args_list]
        return [(p["start"], p["limit"]) for p in asked]

    def test_activity_pages(self):
        ids = [{"activityId": i} for i in range(1, 131)]
        self.assertEqual(self.activities([ids[:100], ids[100:], []]), [(0, 100), (100, 100), (130, 100)])
        self.assertEqual(self.one("SELECT COUNT(*) FROM activities"), 130)

    def test_activity_cap_and_envelope(self):
        ids = [{"activityId": i} for i in range(1, 151)]
        self.assertEqual(self.activities([{"activityList": ids[:100]}, {"activities": ids[100:]}], cap=150), [(0, 100), (100, 50)])
        self.assertEqual(self.one("SELECT COUNT(*) FROM activities"), 150)

    def test_activity_error_keeps_earlier_pages(self):
        self.activities([[{"activityId": i} for i in range(1, 101)], http_error(400)])
        self.assertEqual(self.one("SELECT COUNT(*) FROM activities"), 100)
        self.assertEqual(self.one("SELECT status FROM fetch_log"), "error")

    def test_routes(self):
        point = '<trkpt lat="51.5{:03d}" lon="-0.16"><time>2026-01-01T07:{:02d}:00Z</time></trkpt>'
        gpx = "<gpx>" + "".join(point.format(i, i) for i in range(5)) + "</gpx>"

        def zipped(**files):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                for name, text in files.items():
                    z.writestr(name.replace("__", "."), text)
            return buf.getvalue()

        downloads = {1: zipped(notes__txt="hi", track__gpx=gpx), 2: zipped(notes__txt="hi"), 3: b"not a zip or FIT",
                     4: zipped(track__gpx="<gpx><broken"), 5: http_error(500)}
        for aid in [*downloads, -6]:                          # negative ids are Apple's: never asked for
            self.conn.execute("INSERT INTO activities (activity_id, start_time_local) VALUES (?, ?)", (aid, f"2026-01-0{abs(aid)}"))

        def download(aid):
            if isinstance(downloads[aid], Exception):
                raise downloads[aid]
            return downloads[aid]

        client = mock.Mock()
        client.download_activity.side_effect = download
        client.get_activity.return_value = {"summaryDTO": {"maxHR": 171}}
        client.get_activity_workouts.side_effect = http_error(404)
        with mock.patch.object(pull.time, "sleep"):
            pull.pull_routes(self.conn, client, "run", pull.Throttle(), self.counts)
        self.assertEqual(self.conn.execute("SELECT activity_id, n_points > 0 FROM routes ORDER BY 1").fetchall(),
                         [(1, 1), (2, 0), (3, 0), (4, 0)], "a failed download has no row, so the next sync retries it")
        self.assertEqual(self.one("SELECT max_hr FROM activities WHERE activity_id = 1"), 171)
        self.assertEqual((self.counts["routes:mapped"], self.counts["routes:no_gps"], self.counts["routes:error"]), (1, 3, 1))


class Csv(DatabaseTest):
    def test_wide_table(self):
        for day, steps in (("2026-03-02", 20), ("2026-03-01", 10)):
            pull.store(self.conn, "steps", day, {"total": steps, "note": "text"})
        pull.store(self.conn, "weight", "2026-03-02", {"kg": 70})
        pull.store(self.conn, "weight", "static", {"kg": 1})      # not a day
        pull.export_csv(self.conn, self.tmp / "csv", 10)
        with (self.tmp / "csv" / "daily_wide.csv").open() as f:
            self.assertEqual(list(csv.reader(f)), [["date", "steps.total", "weight.kg"],
                                                   ["2026-03-01", "10.0", ""], ["2026-03-02", "20.0", "70.0"]])

    def test_empty_database(self):
        names = [p.name for p in pull.export_csv(self.conn, self.tmp / "csv", 10)]
        self.assertEqual(names, ["daily_metrics.csv", "activities.csv", "fetch_log.csv"])


class CommandLine(TempDirTest):
    def test_refuses_bad_input_before_creating_anything(self):
        for args, why in ((["--start", "2026-03-02", "--end", "2026-03-01"], "is after"),
                          (["--metrics", "steps,nonsense"], "nonsense"), ([], "Could not find a Garmin Personal API key")):
            with self.subTest(args=args), self.assertRaises(SystemExit) as e:
                pull.main([*args, "--db", str(self.db)])
            self.assertIn(why, str(e.exception.code))
        self.assertFalse(self.db.exists())

    def test_list_metrics(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(pull.main(["--list-metrics"]), 0)
        self.assertEqual(len(out.getvalue().splitlines()), len(pull.METRICS))


if __name__ == "__main__":
    unittest.main()
