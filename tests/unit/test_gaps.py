"""Garmin data that syncs used to miss. Each test failed before its fix."""
from __future__ import annotations

import io
import sys
import unittest
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from common import DatabaseTest

from baseline.training import analysis
from baseline.ingest import pull
from baseline.training import routes
from baseline.dashboard import server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fit_writer as fw  # noqa: E402

TODAY = datetime.now(timezone.utc).date()      # only the last 30 days of syncs are used


def http_error(status: int):
    return pull.HttpError(status_code=status, method="GET", url="https://garmin.test", response_text="no")


def at(day: date, hour: int = 12) -> str:
    return datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc).isoformat(timespec="seconds")


class GapTest(DatabaseTest):
    def setUp(self):
        super().setUp()
        self.counts = Counter()
        pull.LOG.disabled = True
        self.addCleanup(setattr, pull.LOG, "disabled", False)
        for p in (mock.patch.object(pull.time, "sleep"), mock.patch.object(server, "DB_PATH", self.db),
                  mock.patch.object(server, "local_today", lambda: TODAY)):
            p.start()
            self.addCleanup(p.stop)

    def log(self, *rows):
        """(when it ran, data set, day or range, status)"""
        for when, metric, key, status in rows:
            pull.log_fetch(self.conn, when, metric, key, status)
        self.conn.commit()


class LateData(GapTest):
    """A watch that uploaded days late was missed: an empty day counted as
    finished, and the next sync started after it."""

    def test_recent_days_are_checked_again_once_a_day(self):
        yesterday = TODAY - timedelta(days=1)
        self.log((at(yesterday), "sleep", yesterday.isoformat(), "empty"),
                 (at(yesterday), "activity_list", f"{yesterday - timedelta(days=20)}..{yesterday}", "ok"))
        self.assertEqual(server.sync_window()[0], yesterday - timedelta(days=14))

        # The first sync today finished, so another only needs today.
        start = yesterday - timedelta(days=14)
        self.log((at(TODAY), "sleep", TODAY.isoformat(), "ok"), (at(TODAY), "activity_list", f"{start}..{TODAY}", "ok"))
        self.assertEqual(server.sync_window()[0], TODAY)

    def test_a_recheck_that_didnt_finish_is_done_again(self):
        self.log((at(TODAY), "sleep", TODAY.isoformat(), "ok"), (at(TODAY), "activity_list", f"{TODAY - timedelta(days=20)}..{TODAY}", "error"))
        self.assertEqual(server.sync_window()[0], TODAY - timedelta(days=14))

    def test_a_short_sync_isnt_a_recheck(self):
        self.log((at(TODAY), "sleep", TODAY.isoformat(), "ok"), (at(TODAY), "activity_list", f"{TODAY}..{TODAY}", "ok"))
        self.assertEqual(server.sync_window()[0], TODAY - timedelta(days=14))

    def test_never_more_than_thirty_days(self):
        self.log((at(TODAY), "sleep", (TODAY - timedelta(days=20)).isoformat(), "ok"))
        self.assertEqual(server.sync_window()[0], TODAY - timedelta(days=29))


class FailedRequests(GapTest):
    """A day that failed was skipped for good once a later day worked."""

    def missed(self, run="now", names=("sleep", "steps", "activity_list")):
        return pull.missed(self.conn, names, run)

    def test_a_missed_day_is_found(self):
        self.log((at(TODAY), "sleep", "2026-03-01", "ok"), (at(TODAY), "sleep", "2026-03-02", "http_503"),
                 (at(TODAY), "sleep", "2026-03-03", "ok"), (at(TODAY), "sleep", "2026-03-04", "error"))
        self.assertEqual(self.missed(), [("sleep", date(2026, 3, 2), date(2026, 3, 2)), ("sleep", date(2026, 3, 4), date(2026, 3, 4))])

    def test_ranges_fail_whole_and_are_filled_in_by_any_later_success(self):
        self.log((at(TODAY), "steps", "2026-02-01..2026-03-10", "http_500"), (at(TODAY), "steps", "2026-02-10..2026-02-12", "ok"))
        self.assertEqual(self.missed(), [("steps", date(2026, 2, 1), date(2026, 2, 9)), ("steps", date(2026, 2, 13), date(2026, 3, 10))])
        self.log((at(TODAY), "steps", "2026-02-01..2026-02-27", "ok"))
        self.assertEqual(self.missed(), [("steps", date(2026, 2, 28), date(2026, 3, 10))])

    def test_requests_stay_within_garmins_limits(self):
        self.log((at(TODAY), "steps", "2026-01-01..2026-01-30", "http_500"))
        self.assertEqual(self.missed(), [("steps", date(2026, 1, 1), date(2026, 1, 28)), ("steps", date(2026, 1, 29), date(2026, 1, 30))])

    def test_what_isnt_a_failure(self):
        self.log((at(TODAY), "sleep", "2026-03-01", "http_404"), (at(TODAY), "sleep", "2026-03-02", "empty"),
                 (at(TODAY), "profile_settings", "static", "http_500"), (at(TODAY), "import", "rubbish..dates", "http_500"),
                 (at(TODAY), "dropped", "2026-03-01", "http_500"), ("now", "sleep", "2026-03-03", "http_500"))
        self.assertEqual(self.missed(), [], "including one that failed a moment ago, in this same sync")

    def test_it_stops_after_failing_on_seven_different_days(self):
        for n in range(6):
            self.log(*[(at(TODAY + timedelta(days=n), hour), "sleep", "2026-03-01", "http_500") for hour in (6, 12, 18)])
        self.assertEqual(len(self.missed()), 1, "several tries on one day count as one")
        self.log((at(TODAY + timedelta(days=6)), "sleep", "2026-03-01", "http_400"))
        self.assertEqual(self.missed(), [])

    def test_least_recently_tried_first(self):
        self.log((at(TODAY), "sleep", "2026-03-01", "http_500"), (at(TODAY), "sleep", "2026-03-05", "http_500"),
                 (at(TODAY, 13), "sleep", "2026-03-01", "http_500"))
        self.assertEqual([m[1].day for m in self.missed()], [5, 1])

    def retry(self, fetch, days, names=("sleep",)):
        asked = []

        def fn(_client, day):
            asked.append(day)
            return fetch(day)

        self.log(*[(at(TODAY), n, f"2026-03-{d:02d}", "http_503") for n in names for d in days])
        found = [pull.Metric(n, "daily", fn, True) for n in names]
        with mock.patch.dict(pull.METRICS_BY_NAME, {m.name: m for m in found}):
            pull.retry_missed(self.conn, None, found, False, "now", pull.Throttle(), self.counts)
        return asked

    def test_the_next_sync_fills_the_gap(self):
        self.assertEqual(self.retry(lambda d: {"v": 1}, [2]), ["2026-03-02"])
        self.assertEqual(self.one("SELECT date_key FROM daily_metrics"), "2026-03-02")
        self.assertEqual(self.missed("later"), [])

    def test_a_data_set_that_keeps_failing_doesnt_hold_up_the_others(self):
        def fetch(_day):
            raise http_error(503)

        asked = self.retry(fetch, [1, 3, 5, 7], names=("sleep", "hrv"))
        self.assertEqual(asked.count("2026-03-01"), 4, "two quick tries each")
        self.assertEqual(len(asked), 8, "and only two days of each data set")


def activity(i: int, day: str = "2026-03-01", clock: str = "08:00:00", seconds: int = 600, **more) -> dict:
    return {"activityId": i, "activityType": {"typeKey": "running"}, "startTimeLocal": f"{day} {clock}",
            "startTimeGMT": f"{day} {clock}", "duration": seconds, **more}


class EveryWorkout(GapTest):
    """Long lists were cut short at 500, or at any page shorter than 100, and
    still recorded as complete. Garmin also leaves out a triathlon's legs."""

    def list_all(self, total, most=10**6, cap=None, stuck=False):
        self.asked = []

        def get(path, params):
            self.assertEqual(path, "/activitylist-service/activities/search/activities")
            self.asked.append(params)
            start = 0 if stuck else params["start"]
            return [activity(i + 1) for i in range(start, min(total, start + min(most, params["limit"])))]

        worked = pull.pull_activities(self.conn, mock.Mock(get=get), date(2026, 1, 1), date(2026, 3, 1), "run", cap,
                                      pull.Throttle(), self.counts)
        return worked, self.one("SELECT COUNT(*) FROM activities"), self.one("SELECT status FROM fetch_log")

    def test_more_than_five_hundred(self):
        self.assertEqual(self.list_all(730), (True, 730, "ok"))

    def test_garmin_may_return_fewer_than_asked_for(self):
        self.assertEqual(self.list_all(250, most=99), (True, 250, "ok"))
        self.assertEqual([p["start"] for p in self.asked], [0, 99, 198, 250])

    def test_stopping_early_isnt_called_complete(self):
        self.assertEqual(self.list_all(730, cap=150), (False, 150, "partial"))
        self.assertEqual(len(pull.missed(self.conn, ["activity_list"], "next")), 2, "so the rest is fetched next time")

    def test_the_same_page_over_and_over_ends(self):
        self.assertEqual(self.list_all(300, stuck=True), (True, 100, "ok"))
        self.assertEqual(len(self.asked), 2)

    def test_asks_for_the_legs_too(self):
        self.list_all(1)
        self.assertEqual(self.asked[0], {"start": 0, "limit": 100, "startDate": "2026-01-01", "endDate": "2026-03-01",
                                         "excludeChildren": "false"})


class MissingParts(GapTest):
    """Details that failed once were never asked for again, workouts without a
    file never got any, and 40 failing downloads blocked every older one."""

    def setUp(self):
        super().setUp()
        self.files: dict[int, object] = {}
        self.detail: object = {"summaryDTO": {"maxHR": 171}}
        self.client = mock.Mock()
        self.client.download_activity.side_effect = lambda i: self.answer(self.files.get(i, b"not a FIT file"))
        self.client.get_activity.side_effect = lambda i: self.answer(self.detail)
        self.client.get_activity_workouts.side_effect = lambda i: self.answer([])

    @staticmethod
    def answer(value):
        if isinstance(value, Exception):
            raise value
        return value

    def add(self, *ids, day="2026-03-01"):
        for i in ids:
            pull.store_activity(self.conn, activity(i, day))

    def sync(self, run):
        for m in (self.client.download_activity, self.client.get_activity, self.client.get_activity_workouts):
            m.reset_mock()
        got = pull.pull_routes(self.conn, self.client, run, pull.Throttle(), self.counts)
        return (got, *(m.call_count for m in (self.client.download_activity, self.client.get_activity,
                                              self.client.get_activity_workouts)))

    def test_details_are_tried_again_without_the_file(self):
        self.add(1)
        self.detail = http_error(503)
        self.assertEqual(self.sync(at(TODAY))[1:], (1, 6, 1))
        self.detail = {"summaryDTO": {"maxHR": 171}}
        self.assertEqual(self.sync(at(TODAY, 13)), (1, 0, 1, 0))
        self.assertEqual(self.one("SELECT max_hr FROM activities"), 171)
        self.assertEqual(self.sync(at(TODAY, 14)), (0, 0, 0, 0), "nothing is left to ask for")

    def test_a_workout_without_a_file_still_gets_its_details(self):
        self.add(1)
        self.files[1] = http_error(404)
        self.assertEqual(self.sync(at(TODAY)), (1, 1, 1, 1))
        self.assertEqual(self.one("SELECT max_hr FROM activities"), 171)
        for n in range(1, 7):
            self.assertEqual(self.sync(at(TODAY + timedelta(days=n))), (0, 1, 0, 0), "it might be ready later")
        self.assertEqual(self.sync(at(TODAY + timedelta(days=7))), (0, 0, 0, 0), "but not for ever")

    def test_failing_downloads_dont_block_older_ones(self):
        new = range(100, 100 + pull.MAX_ROUTE_DOWNLOADS)
        self.add(*new, day="2026-03-02")
        self.add(1)
        self.files = {i: http_error(404) for i in new}
        self.sync(at(TODAY))
        self.sync(at(TODAY, 13))
        self.assertEqual(self.client.download_activity.call_args_list[0].args, (1,))

    def test_it_stops_when_garmin_isnt_working(self):
        self.add(*range(1, 20))
        self.detail = http_error(503)
        self.files = {i: http_error(503) for i in range(1, 20)}
        self.client.get_activity_workouts.side_effect = http_error(503)
        self.sync(at(TODAY))
        self.assertLessEqual(self.client.download_activity.call_count, 2 * 6)

    def test_an_id_that_looks_like_a_date_isnt_a_day(self):
        self.add(20150315)
        self.sync(at(TODAY))
        self.assertEqual({k for k, in self.conn.execute("SELECT date_key FROM fetch_log")}, {"id:20150315"})
        self.assertEqual(server.sync_window()[2], "first sync")


class TriathlonLegs(GapTest):
    """Garmin might send the whole race's file for each leg. Used as it is, the
    race would count once for every leg, each time as that leg's sport."""

    def setUp(self):
        super().setUp()
        self.start = datetime.fromtimestamp(fw.START, timezone.utc)

    def leg(self, i, begin, seconds):
        when = self.start + timedelta(seconds=begin)
        pull.store_activity(self.conn, activity(i, f"{when:%Y-%m-%d}", f"{when:%H:%M:%S}", seconds, parentId=9))

    def race(self):
        return fw.fit(*fw.records(1200, heart_rate=lambda i: 120 if i < 600 else 160, power=200,
                                  position_lat=lambda i: 51.5 + i * 3e-5, position_long=-0.16),
                      fw.session(fw.SWIMMING), fw.session(fw.RUNNING))

    def test_only_the_legs_own_heart_rate_is_used(self):
        self.leg(1, 600, 600)
        pull.save_download(self.conn, 1, self.race(), self.counts)
        got = analysis.load(self.conn, 1)
        self.assertEqual(set(got["hr_hist"]), {"160"})
        self.assertAlmostEqual(sum(got["hr_hist"].values()), 600, delta=2)
        self.assertIsNone(got["power"])
        self.assertEqual(self.one("SELECT n_points FROM routes"), 0, "the whole race's map isn't this leg's")

    def test_a_legs_own_file_is_used_as_usual(self):
        self.leg(1, 0, 600)
        pull.save_download(self.conn, 1, fw.fit(*fw.records(600, heart_rate=150, power=200), fw.session(fw.CYCLING)), self.counts)
        self.assertIsNotNone(analysis.load(self.conn, 1)["power"])

    def test_the_races_file_stands_in_for_a_leg_without_one(self):
        self.leg(1, 600, 600)
        pull.keep_original(self.conn, 9, self.race())
        client = mock.Mock()
        client.download_activity.side_effect = http_error(404)
        client.get_activity.return_value = client.get_activity_workouts.return_value = None
        pull.pull_routes(self.conn, client, "run", pull.Throttle(), self.counts)
        self.assertEqual(set(analysis.load(self.conn, 1)["hr_hist"]), {"160"})

    def test_distance_is_counted_once(self):
        for a in (activity(9, distance=10_000, isParent=True, activityType={"typeKey": "multi_sport"}),
                  activity(1, distance=4_000, parentId=9), activity(2, distance=6_000, parentId=9)):
            pull.store_activity(self.conn, a)
        got = server.activity_detail(self.conn, "all", None)
        self.assertEqual((len(got["items"]), got["totals"]["meters"], got["totals"]["sessions"]), (3, 10_000, 2))
        self.assertEqual(server.activity_detail(self.conn, "multi_sport", None)["totals"]["meters"], 10_000)


def tcx(sport="Running", points=61, gps=True, extra="", activities=1) -> bytes:
    """A recording at 3 m/s, in Garmin's TCX format."""
    def point(i):
        where = (f"<Position><LatitudeDegrees>{51.5 + i * 30 / 111195:.6f}</LatitudeDegrees>"
                 "<LongitudeDegrees>-0.16</LongitudeDegrees></Position>") if gps else ""
        return (f"<Trackpoint><Time>2026-03-01T07:{i // 6:02d}:{i % 6 * 10:02d}.000Z</Time>{where}"
                f"<AltitudeMeters>20.5</AltitudeMeters><DistanceMeters>{i * 30}</DistanceMeters>"
                f"<HeartRateBpm><Value>150</Value></HeartRateBpm>{extra}</Trackpoint>")

    one = f'<Activity Sport="{sport}"><Id>x</Id><Lap><HeartRateBpm><Value>99</Value></HeartRateBpm><Track>' \
          f'{"".join(map(point, range(points)))}</Track></Lap></Activity>'
    return ('<?xml version="1.0" encoding="UTF-8"?><TrainingCenterDatabase xmlns="http://www.garmin.com/xmlschemas/'
            f'TrainingCenterDatabase/v2"><Activities>{one * activities}</Activities></TrainingCenterDatabase>').encode()


class TcxFiles(GapTest):
    """Workouts uploaded as TCX files lost their map, heart rate and file."""

    RUN = "<Extensions><TPX><Speed>3.0</Speed><RunCadence>85</RunCadence><Watts>250</Watts></TPX></Extensions>"

    def test_every_reading(self):
        points, sports = routes.read_tcx(tcx(extra=self.RUN))
        self.assertEqual((len(points), sports), (61, 1))
        self.assertEqual(points[6], {"lat": 51.501619, "lon": -0.16, "ele": 20.5, "t": fw.START + 60, "speed": 3.0,
                                     "hr": 150, "dist": 180, "cadence": 170, "power": 250})

    def test_only_running_cadence_is_doubled(self):
        for sport, want in (("Running", 160), ("Biking", 80), ("Other", 80)):
            with self.subTest(sport=sport):
                self.assertEqual(routes.read_tcx(tcx(sport, 2, extra="<Cadence>80</Cadence>"))[0][0]["cadence"], want)

    def test_odd_values_are_left_out(self):
        odd = "<Cadence>fast</Cadence><Extensions><TPX><Watts/></TPX></Extensions>"
        point = routes.read_tcx(b"\n  " + tcx(points=1, gps=False, extra=odd))[0][0]
        self.assertEqual((point["lat"], point.get("cadence"), point.get("power")), (None, None, None))

    def save(self, blob):
        pull.store_activity(self.conn, activity(1))
        return pull.save_download(self.conn, 1, blob, self.counts), sorted(p.name for p in (self.tmp / "fit").glob("*"))

    def zipped(self, **files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, data in files.items():
                z.writestr(name.replace("__", "."), data)
        return buf.getvalue()

    def test_from_a_zip_it_is_read_and_kept(self):
        self.assertEqual(self.save(self.zipped(notes__txt="hi", A__TCX=tcx())), (True, ["1.zip"]))
        self.assertEqual(self.conn.execute("SELECT n_points, has_hr, round(distance_m) FROM routes").fetchone(), (61, 1, 1800))
        self.assertEqual(analysis.load(self.conn, 1)["hr_hist"], {"150": 600})

    def test_on_its_own_it_is_kept_under_its_own_name(self):
        self.assertEqual(self.save(tcx(gps=False)), (True, ["1.tcx"]))
        self.assertEqual(pull.kept_original(self.conn, 1), tcx(gps=False))
        self.assertEqual(self.one("SELECT n_points FROM routes"), 0)
        self.assertEqual(analysis.load(self.conn, 1)["hr_hist"], {"150": 600}, "heart rate doesn't need a map")

    def test_several_sports_in_one_file_arent_mixed(self):
        self.save(tcx(activities=2))
        self.assertIsNone((analysis.load(self.conn, 1) or {}).get("hr_hist"))

    def test_ones_already_skipped_are_offered_once(self):
        """Never downloaded by themselves: only from Sources, when asked."""
        pull.store_activity(self.conn, activity(1))
        routes.store_route(self.conn, 1, "garmin", None, None)           # as an earlier version left it
        analysis.store(self.conn, 1, "garmin", None, None)
        self.assertEqual([p for p in pull.unfinished(self.conn, "now") if "activity_file" in p[1]], [])
        self.assertEqual(pull.to_redo(self.conn), [1])
        client = mock.Mock()
        client.download_activity.return_value = b"still not a workout"
        pull.redo_workouts(self.conn, client, pull.Throttle(), self.counts)
        self.assertEqual(pull.to_redo(self.conn), [], "one that can't be read isn't offered for ever")

    def test_the_whole_log_isnt_read_again_for_each_one(self):
        """Sources checks this every time it refreshes, and the log only grows."""
        def work(unreadable):
            self.conn.execute("DELETE FROM activity_analysis")
            for i in range(1, 41):
                pull.store_activity(self.conn, activity(i))
                analysis.store(self.conn, i, "garmin", None if i <= unreadable else "a.fit", None)
            steps = []
            self.conn.set_progress_handler(lambda: steps.append(1) and None, 100)
            pull.to_redo(self.conn)
            self.conn.set_progress_handler(None, 0)
            return len(steps)

        analysis.store(self.conn, 1, "garmin", None, None)                # makes the table
        self.log(*[(at(TODAY), "activity_file", f"id:{i}", "empty") for i in range(1, 2001)])
        self.assertLess(work(40), 2 * work(1))


class OlderData(GapTest):
    """Syncs never went back more than 30 days, so older data was never fetched."""

    NAMES = ("steps", "sleep", "activity_list")

    def jobs(self, start="2025-01-01", end="2025-02-10"):
        return pull.older_jobs(self.conn, self.NAMES, date.fromisoformat(start), date.fromisoformat(end))

    def test_newest_first_and_every_day_once(self):
        jobs = self.jobs()
        for name in self.NAMES:
            days = [d for n, a, b in jobs if n == name for d in pull.date_range(a, b)]
            self.assertEqual(sorted(days), list(pull.date_range(date(2025, 1, 1), date(2025, 2, 10))), name)
        self.assertEqual([(a.isoformat(), b.isoformat()) for n, a, b in jobs if n == "steps"],
                         [("2025-01-14", "2025-02-10"), ("2025-01-01", "2025-01-13")])
        self.assertEqual([a.isoformat() for n, a, _ in jobs if n == "sleep"][:2], ["2025-02-10", "2025-02-09"])
        self.assertEqual(self.jobs("2025-02-11"), [])

    def test_only_what_is_left(self):
        self.log((at(TODAY), "sleep", "2025-02-10", "ok"), (at(TODAY), "sleep", "2025-02-09", "empty"),
                 (at(TODAY), "sleep", "2025-02-08", "http_404"), (at(TODAY), "sleep", "2025-02-07", "http_400"),
                 (at(TODAY), "sleep", "2025-02-06", "http_503"), (at(TODAY), "sleep", "2025-02-05", "http_401"),
                 (at(TODAY), "steps", "2025-01-01..2025-02-08", "ok"),
                 (at(TODAY), "activities", "2025-01-01..2025-02-10", "ok"))
        jobs = self.jobs()
        self.assertEqual([a.isoformat() for n, a, _ in jobs if n == "sleep"][:2], ["2025-02-06", "2025-02-05"],
                         "a refusal is an answer, but a problem at Garmin or with signing in isn't")
        self.assertEqual([j[1:] for j in jobs if j[0] == "steps"], [(date(2025, 2, 9), date(2025, 2, 10))])
        self.assertEqual(len([j for j in jobs if j[0] == "activity_list"]), 2, "the old list could have been cut short")

    def test_a_day_fetched_too_soon_is_fetched_again(self):
        """Earlier versions called a day finished the day after, before a late upload."""
        for days, left in ((1, 1), (13, 1), (14, 0)):
            with self.subTest(days=days):
                self.conn.execute("DELETE FROM fetch_log")
                self.log((at(date(2025, 2, 10) + timedelta(days=days)), "sleep", "2025-02-10", "ok"))
                self.assertEqual(len([j for j in self.jobs("2025-02-10") if j[0] == "sleep"]), left)

    def test_raising_the_setting_checks_very_late_days_again(self):
        self.log((at(date(2025, 2, 10) + timedelta(days=20)), "sleep", "2025-02-10", "empty"))
        for setting, left in ((14, 0), (20, 0), (21, 1)):
            with self.subTest(setting=setting), mock.patch.object(pull, "RECHECK_DAYS", setting):
                self.assertEqual(len([j for j in self.jobs("2025-02-10") if j[0] == "sleep"]), left)

    def test_one_that_failed_on_seven_days_is_given_up_on(self):
        self.log(*[(at(TODAY + timedelta(days=n)), "sleep", "2025-02-10", "http_503") for n in range(7)])
        self.assertEqual([j for j in self.jobs("2025-02-10") if j[0] == "sleep"], [])

    def older(self, fetch, days=3):
        metric = pull.Metric("sleep", "daily", fetch, True)
        client = mock.Mock()
        client.get.return_value = []
        with mock.patch.dict(pull.METRICS_BY_NAME, {"sleep": metric}):
            pull.pull_older(self.conn, client, [metric], True, date(2025, 2, 10) - timedelta(days=days - 1), date(2025, 2, 10),
                            at(TODAY), pull.Throttle(), self.counts)

    def test_it_carries_on_from_where_it_stopped(self):
        asked = []

        def fetch(_client, day):
            asked.append(day)
            if len(asked) == 2:
                raise pull.ConnectionLost("Timeout")
            return {"v": 1}

        with self.assertRaises(pull.ConnectionLost):
            self.older(fetch)
        self.older(fetch)
        self.assertEqual(asked, ["2025-02-10", "2025-02-09", "2025-02-09", "2025-02-08"])

    def test_it_stops_when_nothing_works(self):
        fetch = mock.Mock(side_effect=http_error(503))
        with self.assertRaises(pull.KeepsFailing):
            self.older(fetch, days=40)
        self.assertEqual(fetch.call_count, pull.OLDER_TRIES * pull.OLDER_FAILURES)

    def test_one_data_set_that_fails_doesnt_stop_it(self):
        bad = pull.Metric("sleep", "daily", mock.Mock(side_effect=http_error(403)), True)
        good = pull.Metric("hrv", "daily", mock.Mock(return_value={"v": 1}), True)
        with mock.patch.dict(pull.METRICS_BY_NAME, {"sleep": bad, "hrv": good}):
            pull.pull_older(self.conn, mock.Mock(), [bad, good], False, date(2025, 1, 1), date(2025, 2, 10), "run",
                            pull.Throttle(), self.counts)
        self.assertEqual((bad.fn.call_count, good.fn.call_count), (41, 41))

    def test_copies_are_found_even_if_its_stopped(self):
        pull.upsert_activity(self.conn, -5, {"type": "running", "start_time_local": "2025-02-10 08:00:00", "duration_s": 600,
                                             "source": "apple_health", "source_name": "Phone"}, "2025-03-01")
        client = mock.Mock()
        client.get.side_effect = [[activity(5, "2025-02-10")], [], pull.ConnectionLost("Timeout")]
        with self.assertRaises(pull.ConnectionLost):
            pull.pull_older(self.conn, client, [], True, date(2025, 1, 1), date(2025, 2, 10), "run", pull.Throttle(), self.counts)
        self.assertEqual(self.one("SELECT duplicate_of FROM activities WHERE activity_id = -5"), 5)

    def test_every_workout_not_just_the_first_forty(self):
        for i in range(1, 96):
            pull.store_activity(self.conn, activity(i))
        client = mock.Mock()
        client.get.return_value = []
        client.download_activity.return_value = b"not a workout"
        client.get_activity.return_value = client.get_activity_workouts.return_value = None
        pull.pull_older(self.conn, client, [], True, date(2025, 1, 1), date(2025, 1, 2), "run", pull.Throttle(), self.counts)
        self.assertEqual(client.download_activity.call_count, 95)

    def test_a_normal_sync_still_covers_the_last_thirty_days(self):
        last = TODAY - timedelta(days=pull.RECENT_DAYS)
        self.log((at(TODAY), "sleep", last.isoformat(), "ok"), (at(TODAY), "activity_list", f"2025-01-01..{last}", "ok"))
        self.assertEqual(server.sync_window()[0], last + timedelta(days=1), "with no day between the two")

    def test_the_estimate(self):
        with mock.patch.multiple(server, RATE_PER_HOUR=1500, RATE_PER_MINUTE=90):
            for requests, minutes in ((0, 0), (90, 1), (1200, 14), (1201, 61), (3400, 132)):
                with self.subTest(requests=requests):
                    self.assertEqual(server.older_minutes(requests), minutes)

    def test_dates(self):
        last = TODAY - timedelta(days=pull.RECENT_DAYS)
        self.assertEqual(server.older_dates(None), (last - timedelta(days=364), last))
        self.assertEqual(server.older_dates(last.isoformat()), (last, last))
        self.assertEqual(server.older_dates("2000-01-01")[0], date(2000, 1, 1))
        for bad in ("1999-12-31", (last + timedelta(days=1)).isoformat(), "2025-02-30", "soon", 5, ["2025-01-01"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                server.older_dates(bad)


def weigh_in(day: date, kg: float, **more) -> dict:
    return {"date": 1772323200000, "calendarDate": day.isoformat(), "weight": kg, "bmi": 22.1, "bodyFat": 18.5,
            "bodyWater": 55.0, "boneMass": 3, "muscleMass": 30, "physiqueRating": 5, "visceralFat": 4, "metabolicAge": 30,
            "timestampGMT": 1772323200000, "weightDelta": -0.2, **more}


class GarminWeight(GapTest):
    """Garmin weight was saved, but the Weight metric and cycling power for your
    weight only read Apple's. A test hid it by giving Garmin's weight Apple's name."""

    def setUp(self):
        super().setUp()
        self.days = [TODAY - timedelta(days=n) for n in (3, 2, 1)]
        a, b = self.days[0], self.days[1]
        self.reply = {
            "dailyWeightSummaries": [
                {"summaryDate": a.isoformat(), "numOfWeightEntries": 2, "minWeight": 70.0, "maxWeight": 71.0,
                 "latestWeight": weigh_in(a, 70.0), "allWeightMetrics": [weigh_in(a, 71.0), weigh_in(a, 70.0)]},
                {"summaryDate": b.isoformat(), "numOfWeightEntries": 1, "minWeight": 69.5, "maxWeight": 69.5,
                 "latestWeight": weigh_in(b, 69.5), "allWeightMetrics": [weigh_in(b, 69.5)]}],
            "totalAverage": {"weight": 70.0}, "previousDateWeight": weigh_in(TODAY - timedelta(days=40), 72.0),
            "nextDateWeight": None}

    def save(self):
        pull.store(self.conn, "weight", f"{self.days[0]}..{TODAY}", self.reply)
        pull.store(self.conn, "weight_all", f"{self.days[0]}..{TODAY}",
                   [w for s in self.reply["dailyWeightSummaries"] for w in s["allWeightMetrics"]])

    def weights(self):
        return [(d, v, source) for d, v, source, _ in server._combined(self.conn, server.SERIES["weight"])]

    def test_the_days_latest_weigh_in_or_else_apples(self):
        self.save()
        for day, kg in ((self.days[0], 75.0), (self.days[2], 69.0)):
            pull.store(self.conn, "apple_health", day.isoformat(), {"weightKg": kg})
        self.assertEqual(self.weights()[1:], [(self.days[0].isoformat(), 70.0, "garmin"), (self.days[1].isoformat(), 69.5, "garmin"),
                                              (self.days[2].isoformat(), 69.0, "apple")])

    def test_the_last_one_before_the_dates_asked_for(self):
        self.save()
        self.assertEqual(self.weights()[0], ((TODAY - timedelta(days=40)).isoformat(), 72.0, "garmin"))

    def test_with_nothing_new_the_last_one_is_still_used(self):
        self.reply["dailyWeightSummaries"] = []
        self.save()
        self.assertEqual([w[1] for w in self.weights()], [72.0])
        for odd in (None, {}, {"calendarDate": None, "weight": 70}, {"calendarDate": "soon", "weight": 70}):
            with self.subTest(odd=odd):
                pull.store(self.conn, "weight", "2026-01-01..2026-01-02", {**self.reply, "previousDateWeight": odd})
                self.assertEqual(len(self.weights()), 1)

    def test_cycling_uses_it(self):
        self.save()
        weights = server.training_context(self.conn, "cycling").weights
        self.assertEqual(server.metrics_mod.cycling.weight_on(weights, TODAY.isoformat()), 69.5)

    def test_one_garmin_weigh_in_doesnt_hide_apples_history(self):
        for n in range(5, 25):
            pull.store(self.conn, "apple_health", (TODAY - timedelta(days=n)).isoformat(), {"weightKg": 70.0})
        self.save()
        got = server.metric_detail(self.conn, "weight", None)
        self.assertEqual((got["baseline"]["days"], got["baseline"]["mean"]), (21, 70.0))
        hrv = [("2026-01-01", 60, "apple", "a"), ("2026-01-02", 30, "garmin", "g")]
        self.assertEqual(len(server.same_source(hrv, server.SERIES["hrv"])), 1, "HRV still isn't mixed")

    def test_the_data_page_shows_each_measurement_once(self):
        self.save()
        groups = {g["group"]: g["fields"] for g in server.catalog(self.conn)["groups"]}
        self.assertEqual(list(groups), ["Body"])
        self.assertEqual({f["label"]: f["unit"] for f in groups["Body"]}, {
            "Weight": "kg", "BMI": "", "Body fat": "", "Body water": "", "Bone mass": "", "Muscle mass": "",
            "Physique rating": "", "Visceral fat": "", "Metabolic age": ""})
        got = server.metric_detail(self.conn, None, None, field="latestWeight.weight")
        self.assertEqual((got["label"], got["unit"]), ("Weight", "kg"))

    def test_other_fields_with_those_names_still_show(self):
        pull.store(self.conn, "other", TODAY.isoformat(), {"bmi": 22.0})
        self.assertEqual([f["field"] for g in server.catalog(self.conn)["groups"] for f in g["fields"]], ["bmi"])


class CycleAnalysis(unittest.TestCase):
    def test_its_asked_for(self):
        """Garmin leaves it out unless it's asked for, which the SDK can't do."""
        client = mock.Mock()
        pull.METRICS_BY_NAME["menstrual_cycle_day_view"].fn(client, "2026-03-01")
        client.get.assert_called_once_with("/periodichealth-service/menstrualcycle/dayview/2026-03-01",
                                           params={"todayDate": date.today().isoformat(), "includeAnalysis": "true"})


if __name__ == "__main__":
    unittest.main()
