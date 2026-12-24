"""Made-up people, from a first run to a professional, as real databases.

Nobody here is real. The app has no skill levels, so each person should simply
see what their own data supports. Their workouts are real FIT files, read by the
app's own code.

    from people import PEOPLE, build
    build("triathlete", folder)          # writes folder/garmin.db
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import fit_writer as fw  # noqa: E402

from baseline.ingest import pull  # noqa: E402
from baseline.storage.preferences import UserPreferences  # noqa: E402

TODAY = date.today()
M = 1 / 111195                     # degrees of latitude in a metre


class Person:
    def __init__(self, folder: Path, today: date = TODAY):
        Path(folder).mkdir(parents=True, exist_ok=True)
        self.conn = pull.init_db(Path(folder) / "garmin.db")
        self.preferences = UserPreferences(self.conn)
        self.today, self.next = today, 1

    def add(self, kind: str, days_ago: float, minutes: float, metres: float | None = None, fit: bytes | None = None,
            at: str = "07:00:00", **columns) -> int:
        aid, self.next = self.next, self.next + 1
        row = {"activity_id": aid, "type": kind, "source": "garmin", "source_name": "Garmin Connect", "duration_s": minutes * 60,
               "start_time_local": f"{self.today - timedelta(days=days_ago)} {at}", "distance_m": metres, "payload": "{}", **columns}
        self.conn.execute(f"INSERT INTO activities ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", [*row.values()])
        if fit:
            pull.save_download(self.conn, aid, fit, Counter(), keep=False)
        return aid

    def run(self, days_ago, km, pace=360, hr=150, kind="running", every=5, **more) -> int:
        """An outdoor run with GPS. Pace and heart rate can be functions of seconds."""
        seconds, step, at = int(km * (pace if not callable(pace) else pace(0))), [], 0.0
        for t in range(0, seconds + 1, every):
            step.append(at)
            at += every * 1000 / (pace(t) if callable(pace) else pace)
        metres = more.pop("metres", step[-1])
        fit = fw.fit(*fw.records(len(step), every=every, position_lat=lambda i: 51 + step[i] * M, position_long=-.16, altitude=20,
                                 distance=lambda i: step[i], cadence=more.pop("cadence", 82),
                                 heart_rate=(lambda i: hr(i * every)) if callable(hr) else hr), fw.session(fw.RUNNING))
        return self.add(kind, days_ago, (len(step) - 1) * every / 60, metres, fit,
                        avg_hr=None if callable(hr) else hr, elevation_gain_m=more.pop("climb", 12), **more)

    def ride(self, days_ago, minutes, watts=None, hr=140, kind="road_biking", indoor=False, meter=7, speed=8.0, **more) -> int:
        """A ride, with a power meter if watts are given (a number, or a function of seconds)."""
        n = int(minutes * 60) + 1
        where = {} if indoor else {"position_lat": lambda i: 51 + i * speed * M, "position_long": -.16, "altitude": 30}
        power = {} if watts is None else {"power": watts}
        device = [] if watts is None else [("device_info", {"timestamp": fw.START, "device_type": fw.BIKE_POWER, "manufacturer": 1,
                                                            "serial_number": meter, "source_type": fw.ANT_PLUS})]
        fit = fw.fit(*device, *fw.records(n, distance=lambda i: i * speed, cadence=85, heart_rate=hr, **where, **power),
                     fw.session(fw.CYCLING, fw.INDOOR_CYCLING if indoor else 0))
        return self.add(kind, days_ago, minutes, (n - 1) * speed, fit, avg_hr=hr, elevation_gain_m=None if indoor else 150, **more)

    def swim(self, days_ago, plan, pool=25, yards=False, **more) -> int:
        lengths = [p for p in plan if len(p) > 1]
        return self.add("lap_swimming", days_ago, sum(p[0] for p in plan) / 60, len(lengths) * pool * (.9144 if yards else 1),
                        fw.pool_swim(plan, pool, yards), **more)

    def open_water(self, days_ago, minutes, speed=1.0, **more) -> int:
        n = int(minutes * 12) + 1
        fit = fw.fit(*fw.records(n, every=5, position_lat=lambda i: 51 + i * 5 * speed * M, position_long=0, heart_rate=135),
                     fw.session(fw.SWIMMING, fw.OPEN_WATER))
        return self.add("open_water_swimming", days_ago, minutes, minutes * 60 * speed, fit, **more)

    def setting(self, **values):
        self.preferences.save_settings({k.replace("max_hr_", "max_hr."): v for k, v in values.items()})

    def race(self, aid, effort="race", metres=None, seconds=None):
        self.preferences.save_note(aid, {"effort": effort, "official_distance_m": metres, "official_seconds": seconds})


def lengths(n, seconds=30, strokes=20, stroke=fw.FREESTYLE):
    return [(seconds, strokes, stroke)] * n


def new_runner(p: Person):
    """Three short walk-runs, no heart rate, and no settings."""
    for ago in (9, 5, 2):
        p.run(ago, 0.9, pace=lambda t: 420 if t // 60 % 2 else 720, hr=None, cadence=70)      # about 1.2 km


def amateur_runner(p: Person):
    """Four runs a week for five months, one treadmill, and a marked 5K."""
    p.setting(max_hr_running=188)
    for week in range(20):
        for day, km in ((0, 5), (2, 6), (5, 10 + week / 4)):
            p.run(week * 7 + day + 1, km, 350 + week, every=10)
        p.add("treadmill_running", week * 7 + 4, 30, 5000, fw.fit(
            *fw.records(361, every=5, heart_rate=140, speed=2.8, cadence=83), fw.session(fw.RUNNING, fw.TREADMILL)), avg_hr=140)
    p.race(p.run(10, 5.02, 298, 172, at="18:00:00"), metres=5000, seconds=1500)


def pro_runner(p: Person):
    """Twelve sessions a week, two on most days, very fast, with a low resting and high maximum heart rate."""
    p.setting(max_hr_general=203)
    for day in range(1, 57):
        p.run(day, 18 if day % 7 else 32, 235, 148, every=15)
        if day % 7 < 5:
            p.run(day, 8, 270, 130, every=15, at="17:00:00")
    p.race(p.run(20, 10, 172, 186, every=2, at="12:00:00"), metres=10_000, seconds=1695)
    p.run(12, 0.45, 140, 188, every=1, at="12:00:00")          # fast 400 and 800 m efforts, for critical speed
    p.run(12, 0.9, 155, 192, every=1, at="12:30:00")


def ultra_runner(p: Person):
    """A 14-hour race recorded with only an average heart rate."""
    p.setting(max_hr_general=180)
    p.add("ultra_run", 5, 14 * 60, 100_000, avg_hr=132)
    for ago in (20, 30, 40):
        p.run(ago, 20, 400, 135, every=20)


def new_cyclist(p: Person):
    """No power meter and no heart rate."""
    for ago in (3, 8):
        p.ride(ago, 40, hr=None, speed=5.5)


def pro_cyclist(p: Person):
    """Two power meters, indoors and out, coasting, and a 20-minute test."""
    p.setting(max_hr_cycling=192)
    for d in range(4):
        day = (p.today - timedelta(days=d * 9)).isoformat()
        pull.store(p.conn, "weight", f"{day}..{day}", {"dailyWeightSummaries": [     # exactly as Garmin sends it
            {"summaryDate": day, "latestWeight": {"calendarDate": day, "weight": 68.0}}]})
    for ago in range(2, 60, 4):
        p.ride(ago, 70, lambda i: 0 if i % 10 == 0 else 280 + i % 60, 148)
    for ago in (3, 11, 19):
        p.ride(ago, 45, 260, 140, "virtual_ride", indoor=True, meter=8)
    p.race(p.ride(25, 45, lambda i: 400 if 600 <= i < 1800 else 180, 165), "test")


def adaptive_athletes(p: Person):
    """An e-bike rider, a handcyclist and a wheelchair user."""
    for ago in (2, 9, 16):
        p.ride(ago, 40, 300, 110, "e_bike_fitness", speed=9)
        p.ride(ago + 1, 40, 90, 135, "hand_cycling", meter=9, speed=5)
        p.add("wheelchair_push_run", ago + 2, 30, 4000, avg_hr=140)
    p.setting(max_hr_general=185)


def new_swimmer(p: Person):
    """A 25-yard pool, with rests, drills and no 400."""
    for ago in (3, 10, 17):
        p.swim(ago, [*lengths(2, 42, 28), (45,), *lengths(2, 45, 30), (60,), (70, 0, fw.DRILL), (30,), *lengths(8, 44, 29)], 25, True)


def competitive_swimmer(p: Person):
    """Two pool sizes and two strokes, with marked all-out 200, 400 and 800 m swims."""
    p.setting(max_hr_swimming=178, max_hr_general=192)
    for ago in range(2, 50, 3):
        p.swim(ago, [*lengths(16, 19, 14), (20,), *lengths(8, 22, 15, fw.BACKSTROKE)], 25)
    for ago in (4, 14):
        p.swim(ago, lengths(16, 41, 34), 50, at="18:00:00")
    for ago, n, seconds in ((21, 8, 16), (23, 16, 17), (27, 32, 17.5)):
        p.race(p.swim(ago, lengths(n, seconds, 13), 25, at="12:00:00"), "all_out")


def open_water_swimmer(p: Person):
    for ago in (4, 12, 20):
        p.open_water(ago, 35)


def triathlete(p: Person):
    """All three sports, its own maximum heart rate for each, and a multisport race saved with its parts."""
    p.setting(max_hr_running=190, max_hr_cycling=184, max_hr_swimming=172)
    for week in range(8):
        p.run(week * 7 + 2, 8, 320, 150, every=10)
        p.ride(week * 7 + 3, 60, 190, 140)
        p.swim(week * 7 + 4, [*lengths(16, 28, 19), (30,), *lengths(8, 28, 19)])
    parent = p.add("multi_sport", 1, 130, 25_750, at="08:00:00", avg_hr=150)
    p.add("open_water_swimming", 1, 15, 750, at="08:00:00", avg_hr=145)
    p.add("swimToBikeTransition_v2", 1, 3, 200, at="08:15:00")
    p.add("cycling", 1, 70, 20_000, at="08:18:00", avg_hr=150)
    p.add("running", 1, 41, 5000, at="09:29:00", avg_hr=160)
    return parent


def coming_back(p: Person):
    """Regular running, 90 days off, and two runs since."""
    p.setting(max_hr_general=185)
    for week in range(10):
        p.run(100 + week * 7, 8, 340, 150, every=10)
    for ago in (6, 2):
        p.run(ago, 3, 400, 155)


def older_athlete(p: Person):
    """A measured maximum of 150, far from what an age formula might say."""
    p.setting(max_hr_general=150)
    for ago in range(1, 40, 3):
        p.run(ago, 4, 450, 118)


def no_devices(p: Person):
    """Workouts typed in by hand, years ago, with only a time."""
    for i in range(3):
        p.add("running", 900 + i, 30)
        p.add("strength_training", 950 + i, 45)


def nothing_yet(p: Person):
    """Synced, but no workouts at all."""


PEOPLE = {f.__name__: f for f in (new_runner, amateur_runner, pro_runner, ultra_runner, new_cyclist, pro_cyclist, adaptive_athletes,
                                  new_swimmer, competitive_swimmer, open_water_swimmer, triathlete, coming_back, older_athlete,
                                  no_devices, nothing_yet)}


def build(name: str, folder: Path, today: date = TODAY) -> Path:
    p = Person(folder, today)
    PEOPLE[name](p)
    pull.upsert_metric(p.conn, "steps", today.isoformat(), "totalSteps", 1000, None, datetime.now().isoformat())
    pull.upsert_raw(p.conn, "steps", today.isoformat(), {"made": "up"}, datetime.now().isoformat())
    p.conn.commit()
    p.conn.close()
    return Path(folder) / "garmin.db"


if __name__ == "__main__":
    print(json.dumps({name: f.__doc__ for name, f in PEOPLE.items()}, indent=1))
