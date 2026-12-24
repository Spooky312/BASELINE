"""GPS route processing shared by the Apple GPX importer and the Garmin puller.

Both sources are reduced to the same list of track points and then through one
function, so a run looks and measures the same whichever device recorded it.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import sqlite3
from datetime import datetime, timezone
from xml.etree import ElementTree as ET

ROUTES_SCHEMA = """
CREATE TABLE IF NOT EXISTS routes (
    activity_id  INTEGER PRIMARY KEY,
    source       TEXT,
    file         TEXT,
    n_points     INTEGER,
    distance_m   REAL,
    elapsed_s    REAL,
    moving_s     REAL,
    gain_m       REAL,
    loss_m       REAL,
    has_hr       INTEGER,
    bounds       TEXT,
    thumb        TEXT,
    track        TEXT,
    series       TEXT,
    splits       TEXT,
    efforts      TEXT,
    hr_hist      TEXT,
    gap_pace     REAL,
    sensors      TEXT,
    fetched_at   TEXT,
    observed_at  TEXT
);
"""

MAX_TRACK_POINTS = 1800      # enough for street-level zoom, small enough to ship
THUMB_POINTS = 90            # list-card sketches
SERIES_POINTS = 240          # pace / elevation / HR charts
MOVING_SPEED = 0.5           # m/s; slower than this counts as stopped

# Per-point sensor streams beyond GPS and heart rate, when the watch records them.
SENSORS = {
    "cadence": ("Cadence", "spm"),
    "power": ("Power", "W"),
    "stride": ("Stride length", "m"),
    "gct": ("Ground contact time", "ms"),
    "vosc": ("Vertical oscillation", "cm"),
}

# Benchmark distances for best efforts, in metres (Strava tracks the same set).
EFFORTS = [("400m", 400), ("1/2 mile", 804.67), ("1K", 1000), ("1 mile", 1609.34),
           ("2 mile", 3218.69), ("5K", 5000), ("10K", 10000), ("15K", 15000),
           ("10 mile", 16093.4), ("20K", 20000), ("Half marathon", 21097.5),
           ("30K", 30000), ("Marathon", 42195), ("50K", 50000)]


def best_efforts(dist: list[float], t: list[float], distances: list | None = None) -> list[dict]:
    """Fastest elapsed time over each benchmark distance inside one track.

    Like a race clock, elapsed time is used: a stop in the middle counts.
    Two pointers walk the track once per distance; the finish moment is
    interpolated between GPS points so short efforts aren't rounded up.
    """
    out = []
    n = len(dist)
    for name, metres in distances or EFFORTS:
        if dist[-1] < metres:
            break
        best = None
        j = 0
        for i in range(n):
            target = dist[i] + metres
            if target > dist[-1]:
                break
            while j < n - 1 and dist[j] < target:
                j += 1
            span = dist[j] - dist[j - 1] if j else 0
            f = (target - dist[j - 1]) / span if span else 1.0
            finish = t[j - 1] + f * (t[j] - t[j - 1]) if j else t[j]
            secs = finish - t[i]
            if secs > 0 and (best is None or secs < best[0]):
                best = (secs, dist[i])
        if best:
            out.append({"name": name, "metres": metres, "seconds": round(best[0], 1),
                        "start_m": round(best[1], 1), "end_m": round(best[1] + metres, 1)})
    return out


def grade_cost(grade: float) -> float:
    """Energy cost of running on a slope relative to flat ground.

    Minetti et al. (2002), J Appl Physiol 93:1039 — cost in J/kg/m as a
    polynomial in gradient, divided by the flat-ground cost of 3.6. The grade
    is clamped to ±45 %, the range the study measured.
    """
    g = max(-0.45, min(0.45, grade))
    c = 155.4 * g**5 - 30.4 * g**4 - 43.3 * g**3 + 46.3 * g**2 + 19.5 * g + 3.6
    return max(c, 1.0) / 3.6
ELEVATION_HYSTERESIS = 2.0   # metres; ignore GPS altitude jitter below this


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _haversine(a, b) -> float:
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * 6371008.8 * math.asin(min(1.0, math.sqrt(h)))


def _epoch(text: str | None) -> float | None:
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.strip().replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


# ----------------------------------------------------------------- parsers

def parse_gpx(data: bytes) -> list[dict]:
    """Track points from a GPX file (Apple Health exports GPX 1.1)."""
    points = []
    for _, el in ET.iterparse(io.BytesIO(data), events=("end",)):
        if el.tag.rsplit("}", 1)[-1] != "trkpt":
            continue
        try:
            p = {"lat": float(el.get("lat")), "lon": float(el.get("lon")),
                 "ele": None, "t": None, "speed": None, "hr": None}
        except (TypeError, ValueError):
            el.clear()
            continue
        for child in el.iter():
            name = child.tag.rsplit("}", 1)[-1]
            text = (child.text or "").strip()
            if not text:
                continue
            try:
                if name == "ele":
                    p["ele"] = float(text)
                elif name == "time":
                    p["t"] = _epoch(text)
                elif name == "speed":
                    p["speed"] = float(text)
                elif name in ("hr", "heartrate"):
                    p["hr"] = float(text)
                elif name in ("cad", "cadence", "RunCadence"):
                    p["cadence"] = float(text)
                elif name in ("power", "Watts", "PowerInWatts"):
                    p["power"] = float(text)
            except ValueError:
                pass
        points.append(p)
        el.clear()
    return points


def read_tcx(data: bytes) -> tuple[list[dict], int]:
    """(track points, how many activities) from a Garmin TCX file."""
    points: list[dict] = []
    sport, activities = "", 0
    for event, el in ET.iterparse(io.BytesIO(data.strip()), events=("start", "end")):
        tag = el.tag.rsplit("}", 1)[-1]
        if event == "start":
            if tag == "Activity":
                sport, activities = (el.get("Sport") or "").lower(), activities + 1
            continue
        if tag != "Trackpoint":
            continue
        p: dict = {"lat": None, "lon": None, "ele": None, "t": None, "speed": None, "hr": None}
        for child in el.iter():
            name, text = child.tag.rsplit("}", 1)[-1], (child.text or "").strip()
            if not text:
                continue
            try:
                if name == "Time":
                    p["t"] = _epoch(text)
                elif name in ("Cadence", "RunCadence"):
                    # Like FIT, running cadence counts one foot, so it's doubled to steps.
                    p["cadence"] = float(text) * (2 if name == "RunCadence" or sport == "running" else 1)
                elif name in TCX_FIELDS:
                    p[TCX_FIELDS[name]] = float(text)
            except ValueError:
                pass
        points.append(p)
        el.clear()
    return points, activities


TCX_FIELDS = {"LatitudeDegrees": "lat", "LongitudeDegrees": "lon", "AltitudeMeters": "ele", "DistanceMeters": "dist",
              "Value": "hr", "Speed": "speed", "Watts": "power"}


def read_fit(data: bytes) -> dict:
    """Everything the app uses from a Garmin FIT file: track points, pool
    lengths, pauses, the session, and which power meter was used."""
    import fitdecode  # imported lazily so GPX-only use needs no extra package

    semicircle = 180.0 / 2 ** 31
    points, lengths, pauses, session, watch_zones = [], [], [], {}, []
    sport, sessions, meter, stopped = None, 0, None, None
    with fitdecode.FitReader(io.BytesIO(data)) as fit:
        for frame in fit:
            if not isinstance(frame, fitdecode.FitDataMessage):
                continue

            def get(*names):
                for n in names:
                    if frame.has_field(n):
                        v = frame.get_value(n)
                        if v is not None:
                            return v
                return None

            def when(name):
                v = get(name)
                return v.timestamp() if hasattr(v, "timestamp") else None

            if frame.name in ("sport", "session") and sport is None:
                sport = str(get("sport") or "").lower() or None
            if frame.name == "session":
                sessions += 1
                if sessions == 1:
                    session = {k: get(k) for k in ("sport", "sub_sport", "pool_length", "pool_length_unit")}
            elif frame.name == "time_in_zone" and get("reference_mesg") == "session":
                high, seconds = get("hr_zone_high_boundary"), get("time_in_hr_zone")
                # Garmin gives six boundaries and time below zone 1, in zones
                # 1–5, and (when present) above its highest boundary.
                if (isinstance(high, tuple) and len(high) == 6
                        and all(type(v) is int and v > 0 for v in high)
                        and all(a < b for a, b in zip(high, high[1:]))
                        and isinstance(seconds, tuple) and len(seconds) in (6, 7)
                        and all(isinstance(v, (int, float)) and math.isfinite(v) and v >= 0 for v in seconds)
                        and sum(seconds) > 0):
                    watch_zones.append({"high": list(high), "seconds": list(seconds), "method": get("hr_calc_type")})
            elif frame.name == "event" and str(get("event")) == "timer":
                kind, at = str(get("event_type")), when("timestamp")
                if kind.startswith("stop") and at is not None and stopped is None:
                    stopped = at
                elif kind == "start" and stopped is not None:
                    if at is not None and at > stopped:
                        pauses.append((stopped, at))
                    stopped = None
            elif frame.name == "device_info":
                kind = str(get("antplus_device_type", "ble_device_type", "local_device_type", "device_type")).lower()
                serial = get("serial_number")
                if "power" in kind and serial:
                    # Only used to tell meters apart, so the serial number itself isn't kept.
                    meter = hashlib.sha256(f"{get('manufacturer')}|{serial}".encode()).hexdigest()[:10]
            elif frame.name == "length":
                kind = str(get("length_type") or "").lower()
                lengths.append({"start": when("start_time"), "seconds": get("total_elapsed_time", "total_timer_time"),
                                "strokes": get("total_strokes"), "active": kind in ("active", "1"),
                                "stroke": str(get("swim_stroke")).lower() if get("swim_stroke") is not None else None})
            if frame.name != "record":
                continue

            lat, lon = get("position_lat"), get("position_long")
            cadence = get("cadence")
            p = {
                "lat": lat * semicircle if lat is not None else None,
                "lon": lon * semicircle if lon is not None else None,
                "ele": get("enhanced_altitude", "altitude"),
                "t": when("timestamp"),
                "speed": get("enhanced_speed", "speed"),
                "hr": get("heart_rate"),
                "cadence": (cadence + (get("fractional_cadence") or 0)) if cadence is not None else None,
                "power": get("power", "Power"),
                "stride": get("step_length") / 1000.0 if get("step_length") is not None else None,
                "gct": get("stance_time"),
                "vosc": get("vertical_oscillation") / 10.0 if get("vertical_oscillation") is not None else None,
            }
            if get("distance") is not None:
                p["dist"] = get("distance")
            points.append(p)
    if sessions == 1 and len(watch_zones) == 1:
        session["watch_hr_zones"] = watch_zones[0]
    # Running cadence in FIT counts one foot (strides per minute); show steps.
    if sport in ("running", "walking", "hiking", "training"):
        for p in points:
            if p.get("cadence") is not None:
                p["cadence"] *= 2
    return {"points": points, "lengths": lengths, "pauses": pauses, "session": session, "sports": max(1, sessions), "meter": meter}


def parse_fit(data: bytes) -> list[dict]:
    """Just the track points from a Garmin FIT activity file."""
    return read_fit(data)["points"]


# ------------------------------------------------------------- processing

def _smooth(values: list[float | None], window: int) -> list[float | None]:
    out, half = [], window // 2
    for i in range(len(values)):
        chunk = [v for v in values[max(0, i - half): i + half + 1] if v is not None]
        out.append(sum(chunk) / len(chunk) if chunk else None)
    return out


def _sample(n: int, limit: int) -> list[int]:
    if n <= limit:
        return list(range(n))
    step = (n - 1) / (limit - 1)
    return sorted({round(i * step) for i in range(limit)})


def paused_between(a: float, b: float, pauses: list | None) -> float:
    """Seconds between two moments when the watch was paused."""
    return sum(max(0.0, min(b, end) - max(a, start)) for start, end in pauses or ())


def hill_adjusted(pts: list[dict]) -> tuple[list[float], list[float]]:
    """Distance so far at each point, and the same distance adjusted for hills:
    each step is weighted by how hard its slope is to run.

    Slopes come from smoothed elevation over about 100 m, so GPS jitter in
    altitude doesn't read as hills."""
    dist = [0.0]
    for a, b in zip(pts, pts[1:]):
        dist.append(dist[-1] + _haversine((a["lat"], a["lon"]), (b["lat"], b["lon"])))
    ele = _smooth([p.get("ele") for p in pts], 7)
    eq = [0.0]
    back = 0
    for i in range(1, len(pts)):
        while back < i and dist[i] - dist[back] > 100:
            back += 1
        lo = max(0, back - 1)
        run = dist[i] - dist[lo]
        grade = ((ele[i] - ele[lo]) / run) if run > 30 and ele[i] is not None and ele[lo] is not None else 0.0
        eq.append(eq[-1] + (dist[i] - dist[i - 1]) * grade_cost(grade))
    return dist, eq


def process_track(raw: list[dict], pauses: list | None = None) -> dict | None:
    """Distance, pace, elevation, splits and map/chart geometry for one track.
    Time while the watch was paused isn't moving time or time in a zone."""
    pts = [p for p in raw if p.get("lat") is not None and p.get("lon") is not None
           and -90 <= p["lat"] <= 90 and -180 <= p["lon"] <= 180]
    if len(pts) < 2:
        return None
    if all(p.get("t") is not None for p in pts):
        pts.sort(key=lambda p: p["t"])

    # cumulative distance and per-point speed
    dist, eq = hill_adjusted(pts)
    speeds = []
    for i, p in enumerate(pts):
        if p.get("speed") is not None and p["speed"] >= 0:
            speeds.append(p["speed"])
        elif i and p.get("t") is not None and pts[i - 1].get("t") is not None:
            dt = p["t"] - pts[i - 1]["t"]
            speeds.append((dist[i] - dist[i - 1]) / dt if dt > 0 else None)
        else:
            speeds.append(None)
    speed_s = _smooth(speeds, 9)

    timed = all(p.get("t") is not None for p in pts)
    elapsed = (pts[-1]["t"] - pts[0]["t"]) if timed else None
    moving = None
    if timed:
        moving = 0.0
        for i in range(1, len(pts)):
            dt = pts[i]["t"] - pts[i - 1]["t"]
            running = dt - paused_between(pts[i - 1]["t"], pts[i]["t"], pauses)
            if 0 < dt < 60 and running > 0 and (speed_s[i] or 0) >= MOVING_SPEED:
                moving += running

    # elevation gain / loss on a smoothed profile, with hysteresis
    ele_s = _smooth([p.get("ele") for p in pts], 7)
    gain = loss = 0.0
    anchor = next((e for e in ele_s if e is not None), None)
    for e in ele_s:
        if e is None or anchor is None:
            continue
        if e - anchor >= ELEVATION_HYSTERESIS:
            gain += e - anchor
            anchor = e
        elif anchor - e >= ELEVATION_HYSTERESIS:
            loss += anchor - e
            anchor = e

    # extra sensor streams, lightly smoothed like speed
    sensor_s = {}
    sensors = {}
    for key, (label, unit) in SENSORS.items():
        # 0 W is real (coasting). For the others, 0 means nothing was measured:
        # cadence, for example, is the rate while you're moving.
        raw = [p.get(key) if key == "power" or p.get(key) != 0 else None for p in pts]
        have = [v for v in raw if v is not None]
        if len(have) < 10:
            continue
        sensor_s[key] = _smooth(raw, 5)
        sensors[key] = {"label": label, "unit": unit, "avg": round(sum(have) / len(have), 2),
                        "min": round(min(have), 2), "max": round(max(have), 2),
                        "samples": len(have), "coverage": round(len(have) / len(pts) * 100)}
        if key == "power":
            sensors[key]["zeros"] = True      # worked out since coasting started to count

    efforts, hr_hist, gap_pace = [], {}, None
    if timed:
        ts = [p["t"] for p in pts]
        efforts = best_efforts(dist, ts)
        # seconds spent at each heart rate, for zones worked out at view time
        for i in range(1, len(pts)):
            dt = ts[i] - ts[i - 1] - paused_between(ts[i - 1], ts[i], pauses)
            hr = pts[i].get("hr")
            if hr and 0 < dt <= 30:
                k = str(int(round(hr)))
                hr_hist[k] = hr_hist.get(k, 0) + dt
        hr_hist = {k: round(v, 1) for k, v in hr_hist.items()}
        if eq[-1] > 200 and moving:
            gap_pace = round(moving / (eq[-1] / 1000.0), 1)

    # per-kilometre splits, interpolating the moment each km is crossed
    splits = []
    if timed and dist[-1] >= 200:
        def cross(target):
            for i in range(1, len(dist)):
                if dist[i] >= target:
                    span = dist[i] - dist[i - 1]
                    f = (target - dist[i - 1]) / span if span else 0
                    t = pts[i - 1]["t"] + f * (pts[i]["t"] - pts[i - 1]["t"])
                    e0, e1 = ele_s[i - 1], ele_s[i]
                    e = (e0 + f * (e1 - e0)) if e0 is not None and e1 is not None else None
                    q = eq[i - 1] + f * (eq[i] - eq[i - 1])
                    return t, e, i, q
            return pts[-1]["t"], ele_s[-1], len(pts) - 1, eq[-1]

        prev_t, prev_e, prev_i, prev_q = pts[0]["t"], ele_s[0], 0, 0.0
        km = 1
        while True:
            target = km * 1000.0
            last = target >= dist[-1]
            t, e, i, q = cross(min(target, dist[-1]))
            seg_m = (min(target, dist[-1]) - (km - 1) * 1000.0)
            secs = t - prev_t
            hrs = [p["hr"] for p in pts[prev_i:i + 1] if p.get("hr")]
            if seg_m >= 50:
                splits.append({
                    "km": km, "metres": round(seg_m, 1), "seconds": round(secs, 1),
                    "pace": round(secs / (seg_m / 1000.0), 1) if seg_m else None,
                    "elev": round(e - prev_e, 1) if e is not None and prev_e is not None else None,
                    "hr": round(sum(hrs) / len(hrs)) if hrs else None,
                    "gap": round(secs / ((q - prev_q) / 1000.0), 1) if q - prev_q > 0 else None,
                    "partial": last,
                    **{key: round(sum(v) / len(v), 1) for key in sensor_s
                       for v in [[x for x in (p.get(key) for p in pts[prev_i:i + 1])
                                  if x is not None and (x or key == "power")]] if v},
                })
            if last:
                break
            prev_t, prev_e, prev_i, prev_q = t, e, i, q
            km += 1

    # chart series sampled evenly along the track
    series = []
    for i in _sample(len(pts), SERIES_POINTS):
        sp = speed_s[i]
        series.append({
            "d": round(dist[i] / 1000.0, 3),
            "pace": round(1000.0 / sp, 1) if sp and sp >= MOVING_SPEED else None,
            "ele": round(ele_s[i], 1) if ele_s[i] is not None else None,
            "hr": pts[i].get("hr"),
            "t": round(pts[i]["t"] - pts[0]["t"], 1) if timed else None,
            **{key: (round(sensor_s[key][i], 2) if sensor_s[key][i] is not None else None) for key in sensor_s},
        })

    # map geometry: [lat, lon, speed]; rounding to 6 dp is ~10 cm
    track = [[round(pts[i]["lat"], 6), round(pts[i]["lon"], 6),
              round(speed_s[i], 2) if speed_s[i] is not None else None]
             for i in _sample(len(pts), MAX_TRACK_POINTS)]
    thumb = [[round(pts[i]["lat"], 5), round(pts[i]["lon"], 5)]
             for i in _sample(len(pts), THUMB_POINTS)]
    lats, lons = [p["lat"] for p in pts], [p["lon"] for p in pts]

    return {
        "n_points": len(pts),
        "distance_m": round(dist[-1], 1),
        "elapsed_s": round(elapsed, 1) if elapsed is not None else None,
        "moving_s": round(moving, 1) if moving is not None else None,
        "gain_m": round(gain, 1),
        "loss_m": round(loss, 1),
        "has_hr": int(any(p.get("hr") for p in pts)),
        "bounds": [[min(lats), min(lons)], [max(lats), max(lons)]],
        "thumb": thumb, "track": track, "series": series, "splits": splits,
        "efforts": efforts, "hr_hist": hr_hist, "gap_pace": gap_pace, "sensors": sensors,
    }


def migrate(conn: sqlite3.Connection) -> None:
    """Add route columns introduced after a database was created."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(routes)")}
    for col, decl in (("observed_at", "TEXT"), ("efforts", "TEXT"), ("hr_hist", "TEXT"), ("gap_pace", "REAL"),
                      ("sensors", "TEXT")):
        if col not in have:
            conn.execute(f"ALTER TABLE routes ADD COLUMN {col} {decl}")


def store_route(conn: sqlite3.Connection, activity_id: int, source: str,
                file: str | None, computed: dict | None, observed_at: str | None = None) -> bool:
    """Save a processed route, unless a newer version is already stored.

    A None result is stored as an empty marker so workouts without GPS
    (strength, treadmill) aren't re-fetched every sync. An empty marker never
    replaces a real track, whatever its age.
    """
    conn.executescript(ROUTES_SCHEMA)
    migrate(conn)
    observed_at = observed_at or _now()
    guard = ("WHERE routes.observed_at IS NULL OR excluded.observed_at >= routes.observed_at")
    if computed is None:
        cur = conn.execute(
            "INSERT INTO routes (activity_id, source, file, n_points, fetched_at, observed_at)"
            " VALUES (?,?,?,0,?,?) ON CONFLICT(activity_id) DO NOTHING",
            (activity_id, source, file, _now(), observed_at))
        return cur.rowcount > 0
    c = computed
    cols = ["source", "file", "n_points", "distance_m", "elapsed_s", "moving_s", "gain_m",
            "loss_m", "has_hr", "bounds", "thumb", "track", "series", "splits",
            "efforts", "hr_hist", "gap_pace", "sensors", "fetched_at", "observed_at"]
    vals = [source, file, c["n_points"], c["distance_m"], c["elapsed_s"], c["moving_s"],
            c["gain_m"], c["loss_m"], c["has_hr"], json.dumps(c["bounds"]),
            json.dumps(c["thumb"]), json.dumps(c["track"], separators=(",", ":")),
            json.dumps(c["series"], separators=(",", ":")), json.dumps(c["splits"]),
            json.dumps(c.get("efforts") or []), json.dumps(c.get("hr_hist") or {}, separators=(",", ":")),
            c.get("gap_pace"), json.dumps(c.get("sensors") or {}), _now(), observed_at]
    cur = conn.execute(
        f"INSERT INTO routes (activity_id, {', '.join(cols)}) VALUES ({', '.join('?' * (len(cols) + 1))})"
        f" ON CONFLICT(activity_id) DO UPDATE SET {', '.join(f'{k} = excluded.{k}' for k in cols)} {guard}",
        (activity_id, *vals))
    return cur.rowcount > 0
