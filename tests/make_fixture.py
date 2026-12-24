"""Build a synthetic database for CI: a made-up Apple Health export (records,
sleep stages, workouts with a GPS route) run through the real importer, plus a
few days of made-up Garmin payloads stored through pull.store.

Nothing here is real data. Deterministic for a given seed and end date.

    python tests/make_fixture.py --out /tmp/fixture       # writes garmin.db + export.zip
"""
from __future__ import annotations

import argparse
import contextlib
import io
import math
import random
import sqlite3
import sys
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fit_writer  # noqa: E402
import garmin_samples  # noqa: E402
from baseline.ingest import import_apple_health  # noqa: E402
from baseline.ingest import pull  # noqa: E402

WATCH = 'device="&lt;&lt;HKDevice&gt;, name:Apple Watch, model:Watch&gt;"'
PHONE = 'device="&lt;&lt;HKDevice&gt;, name:iPhone, model:iPhone&gt;"'
TZ = "+0000"
PARK = (51.5073, -0.1657)   # a public park; the route itself is synthetic
WATCH_ZONE_WORKOUT_ID = 801_001
SUMMARY_ZONE_WORKOUT_ID = 801_002


def add_watch_zone_workouts(db: Path) -> None:
    """Give an isolated test server historical FIT and current Connect zones that differ."""
    start = "2026-03-01 07:00:00"
    profile = {"sport": "RUNNING", "trainingMethod": "HR_MAX", "maxHeartRateUsed": 210,
               **{f"zone{i}Floor": floor for i, floor in enumerate((105, 120, 145, 165, 185), 1)}}
    recorded = (0, 0, 60, 60, 120, 0, 0)
    fit = fit_writer.fit(
        *fit_writer.records(49, every=5, heart_rate=lambda i: 132 if i <= 12 else 151 if i <= 24 else 171,
                            distance=lambda i: 17.5 * i, cadence=84, power=lambda i: 0 if i <= 12 else 170),
        fit_writer.session(fit_writer.RUNNING, fit_writer.TREADMILL),
        ("time_in_zone", {"reference_mesg": 18, "time_in_hr_zone": recorded,
                          "hr_zone_high_boundary": (100, 118, 142, 161, 178, 202), "hr_calc_type": 3}),
    )
    zones = {f"hrTimeInZone_{i}": recorded[i] for i in range(1, 6)}
    with contextlib.closing(pull.init_db(db)) as conn:
        pull.store(conn, "heart_rate_zones", "static", [profile])
        for activity_id, name, began in (
            (WATCH_ZONE_WORKOUT_ID, "Synthetic watch workout", start),
            (SUMMARY_ZONE_WORKOUT_ID, "Synthetic summary workout", "2026-03-02 07:00:00"),
        ):
            pull.store_activity(conn, {"activityId": activity_id, "activityName": name,
                                       "activityType": {"typeKey": "treadmill_running"},
                                       "startTimeLocal": began, "startTimeGMT": began,
                                       "duration": 240.0, "distance": 840.0, **zones})
        pull.save_download(conn, WATCH_ZONE_WORKOUT_ID, fit, Counter(), keep=False)
        conn.commit()


def stamp(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S ") + TZ


def rec(kind: str, unit: str, start: datetime, end: datetime, value, device: str = WATCH, src: str = "Watch") -> str:
    return (f'<Record type="{kind}" sourceName="{src}" unit="{unit}" {device} '
            f'startDate="{stamp(start)}" endDate="{stamp(end)}" value="{value}"/>')


def gpx_route(start: datetime, minutes: int, rng: random.Random) -> str:
    pts, lat0, lon0 = [], *PARK
    for i in range(minutes * 6):                  # one point every 10 s
        a = i / (minutes * 6) * 2 * math.pi * 2   # two laps of an oval
        lat = lat0 + 0.004 * math.sin(a)
        lon = lon0 + 0.007 * math.cos(a)
        ele = 30 + 6 * math.sin(a * 3) + rng.uniform(-.3, .3)
        t = start + timedelta(seconds=10 * i)
        pts.append(f'<trkpt lat="{lat:.6f}" lon="{lon:.6f}"><ele>{ele:.1f}</ele>'
                   f'<time>{t.strftime("%Y-%m-%dT%H:%M:%SZ")}</time></trkpt>')
    return ('<?xml version="1.0"?><gpx version="1.1" creator="fixture"><trk><trkseg>'
            + "".join(pts) + "</trkseg></trk></gpx>")


def build_export(end: date, days: int, seed: int) -> tuple[str, dict[str, str]]:
    rng = random.Random(seed)
    out = ['<?xml version="1.0" encoding="UTF-8"?>', "<HealthData locale=\"en_GB\">",
           f'<ExportDate value="{stamp(datetime.combine(end, datetime.min.time()) + timedelta(hours=20))}"/>']
    routes: dict[str, str] = {}
    for n in range(days):
        d = end - timedelta(days=days - 1 - n)
        day0 = datetime.combine(d, datetime.min.time())
        fit = n / days                              # slowly getting fitter
        # Hourly movement, 7:00-22:00, from the watch, with the phone double-counting some.
        for h in range(7, 23):
            s, e = day0 + timedelta(hours=h), day0 + timedelta(hours=h, minutes=59)
            steps = max(0, int(rng.gauss(650 if h in (8, 12, 18) else 380, 160)))
            out.append(rec("HKQuantityTypeIdentifierStepCount", "count", s, e, steps))
            if h % 3 == 0:
                out.append(rec("HKQuantityTypeIdentifierStepCount", "count", s, e, int(steps * 1.05), PHONE, "iPhone"))
            out.append(rec("HKQuantityTypeIdentifierDistanceWalkingRunning", "km", s, e, round(steps * 0.00075, 4)))
            out.append(rec("HKQuantityTypeIdentifierActiveEnergyBurned", "kcal", s, e, round(steps * 0.04 + rng.uniform(2, 8), 1)))
            out.append(rec("HKQuantityTypeIdentifierBasalEnergyBurned", "kcal", s, e, 70))
            out.append(rec("HKQuantityTypeIdentifierHeartRate", "count/min", s + timedelta(minutes=30), s + timedelta(minutes=30),
                           int(rng.gauss(78, 8))))
            if h in (9, 17):
                out.append(rec("HKQuantityTypeIdentifierFlightsClimbed", "count", s, e, rng.randint(1, 6)))
            if h == 14:
                out.append(rec("HKQuantityTypeIdentifierEnvironmentalAudioExposure", "dBASPL", s, s + timedelta(minutes=30),
                               round(rng.gauss(68, 6), 1)))
            if h == 19 and n % 2:
                out.append(rec("HKQuantityTypeIdentifierHeadphoneAudioExposure", "dBASPL", s, s + timedelta(minutes=45),
                               round(rng.gauss(72, 5), 1), PHONE, "iPhone"))
        out.append(rec("HKQuantityTypeIdentifierAppleExerciseTime", "min", day0 + timedelta(hours=18), day0 + timedelta(hours=19),
                       rng.randint(10, 70)))
        out.append(rec("HKQuantityTypeIdentifierRestingHeartRate", "count/min", day0 + timedelta(hours=8), day0 + timedelta(hours=8),
                       round(rng.gauss(58 - 3 * fit, 2.5))))
        out.append(rec("HKQuantityTypeIdentifierWalkingHeartRateAverage", "count/min", day0 + timedelta(hours=12),
                       day0 + timedelta(hours=12), round(rng.gauss(98, 4))))
        for k in range(rng.randint(1, 3)):
            t = day0 + timedelta(hours=2 + 6 * k)
            out.append(rec("HKQuantityTypeIdentifierHeartRateVariabilitySDNN", "ms", t, t, round(rng.lognormvariate(math.log(42 + 8 * fit), .25), 1)))
        out.append(rec("HKQuantityTypeIdentifierRespiratoryRate", "count/min", day0 + timedelta(hours=3), day0 + timedelta(hours=3),
                       round(rng.gauss(15, .8), 1)))
        out.append(rec("HKQuantityTypeIdentifierWalkingSpeed", "km/hr", day0 + timedelta(hours=10), day0 + timedelta(hours=11),
                       round(rng.gauss(4.9, .25), 2), PHONE, "iPhone"))
        out.append(rec("HKQuantityTypeIdentifierWalkingStepLength", "cm", day0 + timedelta(hours=10), day0 + timedelta(hours=11),
                       round(rng.gauss(72, 2), 1), PHONE, "iPhone"))
        if n % 7 == 0:
            out.append(rec("HKQuantityTypeIdentifierBodyMass", "kg", day0 + timedelta(hours=7), day0 + timedelta(hours=7),
                           round(78 - 2 * fit + rng.uniform(-.4, .4), 1), PHONE, "iPhone"))
            out.append(rec("HKQuantityTypeIdentifierVO2Max", "mL/min·kg", day0 + timedelta(hours=19), day0 + timedelta(hours=19),
                           round(44 + 3 * fit, 1)))
        if n % 3 == 0:
            for kind, unit, val in (("HKQuantityTypeIdentifierDietaryEnergyConsumed", "kcal", 2100),
                                    ("HKQuantityTypeIdentifierDietaryProtein", "g", 110),
                                    ("HKQuantityTypeIdentifierDietaryCarbohydrates", "g", 230),
                                    ("HKQuantityTypeIdentifierDietaryFatTotal", "g", 75)):
                out.append(rec(kind, unit, day0 + timedelta(hours=13), day0 + timedelta(hours=13),
                               round(val * rng.uniform(.8, 1.2)), PHONE, "iPhone"))
        out.append(f'<ActivitySummary dateComponents="{d.isoformat()}" activeEnergyBurned="{rng.randint(350, 700)}" '
                   f'activeEnergyBurnedGoal="500" activeEnergyBurnedUnit="kcal" appleExerciseTime="{rng.randint(10, 70)}" '
                   f'appleExerciseTimeGoal="30" appleStandHours="{rng.randint(8, 14)}" appleStandHoursGoal="12"/>')
        # Sleep ending this morning: in bed for older nights, stages for the last 45.
        bed = day0 - timedelta(hours=1, minutes=rng.randint(-40, 50))
        if n >= days - 45:
            t = bed
            for cycle in range(5):
                for stage, mins in (("AsleepCore", rng.randint(30, 50)), ("AsleepDeep", rng.randint(10, 30) if cycle < 3 else 0),
                                    ("AsleepCore", rng.randint(10, 20)), ("AsleepREM", rng.randint(10, 25) + cycle * 4),
                                    ("Awake", rng.randint(0, 3))):
                    if mins:
                        out.append(f'<Record type="HKCategoryTypeIdentifierSleepAnalysis" sourceName="Watch" {WATCH} '
                                   f'startDate="{stamp(t)}" endDate="{stamp(t + timedelta(minutes=mins))}" '
                                   f'value="HKCategoryValueSleepAnalysis{stage}"/>')
                        t += timedelta(minutes=mins)
        else:
            wake = bed + timedelta(hours=7, minutes=rng.randint(-50, 50))
            out.append(f'<Record type="HKCategoryTypeIdentifierSleepAnalysis" sourceName="iPhone" {PHONE} '
                       f'startDate="{stamp(bed)}" endDate="{stamp(wake)}" value="HKCategoryValueSleepAnalysisInBed"/>')
        # Workouts: runs Mon/Wed/Sat, strength on Thursdays.
        if d.weekday() in (0, 2, 5):
            mins = 30 + (20 if d.weekday() == 5 else 0) + rng.randint(-3, 6)
            s = day0 + timedelta(hours=18, minutes=10)
            e = s + timedelta(minutes=mins)
            km = round(mins / (6.1 - .5 * fit), 2)
            name = f"route_{d.isoformat()}.gpx"
            routes[name] = gpx_route(s, mins, rng)
            avg, mx = int(rng.gauss(150, 4)), int(rng.gauss(176, 3))
            out.append(f'<Workout workoutActivityType="HKWorkoutActivityTypeRunning" duration="{mins}" durationUnit="min" '
                       f'sourceName="Watch" {WATCH} startDate="{stamp(s)}" endDate="{stamp(e)}">'
                       f'<MetadataEntry key="HKIndoorWorkout" value="0"/>'
                       f'<MetadataEntry key="HKElevationAscended" value="{rng.randint(20, 60)}00 cm"/>'
                       f'<WorkoutStatistics type="HKQuantityTypeIdentifierDistanceWalkingRunning" startDate="{stamp(s)}" endDate="{stamp(e)}" sum="{km}" unit="km"/>'
                       f'<WorkoutStatistics type="HKQuantityTypeIdentifierActiveEnergyBurned" startDate="{stamp(s)}" endDate="{stamp(e)}" sum="{int(km * 70)}" unit="kcal"/>'
                       f'<WorkoutStatistics type="HKQuantityTypeIdentifierHeartRate" startDate="{stamp(s)}" endDate="{stamp(e)}" average="{avg}" minimum="105" maximum="{mx}" unit="count/min"/>'
                       f'<WorkoutRoute sourceName="Watch" startDate="{stamp(s)}" endDate="{stamp(e)}">'
                       f'<FileReference path="/workout-routes/{name}"/></WorkoutRoute></Workout>')
            # Heart rate through the run (feeds zones and effort), then the 1-minute recovery.
            for k in range(0, mins * 60, 20):
                t = s + timedelta(seconds=k)
                bpm = int(120 + 40 * min(1, k / 600) + rng.uniform(-4, 4))
                out.append(rec("HKQuantityTypeIdentifierHeartRate", "count/min", t, t, bpm))
            out.append(rec("HKQuantityTypeIdentifierHeartRateRecoveryOneMinute", "count/min", e + timedelta(minutes=1),
                           e + timedelta(minutes=1), round(rng.gauss(24, 2), 1)))
        elif d.weekday() == 3:
            s = day0 + timedelta(hours=7)
            e = s + timedelta(minutes=40)
            out.append(f'<Workout workoutActivityType="HKWorkoutActivityTypeTraditionalStrengthTraining" duration="40" durationUnit="min" '
                       f'sourceName="Watch" {WATCH} startDate="{stamp(s)}" endDate="{stamp(e)}">'
                       f'<WorkoutStatistics type="HKQuantityTypeIdentifierHeartRate" startDate="{stamp(s)}" endDate="{stamp(e)}" average="118" minimum="80" maximum="150" unit="count/min"/>'
                       f'</Workout>')
    out.append("</HealthData>")
    return "\n".join(out), routes


def garmin_days(conn, end: date, days: int, seed: int) -> None:
    """A few recent days in the shapes the Garmin Personal API returns."""
    rng = random.Random(seed + 1)
    for n in range(days):
        d = (end - timedelta(days=days - 1 - n)).isoformat()
        pull.store(conn, "sleep", d, {"calendarDate": d, "sleepTimeSeconds": 26000 + rng.randint(-2000, 2000),
                                      "deepSleepSeconds": 4200, "lightSleepSeconds": 15000, "remSleepSeconds": 6000,
                                      "awakeSleepSeconds": 600, "averageRespirationValue": 14.5,
                                      "sleepScores": {"deepPercentage": {"optimalStart": 16.0, "optimalEnd": 33.0},
                                                      "remPercentage": {"optimalStart": 21.0, "optimalEnd": 31.0},
                                                      "lightPercentage": {"optimalStart": 30.0, "optimalEnd": 64.0}}})
        pull.store(conn, "hrv", d, {"hrvSummary": {"calendarDate": d, "lastNightAvg": rng.randint(40, 55)}})
        pull.store(conn, "daily_summaries", d, {"calendarDate": d, "restingHeartRate": rng.randint(52, 58),
                                                "bodyBattery": {"latestValue": rng.randint(30, 90)},
                                                "stress": {"avgLevel": rng.randint(20, 40)}})
    conn.commit()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--days", type=int, default=150)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--end", default=None, help="last day (default: yesterday)")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    end = date.fromisoformat(a.end) if a.end else date.today() - timedelta(days=1)
    xml, routes = build_export(end, a.days, a.seed)
    zpath = out / "export.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("apple_health_export/export.xml", xml)
        for name, gpx in routes.items():
            z.writestr(f"apple_health_export/workout-routes/{name}", gpx)
    db = out / "garmin.db"
    db.unlink(missing_ok=True)
    with contextlib.redirect_stdout(io.StringIO()):
        code = import_apple_health.main([str(zpath), "--db", str(db)])
    if code:
        print("importer failed", file=sys.stderr)
        return code
    conn = pull.init_db(db)
    garmin_days(conn, end, 10, a.seed)
    # Garmin's other topics, for the 30 days before, without changing what the other pages show.
    garmin_samples.store_days(lambda m, k, p: pull.store(conn, m, k, p), end - timedelta(days=10), 30, everything=False)
    conn.commit()
    counts = {t: sqlite3.connect(db).execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("daily_metrics", "activities", "routes", "sleep_intervals", "hourly_metrics")}
    print(f"fixture: {db} ({db.stat().st_size / 1e6:.1f} MB) {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
