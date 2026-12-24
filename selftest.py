#!/usr/bin/env python3
"""Offline self-test for pull.py.

Runs the full store -> flatten -> CSV pipeline against a fake client that
returns Garmin-shaped payloads. Uses no network and no API key, so it is
safe to run any time to check the plumbing after an edit.

    ./.venv/bin/python selftest.py
"""

from __future__ import annotations

import sqlite3
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

from baseline.ingest import pull

START = date(2026, 11, 20)
END = date(2026, 11, 22)


class FakeClient:
    """Stand-in for GarminPersonalApiClient with representative shapes."""

    def get_daily_steps(self, start, end):
        return [
            {"calendarDate": "2026-11-20", "totalSteps": 8432, "stepGoal": 10000},
            {"calendarDate": "2026-11-21", "totalSteps": 12105, "stepGoal": 10000},
            {"calendarDate": "2026-11-22", "totalSteps": 6001, "stepGoal": 10000},
        ]

    def get_daily_sleep(self, day):
        return {
            "dailySleepDTO": {
                "calendarDate": day,
                "sleepTimeSeconds": 26400,
                "deepSleepSeconds": 5400,
                "remSleepSeconds": 6000,
                "sleepScores": {"overall": {"value": 78, "qualifierKey": "GOOD"}},
            }
        }

    def get_daily_hrv(self, day):
        return {
            "hrvSummary": {
                "calendarDate": day,
                "weeklyAvg": 54,
                "lastNightAvg": 51,
                "status": "BALANCED",
            },
            # A long sample series: kept in raw_json, not flattened.
            "hrvReadings": [{"hrvValue": 50 + (i % 7)} for i in range(400)],
        }

    def get_user_profile_settings(self):
        return {"id": 1234, "measurementSystem": "metric", "timeZone": "Europe/London"}

    def get(self, path, *, params=None):
        if not path.endswith("/search/activities") or params["start"] > 0:
            return []
        return [
            {
                "activityId": 987654321,
                "activityName": "Morning Run",
                "activityType": {"typeKey": "running"},
                "startTimeLocal": "2026-11-21 07:14:00",
                "startTimeGMT": "2026-11-21 07:14:00",
                "distance": 10050.3,
                "duration": 2910.0,
                "movingDuration": 2880.0,
                "calories": 712,
                "averageHR": 148,
                "maxHR": 171,
                "averageSpeed": 3.45,
                "elevationGain": 86.0,
                "elevationLoss": 84.0,
            },
            {
                "activityId": 987654322,
                "activityName": "Evening Ride",
                "activityType": {"typeKey": "cycling"},
                "startTimeLocal": "2026-11-22 17:02:00",
                "distance": 24300.0,
                "duration": 3600.0,
                "averageHR": 131,
            },
        ]


def check(label: str, condition: bool, detail: str = "") -> bool:
    print(f"  {'PASS' if condition else 'FAIL'}  {label}{(' — ' + str(detail)) if detail != '' else ''}")
    return condition


def main() -> int:
    failures = 0
    client = FakeClient()
    counts: Counter = Counter()

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "test.db"
        conn = pull.init_db(db_path)
        run_at = pull.now_iso()

        print("\n[1] pulling fake metrics")
        for name in ("steps", "sleep", "hrv", "profile_settings"):
            pull.pull_metric(conn, client, pull.METRICS_BY_NAME[name],
                             START, END, run_at, pull.Throttle(0.0), counts)
        pull.pull_activities(conn, client, START, END, run_at, 500, pull.Throttle(0.0), counts)

        print("\n[2] schema and row counts")
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        failures += not check("all tables created",
                              {"raw_json", "daily_metrics", "activities",
                               "fetch_log"} <= tables, str(sorted(tables)))

        raw = conn.execute("SELECT COUNT(*) FROM raw_json").fetchone()[0]
        failures += not check("raw_json populated", raw > 0, f"{raw} payloads")

        print("\n[3] per-day splitting of range payloads")
        step_days = conn.execute(
            "SELECT COUNT(DISTINCT date_key) FROM daily_metrics WHERE metric='steps'"
        ).fetchone()[0]
        failures += not check("steps split into 3 dates", step_days == 3,
                              f"got {step_days}")

        steps_21 = conn.execute(
            "SELECT value_num FROM daily_metrics WHERE metric='steps'"
            " AND date_key='2026-11-21' AND field='totalSteps'").fetchone()
        failures += not check("step value correct",
                              steps_21 is not None and steps_21[0] == 12105,
                              str(steps_21))

        print("\n[4] nested field flattening")
        score = conn.execute(
            "SELECT value_num FROM daily_metrics WHERE metric='sleep'"
            " AND date_key='2026-11-21'"
            " AND field='dailySleepDTO.sleepScores.overall.value'").fetchone()
        failures += not check("nested sleep score flattened",
                              score is not None and score[0] == 78, str(score))

        qualifier = conn.execute(
            "SELECT value_text FROM daily_metrics WHERE metric='sleep'"
            " AND field LIKE '%qualifierKey'").fetchone()
        failures += not check("text values stored as text",
                              qualifier is not None and qualifier[0] == "GOOD",
                              str(qualifier))

        print("\n[5] long series capped, not flattened")
        # hrv is a per-day metric, so expect exactly one marker per date.
        rows = conn.execute(
            "SELECT field, value_num FROM daily_metrics WHERE metric='hrv'"
            " AND field LIKE 'hrvReadings%' AND date_key='2026-11-21'").fetchall()
        failures += not check("400-sample series collapsed to one length marker",
                              rows == [("hrvReadings[len]", 400.0)], str(rows))
        per_day = conn.execute(
            "SELECT COUNT(*) FROM daily_metrics WHERE metric='hrv'"
            " AND field LIKE 'hrvReadings%'").fetchone()[0]
        failures += not check("one marker per pulled date (3 dates)",
                              per_day == 3, f"{per_day} rows")
        raw_hrv = conn.execute(
            "SELECT payload FROM raw_json WHERE metric='hrv' LIMIT 1").fetchone()[0]
        failures += not check("full series still present in raw_json",
                              raw_hrv.count("hrvValue") == 400,
                              f"{raw_hrv.count('hrvValue')} samples")

        print("\n[6] activities")
        acts = conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0]
        failures += not check("both activities stored", acts == 2, f"{acts} rows")
        run = conn.execute(
            "SELECT name, type, distance_m, avg_hr FROM activities"
            " WHERE activity_id=987654321").fetchone()
        failures += not check("activity fields mapped",
                              run == ("Morning Run", "running", 10050.3, 148.0),
                              str(run))

        print("\n[7] idempotency (re-pull must not duplicate)")
        before = conn.execute("SELECT COUNT(*) FROM daily_metrics").fetchone()[0]
        pull.pull_metric(conn, client, pull.METRICS_BY_NAME["steps"],
                         START, END, run_at, pull.Throttle(0.0), counts)
        pull.pull_activities(conn, client, START, END, run_at, 500, pull.Throttle(0.0), counts)
        after = conn.execute("SELECT COUNT(*) FROM daily_metrics").fetchone()[0]
        failures += not check("row count unchanged after re-pull",
                              before == after, f"{before} -> {after}")

        print("\n[8] CSV export")
        csv_dir = Path(tmp) / "csv"
        written = pull.export_csv(conn, csv_dir, 60)
        names = sorted(p.name for p in written)
        failures += not check("four CSVs written",
                              names == ["activities.csv", "daily_metrics.csv",
                                        "daily_wide.csv", "fetch_log.csv"],
                              str(names))
        wide = (csv_dir / "daily_wide.csv").read_text().splitlines()
        failures += not check("daily_wide has header + 3 date rows",
                              len(wide) == 4, f"{len(wide)} lines")
        failures += not check("daily_wide header includes a steps column",
                              "steps.totalSteps" in wide[0])

        conn.close()

    print("\n[9] GPS routes: known 3 km track at 5:00/km, 30 m climb, 60 s stop")
    from baseline.training import routes
    from datetime import datetime, timezone
    m_per_deg, t, d, rows = 111194.93, 1_700_000_000.0, 0.0, []
    stamp = lambda s: datetime.fromtimestamp(s, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    while d <= 3000.0 + 1e-6:
        lat, ele = 51.0 + d / m_per_deg, 10.0 + 30.0 * d / 3000.0
        rows.append(f'<trkpt lat="{lat:.8f}" lon="0"><ele>{ele:.2f}</ele><time>{stamp(t)}</time>'
                    f'<extensions><speed>3.3333</speed></extensions></trkpt>')
        if abs(d - 1500.0) < 1e-6:
            for _ in range(20):
                t += 3
                rows.append(f'<trkpt lat="{lat:.8f}" lon="0"><ele>{ele:.2f}</ele><time>{stamp(t)}</time>'
                            f'<extensions><speed>0</speed></extensions></trkpt>')
        d, t = d + 10.0, t + 3.0
    gpx = ('<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>'
           + "".join(rows) + "</trkseg></trk></gpx>").encode()
    r = routes.process_track(routes.parse_gpx(gpx))
    failures += not check("distance ~3000 m", abs(r["distance_m"] - 3000) < 15, r["distance_m"])
    failures += not check("stop excluded from moving time", abs(r["moving_s"] - 900) < 30, r["moving_s"])
    paces = [s["pace"] for s in r["splits"]]
    failures += not check("splits 5:00 / 6:00 (stop) / 5:00",
                          len(paces) == 3 and abs(paces[0] - 300) < 3 and abs(paces[1] - 360) < 4
                          and abs(paces[2] - 300) < 3, paces)
    failures += not check("climb ~30 m", abs(r["gain_m"] - 30) < 4, r["gain_m"])
    failures += not check("no-GPS track gives no route",
                          routes.process_track([{"lat": None, "lon": None}]) is None)

    print("\n[10] overlapping devices are counted once (watch > iPhone > apps)")
    from baseline.ingest import import_apple_health as iah
    def samples(*rows):
        s = iah.Samples()
        for r in rows:
            s.add(*r)
        return s
    H = 3600.0
    t = iah.dedup_total(samples((0, H, 1000, 0), (0, H, 1100, 1)))
    failures += not check("same hour on watch + phone counts the watch only", abs(t - 1000) < 1e-6, t)
    t = iah.dedup_total(samples((0, H, 1000, 0), (H, 2 * H, 500, 1)))
    failures += not check("phone-only hour still counts", abs(t - 1500) < 1e-6, t)
    t = iah.dedup_total(samples((0, H, 1000, 0), (H / 2, 1.5 * H, 600, 1)))
    failures += not check("half-overlapping phone sample counts half", abs(t - 1300) < 1e-6, t)
    t = iah.dedup_total(samples((0, H, 1000, 0), (H, H, 7, 2), (H / 2, H / 2, 9, 2)))
    failures += not check("instant inside a watch interval is dropped, at its edge kept",
                          abs(t - 1007) < 1e-6, t)
    t = iah.dedup_total(samples((0, H, 400, 0), (H, 2 * H, 600, 0)))
    failures += not check("back-to-back samples from one device both count", abs(t - 1000) < 1e-6, t)

    print("\n[11] older data never overwrites newer")
    with tempfile.TemporaryDirectory() as tmp2:
        c = pull.init_db(Path(tmp2) / "g.db")
        T1, T2, T3 = "2026-01-01T00:00:00+00:00", "2026-02-01T00:00:00+00:00", "2026-03-01T00:00:00+00:00"
        pull.upsert_metric(c, "m", "2026-01-01", "f", 2.0, None, T2)
        pull.upsert_metric(c, "m", "2026-01-01", "f", 1.0, None, T1)
        v = c.execute("SELECT value_num FROM daily_metrics").fetchone()[0]
        failures += not check("older reading is refused", v == 2.0, v)
        pull.upsert_metric(c, "m", "2026-01-01", "f", 3.0, None, T3)
        v = c.execute("SELECT value_num FROM daily_metrics").fetchone()[0]
        failures += not check("newer reading replaces it", v == 3.0, v)
        n = c.execute("SELECT COUNT(*) FROM daily_metrics").fetchone()[0]
        failures += not check("still exactly one row", n == 1, n)

        pull.upsert_activity(c, 42, {"distance_m": 5000.0, "avg_hr": 150.0}, T2)
        pull.upsert_activity(c, 42, {"distance_m": 9999.0, "avg_hr": 99.0}, T1)
        row = c.execute("SELECT distance_m, avg_hr FROM activities WHERE activity_id=42").fetchone()
        failures += not check("older workout record refused", row == (5000.0, 150.0), row)
        pull.upsert_activity(c, 42, {"distance_m": 5100.0, "avg_hr": None}, T3)
        row = c.execute("SELECT distance_m, avg_hr FROM activities WHERE activity_id=42").fetchone()
        failures += not check("newer record updates, but keeps fields it leaves empty",
                              row == (5100.0, 150.0), row)

        route = routes.process_track(routes.parse_gpx(gpx))
        routes.store_route(c, 42, "test", "a.gpx", route, observed_at=T2)
        routes.store_route(c, 42, "test", "b.gpx", None, observed_at=T3)
        f = c.execute("SELECT file, n_points > 0 FROM routes WHERE activity_id=42").fetchone()
        failures += not check("an empty 'no GPS' marker never replaces a real track", f == ("a.gpx", 1), f)
        routes.store_route(c, 42, "test", "old.gpx", route, observed_at=T1)
        f = c.execute("SELECT file FROM routes WHERE activity_id=42").fetchone()[0]
        failures += not check("older track refused", f == "a.gpx", f)

    print("\n[12] whole Apple imports: older export can't overwrite a newer one")
    def export(path, stamp, watch_steps, phone_steps):
        xml = (f'<?xml version="1.0"?><HealthData><ExportDate value="{stamp}"/>'
               f'<Record type="HKQuantityTypeIdentifierStepCount" sourceName="w" unit="count"'
               f' device="&lt;&lt;HKDevice&gt;, model:Watch&gt;" startDate="2026-11-20 09:00:00 +0900"'
               f' endDate="2026-11-20 10:00:00 +0900" value="{watch_steps}"/>'
               f'<Record type="HKQuantityTypeIdentifierStepCount" sourceName="p" unit="count"'
               f' device="&lt;&lt;HKDevice&gt;, model:iPhone&gt;" startDate="2026-11-20 09:00:00 +0900"'
               f' endDate="2026-11-20 10:00:00 +0900" value="{phone_steps}"/></HealthData>')
        Path(path).write_text(xml)
    with tempfile.TemporaryDirectory() as tmp3:
        db, new_x, old_x = Path(tmp3) / "a.db", Path(tmp3) / "new.xml", Path(tmp3) / "old.xml"
        export(new_x, "2026-11-27 20:00:00 +0900", 4000, 4300)
        export(old_x, "2026-11-20 12:00:00 +0900", 1500, 1600)
        import contextlib, io
        with contextlib.redirect_stderr(io.StringIO()):
            iah.main([str(new_x), "--db", str(db)])
            iah.main([str(old_x), "--db", str(db)])
            iah.main([str(new_x), "--db", str(db)])
        c = sqlite3.connect(db)
        steps = c.execute("SELECT value_num FROM daily_metrics WHERE field='totalSteps'").fetchall()
        failures += not check("phone + watch for the same hour count once (4000, not 8300)",
                              steps == [(4000.0,)], steps)
        failures += not check("importing the older export afterwards changed nothing",
                              steps == [(4000.0,)], steps)
        rows = c.execute("SELECT COUNT(*) FROM daily_metrics WHERE field='totalSteps'").fetchone()[0]
        failures += not check("re-importing the same export adds no duplicate rows", rows == 1, rows)

    print("\n[13] rate limiter paces requests before Garmin has to refuse them")
    class Clock:
        def __init__(self): self.t, self.slept = 1_000_000.0, []
        def now(self): return self.t
        def sleep(self, s): self.slept.append(round(s, 3)); self.t += s
    with tempfile.TemporaryDirectory() as tmp4:
        c = pull.init_db(Path(tmp4) / "r.db")
        clk = Clock()
        lim = pull.RateLimiter(c, per_minute=60, per_hour=1000, burst=3, clock=clk.now, sleep=clk.sleep)
        for _ in range(3):
            lim.acquire()
        failures += not check("a burst of 3 goes straight through", clk.slept == [], clk.slept)
        lim.acquire()
        failures += not check("the 4th waits one token (1 s at 60/min)", clk.slept == [1.0], clk.slept)
        clk.slept.clear()
        for _ in range(5):
            lim.acquire()
        failures += not check("then a steady 1 request per second", clk.slept == [1.0] * 5, clk.slept)

        clk.t += 3600 * 2                    # a fresh hour, full bucket
        lim2 = pull.RateLimiter(c, per_minute=6000, per_hour=4, burst=100, clock=clk.now, sleep=clk.sleep)
        clk.slept.clear()
        for _ in range(4):
            lim2.acquire()
        lim2.acquire()
        failures += not check("the hourly cap pauses until the hour rolls over",
                              len(clk.slept) == 1 and 3590 < clk.slept[0] <= 3600, clk.slept)

        clk.t += 3600 * 2
        lim3 = pull.RateLimiter(c, per_minute=60, per_hour=1000, burst=3, clock=clk.now, sleep=clk.sleep)
        lim3.acquire(); lim3.acquire()
        reopened = pull.RateLimiter(c, per_minute=60, per_hour=1000, burst=3, clock=clk.now, sleep=clk.sleep)
        failures += not check("budget carries over to the next run (2 used this hour)",
                              reopened.hour_count == 2, reopened.hour_count)

        reopened.penalize()
        failures += not check("after a 429 the rate halves (60 -> 30/min)",
                              abs(reopened.rate() * 60 - 30) < 1e-9, reopened.rate() * 60)
        clk.slept.clear()
        reopened.acquire()
        failures += not check("and the burst is drained, so the next request waits 2 s",
                              clk.slept == [2.0], clk.slept)
        clk.t += pull.RateLimiter.SLOWDOWN_SECONDS + 1
        failures += not check("full rate returns after ten minutes",
                              abs(reopened.rate() * 60 - 60) < 1e-9, reopened.rate() * 60)

    print("\n[14] run analysis: best efforts, grade-adjusted pace, sensor streams")
    def track(seg_paces, climb_per_km=0.0, cad=None, hr=150):
        """1 km segments at the given s/km pace, points every 10 m."""
        rows, t, d = [], 1_700_000_000.0, 0.0
        total = 1000.0 * len(seg_paces)
        while d <= total + 1e-6:
            pace = seg_paces[min(int(d // 1000), len(seg_paces) - 1)]
            lat, ele = 51.0 + d / m_per_deg, 10.0 + climb_per_km * d / 1000.0
            ext = f"<speed>{1000.0 / pace:.4f}</speed><hr>{hr}</hr>" + (f"<cad>{cad}</cad>" if cad else "")
            rows.append(f'<trkpt lat="{lat:.8f}" lon="0"><ele>{ele:.2f}</ele><time>{stamp(t)}</time>'
                        f'<extensions>{ext}</extensions></trkpt>')
            d, t = d + 10.0, t + pace / 100.0
        return routes.process_track(routes.parse_gpx(
            ('<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>' + "".join(rows)
             + "</trkseg></trk></gpx>").encode()))
    r = track([300, 300, 240, 300, 300, 300], cad=172)
    eff = {e["name"]: e for e in r["efforts"]}
    failures += not check("fastest 1K is the 4:00 kilometre", abs(eff["1K"]["seconds"] - 240) < 2
                          and abs(eff["1K"]["start_m"] - 2000) < 15, eff.get("1K"))
    failures += not check("fastest 5K includes it: 4 x 5:00 + 4:00 = 1440 s",
                          abs(eff["5K"]["seconds"] - 1440) < 3, eff.get("5K"))
    failures += not check("no 10K effort on a 6 km run", "10K" not in eff, list(eff))
    failures += not check("flat ground: grade-adjusted pace equals pace",
                          all(abs(sp["gap"] - sp["pace"]) < 2 for sp in r["splits"]), r["splits"])
    failures += not check("cadence stream and summary", r["sensors"].get("cadence", {}).get("avg") == 172
                          and r["series"][50].get("cadence") == 172, r["sensors"])
    failures += not check("heart-rate time adds up to the run",
                          abs(sum(r["hr_hist"].values()) - 1740) < 5 and list(r["hr_hist"]) == ["150"], r["hr_hist"])
    hill = track([360, 360], climb_per_km=100.0)
    failures += not check("10 % climb: grade-adjusted pace is faster than actual",
                          all(sp["gap"] < sp["pace"] * 0.7 for sp in hill["splits"]), hill["splits"])
    failures += not check("Minetti cost: flat 1.0, +10 % ~1.66",
                          abs(routes.grade_cost(0) - 1) < 1e-9 and abs(routes.grade_cost(0.1) - 1.658) < 0.01,
                          routes.grade_cost(0.1))

    print("\n[15] hourly split: counted once, spread across clock hours, totals preserved")
    hrs = {}
    iah.spread_hours(3600 * 10 + 1800, 3600 * 12, 90.0, 0, hrs)       # 10:30-12:00 UTC, 90 steps
    failures += not check("a 90-minute sample splits 30 / 60 across hours 10 and 11",
                          abs(hrs[("1970-01-01", 10)] - 30) < 1e-6 and abs(hrs[("1970-01-01", 11)] - 60) < 1e-6, hrs)
    hrs = {}
    iah.spread_hours(3600 * 23, 3600 * 23 + 60, 10.0, 9 * 3600, hrs)  # 23:00 UTC = 08:00 next day at +09:00
    failures += not check("local offset moves it to 08:00 the next day", list(hrs) == [("1970-01-02", 8)], hrs)
    parts = []
    tot = iah.dedup_total(samples((0, 100, 100, 0), (0, 100, 100, 1), (100, 200, 50, 1)), parts)
    failures += not check("overlap counted once and the parts add up to the total",
                          abs(tot - 150) < 1e-6 and abs(sum(p[2] for p in parts) - tot) < 1e-6, parts)

    print("\n[16] sound dose: WHO 80 dB for 40 h a week = 100 %")
    failures += not check("40 h at 80 dB is the whole weekly allowance", abs(iah.sound_dose(80, 40 * 3600) - 100) < 1e-9)
    failures += not check("+10 dB uses it ten times faster (4 h at 90 dB = 100 %)", abs(iah.sound_dose(90, 4 * 3600) - 100) < 1e-6)
    failures += not check("1 h at 70 dB is 0.25 %", abs(iah.sound_dose(70, 3600) - 0.25) < 1e-9, iah.sound_dose(70, 3600))

    print("\n[17] Data tab lists only groups that have data")
    from baseline.dashboard import server
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE daily_metrics (metric TEXT, date_key TEXT, field TEXT, value_num REAL, value_text TEXT, observed_at TEXT)")
    c.executemany("INSERT INTO daily_metrics VALUES ('apple_health', ?, ?, ?, NULL, NULL)",
                  [("2026-11-01", "hk.WalkingSpeed", 1.3), ("2026-11-02", "hk.WalkingSpeed", 1.2), ("2026-11-02", "hk.WalkingStepLength", 0.7)])
    got = server.group_summary(c)["groups"]
    failures += not check("mobility counts distinct days (2), nutrition and hearing are empty",
                          got.get("mobility") == 2 and got.get("nutrition") == 0 and got.get("hearing") == 0, got)

    print("\n[18] sleep stages: Apple timeline minutes, Garmin totals, Garmin wins a shared night")
    c.execute("CREATE TABLE sleep_intervals (source TEXT, night TEXT, start_epoch REAL, end_epoch REAL, stage TEXT, tz_offset INTEGER, observed_at TEXT)")
    t0 = 1_790_000_000
    c.executemany("INSERT INTO sleep_intervals VALUES ('apple_health', ?, ?, ?, ?, 0, NULL)",
                  [("2026-11-01", t0, t0 + 3600, "AsleepCore"), ("2026-11-01", t0 + 3600, t0 + 5400, "AsleepDeep"),
                   ("2026-11-01", t0 + 5400, t0 + 5700, "Awake"), ("2026-11-01", t0 + 5700, t0 + 7500, "AsleepREM"),
                   ("2026-11-02", t0 + 86400, t0 + 90000, "AsleepCore")])
    c.executemany("INSERT INTO daily_metrics VALUES ('sleep', '2026-11-02', ?, ?, NULL, NULL)",
                  [("deepSleepSeconds", 3000), ("lightSleepSeconds", 12000), ("remSleepSeconds", 6000), ("awakeSleepSeconds", 600)])
    sn = {n["night"]: n for n in server.stage_nights(c)}
    a, g = sn.get("2026-11-01", {}), sn.get("2026-11-02", {})
    failures += not check("Apple night: 60 core, 30 deep, 30 REM, 5 awake, with a timeline",
                          (a.get("light"), a.get("deep"), a.get("rem"), a.get("awake"), len(a.get("segments") or [])) == (60, 30, 30, 5, 4), a)
    failures += not check("shared night uses Garmin's totals (50 deep, 200 light) and has no timeline",
                          (g.get("source"), g.get("deep"), g.get("light"), g.get("segments")) == ("Garmin", 50, 200, None), g)

    print("\n[19] weekly HRV: Monday weeks, log-scale average and CV, thin weeks left out")
    import math as _m
    wk = server.hrv_weekly([("2026-11-02", 40), ("2026-11-04", 40), ("2026-11-08", 40),   # Mon..Sun, flat
                            ("2026-11-09", 20), ("2026-11-10", 80), ("2026-11-12", 40),   # spread
                            ("2026-11-16", 50), ("2026-11-17", 50)])                      # only 2: dropped
    exp_cv = round(__import__("statistics").stdev([_m.log(20), _m.log(80), _m.log(40)]) / _m.log(40) * 100, 2)
    failures += not check("three weeks in, two kept (the 2-reading week is dropped)", [w["week"] for w in wk] == ["2026-11-02", "2026-11-09"], wk)
    failures += not check("flat week: 40 ms, 0 % variation", (wk[0]["mean"], wk[0]["cv"]) == (40.0, 0.0), wk[0])
    failures += not check("20/80/40 week: geometric mean 40 ms, CV of ln values", (wk[1]["mean"], wk[1]["cv"]) == (40.0, exp_cv), (wk[1], exp_cv))

    print("\n[20] blood oxygen and respiration read the right Garmin fields")
    c2 = sqlite3.connect(":memory:")
    c2.execute("CREATE TABLE daily_metrics (metric TEXT, date_key TEXT, field TEXT, value_num REAL, value_text TEXT, observed_at TEXT)")
    c2.executemany("INSERT INTO daily_metrics VALUES (?, '2026-11-28', ?, ?, NULL, NULL)",
                   [("spo2", "averageSpO2", 95), ("spo2", "avgSleepSpO2", 94), ("apple_health", "spo2", 97),
                    ("user_summary", "avgWakingRespirationValue", 13), ("sleep", "averageRespirationValue", 15),
                    ("apple_health", "respiratoryRate", 16)])
    sp = server._combined(c2, server.SERIES["spo2"])
    rr = server._combined(c2, server.SERIES["respiration"])
    failures += not check("SpO2 uses Garmin's overnight average (94 %)", [(v, f) for _, v, _, f in sp] == [(94.0, "avgSleepSpO2")], sp)
    failures += not check("respiration uses the sleep rate (15), not the waking one (13)", [v for _, v, _, _ in rr] == [15.0], rr)

    print("\n[21] backups: consistent copies, rotation spares hand-made files, restore is undoable")
    from baseline.storage import backup
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz
    with tempfile.TemporaryDirectory() as tb:
        db = Path(tb) / "garmin.db"
        cb = sqlite3.connect(db); cb.execute("CREATE TABLE x (a)"); cb.execute("INSERT INTO x VALUES (1)"); cb.commit(); cb.close()
        (Path(tb) / "backups").mkdir(); (Path(tb) / "backups" / "garmin-by-hand.db").write_bytes(b"keep me")
        t0 = _dt(2026, 11, 28, tzinfo=_tz.utc)
        for i in range(12):
            backup.make_backup(db, "sync", keep=10, now=t0 + _td(hours=i))
        failures += not check("12 copies made, newest 10 kept", len(backup.list_backups(db)) == 10, len(backup.list_backups(db)))
        failures += not check("a copy made by hand is never rotated away", (Path(tb) / "backups" / "garmin-by-hand.db").exists())
        failures += not check("no new copy when the last is under 20 h old",
                              backup.make_backup(db, "sync", min_age_hours=20, now=t0 + _td(hours=12)) is None)
        cb = sqlite3.connect(db); cb.execute("INSERT INTO x VALUES (2)"); cb.commit(); cb.close()
        backup.restore(db, backup.list_backups(db)[0]["name"])
        rows = sqlite3.connect(db).execute("SELECT COUNT(*) FROM x").fetchone()[0]
        failures += not check("restore brings back the copy (1 row, not 2)", rows == 1, rows)
        failures += not check("and the replaced database was saved first",
                              any(b["reason"] == "before_restore" for b in backup.list_backups(db)))

    print("\n[22] automatic sync: runs once a day at the set time, catches up, never hammers")
    from baseline.dashboard import autosync
    from datetime import datetime as _dt2, timedelta as _td2, timezone as _tz2
    Z = _tz2(_td2(hours=9))
    S = {"auto_sync": True, "auto_sync_time": "06:30", "timezone": "Asia/Tokyo"}
    at = lambda h, m=0, day=28: _dt2(2026, 11, day, h, m, tzinfo=Z)
    def dec(now, last_sync, last_attempt=None, fails=0, **kw):
        base = {"has_key": True, "running": False}
        base.update(kw)
        return autosync.decide(now, S if "settings" not in kw else kw.pop("settings"), last_sync=last_sync,
                               last_attempt=last_attempt, failures_today=fails, **{k: v for k, v in base.items() if k != "settings"})
    cases = [
        ("waits until the set time", dec(at(6, 0), at(22, 0, 27)), (False, "not yet")),
        ("runs at the set time", dec(at(6, 31), at(22, 0, 27)), (True, "scheduled")),
        ("a sync at 05:00 counts as today's", dec(at(7, 30), at(5, 0)), (False, "done today")),
        ("a sync at 03:00 doesn't", dec(at(6, 31), at(3, 0)), (True, "scheduled")),
        ("catches up after 20 h without a sync", dec(at(2, 0), at(5, 0, 27)), (True, "catch-up")),
        ("first ever sync", dec(at(12, 0), None), (True, "catch-up")),
        ("no retry within the hour", dec(at(7, 0), at(22, 0, 27), at(6, 31)), (False, "tried recently")),
        ("retries an hour after a failure", dec(at(7, 40), at(22, 0, 27), at(6, 31), 1), (True, "scheduled")),
        ("gives up after 3 failures a day", dec(at(9, 40), at(22, 0, 27), at(8, 31), 3), (False, "failed 3 times today")),
        ("never without a key", dec(at(6, 31), None, has_key=False), (False, "no Garmin key")),
        ("never while busy", dec(at(6, 31), None, running=True), (False, "busy")),
        ("never when off", autosync.decide(at(6, 31), {**S, "auto_sync": False}, has_key=True, running=False,
                                           last_sync=None, last_attempt=None), (False, "off")),
    ]
    for name, got, want in cases:
        failures += not check(name, got == want, got)
    failures += not check("next run is tomorrow once today's is done",
                          autosync.next_run(at(9, 0), S, at(6, 35)) == at(6, 30, 29))
    with tempfile.TemporaryDirectory() as ts:
        dbp = Path(ts) / "garmin.db"
        saved = autosync.save(dbp, {"auto_sync_time": "7:05", "timezone": "Europe/London", "auto_sync": False, "junk": 1})
        failures += not check("settings saved and normalised", (saved["auto_sync_time"], saved["timezone"], saved["auto_sync"]) == ("07:05", "Europe/London", False), saved)
        try:
            autosync.save(dbp, {"timezone": "Mars/Olympus"})
            bad_tz = False
        except ValueError:
            bad_tz = True
        failures += not check("unknown time zone refused", bad_tz)

    print("\n[23] off-machine copies: mirrored, checked, rotated; a missing mirror never breaks a backup")
    import os as _os
    with tempfile.TemporaryDirectory() as tm:
        db = Path(tm) / "data" / "garmin.db"; db.parent.mkdir()
        mirror = Path(tm) / "icloud"; mirror.mkdir()
        cm = sqlite3.connect(db); cm.execute("CREATE TABLE x (a)"); cm.execute("INSERT INTO x VALUES (1)"); cm.commit(); cm.close()
        old_env = {k: _os.environ.get(k) for k in ("BACKUP_MIRROR", "BACKUP_MIRROR_MOUNT")}
        _os.environ["BACKUP_MIRROR"] = str(mirror); _os.environ.pop("BACKUP_MIRROR_MOUNT", None)
        try:
            t0 = _dt(2026, 11, 28, tzinfo=_tz.utc)
            for i in range(4):
                backup.make_backup(db, "sync", keep=3, now=t0 + _td(hours=i))
            copies = sorted(p.name for p in mirror.glob("auto-*.db"))
            failures += not check("each backup copied off-machine, newest 3 kept", len(copies) == 3 and not list(mirror.glob("*.part")), copies)
            st = backup.mirror_status(db)
            failures += not check("status reports the last good copy", st["reachable"] and st["last_error"] is None and st["copies"] == 3, st)
            (Path(tm) / "data" / "backups").joinpath(copies[-1]).unlink()      # lose the local copy...
            cm = sqlite3.connect(db); cm.execute("INSERT INTO x VALUES (2)"); cm.commit(); cm.close()
            backup.restore(db, copies[-1])                                     # ...and restore from the mirror
            n = sqlite3.connect(db).execute("SELECT COUNT(*) FROM x").fetchone()[0]
            failures += not check("restore works straight from the mirror", n == 1, n)
            _os.environ["BACKUP_MIRROR"] = str(Path(tm) / "unplugged-disk")
            made = backup.make_backup(db, "sync", keep=3, now=t0 + _td(hours=9))
            st = backup.mirror_status(db)
            failures += not check("mirror missing: local backup still made, problem recorded",
                                  made is not None and made.exists() and "isn't there" in (st["last_error"] or ""), st)
        finally:
            for k, v in old_env.items():
                _os.environ.pop(k, None) if v is None else _os.environ.__setitem__(k, v)

    print("\n[24] sleep that starts before midnight stays in one night")
    failures += not check("a segment ending 23:40 belongs to the next morning",
                          iah.night_of("2026-11-16 23:40:00 +0000") == "2026-11-17")
    failures += not check("one ending 06:30 belongs to that morning",
                          iah.night_of("2026-11-17 06:30:00 +0000") == "2026-11-17")
    failures += not check("an afternoon nap stays on its day",
                          iah.night_of("2026-11-17 15:00:00 +0900") == "2026-11-17")

    print("\n[25] sync resumes where the last one left off")
    from datetime import date as _d
    T = _d(2026, 11, 28)
    rw = lambda log, **kw: server.resume_window(log, T, **kw)[0].isoformat()
    failures += not check("synced this morning: fetch today only",
                          rw([("sleep", "2026-11-28"), ("steps", "2026-11-26..2026-11-28")]) == "2026-11-28")
    failures += not check("synced yesterday: yesterday (to finish it) and today",
                          rw([("sleep", "2026-11-27"), ("hrv", "2026-11-27")]) == "2026-11-27")
    failures += not check("a data set that failed goes back to its last good day",
                          rw([("sleep", "2026-11-28"), ("hrv", "2026-11-25")]) == "2026-11-25")
    failures += not check("never synced: the last 30 days", rw([]) == "2026-10-30")
    failures += not check("months away: capped at 30 days", rw([("sleep", "2026-08-01")]) == "2026-10-30")
    failures += not check("'static' and 'import' keys ignored",
                          rw([("sleep", "2026-11-28"), ("profile_settings", "static")]) == "2026-11-28")
    failures += not check("SYNC_OVERLAP_DAYS adds days back", rw([("sleep", "2026-11-28")], overlap=2) == "2026-11-26")

    print("\n[26] range responses land on their own days")
    sr = pull.split_records
    vo2 = [{"generic": {"calendarDate": "2026-11-29", "vo2MaxPreciseValue": 43.8}, "cycling": None}]
    failures += not check("VO2 max: date nested under 'generic'",
                          sr(vo2, "2026-11-28..2026-11-29")[0][0] == "2026-11-29")
    hrv = {"hrvSummaries": [{"calendarDate": "2026-11-28", "lastNightAvg": 60},
                            {"calendarDate": "2026-11-29", "lastNightAvg": 63}], "userProfilePk": 1}
    failures += not check("HRV summaries: envelope unwrapped, one record per day",
                          [d for d, _ in sr(hrv, "2026-11-28..2026-11-29")] == ["2026-11-28", "2026-11-29"])
    blank = [{"calendarDate": None, "sleepTimeSeconds": None, "nextSleepNeed": {"calendarDate": "2026-11-30"}}]
    failures += not check("an empty placeholder doesn't borrow a nested date",
                          sr(blank, "2026-11-25..2026-11-27")[0][0] == "2026-11-25..2026-11-27")
    day = {"hrvSummary": {"lastNightAvg": 63}, "items": [], "readings": [{"date": "2026-11-29", "v": 1}]}
    failures += not check("a single day's own lists aren't unwrapped",
                          sr(day, "2026-11-29") == [("2026-11-29", day)])
    with tempfile.TemporaryDirectory() as tmp6:
        c = pull.init_db(Path(tmp6) / "r.db")
        key = "2026-11-28..2026-11-29"
        pull.upsert_raw(c, "vo2_max", key, vo2, "2026-11-29T08:00:00+00:00")       # as an older version left it
        pull.upsert_metric(c, "vo2_max", key, "generic.vo2MaxPreciseValue", 43.8, None, "2026-11-29T08:00:00+00:00")
        c.commit()
        moved = pull.refile_range_rows(c)
        days = [r[0] for r in c.execute("SELECT date_key FROM daily_metrics WHERE metric='vo2_max'")]
        failures += not check("old range rows refiled onto their day", moved == 1 and set(days) == {"2026-11-29"})
        failures += not check("refiling twice does nothing", pull.refile_range_rows(c) == 0)
        c.close()

    print("\n[27] usual range only from the device that took the latest reading")
    spec = {"combine": "garmin"}
    mixed = [("2026-11-01", 36.0, "apple", "f"), ("2026-11-02", 37.0, "apple", "f"), ("2026-11-29", 69.0, "garmin", "f")]
    failures += not check("readings: Apple rows dropped once Garmin is newest",
                          [r[2] for r in server.same_source(mixed, spec)] == ["garmin"])
    failures += not check("counters (steps) keep every source",
                          len(server.same_source(mixed, {"combine": "max"})) == 3)

    failures += not check("comparisons across months split counters too",
                          [r[2] for r in server.same_source(mixed, {"combine": "max"}, counters=True)] == ["garmin"])
    from datetime import timedelta as _td
    d0 = _d(2026, 10, 1)
    rhr = [((d0 + _td(days=i)).isoformat(), 60.0 + (i % 3), "apple", "f") for i in range(30)]
    rhr += [((d0 + _td(days=30 + i)).isoformat(), 75.0, "garmin", "f") for i in range(3)]
    flagged = server.metric_insights("resting_hr", rhr, [{"date": r[0]} for r in rhr]).get("flags", [])
    failures += not check("a new device reading higher isn't flagged as raised resting HR", flagged == [])
    hrv = [((d0 + _td(days=i)).isoformat(), 36.0 + (i % 4), "apple", "f") for i in range(30)]
    hrv += [((d0 + _td(days=30 + i)).isoformat(), 69.0 + (i % 3), "garmin", "f") for i in range(5)]
    tr = server.metric_insights("hrv", hrv, [{"date": r[0]} for r in hrv])["trend"]
    last = tr["points"][-1]
    failures += not check("HRV 7-day average uses only the new device's readings", 69 <= last["value"] <= 72)
    failures += not check("HRV normal range waits for 14 readings from the new device",
                          not any(b["date"] > hrv[29][0] for b in tr["band"]))

    print(f"\n{'=' * 52}")
    print("ALL CHECKS PASSED" if failures == 0 else f"{failures} CHECK(S) FAILED")
    print("=" * 52)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
