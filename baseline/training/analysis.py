"""What a workout's sensors recorded, with or without GPS: heart rate, power,
pool lengths, and a compact timeline that running metrics are worked out from.

routes.py draws maps and needs GPS. This doesn't, so pool swims, indoor rides
and treadmill runs keep everything else. It never invents positions.

Rules used throughout:
  * a missing reading is missing, never zero; but 0 W is real (coasting);
  * time while the watch was paused doesn't count;
  * limits marked "our choice" aren't from a study.
"""

from __future__ import annotations

import bisect
import json
import sqlite3
import statistics
from collections import defaultdict
from datetime import datetime, timezone

from baseline.training import routes

CALC_VERSION = 1            # raise this when a calculation below changes, so old workouts can be redone

GRID_S = 15                 # seconds in each step of the timeline
MAX_GAP_S = 30              # a longer gap between readings is missing time (the same as routes.py)
POWER_HOLD_S = 10           # our choice: how long one power reading can stand for (some watches save every few seconds)
DENSE_S = 2                 # our choice: efforts under a minute need a reading at least this often
WEIGHTED_MIN_S = 600        # weighted power isn't meant for shorter efforts

# Best average power over these times, in seconds. 2, 5 and 12 minutes are for critical power.
POWER_BESTS = (5, 60, 120, 300, 720, 1200, 3600)

# Continuous swims, in the pool's own units.
SWIM_BESTS = (50, 100, 200, 400, 800, 1500)
YARD = 0.9144

# Fastest hill-adjusted efforts, for critical speed, in metres.
HILL_EFFORTS = (400, 800, 5000)

SCHEMA = """
CREATE TABLE IF NOT EXISTS activity_analysis (
    activity_id INTEGER PRIMARY KEY, calc_version INTEGER, source TEXT, file TEXT,
    info TEXT, hr_hist TEXT, power TEXT, swim TEXT, grid TEXT,
    fetched_at TEXT, observed_at TEXT);
"""


# --------------------------------------------------------------------- time

def timer_times(points: list[dict], pauses: list | None = None) -> list[float]:
    """Each point's time on the workout's own clock, which stops while paused."""
    out, total = [], 0.0
    for i, p in enumerate(points):
        if i:
            a, b = points[i - 1]["t"], p["t"]
            total += max(0.0, b - a - routes.paused_between(a, b, pauses))
        out.append(total)
    return out


def hr_histogram(points: list[dict], clock: list[float]) -> dict[str, float]:
    """Seconds at each heart rate."""
    out: dict[str, float] = {}
    for i in range(1, len(points)):
        dt, hr = clock[i] - clock[i - 1], points[i].get("hr")
        if hr and 0 < dt <= MAX_GAP_S:
            key = str(int(round(hr)))
            out[key] = out.get(key, 0.0) + dt
    return {k: round(v, 1) for k, v in out.items()}


def timeline(points: list[dict], clock: list[float]) -> dict | None:
    """Averages for every GRID_S seconds of recorded time, kept small enough to
    store: heart rate, speed, hill-adjusted speed, cadence and power.

    Speed uses the watch's own distance when there is one, otherwise GPS.
    Hill-adjusted speed needs both GPS and altitude."""
    if len(points) < 2:
        return None
    gps = all(p.get("lat") is not None and p.get("lon") is not None for p in points)
    track, hills = routes.hill_adjusted(points) if gps else (None, None)
    level = not gps or any(p.get("ele") is None for p in points)
    device = [p.get("dist") for p in points]
    steps: list[dict] = []
    for i in range(1, len(points)):
        dt = clock[i] - clock[i - 1]
        if not 0 < dt <= MAX_GAP_S:
            continue
        # The middle of the interval decides which step it belongs to.
        n = int((clock[i] + clock[i - 1]) / 2 // GRID_S)
        while len(steps) <= n:
            steps.append({"s": 0.0, "m": 0.0, "ms": 0.0, "h": 0.0, "hs": 0.0})
        step, p = steps[n], points[i]
        step["s"] += dt
        metres = None
        if device[i] is not None and device[i - 1] is not None:
            metres = device[i] - device[i - 1]
        elif track:
            metres = track[i] - track[i - 1]
        elif p.get("speed") is not None:
            metres = p["speed"] * dt
        if metres is not None and metres >= 0:
            step["m"] += metres
            step["ms"] += dt
            if not level and track and track[i] > track[i - 1]:
                step["h"] += metres * (hills[i] - hills[i - 1]) / (track[i] - track[i - 1])
                step["hs"] += dt
            elif not level:
                step["hs"] += dt                 # standing still
        for key in ("hr", "cadence", "power"):
            v = p.get(key)
            if v is not None and (v or key == "power"):
                total, secs = step.get(key, (0.0, 0.0))
                step[key] = (total + v * dt, secs + dt)
    if not steps:
        return None

    def mean(step, key):
        total, secs = step.get(key, (0.0, 0.0))
        return round(total / secs, 1) if secs >= step["s"] / 2 > 0 else None

    out = {"step": GRID_S, "secs": [round(s["s"], 1) for s in steps],
           "speed": [round(s["m"] / s["ms"], 3) if s["ms"] >= s["s"] / 2 > 0 else None for s in steps],
           "gap": [round(s["h"] / s["hs"], 3) if s["hs"] >= s["s"] / 2 > 0 else None for s in steps],
           **{key: [mean(s, key) for s in steps] for key in ("hr", "cadence", "power")}}
    return {k: v for k, v in out.items() if k in ("step", "secs") or any(x is not None for x in v)}


def hill_adjusted_efforts(points: list[dict]) -> dict[str, float]:
    """The fastest time over each distance in HILL_EFFORTS, with the distance
    adjusted for hills. By the clock, so stops count. Needs GPS and altitude at
    every point."""
    if len(points) < 2 or any(p.get("lat") is None or p.get("lon") is None or p.get("ele") is None for p in points):
        return {}
    _, hills = routes.hill_adjusted(points)
    times = [p["t"] for p in points]
    return {str(m): found[0]["seconds"] for m in HILL_EFFORTS if (found := routes.best_efforts(hills, times, [(str(m), m)]))}


# -------------------------------------------------------------------- power

def power_seconds(points: list[dict], clock: list[float]) -> list[list[float]]:
    """Power for each second, in unbroken stretches. A reading stands until the
    next one, for POWER_HOLD_S at most. Pauses and longer gaps end a stretch."""
    have = [(clock[i], p["t"], float(p["power"])) for i, p in enumerate(points) if p.get("power") is not None]
    out: list[list[float]] = []
    run: list[float] = []
    for k, (at, real, watts) in enumerate(have):
        if k + 1 == len(have):
            run.append(watts)
            break
        nxt, nxt_real, _ = have[k + 1]
        seconds = int(nxt) - int(at)
        paused = (nxt_real - real) - (nxt - at) > 1
        if nxt - at > POWER_HOLD_S or paused:
            run.append(watts)
            out.append(run)
            run = []
        else:
            run += [watts] * seconds
    if run:
        out.append(run)
    return out


def best_average(stretches: list[list[float]], seconds: int) -> float | None:
    """The highest average over exactly this long, inside one stretch."""
    best = None
    for run in stretches:
        if len(run) < seconds:
            continue
        total = sum(run[:seconds])
        top = total
        for i in range(seconds, len(run)):
            total += run[i] - run[i - seconds]
            top = max(top, total)
        best = top / seconds if best is None else max(best, top / seconds)
    return round(best, 1) if best is not None else None


def weighted_power(stretches: list[list[float]]) -> float | None:
    """A 30-second average, to the 4th power, averaged, then the 4th root. It
    reflects hard surges better than a plain average."""
    if sum(map(len, stretches)) < WEIGHTED_MIN_S:
        return None
    total, n = 0.0, 0
    for run in stretches:
        if len(run) < 30:
            continue
        window = sum(run[:30])
        total += (window / 30) ** 4
        n += 1
        for i in range(30, len(run)):
            window += run[i] - run[i - 30]
            total += (max(0.0, window) / 30) ** 4
            n += 1
    return round((total / n) ** 0.25, 1) if n else None


def power_summary(points: list[dict], clock: list[float], meter: str | None = None) -> dict | None:
    stretches = power_seconds(points, clock)
    every = [w for run in stretches for w in run]
    if len(every) < 10 or not any(every):
        return None
    times = [clock[i] for i, p in enumerate(points) if p.get("power") is not None]
    dense = statistics.median([b - a for a, b in zip(times, times[1:])] or [99]) <= DENSE_S
    best = {str(s): b for s in POWER_BESTS if (dense or s >= 60) and (b := best_average(stretches, s)) is not None}
    return {"avg": round(sum(every) / len(every), 1), "max": round(max(every)), "weighted": weighted_power(stretches),
            "seconds": len(every), "best": best, "meter": meter}


# --------------------------------------------------------------------- swim

def pool_of(session: dict) -> dict | None:
    """The pool: its length in its own units, and which group it belongs to.
    Turns change how fast a swim is, so pools are never mixed."""
    metres = session.get("pool_length")
    if not metres:
        return None
    unit = "yd" if str(session.get("pool_length_unit")) in ("statute", "1") else "m"
    length = round(metres / YARD if unit == "yd" else metres, 2)
    for n in (25, 50):
        if abs(length - n) < 0.1:
            length = n
    label = f"{length:g} {unit}"
    return {"length": length, "unit": unit, "metres": metres, "group": label if label in ("25 yd", "25 m", "50 m") else f"other ({label})"}


def swim_summary(lengths: list[dict], session: dict) -> dict | None:
    """A pool swim from its lengths. Rests aren't swimming time. Drills count
    towards distance, but not towards best swims or technique."""
    pool = pool_of(session)
    active = [x for x in lengths if x.get("active") and x.get("seconds")]
    if not pool or not active:
        return None
    strokes: dict[str, dict] = {}
    for x in active:
        if x.get("stroke") in ("drill", None) or not x.get("strokes"):
            continue
        s = strokes.setdefault(x["stroke"], {"lengths": 0, "seconds": 0.0, "strokes": 0})
        s["lengths"] += 1
        s["seconds"] += x["seconds"]
        s["strokes"] += x["strokes"]
    for s in strokes.values():
        s["rate"] = round(s["strokes"] / s["seconds"] * 60, 1)
        s["per_stroke"] = round(s["lengths"] * pool["length"] / s["strokes"], 2)
        s["swolf"] = round((s["seconds"] + s["strokes"]) / s["lengths"], 1)
        s["seconds"] = round(s["seconds"], 1)
    swum = sum(x["seconds"] for x in active)
    return {"pool": pool, "lengths": len(active), "distance": round(len(active) * pool["length"], 1),
            "swim_s": round(swum, 1), "pace_100": round(swum / (len(active) * pool["length"]) * 100, 1),
            "rest_s": round(sum(x["seconds"] or 0 for x in lengths if not x.get("active")), 1),
            "strokes": strokes, "best": best_swims(lengths, pool["length"]), "whole": best_swims(lengths, pool["length"], whole=True)}


REST_GAP_S = 3              # our choice: more than this between two lengths is a rest


def continuous(lengths: list[dict]) -> list[list[dict]]:
    """Lengths swum one after another, without a rest or a drill."""
    runs: list[list[dict]] = [[]]
    for x in lengths:
        good = x.get("active") and x.get("seconds") and x.get("stroke") != "drill"
        prev = runs[-1][-1] if runs[-1] else None
        rested = bool(prev and x.get("start") is not None and prev.get("start") is not None
                      and x["start"] - (prev["start"] + prev["seconds"]) > REST_GAP_S)
        if (not good or rested) and runs[-1]:
            runs.append([])
        if good:
            runs[-1].append(x)
    return [run for run in runs if run]


def best_swims(lengths: list[dict], pool_length: float, whole: bool = False) -> dict[str, dict[str, float]]:
    """{stroke: {distance: seconds}}, for swims without a rest. A swim that
    changes stroke, or has a length the watch couldn't name, is "mixed".

    With `whole`, only swims of exactly that distance count. The first 200 m of
    an all-out 800 m isn't an all-out 200 m."""
    runs = continuous(lengths)
    out: dict[str, dict[str, float]] = {}
    for distance in SWIM_BESTS:
        n = round(distance / pool_length)
        if not n or abs(n * pool_length - distance) > distance * 0.005:
            continue                                  # this pool can't measure it
        for run in runs:
            if whole and len(run) != n:
                continue
            for i in range(len(run) - n + 1):
                part = run[i:i + n]
                kinds = {x.get("stroke") for x in part}
                stroke = kinds.pop() if len(kinds) == 1 else "mixed"
                stroke = stroke if stroke and stroke != "im" else "mixed"
                seconds = round(sum(x["seconds"] for x in part), 1)
                mine = out.setdefault(stroke, {})
                if seconds < mine.get(str(distance), float("inf")):
                    mine[str(distance)] = seconds
    return out


# ---------------------------------------------------------- zone samples

ZONE_SENSORS = {
    "hr": "avg_hr", "cadence": "avg_cadence", "power": "avg_power_w",
    "stride": "avg_stride_m", "gct": "avg_ground_contact_ms", "vosc": "avg_vertical_oscillation_cm",
}


def zone_sample_metrics(intervals, floors: list[int], ceiling: int | None = None) -> dict:
    """Sum or time-weight only the sensor readings paired with a heart-rate interval."""
    buckets = defaultdict(lambda: {"sample_s": 0.0, "sums": defaultdict(float), "times": defaultdict(float), "max_hr": 0})
    for seconds, metres, rise, sensors in intervals:
        hr = sensors.get("hr")
        if not hr or seconds <= 0:
            continue
        zone = 6 if ceiling is not None and hr > ceiling else bisect.bisect_right(floors, hr)
        bucket = buckets[zone]
        bucket["sample_s"] += seconds
        bucket["max_hr"] = max(bucket["max_hr"], hr)
        sums, times = bucket["sums"], bucket["times"]
        if metres is not None and metres >= 0:
            sums["distance_m"] += metres
            sums["distance_heartbeats"] += hr * seconds / 60
            times["distance_m"] += seconds
        if rise is not None:
            sums["gain_m"] += max(0, rise)
            sums["loss_m"] += max(0, -rise)
        for key, field in ZONE_SENSORS.items():
            value = sensors.get(key)
            if value is not None and (value > 0 or (key == "power" and value == 0)):
                sums[field] += value * seconds
                times[field] += seconds
                if key == "power":
                    sums["power_hr"] += hr * seconds
    out = {}
    total_distance = sum(b["sums"].get("distance_m", 0) for b in buckets.values())
    for zone, bucket in buckets.items():
        sums, times = bucket["sums"], bucket["times"]
        result = {"sample_s": round(bucket["sample_s"], 1), "max_hr": bucket["max_hr"]}
        result.update({field: round(sums[field] / times[field], 1) for field in ZONE_SENSORS.values() if times[field]})
        if times["distance_m"]:
            result.update(distance_m=round(sums["distance_m"], 1), distance_sample_s=round(times["distance_m"], 1),
                          speed_mps=round(sums["distance_m"] / times["distance_m"], 3))
            if total_distance > 0:
                result["distance_share_pct"] = round(100 * sums["distance_m"] / total_distance, 1)
            if sums["distance_m"] > 0:
                result["pace_s_per_km"] = round(1000 * times["distance_m"] / sums["distance_m"], 1)
                result["metres_per_beat"] = round(sums["distance_m"] / sums["distance_heartbeats"], 3)
        if "gain_m" in sums:
            result.update(gain_m=round(sums["gain_m"], 1), loss_m=round(sums["loss_m"], 1))
        if times["avg_power_w"]:
            result["work_kj"] = round(sums["avg_power_w"] / 1000, 1)
            result["watts_per_bpm"] = round(sums["avg_power_w"] / sums["power_hr"], 3)
        out[str(zone)] = result
    return out


def watch_zone_metrics(points: list[dict], clock: list[float], high: list[int]) -> dict:
    """Pair original FIT samples with the watch's saved boundaries. Skip gaps and pauses."""
    elevations = routes._smooth([p.get("ele") for p in points], 7)

    def intervals():
        for i, (a, b) in enumerate(zip(points, points[1:]), 1):
            seconds = clock[i] - clock[i - 1]
            if not 0 < seconds <= MAX_GAP_S or abs(seconds - (b["t"] - a["t"])) > 0.001:
                continue
            if a.get("dist") is not None and b.get("dist") is not None:
                metres = b["dist"] - a["dist"]
            elif all(p.get("lat") is not None and p.get("lon") is not None for p in (a, b)):
                metres = routes._haversine((a["lat"], a["lon"]), (b["lat"], b["lon"]))
            else:
                metres = b["speed"] * seconds if b.get("speed") is not None else None
            e0, e1 = elevations[i - 1], elevations[i]
            rise = e1 - e0 if e0 is not None and e1 is not None else None
            yield seconds, metres, rise, b

    return zone_sample_metrics(intervals(), high[:-1], high[-1])


def grid_zone_metrics(grid: dict | None, floors: list[int]) -> dict:
    """Estimate from 15-second averages when the original recording isn't used."""
    if not grid or not grid.get("hr"):
        return {}
    keys = [k for k in ZONE_SENSORS if k in grid]
    speed = grid.get("speed")
    result = zone_sample_metrics(((seconds, speed[i] * seconds if speed and speed[i] is not None else None,
                                   None, {key: grid[key][i] for key in keys})
                                  for i, seconds in enumerate(grid["secs"])), floors)
    for metrics in result.values():
        metrics.pop("max_hr", None)     # a 15-second mean cannot recover the peak
        metrics.pop("work_kj", None)    # the mean may stand for only part of the window
    return result


# ------------------------------------------------------------ one workout

def analyse(points: list[dict], *, pauses: list | None = None, lengths: list | None = None,
            session: dict | None = None, meter: str | None = None, sports: int = 1) -> dict | None:
    """Everything that can be worked out from one recording, or None if there's
    nothing. A file holding several sports isn't split up, so it's left alone."""
    if sports > 1:
        return None
    session = session or {}
    pts = sorted((p for p in points if p.get("t") is not None), key=lambda p: p["t"])
    clock = timer_times(pts, pauses)
    swim = swim_summary(lengths or [], session)
    hist = hr_histogram(pts, clock)
    power = power_summary(pts, clock, meter)
    grid = timeline(pts, clock)
    watch = session.get("watch_hr_zones")
    if watch:
        watch = {**watch, "samples": watch_zone_metrics(pts, clock, watch["high"])}
    if not (hist or power or swim or watch or (grid and len(grid) > 2)):
        return None
    elapsed = pts[-1]["t"] - pts[0]["t"] if pts else None
    return {"info": {"timer_s": round(clock[-1], 1) if clock else None, "elapsed_s": round(elapsed, 1) if elapsed is not None else None,
                     "points": len(pts), "sub_sport": session.get("sub_sport"),
                     "gps": bool(pts) and all(p.get("lat") is not None for p in pts),
                     "hill_efforts": hill_adjusted_efforts(pts), "watch_hr_zones": watch},
            "hr_hist": hist, "power": power, "swim": swim, "grid": grid}


PARTS = ("info", "hr_hist", "power", "swim", "grid")


def store(conn: sqlite3.Connection, activity_id: int, source: str, file: str | None, result: dict | None,
          observed_at: str | None = None) -> bool:
    """Save a workout's results, unless newer ones are stored. An empty result
    is remembered too, so it isn't fetched again and again, but it never
    replaces real results."""
    conn.executescript(SCHEMA)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    values = [json.dumps(result[k], separators=(",", ":")) if result and result.get(k) else None for k in PARTS]
    row = (activity_id, CALC_VERSION, source, file, *values, now, observed_at or now)
    sql = (f"INSERT INTO activity_analysis (activity_id, calc_version, source, file, {', '.join(PARTS)}, fetched_at, observed_at)"
           f" VALUES ({', '.join('?' * len(row))}) ON CONFLICT(activity_id) DO UPDATE SET ")
    if result:
        cols = ("calc_version", "source", "file", *PARTS, "fetched_at", "observed_at")
        sql += (", ".join(f"{c} = excluded.{c}" for c in cols)
                + " WHERE activity_analysis.observed_at IS NULL OR excluded.observed_at >= activity_analysis.observed_at")
    else:
        sql += "calc_version = excluded.calc_version"
    return conn.execute(sql, row).rowcount > 0


def load(conn: sqlite3.Connection, activity_id: int) -> dict | None:
    """One workout's results, or None if there aren't any."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='activity_analysis'").fetchone():
        return None
    row = conn.execute(f"SELECT calc_version, source, {', '.join(PARTS)} FROM activity_analysis"
                       " WHERE activity_id = ? AND info IS NOT NULL", (activity_id,)).fetchone()
    return {"calc_version": row[0], "source": row[1],
            **{k: json.loads(v) if v else None for k, v in zip(PARTS, row[2:])}} if row else None
