"""Garmin data that syncs used to miss. Each test failed before its fix."""
from __future__ import annotations

import unittest
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from unittest import mock

from common import DatabaseTest

import pull
import server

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
    still recorded as complete."""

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


if __name__ == "__main__":
    unittest.main()
