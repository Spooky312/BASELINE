"""GPS route processing shared by the Apple GPX importer and the Garmin puller.

Both sources are reduced to the same list of track points and then through one
function, so a run looks and measures the same whichever device recorded it.
"""

from __future__ import annotations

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


def best_efforts(dist: list[float], t: list[float]) -> list[dict]:
    """Fastest elapsed time over each benchmark distance inside one track.

    Like a race clock, elapsed time is used: a stop in the middle counts.
    Two pointers walk the track once per distance; the finish moment is
    interpolated between GPS points so short efforts aren't rounded up.
    """
    out = []
    n = len(dist)
    for name, metres in EFFORTS:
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


def parse_fit(data: bytes) -> list[dict]:
    """Track points from a Garmin FIT activity file."""
    import fitdecode  # imported lazily so GPX-only use needs no extra package

    semicircle = 180.0 / 2 ** 31
    points = []
    sport = None
    with fitdecode.FitReader(io.BytesIO(data)) as fit:
        for frame in fit:
            if not isinstance(frame, fitdecode.FitDataMessage):
                continue
            if frame.name in ("sport", "session") and frame.has_field("sport") and sport is None:
                sport = str(frame.get_value("sport") or "").lower() or None
            if frame.name != "record":
                continue

            def get(*names):
                for n in names:
                    if frame.has_field(n):
                        v = frame.get_value(n)
                        if v is not None:
                            return v
                return None

            lat, lon = get("position_lat"), get("position_long")
            ts = get("timestamp")
            points.append({
                "lat": lat * semicircle if lat is not None else None,
                "lon": lon * semicircle if lon is not None else None,
                "ele": get("enhanced_altitude", "altitude"),
                "t": ts.timestamp() if hasattr(ts, "timestamp") else None,
                "speed": get("enhanced_speed", "speed"),
                "hr": get("heart_rate"),
                "cadence": (get("cadence") + (get("fractional_cadence") or 0)) if get("cadence") is not None else None,
                "power": get("power", "Power"),
                "stride": get("step_length") / 1000.0 if get("step_length") is not None else None,
                "gct": get("stance_time"),
                "vosc": get("vertical_oscillation") / 10.0 if get("vertical_oscillation") is not None else None,
            })
    # Running cadence in FIT counts one foot (strides per minute); show steps.
    if sport in ("running", "walking", "hiking", "training"):
        for p in points:
            if p.get("cadence") is not None:
                p["cadence"] *= 2
    return points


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


def process_track(raw: list[dict]) -> dict | None:
    """Distance, pace, elevation, splits and map/chart geometry for one track."""
    pts = [p for p in raw if p.get("lat") is not None and p.get("lon") is not None
           and -90 <= p["lat"] <= 90 and -180 <= p["lon"] <= 180]
    if len(pts) < 2:
        return None
    if all(p.get("t") is not None for p in pts):
        pts.sort(key=lambda p: p["t"])

    # cumulative distance and per-point speed
    dist = [0.0]
    for a, b in zip(pts, pts[1:]):
        dist.append(dist[-1] + _haversine((a["lat"], a["lon"]), (b["lat"], b["lon"])))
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
            if 0 < dt < 60 and (speed_s[i] or 0) >= MOVING_SPEED:
                moving += dt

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

    # Grade-adjusted distance: each step weighted by how hard its slope is to run.
    # Grades come from the smoothed elevation over ~100 m, so GPS jitter in
    # altitude doesn't read as hills.
    eq = [0.0]
    back = 0
    for i in range(1, len(pts)):
        ds = dist[i] - dist[i - 1]
        while back < i and dist[i] - dist[back] > 100:
            back += 1
        lo = max(0, back - 1)
        run = dist[i] - dist[lo]
        grade = ((ele_s[i] - ele_s[lo]) / run) if run > 30 and ele_s[i] is not None and ele_s[lo] is not None else 0.0
        eq.append(eq[-1] + ds * grade_cost(grade))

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
            dt = ts[i] - ts[i - 1]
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
