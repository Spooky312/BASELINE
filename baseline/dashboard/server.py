"""Local web UI for pulling Garmin data.

Starts a small server on 127.0.0.1 and opens a page with a Sync button.
Pressing it runs pull.py as a subprocess and streams its progress to the page.

    ./.venv/bin/python server.py

Nothing is exposed to the network: the socket is bound to loopback only, and
mutating requests require a token generated fresh at each startup, so another
page in your browser can't trigger a sync.
"""

from __future__ import annotations

import csv
import io
import itertools
import json
import statistics
import math
import re
import os
import secrets
import sqlite3
import shutil
import sys
import threading
import tempfile
import time
import traceback
import webbrowser
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from baseline import PROJECT_DIR
from baseline.dashboard import autosync
from baseline.dashboard import garmin as garmin_mod
from baseline.dashboard.metric_evidence import metric_guide
from baseline.dashboard import recovery
from baseline.dashboard.jobs import SyncJob
from baseline.dashboard.recovery_evidence import explanations as recovery_explanations
from baseline.dashboard.recovery_export import write_recovery_export
from baseline.dashboard.trends_export import write_running_trend
from baseline.ingest import pull as pull_mod
from baseline.storage import backup as backup_mod
from baseline.storage import has_table
from baseline.storage.preferences import UserPreferences
from baseline.training import analysis as analysis_mod
from baseline.training import intensity
from baseline.training import metrics as metrics_mod
from baseline.training import routes as routes_mod
from baseline.training import rules as training
from baseline.training import running as running_mod
from baseline.training.rules import session_effort, zone_of  # noqa: F401 - the same rules, under their old names

WEB_DIR = PROJECT_DIR / "web"
DB_PATH = Path(os.environ.get("GARMIN_DB") or PROJECT_DIR / "garmin.db")
KEY_FILE = Path(
    os.environ.get("GARMIN_KEY_FILE",
                   Path.home() / ".config/garmin/connect-personal-api-key")
)
VENV_PYTHON = PROJECT_DIR / ".venv/bin/python"
PYTHON = str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable

TOKEN = secrets.token_urlsafe(24)

# Who may talk to the app. By default only this computer: requests must name
# localhost (or 127.0.0.1 / ::1) as their host, which also stops "DNS
# rebinding" pages from reading your data. ALLOWED_ORIGINS adds full origins,
# e.g. https://mac.tailnet-name.ts.net for phone access over Tailscale; their
# hosts are allowed too. ALLOWED_HOSTS adds bare host names.
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
ALLOWED_ORIGINS = {o.strip().rstrip("/").lower() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()}
ALLOWED_HOSTS = LOCAL_HOSTS | {urlparse(o).hostname or "" for o in ALLOWED_ORIGINS} | {
    h.strip().lower() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()}


def host_allowed(header: str | None) -> bool:
    if not header:
        return True                       # HTTP/1.0 clients; a browser always sends one
    try:
        host = urlparse("//" + header.strip().lower()).hostname or ""
    except ValueError:                    # malformed, e.g. "[::1"
        return False
    return host in ALLOWED_HOSTS


def origin_allowed(origin: str | None) -> bool:
    if not origin:
        return True                       # same-origin form posts and scripts may omit it
    o = origin.strip().rstrip("/").lower()
    if o in ALLOWED_ORIGINS:
        return True
    try:
        u = urlparse(o)
        return u.scheme == "http" and (u.hostname or "") in LOCAL_HOSTS
    except ValueError:
        return False


MAX_DAYS = 36500                  # 100 years: more than any history, and still a valid date

# Dashboard-side protection for the Garmin API. The puller paces every
# request itself (pull.RateLimiter); this stops the Sync button being pressed
# again while the last sync is barely cold, and makes routine syncs fetch only
# what's new instead of re-fetching a month each time.
SYNC_COOLDOWN = int(os.environ.get("SYNC_COOLDOWN_SECONDS", "60"))
RATE_PER_MINUTE = float(os.environ.get("GARMIN_RATE_PER_MINUTE", "90"))
RATE_PER_HOUR = int(os.environ.get("GARMIN_RATE_PER_HOUR", "1500"))
# Once a day, this many days before where the last sync left off are checked
# again, for data that arrived late. 0 = never.
SYNC_OVERLAP_DAYS = pull_mod.RECHECK_DAYS
SYNC_MAX_AUTO_DAYS = pull_mod.RECENT_DAYS
_last_sync = {"started": 0.0}


JOB = SyncJob(PYTHON, PROJECT_DIR)


# --------------------------------------------------------------------------
# summary from the database
# --------------------------------------------------------------------------

# Each metric lists every field, from either source, that measures it, in
# priority order. A day's value is reconciled across all of them:
#   "max"    — counters (steps, distance, energy). A partial day from one
#              device is always an undercount, so the larger reading wins.
#   "garmin" — point-in-time readings. Garmin's device is canonical; Apple
#              fills the days Garmin doesn't have. Values <= 0 are treated as
#              "not measured", which is how Garmin reports a missing reading.
#   "raw"    — a single field browsed as-is, zeros included.
SERIES = {
    "steps": {"fields": ["totalSteps", "movement.steps.value"], "combine": "max",
              "unit": "steps", "label": "Steps", "group": "Activity", "goal": 10000},
    "distance": {"fields": ["distanceMeters", "movement.steps.distanceInMeters", "totalDistance"],
                 "combine": "max", "unit": "m", "label": "Walking + Running Distance",
                 "group": "Activity"},
    "active_energy": {"fields": ["activeCalories", "calories.burnedActive", "activeKilocalories"],
                      "combine": "max", "unit": "kcal", "label": "Active Energy",
                      "group": "Activity", "goal": 500},
    "total_energy": {"fields": ["totalKilocalories", "calories.burnedTotal"], "combine": "max",
                     "unit": "kcal", "label": "Total Energy", "group": "Activity"},
    "exercise_minutes": {"fields": ["exerciseMinutes", "intensityMinutes.total"], "combine": "max",
                         "unit": "min", "label": "Active Minutes", "group": "Activity", "goal": 30,
                         "per_device": True},   # Apple and Garmin each have their own definition
    "floors": {"fields": ["floorsClimbed", "movement.floorsAscended.value"], "combine": "max",
               "unit": "floors", "label": "Floors Climbed", "group": "Activity"},
    "sleep_seconds": {"fields": ["dailySleepDTO.sleepTimeSeconds", "sleepTimeSeconds"],
                      "combine": "garmin", "unit": "s", "label": "Sleep", "group": "Sleep",
                      "goal": 8 * 3600},
    "hrv": {"fields": ["hrvSummary.lastNightAvg", "lastNightAvg"], "combine": "garmin",
            "unit": "ms", "label": "Heart Rate Variability", "group": "Heart"},
    "resting_hr": {"fields": ["restingHeartRate", "heartRate.restingValue"], "combine": "garmin",
                   "unit": "bpm", "label": "Resting Heart Rate", "group": "Heart",
                   "lower_better": True},
    "walking_hr": {"fields": ["walkingHeartRate"], "combine": "garmin", "unit": "bpm",
                   "label": "Walking Heart Rate", "group": "Heart", "lower_better": True},
    # Apple's respiratory rate is measured during sleep, so Garmin's sleep
    # average is the like-for-like reading (its waking rate runs lower).
    "respiration": {"fields": ["averageRespirationValue", "respiratoryRate"], "combine": "garmin", "unit": "br/min",
                    "label": "Respiratory Rate", "group": "Heart"},
    "spo2": {"fields": ["avgSleepSpO2", "averageSpO2", "spo2"], "combine": "garmin", "unit": "%", "label": "Blood Oxygen",
             "group": "Heart"},
    "vo2max": {"fields": ["generic.vo2MaxPreciseValue", "vo2Max"], "combine": "garmin", "unit": "ml/kg/min",
               "label": "Cardio Fitness", "group": "Heart"},
    "body_battery": {"fields": ["bodyBattery.latestValue", "bodyBatteryMostRecentValue"],
                     "combine": "garmin", "unit": "of 100", "label": "Body Battery",
                     "group": "Recovery", "goal": 100, "changes_all_day": True},
    "stress": {"fields": ["stress.avgLevel", "averageStressLevel"], "combine": "garmin",
               "unit": "", "label": "Stress", "group": "Recovery", "lower_better": True,
               "changes_all_day": True},
    # Weigh-ins are confirmed to be in kilograms, though Garmin's goals are in grams.
    # Unlike HRV, every scale measures the same thing, so sources can be compared.
    "weight": {"fields": ["latestWeight.weight", "weightKg"], "combine": "garmin", "unit": "kg", "label": "Weight",
               "group": "Body", "any_source": True},
}

# Garmin sends each weigh-in twice. The Data page shows the day's latest, and
# only the units that have been confirmed.
BODY_FIELDS = {f"latestWeight.{key}": (label, unit) for key, label, unit in (
    ("weight", "Weight", "kg"), ("bmi", "BMI", ""), ("bodyFat", "Body fat", ""), ("bodyWater", "Body water", ""),
    ("boneMass", "Bone mass", ""), ("muscleMass", "Muscle mass", ""), ("physiqueRating", "Physique rating", ""),
    ("visceralFat", "Visceral fat", ""), ("metabolicAge", "Metabolic age", ""))}

# Field names that are bookkeeping rather than measurements.
NOISE = re.compile(r"(PK|Pk|Id|Uuid|uuid|Version|version|Timestamp|timestamp|deviceId|"
                   r"\[\d+\]|userProfile|algorithm|Goal|goal|stale|includes|retro|"
                   r"Capable|Confirm|Type|Source|source|Offset|calendarDate)")


def _combined(conn, spec) -> list[tuple[str, float, str, str]]:
    """[(date, value, 'garmin'|'apple', field)] reconciled across every field."""
    fields = spec["fields"]
    prio = {f: i for i, f in enumerate(fields)}
    marks = ",".join("?" * len(fields))
    rows = conn.execute(
        f"SELECT date_key, field, metric, value_num FROM daily_metrics"
        f" WHERE field IN ({marks}) AND value_num IS NOT NULL AND length(date_key) = 10",
        fields).fetchall()
    combine = spec.get("combine", "garmin")
    by_day: dict[str, list] = {}
    scale = spec.get("scale", 1)
    for d, f, m, v in rows:
        if combine == "garmin" and v <= 0:
            continue
        v *= scale
        by_day.setdefault(d, []).append((prio[f], m != "apple_health", f, v))
    out = []
    for d in sorted(by_day):
        cands = by_day[d]
        if combine == "max":
            best = max(cands, key=lambda c: c[3])
        else:
            pool = [c for c in cands if c[1]] or cands     # Garmin first
            best = min(pool, key=lambda c: c[0])
        out.append((d, best[3], "garmin" if best[1] else "apple", best[2]))
    return out


def same_source(rows, spec, counters: bool = False) -> list:
    """For readings (HRV, resting HR, VO2 max…), only the rows from the source
    of the newest one. Devices measure these differently — Apple's HRV is SDNN,
    Garmin's overnight RMSSD, typically about double — so a usual range or a
    trend mixing them would show the change of device, not a change in you.
    Counters (steps, energy) are close enough across devices to keep whole for
    a usual range; `counters=True` splits them too, for comparisons across
    months where a switch of device would read as a trend (floors, for example:
    phones and watches count them very differently)."""
    if not rows or spec.get("any_source") or (spec.get("combine") == "max" and not counters and not spec.get("per_device")):
        return rows
    src = rows[-1][2]
    return [r for r in rows if r[2] == src]


def finished(rows, spec, today: date | None = None) -> list:
    """Rows that won't change any more. Today's steps (or Body Battery) are only
    the value so far, so they're shown but never compared with whole days.
    Overnight readings such as HRV are already final."""
    if spec.get("combine") == "max" or spec.get("changes_all_day"):
        day = (today or local_today()).isoformat()
        return [r for r in rows if r[0] < day]
    return rows


def _spec_for(name: str | None, field: str | None, conn) -> dict | None:
    if name and name in SERIES:
        return dict(SERIES[name], key=name)
    if field:
        row = BODY_FIELDS.get(field) or (conn.execute("SELECT label, unit FROM field_info WHERE field = ?",
                                                      (field,)).fetchone() if has_table(conn, "field_info") else None)
        scale = 1
        if not row and (found := garmin_mod.field_info(conn, field)):
            row, scale = (found["label"], found["unit"]), found["scale"]
        unit = (row[1] if row else "") or ""
        return {"fields": [field], "combine": "raw", "unit": "bpm" if unit == "count/min" else unit,
                "label": (row[0] if row and row[0] else field), "key": "field:" + field, "scale": scale}
    return None


def baseline(rows, before: str, days: int = 30, min_days: int = 7) -> dict | None:
    """Your usual range: mean ± 1 SD of the `days` before a given date.

    This is the honest version of a 'readiness' score — instead of inventing a
    number, each reading is placed against your own recent normal.
    """
    lo = (date.fromisoformat(before) - timedelta(days=days)).isoformat()
    vals = [v for d, v, *_ in rows if lo <= d < before]
    if len(vals) < min_days:
        return None
    mean = sum(vals) / len(vals)
    sd = (sum((v - mean) ** 2 for v in vals) / (len(vals) - 1)) ** 0.5 if len(vals) > 1 else 0.0
    return {"mean": round(mean, 3), "sd": round(sd, 3), "low": round(mean - sd, 3),
            "high": round(mean + sd, 3), "days": len(vals), "window": days}


def place(value, base, lower_better: bool) -> dict | None:
    """Where a reading sits against a baseline, and whether that's good."""
    if value is None or not base:
        return None
    if base["sd"] == 0:
        status = "usual"
    elif value > base["high"]:
        status = "higher"
    elif value < base["low"]:
        status = "lower"
    else:
        status = "usual"
    z = (value - base["mean"]) / base["sd"] if base["sd"] else 0.0
    favourable = None if status == "usual" else ((status == "lower") == bool(lower_better))
    return {"status": status, "z": round(z, 2), "favourable": favourable}


def pick_series(conn, spec, limit: int = 60) -> dict:
    """Recent daily values for a metric plus what the overview cards need."""
    rows = _combined(conn, spec)
    base = {"label": spec.get("label"), "unit": spec.get("unit", ""),
            "group": spec.get("group"), "goal": spec.get("goal"),
            "lower_better": bool(spec.get("lower_better")), "combine": spec.get("combine")}
    if not rows:
        return {**base, "points": [], "latest": None, "latest_date": None,
                "stale_days": None, "count": 0, "total_days": 0}

    today = local_today()
    recent = rows[-limit:]
    points = [{"date": d, "value": round(v, 3), "src": s} for d, v, s, _ in recent]
    values = [p["value"] for p in points]

    # Week on week: one device, whole days only. A value still building up
    # today starts the week yesterday, so both weeks have seven days.
    done = finished(rows, spec, today)
    comparable = same_source(done, spec, counters=True)
    shift = 1 if spec.get("combine") == "max" or spec.get("changes_all_day") else 0

    def window(lo_days: int, hi_days: int):
        lo = (today - timedelta(days=lo_days + shift)).isoformat()
        hi = (today - timedelta(days=hi_days + shift)).isoformat()
        vals = [v for d, v, *_ in comparable if lo <= d <= hi]
        return sum(vals) / len(vals) if vals else None

    this_week, last_week = window(6, 0), window(13, 7)
    used = Counter(f for *_, f in rows)
    latest_date = rows[-1][0]
    usual = baseline(same_source(rows, spec), latest_date)
    return {
        **base,
        "points": points,
        "latest": round(rows[-1][1], 3),
        "latest_date": latest_date,
        "latest_source": rows[-1][2],
        "today": round(rows[-1][1], 3) if latest_date == today.isoformat() else None,
        "stale_days": (today - date.fromisoformat(latest_date)).days,
        "average": round(sum(values) / len(values), 2),
        "min": min(values), "max": max(values),
        "count": len(values),
        "total_days": len(rows),
        "first_date": rows[0][0],
        "week_avg": round(this_week, 2) if this_week is not None else None,
        "prev_week_avg": round(last_week, 2) if last_week is not None else None,
        "field": used.most_common(1)[0][0],
        "fields_used": [f for f, _ in used.most_common()],
        "sources": sorted({s for _, _, s, _ in rows}),
        "baseline": usual,
        "position": place(rows[-1][1], usual, spec.get("lower_better")) if len(done) == len(rows) else None,
        "so_far": len(done) < len(rows),
    }


def recovery_snapshot(conn: sqlite3.Connection | None, today: date, now: datetime) -> dict:
    """Recovery data only from saved source records and owner preferences."""
    saved = UserPreferences(conn).settings() if conn is not None else {}
    settings = recovery.settings_view(saved)
    day = today.isoformat()
    data = conn if conn is not None and has_table(conn, "daily_metrics") else None
    readings = dict.fromkeys(recovery.READINGS)
    if data is not None:
        for key in readings:
            spec = SERIES[key]
            if key in ("body_battery", "stress"):
                fields = spec["fields"]
                if key == "stress":
                    fields = [*fields, "values.overallStressLevel"]
                rows = recovery.garmin_status_series(data, fields, day)
            else:
                rows = _combined(data, spec)
            rows = [row for row in rows if row[0] <= day and _is_day(row[0]) and math.isfinite(row[1])]
            if not rows:
                continue
            on, value, source, _ = rows[-1]
            usual = baseline(same_source(rows, spec), on) if key in ("hrv", "resting_hr") else None
            readings[key] = {"value": round(value, 3), "unit": spec["unit"], "date": on, "source": source,
                             "usual": {k: usual[k] for k in ("low", "high", "days", "window")} if usual else None,
                             "so_far": on == day and bool(spec.get("changes_all_day"))}
    units = units_in_use(conn) if conn is not None and has_table(conn, "raw_json") else saved.get("units", "metric")
    snapshot = {"today": day, "as_of": now.isoformat(), "units": units, "settings": settings,
                "timer": recovery.timer_snapshot(saved, now),
                "intensity": recovery.weekly_intensity(data, today, settings["weekly_intensity_goal"]),
                "hydration": recovery.hydration(data, today), "readings": readings}
    return {**snapshot, "explanations": recovery_explanations(snapshot)}


def dashboard_metric_guide(conn: sqlite3.Connection | None) -> dict:
    """Shared explanations with only the profile context they can use."""
    saved = UserPreferences(conn).settings() if conn is not None else {}
    settings = recovery.settings_view(saved)
    units = units_in_use(conn) if conn is not None and has_table(conn, "raw_json") else saved.get("units", "metric")
    readings = {}
    if (conn is not None and settings["height_cm"] is not None and (settings["age"] or 0) >= 20
            and has_table(conn, "daily_metrics")):
        today = local_today().isoformat()
        weights = [v for d, v, *_ in _combined(conn, SERIES["weight"]) if d <= today and math.isfinite(v)]
        if weights:
            readings["weight"] = {"value": weights[-1]}
    return metric_guide({"settings": settings, "units": units, "readings": readings})


def highlights(conn, limit: int = 6) -> list[dict]:
    """Trend highlights: the last 30 days against the 90 before them.

    Apple's Trends are liked but often absent until 180 days of data exist; these
    always appear once there's enough to compare, and say exactly what they
    compare.
    """
    today = local_today()
    recent_lo = (today - timedelta(days=29)).isoformat()
    prior_lo = (today - timedelta(days=119)).isoformat()
    out = []
    for name, spec in SERIES.items():
        rows = same_source(finished(_combined(conn, spec), spec, today), spec, counters=True)
        recent = [v for d, v, *_ in rows if d >= recent_lo]
        prior = [v for d, v, *_ in rows if prior_lo <= d < recent_lo]
        if len(recent) < 10 or len(prior) < 30:
            continue
        a, b = sum(recent) / len(recent), sum(prior) / len(prior)
        if not b:
            continue
        pct = (a - b) / abs(b) * 100
        if abs(pct) < 5:
            continue
        up = pct > 0
        out.append({"metric": name, "label": spec["label"], "unit": spec.get("unit", ""),
                    "recent": round(a, 2), "prior": round(b, 2), "pct": round(pct, 1),
                    "recent_days": len(recent), "prior_days": len(prior),
                    "favourable": up != bool(spec.get("lower_better"))})
    out.sort(key=lambda h: -abs(h["pct"]))
    return out[:limit]


def metric_detail(conn, name: str | None, days: int | None, field: str | None = None) -> dict:
    """Everything the detail page shows for one metric or one raw field."""
    spec = _spec_for(name, field, conn)
    if not spec:
        return {"error": f"unknown metric: {name or field}"}
    rows = _combined(conn, spec)
    head = {"name": spec["key"], "label": spec.get("label"), "unit": spec.get("unit", ""),
            "goal": spec.get("goal"), "combine": spec.get("combine"),
            "lower_better": bool(spec.get("lower_better")), "fields": spec["fields"]}
    if not rows:
        return {**head, "found": False}

    today = local_today()
    points = [{"date": d, "value": round(v, 3), "src": s} for d, v, s, _ in rows]
    if days:
        cutoff = (today - timedelta(days=days - 1)).isoformat()
        points = [p for p in points if p["date"] >= cutoff]
    out = {**head, "found": True, "points": points,
           "latest": points[-1]["value"] if points else rows[-1][1],
           "latest_date": rows[-1][0],
           "latest_source": rows[-1][2],
           "stale_days": (today - date.fromisoformat(rows[-1][0])).days,
           "total_days": len(rows), "first_date": rows[0][0], "window_days": days,
           "by_source": [], "fields_used": [],
           "baseline": baseline(same_source(rows, spec), rows[-1][0])}

    out.update(metric_insights(spec["key"], rows, points))
    used = Counter((f, s) for _, _, s, f in rows)
    out["fields_used"] = [{"field": f, "source": "Garmin" if s == "garmin" else "Apple Health",
                           "days": n} for (f, s), n in used.most_common()]
    per_src = Counter(s for _, _, s, _ in rows)
    for s, n in per_src.most_common():
        ds = [d for d, _, src, _ in rows if src == s]
        out["by_source"].append({"source": "Garmin" if s == "garmin" else "Apple Health",
                                 "days": n, "first": ds[0], "last": ds[-1]})

    if spec.get("combine") == "raw":
        f = spec["fields"][0]
        lows = dict(conn.execute("SELECT date_key, value_num FROM daily_metrics"
                                 " WHERE field = ? AND length(date_key)=10", (f + ".min",)))
        highs = dict(conn.execute("SELECT date_key, value_num FROM daily_metrics"
                                  " WHERE field = ? AND length(date_key)=10", (f + ".max",)))
        if lows and highs:
            for p in points:
                if p["date"] in lows and p["date"] in highs:
                    p["lo"], p["hi"] = round(lows[p["date"]], 2), round(highs[p["date"]], 2)
            out["has_band"] = True

    # Statistics and records leave out a day that isn't over yet, unless it's
    # the only one. The chart still shows it.
    if len(finished(rows, spec, today)) < len(rows):
        out["so_far"] = True
        points = [p for p in points if p["date"] < today.isoformat()] or points
    values = [p["value"] for p in points]
    if not values:
        return out
    ordered = sorted(values)
    n = len(ordered)

    def pct(q):
        if n == 1:
            return ordered[0]
        pos = q * (n - 1)
        lo, hi = int(pos), min(int(pos) + 1, n - 1)
        return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)

    out["stats"] = {"count": n, "mean": round(sum(values) / n, 2), "median": round(pct(.5), 2),
                    "p25": round(pct(.25), 2), "p75": round(pct(.75), 2),
                    "min": ordered[0], "max": ordered[-1]}
    out["best"] = max(points, key=lambda p: p["value"])
    out["worst"] = min(points, key=lambda p: p["value"])

    months: dict[str, list[float]] = {}
    for p in points:
        months.setdefault(p["date"][:7], []).append(p["value"])
    out["monthly"] = [{"month": m, "mean": round(sum(v) / len(v), 2), "days": len(v),
                       "total": round(sum(v), 2)} for m, v in sorted(months.items())]

    weekdays = [[] for _ in range(7)]
    for p in points:
        weekdays[date.fromisoformat(p["date"]).weekday()].append(p["value"])
    out["weekday"] = [{"day": "MTWTFSS"[i], "mean": round(sum(v) / len(v), 2) if v else None,
                       "days": len(v)} for i, v in enumerate(weekdays)]

    lo, hi = ordered[0], ordered[-1]
    buckets = 12
    width = (hi - lo) / buckets if hi > lo else 1
    counts = [0] * buckets
    for v in values:
        counts[buckets - 1 if width == 0 else min(buckets - 1, int((v - lo) / width))] += 1
    out["histogram"] = [{"from": round(lo + i * width, 2), "to": round(lo + (i + 1) * width, 2),
                         "count": c} for i, c in enumerate(counts)]
    span = (today - date.fromisoformat(points[0]["date"])).days + 1
    out["coverage"] = {"days_with_data": n, "calendar_days": span,
                       "percent": round(100 * n / span, 1) if span else 0}
    return out


def catalog(conn) -> dict:
    """Every measurement in the database, grouped, for the All Data browser."""
    info = {}
    if has_table(conn, "field_info"):
        info = {r[0]: (r[1], r[2], r[3]) for r in conn.execute(
            "SELECT field, label, unit, kind FROM field_info")}
    info.update({field: (label, unit, None) for field, (label, unit) in BODY_FIELDS.items()})
    rows = conn.execute(
        "SELECT field, CASE WHEN metric='apple_health' THEN 'Apple Health' ELSE 'Garmin' END,"
        " COUNT(DISTINCT date_key), MIN(date_key), MAX(date_key), MIN(metric)"
        " FROM daily_metrics WHERE value_num IS NOT NULL AND value_num <> 0"
        " AND length(date_key) = 10 AND metric <> 'weight_all'"
        f" AND (metric <> 'weight' OR field IN ({','.join('?' * len(BODY_FIELDS))})) GROUP BY field, 2",
        list(BODY_FIELDS)).fetchall()

    def group_of(field: str) -> str:
        if field in BODY_FIELDS:
            return "Body"
        f = field.lower()
        for name, keys in (("Sleep", ("sleep",)),
                           ("Heart", ("heart", "hrv", "pulse", "spo2", "respir", "vo2",
                                      "cardio", "oxygen", "electro")),
                           ("Recovery & Stress", ("stress", "battery", "fitnessage", "fitness age")),
                           ("Nutrition", ("dietary", "food", "nutrition", "water", "hydration",
                                          "caffeine")),
                           ("Body", ("weight", "mass", "fat", "height", "bmi", "bodymass",
                                     "waist", "temperature")),
                           ("Mobility", ("walking", "steadiness", "asymmetry", "steplength",
                                         "doublesupport", "stair", "sixminute", "running")),
                           ("Hearing", ("audio", "hearing", "noise")),
                           ("Mindfulness", ("mindful",)),
                           ("Activity", ("step", "distance", "floor", "energy", "calor",
                                         "exercise", "intensity", "stand", "move", "ring",
                                         "kilocal", "flights", "activ"))):
            if any(k in f for k in keys):
                return name
        return "Other"

    groups: dict[str, list] = {}
    for field, src, days, first, last, metric in rows:
        if src == "Garmin" and field not in info:
            found = garmin_mod.label_for(metric, field)
            if found["kind"] == "number":
                info[field] = (found["label"], found["unit"], None)
        # Garmin's intraday arrays arrive flattened ("heartRateValues[9][1]");
        # they are shown as timelines on the day view, not as fields.
        if NOISE.search(field) or field.endswith((".min", ".max")) or "[" in field:
            continue
        label, unit, kind = info.get(field, (None, None, None))
        if not label:
            label = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", field.split(".")[-1]).strip().capitalize()
            parent = field.rsplit(".", 1)[0] if "." in field else ""
            if parent and not field.startswith("hk."):
                label = f"{re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', parent).capitalize()}: {label.lower()}"
        groups.setdefault(group_of(field), []).append({
            "field": field, "label": label, "unit": unit or "", "source": src,
            "days": days, "first": first, "last": last})
    order = ["Activity", "Heart", "Sleep", "Recovery & Stress", "Body", "Mobility",
             "Nutrition", "Hearing", "Mindfulness", "Other"]
    out = [{"group": g, "fields": sorted(groups[g], key=lambda x: (-x["days"], x["label"]))}
           for g in order if g in groups]
    return {"groups": out, "total": sum(len(g["fields"]) for g in out)}


# ---------------------------------------------------------------- workouts

def _route(conn, activity_id: int, full: bool):
    if not has_table(conn, "routes"):
        return None
    cols = ("activity_id, source, file, n_points, distance_m, elapsed_s, moving_s,"
            " gain_m, loss_m, has_hr, bounds, thumb")
    if full:
        cols += ", track, series, splits, efforts, hr_hist, gap_pace, sensors"
    row = conn.execute(f"SELECT {cols} FROM routes WHERE activity_id = ? AND n_points > 0",
                       (activity_id,)).fetchone()
    if not row:
        return None
    keys = [c.strip() for c in cols.split(",")]
    r = dict(zip(keys, row))
    for k in ("bounds", "thumb", "track", "series", "splits", "efforts", "hr_hist", "sensors"):
        if k in r and r[k]:
            r[k] = json.loads(r[k])
    return r


BIKE = re.compile(r"cycl|bik|ride|bmx|mtb")


def trusted_sensors(route: dict | None, sport: str | None) -> dict | None:
    """Drop a bike's stored values that were worked out wrongly: "cadence" that
    was really Apple's step count, and average power that left out coasting."""
    if not route or not BIKE.search(sport or ""):
        return route
    sensors = route.get("sensors") or {}
    bad = [k for k, wrong in (
        ("cadence", route.get("source") != "garmin" and (sensors.get("cadence") or {}).get("unit") != "rpm"),
        ("power", not (sensors.get("power") or {}).get("zeros"))) if k in sensors and wrong]
    route["sensors"] = {k: v for k, v in sensors.items() if k not in bad}
    for part in ("series", "splits"):
        route[part] = [{k: v for k, v in p.items() if k not in bad} for p in route.get(part) or []]
    return route


def _route_with_fallback(conn, activity_id: int, full: bool):
    """A workout's own track, or one recorded by its duplicate copy."""
    r = _route(conn, activity_id, full)
    if r:
        return r, False
    for (other,) in conn.execute(
            "SELECT activity_id FROM activities WHERE duplicate_of = ?"
            " UNION SELECT duplicate_of FROM activities WHERE activity_id = ?"
            " AND duplicate_of IS NOT NULL", (activity_id, activity_id)):
        r = _route(conn, other, full)
        if r:
            return r, True
    return None, False


def route_quality(route: dict | None, seconds: float | None, metres: float | None) -> dict | None:
    """Whether a GPS track honestly represents the workout."""
    if not route:
        return None
    (la1, lo1), (la2, lo2) = route["bounds"]
    footprint = routes_mod._haversine((la1, lo1), (la2, lo2))
    coverage = (route["elapsed_s"] / seconds) if seconds and route.get("elapsed_s") else None
    if footprint < 250 and max(metres or 0, route["distance_m"] or 0) > 1000:
        kind, note = "stationary", ("GPS barely moved — likely a treadmill or indoor track,"
                                    " so there's no meaningful route to draw.")
    elif coverage is not None and coverage < 0.8:
        kind, note = "partial", (f"GPS covers {coverage:.0%} of this workout. The distance shown"
                                 " is your watch's, which counts the whole session.")
    else:
        kind, note = "ok", None
    return {"kind": kind, "note": note, "footprint_m": round(footprint),
            "coverage": round(coverage, 2) if coverage is not None else None,
            # GPS that measures long makes every effort look faster than it was.
            "distance_off": bool(kind == "ok" and metres and route["distance_m"]
                                 and abs(route["distance_m"] / metres - 1) > GPS_TOLERANCE)}


GPS_TOLERANCE = 0.02         # our choice: GPS and watch distance should agree within 2 %


def gps_is_good(conn, activity_id: int, seconds: float | None, metres: float | None) -> bool:
    q = route_quality(_route(conn, activity_id, full=False), seconds, metres)
    return bool(q and q["kind"] == "ok")


def _workout_row(r) -> dict:
    keys = ["id", "name", "type", "start", "distance_m", "duration_s", "moving_s", "calories",
            "avg_hr", "max_hr", "elev_gain", "elev_loss", "avg_speed", "source", "source_name",
            "duplicate_of"]
    return dict(zip(keys, r))


WORKOUT_COLS = ("activity_id, name, type, start_time_local, distance_m, duration_s,"
                " moving_duration_s, calories, avg_hr, max_hr, elevation_gain_m,"
                " elevation_loss_m, avg_speed_mps, source, source_name, duplicate_of")


def _with_thumb(conn, item: dict) -> dict:
    route, _ = _route_with_fallback(conn, item["id"], full=False)
    q = route_quality(route, item["duration_s"], item["distance_m"])
    item["route"] = ({"thumb": route["thumb"], "quality": q["kind"],
                      "distance_m": route["distance_m"]} if route else None)
    return item


def workout_detail(conn, activity_id: int) -> dict:
    row = conn.execute(f"SELECT {WORKOUT_COLS}, payload FROM activities WHERE activity_id = ?",
                       (activity_id,)).fetchone()
    if not row:
        return {"error": "no such workout"}
    w = _workout_row(row[:-1])
    payload = json.loads(row[-1] or "{}")
    route, borrowed = _route_with_fallback(conn, activity_id, full=True)
    route = trusted_sensors(route, w["type"])
    found = analysis_mod.load(conn, activity_id)
    w["analysis"] = {k: found[k] for k in ("calc_version", "info", "power", "swim")} if found else None
    if route and found:
        if found["power"] and not route["sensors"].get("power"):      # coasting counts as 0 W here
            route["sensors"]["power"] = {"label": "Power", "unit": "W", "avg": found["power"]["avg"], "min": 0, "max": found["power"]["max"],
                                         "samples": found["power"]["seconds"], "coverage": 100, "zeros": True}
    if route and BIKE.search(w["type"] or "") and "cadence" in (route.get("sensors") or {}):
        route["sensors"]["cadence"]["unit"] = "rpm"
    w["route"] = route
    w["route_borrowed"] = borrowed
    w["route_quality"] = route_quality(route, w["duration_s"], w["distance_m"])
    w["stats"] = payload.get("stats") or {}
    w["meta"] = {k: v for k, v in (payload.get("meta") or {}).items()
                 if not k.lower().startswith(("timezone", "device", "sync", "external"))}
    w["indoor"] = payload.get("indoor")
    w["temp_c"] = payload.get("temp_c")
    # Start to finish, pauses included — the watch's own timestamps, not the GPS file's.
    if payload.get("start_epoch") and payload.get("end_epoch"):
        w["elapsed_s"] = payload["end_epoch"] - payload["start_epoch"]
    w["copies"] = [{"source_name": r[0], "duration_s": r[1], "distance_m": r[2]}
                   for r in conn.execute(
                       "SELECT source_name, duration_s, distance_m FROM activities"
                       " WHERE duplicate_of = ?", (activity_id,))]
    if w["source"] == "garmin":
        w["garmin_record"], w["garmin_lists"] = garmin_mod.workout_extras(conn, activity_id, payload)
    if w["distance_m"] and w["duration_s"] and w["type"] in ("running", "walking", "hiking",
                                                              "trail_running"):
        w["pace_s_per_km"] = round(w["duration_s"] / (w["distance_m"] / 1000), 1)
    w["similar"] = similar_workouts(conn, w)
    w["title"] = workout_title(w)
    good_gps = bool(route) and w["route_quality"]["kind"] == "ok"
    if route:
        w["best_efforts"] = rank_efforts(conn, w, route) if good_gps else []
        if not good_gps:              # pace and hills from a track that isn't the workout mean nothing
            route["gap_pace"] = None
            for split in route.get("splits") or []:
                split.pop("gap", None)
    if good_gps and found and found["grid"] and not w["route_quality"]["distance_off"] \
            and training.sport_of(w["type"]) == "running" and w["type"] not in training.TOTALS_ONLY:
        ef, drift = running_mod.efficiency(found["grid"]), running_mod.decoupling(found["grid"])
        w["efficiency"] = {"ef": ef, "decoupling": drift} if ef is not None else None
        w["route"]["gap_pace"] = running_mod.adjusted_pace(found["grid"]) or w["route"]["gap_pace"]      # without pauses
    w["sport"] = training.sport_of(w["type"])
    w["zones"] = workout_zones(conn, activity_id, w["sport"], w["source"], payload, found, (route or {}).get("hr_hist"))
    w["note"] = UserPreferences(conn).note(activity_id)
    if w["duplicate_of"] is None and w["start"]:
        day = w["start"][:10]
        mine = next((s for s in scored_sessions(conn, day) if s["id"] == activity_id), None)
        w["effort"] = session_summary(mine) | {"max_hr": max_heart_rates(conn)[w["sport"]]} if mine else None
    w["collected"] = collected_streams(w, route)
    w["record"] = workout_record(w, payload, route)
    return w


def workout_title(w: dict) -> str:
    """A Garmin activity keeps its own name; otherwise time of day + sport,
    the way most training apps name a session ("Evening Run")."""
    if w.get("source") == "garmin" and w.get("name"):
        return w["name"]
    try:
        hour = int((w.get("start") or "")[11:13])
    except ValueError:
        hour = 12
    part = ("Night" if hour < 5 else "Morning" if hour < 12 else "Afternoon" if hour < 17
            else "Evening" if hour < 21 else "Night")
    sport = {"running": "Run", "trail_running": "Trail Run", "walking": "Walk", "hiking": "Hike",
             "cycling": "Ride", "swimming": "Swim", "strength_training": "Strength Session"}.get(
        w.get("type"), (w.get("type") or "Workout").replace("_", " ").title())
    return f"{part} {sport}"


def rank_efforts(conn, w: dict, route: dict) -> list[dict]:
    """This session's best effort at each benchmark distance, ranked against
    the same sport's efforts in every other session you've recorded."""
    mine = route.get("efforts") or []
    if not mine:
        return []
    others: dict[str, list] = defaultdict(list)
    for aid, start, secs, metres, efforts in conn.execute(
            "SELECT a.activity_id, a.start_time_local, a.duration_s, a.distance_m, r.efforts FROM activities a"
            " JOIN routes r ON r.activity_id = a.activity_id"
            " WHERE a.type = ? AND a.duplicate_of IS NULL AND a.activity_id <> ?"
            " AND r.efforts IS NOT NULL AND r.n_points > 0", (w["type"], w["id"])).fetchall():
        if not gps_is_good(conn, aid, secs, metres):
            continue
        for e in json.loads(efforts or "[]"):
            others[e["name"]].append((e["seconds"], aid, start))
    out = []
    for e in mine:
        field = sorted(others.get(e["name"], []))
        rank = 1 + sum(1 for sec, _, _ in field if sec < e["seconds"])
        best = field[0] if field else None
        out.append({**e, "pace": round(e["seconds"] / (e["metres"] / 1000), 1),
                    "rank": rank, "of": len(field) + 1,
                    "record": None if not best or rank == 1 else
                    {"seconds": best[0], "id": best[1], "start": best[2]}})
    return out


def garmin_zones(conn) -> dict[str, dict]:
    """Garmin Connect's heart-rate zones, by sport ("general" is its default)."""
    row = conn.execute("SELECT payload FROM raw_json WHERE metric = 'heart_rate_zones'"
                       " ORDER BY fetched_at DESC LIMIT 1").fetchone()
    try:
        zones = json.loads(row[0]) if row else []
    except (ValueError, TypeError):
        return {}
    if not isinstance(zones, list):
        return {}
    return {("general" if z["sport"].lower() == "default" else z["sport"].lower()): z
            for z in zones if isinstance(z, dict) and isinstance(z.get("sport"), str) and z.get("zone1Floor")}


def garmin_zone_floors(zone: dict) -> list | None:
    floors = [zone.get(f"zone{i}Floor") for i in range(1, 6)]
    if all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in floors) \
            and all(a < b for a, b in zip(floors, floors[1:])):
        return floors
    return None


def training_settings(conn) -> dict:
    """Units and maximum heart rates: what was chosen, and what's used."""
    saved, units = UserPreferences(conn).settings(), units_in_use(conn)
    zones = garmin_zones(conn)
    profiles = []
    for sport in ("general", "running", "cycling", "swimming"):
        zone = zones.get(sport, {})
        if floors := garmin_zone_floors(zone):
            method = zone.get("trainingMethod")
            profiles.append({"sport": sport, "floors": floors, "max_hr": zone.get("maxHeartRateUsed"),
                             "method": garmin_mod.ZONE_METHODS.get(method, method) if isinstance(method, str) else None})
    reference = intensity.ZoneReference.from_saved(saved.get(intensity.REFERENCE_KEY))
    return {"units": units, "units_chosen": "units" in saved, "max_hr": max_heart_rates(conn),
            "running_zone_reference": reference.as_dict() if reference else None,
            "max_hr_chosen": {k.removeprefix("max_hr."): v for k, v in saved.items() if k.startswith("max_hr.")},
            "garmin_zones": profiles}


def max_heart_rates(conn) -> dict[str, dict]:
    saved = {k.removeprefix("max_hr."): v for k, v in UserPreferences(conn).settings().items() if k.startswith("max_hr.")}
    garmin = {sport: z.get("maxHeartRateUsed") for sport, z in garmin_zones(conn).items() if z.get("maxHeartRateUsed")}
    got = training.max_hr_by_sport(saved, garmin, [])
    if all(v["bpm"] for v in got.values()):
        return got
    hist, joins = hr_hist_sql(conn)
    seen = [{"hist": json.loads(h) if h else None, "max_hr": m} for h, m in conn.execute(
        f"SELECT {hist}, a.max_hr FROM activities a {joins} WHERE a.duplicate_of IS NULL")]
    return training.max_hr_by_sport(saved, garmin, seen)


def hr_hist_sql(conn) -> tuple[str, str]:
    """SQL for a workout's seconds at each heart rate, and the joins it needs.
    The sensor analysis leaves out pauses and doesn't need GPS; older routes don't have it."""
    tables = [(t, f"{t}.hr_hist") for t in ("activity_analysis", "routes") if has_table(conn, t)]
    joins = " ".join(f"LEFT JOIN {t} ON {t}.activity_id = a.activity_id" for t, _ in tables)
    columns = [c for _, c in tables]
    return (f"COALESCE({', '.join(columns)}, NULL)" if columns else "NULL"), joins


def zone_floors(conn, sport: str = "running") -> tuple:
    """Heart-rate zone floors (zones 1-5) for showing time in zones, the max HR
    they top out at, and where they came from: that sport's Garmin Connect
    zones, then Garmin's general ones, then 50/60/70/80/90 % of maximum.
    Training load doesn't use these; see training.effort_floors."""
    zones = garmin_zones(conn)
    for key, name in ((sport, "Your Garmin Connect heart-rate zones"),
                      ("general", "Your general Garmin Connect heart-rate zones")):
        z = zones.get(key, {})
        if floors := garmin_zone_floors(z):
            return floors, z.get("maxHeartRateUsed"), name
    used = max_heart_rates(conn)[sport]
    if not used["bpm"]:
        return None, None, None
    return ([round(used["bpm"] * f) for f in training.ZONE_STARTS], used["bpm"],
            f"50–90 % of {round(used['bpm'])} bpm ({used['source']})")


def training_setting_changes(conn, body: dict) -> dict:
    """Validate settings and resolve a request to save the current running zones."""
    if intensity.REFERENCE_KEY not in body:
        return training.clean_settings(body)
    if body[intensity.REFERENCE_KEY] != "save_current":
        raise ValueError("Use save_current to save the current running zones.")
    ordinary = {key: value for key, value in body.items() if key != intensity.REFERENCE_KEY}
    changes = training.clean_settings(ordinary) if ordinary else {}
    floors, _, source = zone_floors(conn, "running")
    floors = intensity.valid_floors(floors)
    if not floors:
        raise ValueError("No running zones are available to save. Sync Garmin or set your maximum heart rate in Sources.")
    reference = intensity.ZoneReference(floors, source, datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return {**changes, intensity.REFERENCE_KEY: reference.as_dict()}


def scored_sessions(conn, since: str | None = None) -> list[dict]:
    """Every workout, with what it adds to training time and load. Copies of the
    same session are merged, borrowing heart rate from a copy that has it."""
    hist, joins = hr_hist_sql(conn)
    # A few days early, so a session that began before `since` still overlaps properly.
    early = _shift(since, -15) if since else "0000"
    rows = conn.execute(
        "SELECT a.activity_id, a.duplicate_of, a.type, a.start_time_local, a.duration_s, a.distance_m, a.calories,"
        f" a.avg_hr, a.max_hr, a.name, {hist} FROM activities a {joins}"
        " WHERE a.start_time_local IS NOT NULL AND substr(a.start_time_local,1,10) >= ?"
          " ORDER BY a.start_time_local, a.activity_id", (early,)).fetchall()
    keys = ("id", "copy_of", "type", "start", "seconds", "meters", "calories", "avg_hr", "max_hr", "name", "hist")
    every = [dict(zip(keys, r)) for r in rows]
    main = {s["id"]: s for s in every if s["copy_of"] is None}
    for s in every:
        s["hist"] = json.loads(s["hist"]) if s["hist"] else None
    for s in every:
        original = main.get(s["copy_of"])
        if original and s["hist"] and not original["hist"]:
            original["hist"] = s["hist"]
        if original and s["avg_hr"] and not original["avg_hr"]:
            original["avg_hr"] = s["avg_hr"]
    choices = {i: n["counting"] for i, n in UserPreferences(conn).notes().items() if n["counting"]}
    out = training.score(list(main.values()), max_heart_rates(conn), choices)
    return [s for s in out if not since or s["start"][:10] >= since]


def units_in_use(conn) -> str:
    saved = UserPreferences(conn).settings().get("units")
    if saved:
        return saved
    row = conn.execute("SELECT payload FROM raw_json WHERE metric = 'profile_settings' LIMIT 1").fetchone()
    try:
        system = str((json.loads(row[0]).get("userData") or {}).get("measurementSystem") or "") if row else ""
    except (ValueError, AttributeError):
        system = ""
    return "imperial" if system.startswith("statute") else "metric"


INDOOR_SUB_SPORTS = {"treadmill", "indoor_running", "indoor_cycling", "spin", "virtual_activity"}


def training_context(conn, sport: str, scored: list[dict] | None = None) -> metrics_mod.Context:
    """One sport's workouts, with everything its metrics can use."""
    rows = [s for s in (scored_sessions(conn) if scored is None else scored) if s["sport"] == sport]
    has_routes, has_analysis = has_table(conn, "routes"), has_table(conn, "activity_analysis")
    preferences = UserPreferences(conn)
    notes = preferences.notes()
    extra = {r[0]: r[1:] for r in conn.execute(
        "SELECT activity_id, source, elevation_gain_m, CASE WHEN json_valid(payload) THEN json_extract(payload, '$.indoor') END,"
        " CASE WHEN json_valid(payload) THEN json_extract(payload, '$.meta.SwimmingLocationType') END FROM activities")}
    found = {r[0]: [json.loads(v) if v else None for v in r[1:]] for r in conn.execute(
        "SELECT activity_id, info, power, swim FROM activity_analysis WHERE info IS NOT NULL")} if has_analysis else {}
    tracks = {r[0]: r[1:] for r in conn.execute(
        "SELECT activity_id, distance_m, elapsed_s, bounds, gain_m, efforts, sensors FROM routes WHERE n_points > 0")} if has_routes else {}
    for s in rows:
        source, climb, indoor, where = extra.get(s["id"], (None, None, None, None))
        info, power, swim = found.get(s["id"]) or (None, None, None)
        sub = (info or {}).get("sub_sport")
        metres, elapsed, bounds, gain, efforts, sensors = tracks.get(s["id"], (None,) * 6)
        quality = route_quality({"distance_m": metres, "elapsed_s": elapsed, "bounds": json.loads(bounds)},
                                s["seconds"], s["meters"]) if bounds else None
        if swim and sport == "swimming":
            s["meters"] = round(swim["distance"] * (analysis_mod.YARD if swim["pool"]["unit"] == "yd" else 1), 1)
        s.update(
            source="apple" if source == "apple_health" else "garmin", power=power, swim=swim, note=notes.get(s["id"]),
            # GPS that never moved means a treadmill, whatever the workout was called.
            indoor=bool((s["type"] or "") in training.INDOOR_DISTANCE or indoor or sub in INDOOR_SUB_SPORTS
                        or (quality and quality["kind"] == "stationary")),
            open_water=(s["type"] == "open_water_swimming" or sub == "open_water" or str(where) == "2"),
            climb=climb if climb is not None else gain, gps=quality, analysed=info is not None, hill_efforts=(info or {}).get("hill_efforts") or {}, sensors=json.loads(sensors or "{}"),
            efforts=json.loads(efforts or "[]") if quality and quality["kind"] == "ok" else [])

    def grid(activity_id: int) -> dict | None:
        row = conn.execute("SELECT grid FROM activity_analysis WHERE activity_id = ?", (activity_id,)).fetchone() if has_analysis else None
        return json.loads(row[0]) if row and row[0] else None

    reference = (intensity.ZoneReference.from_saved(preferences.settings().get(intensity.REFERENCE_KEY))
                 if sport == "running" else None)
    return metrics_mod.Context(
        sport=sport, sessions=rows, today=local_today(), zones=zone_floors(conn, sport), max_hr=max_heart_rates(conn)[sport],
        weights=[(d, v) for d, v, *_ in _combined(conn, SERIES["weight"])], grid=grid, running_zone_reference=reference)


def trends_page(conn, sport: str) -> dict:
    """What the Trends page shows for one sport, or for all of them together."""
    scored = scored_sessions(conn)
    out = {"sport": sport, "units": units_in_use(conn), "tabs": [s for s in training.SPORTS if any(x["sport"] == s for x in scored)]}
    if sport == "overview":
        start = metrics_mod.monday(local_today())
        week = [x for x in scored if x["start"][:10] >= start.isoformat()]
        out["week"] = [{"sport": s, "sessions": sum(x["sport"] == s for x in week),
                        "seconds": sum(x["counted_s"] for x in week if x["sport"] == s),
                        "points": round(sum(x["points"] or 0 for x in week if x["sport"] == s)),
                        "with_hr": sum(x["sport"] == s and x["points"] is not None for x in week)} for s in out["tabs"]]
        return out
    ctx = training_context(conn, sport, scored)
    out["sections"] = metrics_mod.page(ctx)
    if sport == "other":
        since = (local_today() - timedelta(days=89)).isoformat()
        kinds: dict[str, dict] = {}
        for s in ctx.sessions:
            if s["start"][:10] >= since:
                k = kinds.setdefault(s["type"] or "other", {"type": s["type"] or "other", "sessions": 0, "seconds": 0, "meters": 0, "points": 0})
                k["sessions"] += 1
                k["seconds"] += s["counted_s"]
                k["meters"] += (s["meters"] or 0) if s["included"] else 0
                k["points"] += s["points"] or 0
        out["types"] = sorted(kinds.values(), key=lambda k: -k["seconds"])
    return out


def derived(conn, name: str, sport: str, by: str | None, days: int | None) -> dict | None:
    """One calculated metric's graph. None means there's no such graph."""
    m = metrics_mod.find(name, sport)
    if not m or (by and by not in m.by):
        return None
    got = metrics_mod.detail(m, training_context(conn, sport), by or m.by[0], days)
    return {**(got or {**metrics_mod.describe(m), "sport": sport, "state": "hidden", "points": []}), "units": units_in_use(conn)}


def session_summary(s: dict) -> dict:
    return {**{k: s[k] for k in ("id", "type", "sport", "start", "seconds", "points", "how", "flag", "choice", "included", "counted_s")},
            "title": workout_title({"type": s["type"], "start": s["start"], "name": s["name"], "source": "garmin" if s["name"] else None}),
            "overlap_s": round((s["seconds"] or 0) - s["counted_s"]) if s["included"] else 0}


ZONE_NAMES = ("Below zone 1", "Zone 1 · Warm up", "Zone 2 · Easy", "Zone 3 · Aerobic",
              "Zone 4 · Threshold", "Zone 5 · Maximum", "Above zone 5")


def zone_breakdown(secs, bounds, source, origin, *, method=None, sample_basis=None, samples=None) -> dict | None:
    total = sum(secs)
    if not total:
        return None
    return {"source": source, "origin": origin, "total_s": round(total), "method": method,
            "sample_basis": sample_basis, "zones": [
        {"zone": i, "name": ZONE_NAMES[i], "from": lo, "to": hi, "seconds": round(t),
         "pct": round(t / total * 100, 1), "cross_engineered": (samples or {}).get(str(i))}
        for i, (t, (lo, hi)) in enumerate(zip(secs, bounds)) if 1 <= i <= 5 or t > 0 or str(i) in (samples or {})]}


def hr_zones(conn, hist: dict, sport: str = "running", grid: dict | None = None) -> dict | None:
    """Time in each current zone when no workout-specific Garmin record is available."""
    if not hist:
        return None
    floors, max_hr, source = zone_floors(conn, sport)
    if not floors:
        return None
    secs = [0.0] * 6
    for bpm, t in hist.items():
        secs[zone_of(float(bpm), floors)] += t
    bounds = [(None, floors[0]), *zip(floors, [*floors[1:], max_hr])]
    samples = analysis_mod.grid_zone_metrics(grid, floors)
    # Averages over 15 seconds can land in a zone the original samples only
    # crossed. Don't attach such a bin to a row with no matching sample time.
    samples = {key: value for key, value in samples.items() if secs[int(key)] > 0}
    return zone_breakdown(secs, bounds, source, "samples", sample_basis="15-second averages" if samples else None, samples=samples)


def workout_zones(conn, activity_id: int, sport: str, source: str, payload: dict, analysis: dict | None,
                  route_hist: dict | None = None) -> dict | None:
    """Use the recording's own zones when Garmin made them available."""
    found = analysis or {}
    if source == "garmin":
        info = found.get("info") or {}
        watch = info.get("watch_hr_zones") if "watch_hr_zones" in info else pull_mod.kept_watch_hr_zones(conn, activity_id)
        if watch:
            high = watch["high"]
            bounds = list(zip([None, *high], [*high, None]))
            return zone_breakdown(watch["seconds"], bounds, "Garmin watch recording", "garmin_watch",
                                  method=garmin_mod.ZONE_METHODS.get(watch.get("method")),
                                  sample_basis="recorded sensor samples" if watch.get("samples") else None,
                                  samples=watch.get("samples"))
        if seconds := garmin_mod.workout_zone_seconds(payload):
            return zone_breakdown(seconds, [(None, None)] * 6, "Garmin Connect workout summary", "garmin_summary")
    return hr_zones(conn, found.get("hr_hist") or route_hist or {}, sport, found.get("grid"))


STREAMS = [("gps", "GPS position", None), ("speed", "Speed / pace", None), ("ele", "Elevation", "m"),
           ("hr", "Heart rate", "bpm"), ("cadence", "Cadence", "spm"), ("power", "Running power", "W"),
           ("stride", "Stride length", "m"), ("gct", "Ground contact time", "ms"),
           ("vosc", "Vertical oscillation", "cm")]


def collected_streams(w: dict, route: dict | None) -> list[dict]:
    """Which sensor streams this workout recorded — and which it didn't — so
    an empty chart is never mistaken for a zero."""
    out = []
    series = (route or {}).get("series") or []
    n = len(series) or 1
    sensors = (route or {}).get("sensors") or {}
    for key, label, unit in STREAMS:
        if not route:
            if key == "hr" and w.get("avg_hr"):
                out.append({"key": key, "label": label, "recorded": True, "unit": unit, "avg": w["avg_hr"],
                            "min": (w.get("stats") or {}).get("HeartRate", {}).get("minimum") and
                                   float(w["stats"]["HeartRate"]["minimum"]),
                            "max": w.get("max_hr"),
                            "note": "average, low and high only — no GPS track to line samples up against"})
            else:
                out.append({"key": key, "label": label, "recorded": False,
                            "note": "No GPS route for this workout" if key in ("gps", "speed", "ele")
                            else "Not recorded for this workout"})
            continue
        if key == "gps":
            interval = (route.get("elapsed_s") or 0) / max(1, (route.get("n_points") or 1) - 1)
            out.append({"key": key, "label": label, "recorded": True, "samples": route.get("n_points"),
                        "note": f"a point every {interval:.1f} s" if interval else None})
            continue
        if key in sensors:
            sx = sensors[key]
            out.append({"key": key, "label": label, "recorded": True, "samples": sx["samples"],
                        "coverage": sx["coverage"], "avg": sx["avg"], "min": sx["min"], "max": sx["max"],
                        "unit": unit})
            continue
        field = {"speed": "pace"}.get(key, key)
        have = sum(1 for p in series if p.get(field) is not None)
        out.append({"key": key, "label": label, "recorded": have > 0,
                    "coverage": round(have / n * 100) if have else 0, "unit": unit,
                    "note": None if have else "Not recorded by this device"})
    return out


def _meta_value(key: str, raw):
    """Apple metadata arrives as "<number> <unit>"; show it in everyday units
    and keep the original alongside."""
    text = str(raw)
    try:
        num, _, unit = text.partition(" ")
        v = float(num)
    except ValueError:
        return text, None
    if unit == "degF":
        return f"{(v - 32) * 5 / 9:.1f} °C", text
    if unit == "cm":
        return f"{v / 100:.1f} m", text
    if unit == "%" and v > 100:            # Apple stores humidity ×100
        return f"{v / 100:.0f} %", text
    if unit in ("", None):
        return text, None
    return f"{v:g} {unit}", None


def workout_record(w: dict, payload: dict, route: dict | None) -> list[dict]:
    """Every value stored for this workout, grouped, labelled and unit-normalised,
    with the original where it was converted."""
    rows = []
    def add(group, label, value, raw=None):
        if value is None or value == "":
            return
        rows.append({"group": group, "label": label, "value": value, "raw": raw})
    add("Workout", "Sport", (w.get("type") or "").replace("_", " "))
    add("Workout", "Start", w.get("start"))
    add("Workout", "End", payload.get("end"))
    add("Workout", "Duration", f"{w['duration_s']:.0f} s" if w.get("duration_s") else None)
    add("Workout", "Distance", f"{w['distance_m']:.1f} m" if w.get("distance_m") else None)
    add("Workout", "Active energy", f"{w['calories']:.0f} kcal" if w.get("calories") else None)
    add("Workout", "Average heart rate", f"{w['avg_hr']:.0f} bpm" if w.get("avg_hr") else None)
    add("Workout", "Maximum heart rate", f"{w['max_hr']:.0f} bpm" if w.get("max_hr") else None)
    add("Workout", "Elevation gain", f"{w['elev_gain']:.1f} m" if w.get("elev_gain") else None)
    add("Workout", "Indoor", {True: "yes", False: "no"}.get(payload.get("indoor")))
    add("Workout", "Recorded by", w.get("source_name"))
    add("Workout", "Source", "Apple Health" if w.get("source") == "apple_health" else "Garmin Connect")
    for name, st in sorted((payload.get("stats") or {}).items()):
        label = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
        unit = "bpm" if st.get("unit") == "count/min" else st.get("unit") or ""
        for k in ("sum", "average", "minimum", "maximum"):
            if st.get(k) is not None:
                add("Statistics", f"{label} ({'total' if k == 'sum' else k})", f"{float(st[k]):g} {unit}".strip())
    for name, raw in sorted((payload.get("meta") or {}).items()):
        if name.lower().startswith(("device", "sync", "external")):
            continue
        value, original = _meta_value(name, raw)
        add("Metadata", re.sub(r"([a-z])([A-Z])", r"\1 \2", name).replace("H K", "HK"), value, original)
    rows += w.get("garmin_record") or []
    if route:
        add("GPS route", "Track file", route.get("file"))
        add("GPS route", "Points", f"{route.get('n_points'):,}")
        add("GPS route", "GPS distance", f"{route.get('distance_m'):.1f} m")
        add("GPS route", "Elapsed time", f"{route['elapsed_s']:.0f} s" if route.get("elapsed_s") else None)
        add("GPS route", "Moving time", f"{route['moving_s']:.0f} s" if route.get("moving_s") else None)
        add("GPS route", "Climb", f"{route.get('gain_m'):.1f} m")
        add("GPS route", "Descent", f"{route.get('loss_m'):.1f} m")
        add("GPS route", "Grade-adjusted pace", f"{route['gap_pace']:.0f} s/km" if route.get("gap_pace") else None)
        for key, sx in (route.get("sensors") or {}).items():
            add("GPS route", f"{sx['label']} (avg / min / max)", f"{sx['avg']:g} / {sx['min']:g} / {sx['max']:g} {sx['unit']}")
    return rows


def similar_workouts(conn, w: dict, limit: int = 12) -> dict | None:
    """Same sport and a comparable distance (±25%), most recent first — the
    yardstick for "was that a good one for me?"."""
    if not w.get("distance_m") or not w.get("duration_s") or w["distance_m"] < 300:
        return None
    lo, hi = w["distance_m"] * 0.75, w["distance_m"] * 1.25
    rows = conn.execute(
        "SELECT activity_id, start_time_local, distance_m, duration_s, avg_hr FROM activities"
        " WHERE type = ? AND duplicate_of IS NULL AND activity_id <> ? AND distance_m BETWEEN ? AND ?"
        " AND duration_s > 0 ORDER BY start_time_local DESC LIMIT ?",
        (w["type"], w["id"], lo, hi, limit)).fetchall()
    if not rows:
        return {"count": 0, "items": []}
    me = w["duration_s"] / (w["distance_m"] / 1000)
    items = [{"id": r[0], "start": r[1], "distance_m": r[2], "duration_s": r[3],
              "pace": round(r[3] / (r[2] / 1000), 1), "avg_hr": r[4]} for r in rows]
    paces = [i["pace"] for i in items]
    return {"count": len(items), "items": items, "pace": round(me, 1),
            "avg_pace": round(sum(paces) / len(paces), 1),
            "faster_than": sum(1 for p in paces if me < p),
            "range_km": [round(lo / 1000, 1), round(hi / 1000, 1)]}


def activity_detail(conn, kind: str | None, days: int | None,
                    include_dupes: bool = False, start: str | None = None,
                    end: str | None = None) -> dict:
    """Full activity log, optionally filtered by sport and recency."""
    where, args = ["start_time_local IS NOT NULL"], []
    if not include_dupes:
        where.append("duplicate_of IS NULL")
    if kind and kind != "all":
        where.append("type = ?")
        args.append(kind)
    if days:
        where.append("substr(start_time_local,1,10) >= ?")
        args.append((local_today() - timedelta(days=days - 1)).isoformat())
    for value, op in ((start, ">="), (end, "<=")):
        if value and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            where.append(f"substr(start_time_local,1,10) {op} ?")
            args.append(value)
    clause = " AND ".join(where)
    # A multisport workout and its legs are the same distance and time, so a
    # total that could include both leaves the whole one out.
    once = clause if kind and kind != "all" else clause + (
        " AND activity_id NOT IN (SELECT COALESCE(CASE WHEN json_valid(payload)"
        " THEN json_extract(payload, '$.parentId') END, 0) FROM activities)")
    items = [_with_thumb(conn, _workout_row(r)) for r in conn.execute(
        f"SELECT {WORKOUT_COLS} FROM activities WHERE {clause}"
        f" ORDER BY start_time_local DESC LIMIT 500", args)]
    totals = conn.execute(
        f"SELECT COUNT(*), SUM(duration_s), SUM(distance_m), SUM(calories),"
        f" AVG(duration_s), MAX(duration_s), MAX(distance_m)"
        f" FROM activities WHERE {once}", args).fetchone()
    return {
        "items": items,
        "filter": {"type": kind or "all", "days": days},
        "totals": {"sessions": totals[0] or 0, "seconds": totals[1] or 0,
                   "meters": totals[2] or 0, "calories": totals[3] or 0,
                   "avg_seconds": totals[4] or 0, "longest_seconds": totals[5] or 0,
                   "furthest_meters": totals[6] or 0,
                   "mapped": sum(1 for i in items if i["route"])},
        "duplicates_hidden": conn.execute(
            "SELECT COUNT(*) FROM activities WHERE duplicate_of IS NOT NULL").fetchone()[0],
        "showing_duplicates": include_dupes,
        "types": [{"type": r[0] or "other", "n": r[1]} for r in conn.execute(
            "SELECT type, COUNT(*) FROM activities WHERE duplicate_of IS NULL"
            " GROUP BY type ORDER BY 2 DESC")],
        "by_source": [{"name": r[0] or "unknown", "n": r[1]} for r in conn.execute(
            "SELECT source_name, COUNT(*) FROM activities GROUP BY source_name"
            " ORDER BY 2 DESC LIMIT 12")],
    }


def last_garmin_sync() -> datetime | None:
    """When Garmin last answered a sync successfully."""
    if not DB_PATH.exists():
        return None
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        row = conn.execute(
            "SELECT MAX(run_at) FROM fetch_log WHERE metric NOT IN ('apple_health')"
            " AND metric NOT LIKE 'activity%' AND status IN ('ok', 'empty')").fetchone()
    except sqlite3.Error:
        row = None
    finally:
        conn.close()
    if not row or not row[0]:
        return None
    t = datetime.fromisoformat(row[0])
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def has_garmin_key() -> bool:
    return (KEY_FILE.is_file() and KEY_FILE.stat().st_size > 0) or bool(
        (os.environ.get("GARMIN_PERSONAL_API_KEY") or "").strip())


def resume_window(log: list[tuple[str, str]], today: date, overlap: int = 0,
                  max_days: int = SYNC_MAX_AUTO_DAYS) -> tuple[date, str]:
    """Where a routine sync should start: the newest day each Garmin data set
    was fetched successfully, taking the one furthest behind. That day is
    fetched again because it was still in progress when it synced. `overlap`
    adds days before it, whose data may have arrived late. A long gap, or never
    having synced, falls back to the last max_days."""
    newest: dict[str, date] = {}
    for metric, key in log:
        try:
            d = date.fromisoformat(key.split("..")[-1])
        except ValueError:
            continue                                 # 'static', 'import'
        if metric not in newest or d > newest[metric]:
            newest[metric] = d
    floor = today - timedelta(days=max_days - 1)
    if not newest:
        return floor, "first sync"
    behind = min(newest, key=newest.get)
    start = min(newest[behind], today) - timedelta(days=overlap)
    if start < floor:
        return floor, f"catching up the last {max_days} days"
    return start, f"checking the last {overlap} days again for late data" if overlap else "from where the last sync left off"


def local_today() -> date:
    """Today in your time zone (the container's clock runs on UTC)."""
    try:
        return datetime.now(autosync.zone(autosync.load(DB_PATH).get("timezone"))).date()
    except ValueError:
        return date.today()


def sync_window() -> tuple[date, date, str]:
    today = local_today()
    log: list[tuple[str, str]] = []
    checked: list[tuple[str, str]] = []
    if DB_PATH.exists():
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        try:
            # Workouts are listed after everything else, so this means a sync got that far.
            checked = conn.execute("SELECT run_at, date_key FROM fetch_log WHERE metric = ? AND status = 'ok' AND run_at >= ?",
                                   (pull_mod.ACTIVITY_LIST, (today - timedelta(days=2)).isoformat())).fetchall()
            # Only data sets still being fetched (tried in the last 30 days) count,
            # so one that was dropped can't hold every sync back.
            recent = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat(timespec="seconds")
            log = conn.execute("SELECT DISTINCT metric, date_key FROM fetch_log WHERE status IN ('ok', 'empty')"
                               " AND metric NOT IN ('apple_health', 'activities') AND date_key GLOB '[0-9]*'"
                               " AND metric IN (SELECT metric FROM fetch_log WHERE run_at >= ?)", (recent,)).fetchall()
        except sqlite3.Error:
            log = []
        finally:
            conn.close()
    settings = autosync.load(DB_PATH)
    enough = (today - timedelta(days=SYNC_OVERLAP_DAYS)).isoformat()
    done = any(_local_day(datetime.fromisoformat(run), settings) == today.isoformat()
               and key[:10] <= enough and key[-10:] == today.isoformat() for run, key in checked)
    start, why = resume_window(log, today, 0 if done else SYNC_OVERLAP_DAYS)
    return start, today, why


def rate_status() -> dict:
    out = {"per_minute": RATE_PER_MINUTE, "per_hour": RATE_PER_HOUR, "used_this_hour": 0,
           "slowed_until": None, "cooldown": SYNC_COOLDOWN,
           "cooldown_remaining": max(0, round(_last_sync["started"] + SYNC_COOLDOWN - time.time()))}
    if not DB_PATH.exists():
        return out
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        row = conn.execute("SELECT hour_start, hour_count, slow_until FROM rate_limit"
                           " WHERE name = 'garmin'").fetchone()
    except sqlite3.Error:
        row = None
    finally:
        conn.close()
    if row:
        now = time.time()
        out["used_this_hour"] = row[1] if now - row[0] < 3600 else 0
        if row[2] and row[2] > now:
            out["slowed_until"] = datetime.fromtimestamp(row[2], timezone.utc).isoformat(timespec="seconds")
    return out


def start_sync(body: dict, trigger: str = "manual", on_finish=None) -> tuple[bool, str, list[str], str | None]:
    args: list[str] = []
    note = None
    if body.get("start") and body.get("end"):
        args += ["--start", str(body["start"]), "--end", str(body["end"])]
    elif body.get("days", "auto") == "auto":
        start, end, why = sync_window()
        args += ["--start", start.isoformat(), "--end", end.isoformat()]
        span = (end - start).days + 1
        note = f"{span} day{'s' if span != 1 else ''} ({why})"
    else:
        try:
            days = max(1, min(int(body.get("days", 30)), 3650))
        except (TypeError, ValueError):
            days = 30
        args += ["--days", str(days)]
    if not body.get("include_activities", True):
        args.append("--no-activities")
    if body.get("csv", True):
        args += ["--csv-dir", os.environ.get("GARMIN_CSV_DIR", "csv")]
    if body.get("metrics"):
        args += ["--metrics", str(body["metrics"])]
    saved = None if JOB.running else auto_backup("sync", min_age_hours=20)
    ok, message = JOB.start(["pull.py", "--db", str(DB_PATH), *args], trigger=trigger, on_finish=on_finish)
    if ok and saved:
        message = f"{saved} {message}"
    if ok:
        _last_sync["started"] = time.time()
    return ok, message, args, note


# ---- automatic daily sync -------------------------------------------------
def _local_day(now: datetime, settings: dict) -> str:
    return now.astimezone(autosync.zone(settings.get("timezone"))).date().isoformat()


def _auto_finished(code: int) -> None:
    now = datetime.now(timezone.utc)
    s = autosync.load(DB_PATH)
    day = _local_day(now, s)
    fails = s.get("auto_failures") if isinstance(s.get("auto_failures"), dict) else {}
    n = (fails.get("n", 0) if fails.get("day") == day else 0) + (code != 0)
    autosync.save(DB_PATH, {"auto_last_finished": now.isoformat(timespec="seconds"),
                            "auto_last_result": {"ok": code == 0, "exit_code": code},
                            "auto_failures": {"day": day, "n": n}})


def _auto_inputs(now: datetime) -> tuple[dict, dict]:
    s = autosync.load(DB_PATH)
    attempt = s.get("auto_last_attempt")
    fails = s.get("auto_failures") if isinstance(s.get("auto_failures"), dict) else {}
    return s, {"has_key": has_garmin_key(), "running": JOB.running, "last_sync": last_garmin_sync(),
               "last_attempt": datetime.fromisoformat(attempt) if attempt else None,
               "failures_today": fails.get("n", 0) if fails.get("day") == _local_day(now, s) else 0}


def auto_sync_tick(now: datetime | None = None) -> tuple[bool, str]:
    now = now or datetime.now(timezone.utc)
    s, inputs = _auto_inputs(now)
    go, why = autosync.decide(now, s, **inputs)
    if go:
        autosync.save(DB_PATH, {"auto_last_attempt": now.isoformat(timespec="seconds")})
        ok, message, _, _ = start_sync({"days": "auto", "include_activities": True, "csv": True},
                                       trigger="auto", on_finish=_auto_finished)
        if not ok:
            return False, message
        print(f"  automatic sync started ({why})", flush=True)
    return go, why


def auto_sync_state() -> dict:
    now = datetime.now(timezone.utc)
    try:
        s, inputs = _auto_inputs(now)
        _, why = autosync.decide(now, s, **inputs)
        nxt = autosync.next_run(now, s, inputs["last_sync"]) if s.get("auto_sync") and inputs["has_key"] else None
    except ValueError as e:
        return {"error": str(e)}
    return {"enabled": bool(s.get("auto_sync")), "time": s.get("auto_sync_time"), "timezone": s.get("timezone"),
            "status": why, "next": nxt.isoformat(timespec="minutes") if nxt else None,
            "last_attempt": s.get("auto_last_attempt"), "last_finished": s.get("auto_last_finished"),
            "last_result": s.get("auto_last_result")}


def auto_sync_loop() -> None:
    poll = float(os.environ.get("AUTO_SYNC_POLL_SECONDS", "60"))
    while True:
        time.sleep(poll)
        try:
            auto_sync_tick()
        except Exception as exc:  # noqa: BLE001 - never kill the server over a schedule
            print(f"  automatic sync check failed: {exc!r}", flush=True)


MAX_UPLOAD = int(os.environ.get("BASELINE_MAX_UPLOAD", str(4 * 10**9)))


def auto_backup(reason: str, min_age_hours: float = 0) -> str | None:
    """Copy the database before a big write. Never blocks the write: a failed
    copy is reported, not fatal."""
    try:
        made = backup_mod.make_backup(DB_PATH, reason=reason, min_age_hours=min_age_hours)
        return f"Backed up first ({made.name})." if made else None
    except Exception as e:  # noqa: BLE001
        return f"Backup before {reason} failed: {e}"


def redo_state() -> dict:
    """How many workouts could be worked out again. Garmin's need downloading
    unless the original was kept; Apple's need the export imported again."""
    out = {"garmin": 0, "kept": 0, "apple": 0, "batch": pull_mod.MAX_ROUTE_DOWNLOADS}
    if not DB_PATH.exists():
        return out
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        todo = pull_mod.to_redo(conn)
        out["garmin"] = len(todo)
        folder = DB_PATH.parent / "fit"
        out["kept"] = sum((folder / f"{i}.{ext}").is_file() for i in todo for ext in pull_mod.ORIGINALS) if folder.is_dir() else 0
        newer = " AND a.activity_id NOT IN (SELECT activity_id FROM activity_analysis WHERE calc_version >= ?)" \
            if has_table(conn, "activity_analysis") else ""
        out["apple"] = conn.execute(
            "SELECT COUNT(*) FROM activities a WHERE a.activity_id < 0" + newer, (analysis_mod.CALC_VERSION,) if newer else ()).fetchone()[0]
    except sqlite3.Error:
        pass
    finally:
        conn.close()
    return out


OLDEST = date(2000, 1, 1)


def older_dates(text: str | None) -> tuple[date, date]:
    """The period to fetch older data for. It ends where normal syncs begin,
    and starts a year before that unless a date is given."""
    end = local_today() - timedelta(days=pull_mod.RECENT_DAYS)
    if text is None:
        return end - timedelta(days=364), end
    if not isinstance(text, str) or not _is_day(text) or not OLDEST <= date.fromisoformat(text) <= end:
        raise ValueError(f"Choose a date from {OLDEST} to {end}.")
    return date.fromisoformat(text), end


def older_minutes(requests: int) -> int:
    """Roughly how long that many requests take within the app's limits."""
    if not requests:
        return 0
    per_hour = max(1, int(RATE_PER_HOUR * pull_mod.OLDER_SHARE))
    full_hours = (requests - 1) // per_hour
    return full_hours * 60 + math.ceil((requests - full_hours * per_hour) / RATE_PER_MINUTE)


def older_state(text: str | None) -> dict:
    """What fetching older data would still need to do."""
    start, end = older_dates(text)
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True) if DB_PATH.exists() else None
    try:
        if conn is None or not has_table(conn, "fetch_log") or not has_table(conn, "routes"):
            if conn:
                conn.close()
            conn = pull_mod.init_db(":memory:")
        jobs = pull_mod.older_jobs(conn, pull_mod.older_names(pull_mod.METRICS), start, end)
        workouts = pull_mod.unfinished(conn, "")
    finally:
        if conn:
            conn.close()
    requests = len(jobs)
    return {"start": start.isoformat(), "end": end.isoformat(), "oldest": OLDEST.isoformat(), "requests": requests,
            "workouts": len(workouts), "minutes": older_minutes(requests + sum(len(parts) for _, parts in workouts))}


def backup_state() -> dict:
    items = backup_mod.list_backups(DB_PATH)
    return {"count": len(items), "latest": items[:5], "keep": backup_mod.KEEP,
            "mb": round(sum(b["mb"] for b in items), 1), "folder": str(backup_mod.backup_dir(DB_PATH)),
            "mirror": backup_mod.mirror_status(DB_PATH)}


def find_exports() -> list[dict]:
    """Apple Health exports sitting beside the database, ready to import."""
    found = []
    # The project's own folders only count when its database is there too. With
    # a database somewhere else (as in tests), those exports may be someone else's.
    folders = [DB_PATH.parent]
    if PROJECT_DIR in DB_PATH.resolve().parents or PROJECT_DIR in DB_PATH.parents:
        folders += [f for f in (PROJECT_DIR, PROJECT_DIR / "data") if f not in folders]
    for folder in folders:
        if not folder.is_dir():
            continue
        for pattern in ("export*.zip", "export*.xml", "*apple*health*.zip"):
            for f in sorted(folder.glob(pattern)):
                if f.name.endswith("export_cda.xml") or not f.is_file():
                    continue
                if any(e["path"] == str(f) for e in found):
                    continue
                found.append({"name": f.name, "path": str(f),
                              "mb": round(f.stat().st_size / 1e6, 1),
                              "modified": datetime.fromtimestamp(f.stat().st_mtime, timezone.utc)
                                          .isoformat(timespec="seconds")})
    # Has each file already been imported? Compare with when Apple data last landed.
    last = None
    if DB_PATH.exists():
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        try:
            last = conn.execute("SELECT MAX(fetched_at) FROM raw_json WHERE metric = 'apple_health'").fetchone()[0]
        except sqlite3.Error:
            last = None
        finally:
            conn.close()
    for e in found:
        e["imported"] = bool(last and last >= e["modified"])
        e["last_import"] = last
    return found


# ---------------------------------------------------------------- overview

def build_rings(conn) -> dict:
    """Today's three daily goals and the last seven days of them.

    Goals come from your own Apple Health goal settings where they exist, otherwise
    from Garmin's step goal, otherwise sensible defaults — and the response
    says which, so the page never implies a goal you didn't set.
    """
    def latest(field: str):
        row = conn.execute(
            "SELECT value_num FROM daily_metrics WHERE field = ? AND value_num > 0"
            " AND length(date_key) = 10 ORDER BY date_key DESC LIMIT 1", (field,)).fetchone()
        return row[0] if row else None

    goals, goal_from = {}, {}
    for key, field, default, origin in (
            ("active_energy", "ring.moveGoal", 500, "from Apple Health"),
            ("exercise_minutes", "ring.exerciseGoal", 30, "from Apple Health"),
            ("steps", "movement.steps.goal", 10000, "from Garmin")):
        got = latest(field)
        goals[key] = got or default
        goal_from[key] = origin if got else "default"

    series = {k: {d: v for d, v, *_ in _combined(conn, SERIES[k])} for k in goals}
    today = local_today()
    week = []
    for i in range(6, -1, -1):
        d = (today - timedelta(days=i)).isoformat()
        week.append({"date": d, **{k: series[k].get(d) for k in goals}})
    return {"goals": goals, "goal_from": goal_from, "today": week[-1], "week": week}


def build_training(conn) -> dict:
    """Activity-derived aggregates: volume, consistency, mix, records."""
    today = local_today()
    since = (today - timedelta(days=370)).isoformat()
    everything = scored_sessions(conn)
    scored = [s for s in everything if s["start"][:10] >= since]
    per_day: dict = {}
    for s in scored:
        d = per_day.setdefault(s["start"][:10], {"sessions": 0, "seconds": 0, "meters": 0})
        d["sessions"] += 1
        d["seconds"] += s["counted_s"]                 # overlaps and likely mistakes count once or not at all
        d["meters"] += (s["meters"] or 0) if s["included"] else 0
    streak, cursor = 0, today
    if cursor.isoformat() not in per_day:
        cursor -= timedelta(days=1)
    while cursor.isoformat() in per_day:
        streak += 1
        cursor -= timedelta(days=1)

    # Training load per day for the weekly chart's Effort view.
    monday = today - timedelta(days=today.weekday())
    load: dict = defaultdict(lambda: {"effort": 0.0, "with_hr": 0, "estimated": 0, "no_hr": 0, "left_out": 0})
    kinds = {"samples": "with_hr", "average": "estimated", "no heart rate": "no_hr", "left out": "left_out"}
    for s in scored:
        d = load[s["start"][:10]]
        d["effort"] += s["points"] or 0
        d[kinds[s["how"]]] += 1

    weeks = []
    for i in range(13, -1, -1):
        start = monday - timedelta(weeks=i)
        total = {"sessions": 0, "seconds": 0, "meters": 0, "effort": 0.0, "with_hr": 0, "estimated": 0, "no_hr": 0, "left_out": 0}
        for offset in range(7):
            key = (start + timedelta(days=offset)).isoformat()
            for src in (per_day.get(key), load.get(key)):
                for k, v in (src or {}).items():
                    total[k] += v
        total["effort"] = round(total["effort"])
        weeks.append({"start": start.isoformat(),
                      "end": (start + timedelta(days=6)).isoformat(),
                      "label": start.strftime("%-d %b"), **total})
    # Weeks before someone's first workout aren't weeks off.
    first = min((s["start"][:10] for s in everything), default="9999")
    weeks = [w for w in weeks if w["end"] >= first]

    def total(start: date | None = None, end: date | None = None) -> dict:
        out = {"sessions": 0, "seconds": 0, "meters": 0, "calories": None}        # None: nothing recorded any
        for s in scored:
            if (start is None or s["start"][:10] >= start.isoformat()) and (end is None or s["start"][:10] <= end.isoformat()):
                out["sessions"] += 1
                out["seconds"] += s["counted_s"]
                if s["included"]:
                    out["meters"] += s["meters"] or 0
                    if s["calories"]:
                        out["calories"] = (out["calories"] or 0) + s["calories"]
        return out

    def mix(rows: list[dict]) -> list:
        out: dict[str, dict] = {}
        for s in rows:
            m = out.setdefault(s["type"] or "other", {"type": s["type"] or "other", "sessions": 0, "seconds": 0, "meters": 0})
            m["sessions"] += 1
            m["seconds"] += s["counted_s"]
            m["meters"] += (s["meters"] or 0) if s["included"] else 0
        return sorted(out.values(), key=lambda m: -m["seconds"])[:8]

    prev_monday = monday - timedelta(weeks=1)
    last_90 = (today - timedelta(days=89)).isoformat()

    return {
        "per_day": per_day, "streak": streak, "weeks": weeks,
        "max_hr": max_heart_rates(conn),
        "this_week": total(monday),
        "last_week": total(prev_monday, monday - timedelta(days=1)),
        # The fair comparison part-way through a week: last week up to the same weekday.
        "last_week_so_far": total(prev_monday, today - timedelta(days=7)),
        "last_7": total(today - timedelta(days=6)), "last_28": total(today - timedelta(days=27)),
        "mix_90": mix([s for s in scored if s["start"][:10] >= last_90]), "mix_all": mix(everything),
    }


# ----------------------------------------------------------------- inferences
# Each one is a published method applied to your own data, explained where it
# is shown. Descriptive, never diagnostic.

REFERENCES = {
    "steps": [{"from": 6000, "to": 10000, "label": "6–10k: where the mortality benefit levels off (Paluch 2022)"}],
    "hk.WalkingSpeed": [{"value": 1.0, "label": "1.0 m/s"}, {"value": 0.6, "label": "0.6 m/s: risk rises quickly below (Studenski 2011)"}],
    "hk.HeadphoneAudioExposure": [{"value": 80, "label": "80 dB: WHO safe-listening level (40 h/week)"}],
    "hk.EnvironmentalAudioExposure": [{"value": 80, "label": "80 dB: WHO safe-listening level (40 h/week)"}],
    "hk.HeartRateRecoveryOneMinute": [{"value": 12, "label": "12 bpm: 'abnormal' in clinical stress tests (Cole 1999)"}],
}


def _ewma(points: list[tuple[str, float]], per_day: float) -> list[dict]:
    """Exponentially smoothed trend that handles gaps between readings:
    after n days the old trend keeps (1 - per_day)^n of its weight."""
    out, trend, prev = [], None, None
    for d, v in points:
        day = date.fromisoformat(d)
        if trend is None:
            trend = v
        else:
            keep = (1 - per_day) ** max(1, (day - prev).days)
            trend = keep * trend + (1 - keep) * v
        prev = day
        out.append({"date": d, "value": round(trend, 3)})
    return out


def hrv_weekly(series: list[tuple[str, float]], min_n: int = 3) -> list[dict]:
    """Monday-to-Sunday HRV: the average (geometric, from ln values) and the
    coefficient of variation of ln HRV — Plews et al.'s weekly pair. Weeks
    with fewer than min_n readings are left out."""
    weeks: dict[str, list[float]] = defaultdict(list)
    for d, v in series:
        if v > 0:
            day = date.fromisoformat(d)
            weeks[(day - timedelta(days=day.weekday())).isoformat()].append(math.log(v))
    out = []
    for wk in sorted(weeks):
        xs = weeks[wk]
        if len(xs) < min_n:
            continue
        m = sum(xs) / len(xs)
        out.append({"week": wk, "mean": round(math.exp(m), 1), "cv": round(statistics.stdev(xs) / m * 100, 2) if m else 0.0, "n": len(xs)})
    return out


def hrv_weekly_by_device(rows: list) -> list[dict]:
    """hrv_weekly, one device at a time. In the week you change device, the one
    with more readings is used (the newer one if it's a tie)."""
    weeks: dict[str, dict] = {}
    for src in dict.fromkeys(r[2] for r in rows):              # in the order each first appeared
        for w in hrv_weekly([(d, v) for d, v, s, *_ in rows if s == src]):
            if w["week"] not in weeks or w["n"] >= weeks[w["week"]]["n"]:
                weeks[w["week"]] = {**w, "src": src}
    return [weeks[k] for k in sorted(weeks)]


def metric_insights(key: str, rows: list, points: list) -> dict:
    out: dict = {"facts": []}
    shown = {p["date"] for p in points}
    series = [(d, v) for d, v, _, _ in rows]
    ref_key = key.removeprefix("field:")
    if ref_key in REFERENCES:
        out["refs"] = REFERENCES[ref_key]
    if key == "steps" and points:
        inside = sum(1 for p in points if p["value"] >= 6000)
        out["facts"].append(f"{round(inside / len(points) * 100)} % of these days reached 6,000 steps;"
                            f" {round(sum(1 for p in points if p['value'] >= 8000) / len(points) * 100)} % reached 8,000.")
    if key == "hrv" and len(series) >= 10:
        # Plews / AIS method: 7-day rolling mean of ln(HRV), judged against your
        # normal range (60-day mean ± 1 SD of daily ln values); shown in ms.
        # Windows stay within one device: Apple's HRV (SDNN) and Garmin's (RMSSD) differ.
        lnv = [(date.fromisoformat(d), math.log(v), src) for d, v, src, _ in rows if v > 0]
        trend, band = [], []
        for i, (day, _, src) in enumerate(lnv):
            week = [x for dd, x, ss in lnv[max(0, i - 14):i + 1] if (day - dd).days < 7 and ss == src]
            base = [x for dd, x, ss in lnv[max(0, i - 90):i + 1] if (day - dd).days < 60 and ss == src]
            if len(week) >= 3:
                m = sum(week) / len(week)
                cv = (statistics.stdev(week) / m * 100) if m else None
                trend.append({"date": day.isoformat(), "src": src, "value": round(math.exp(m), 1), "cv": round(cv, 1) if cv else None, "n": len(week)})
            if len(base) >= 14:
                bm, bs = sum(base) / len(base), statistics.stdev(base)
                band.append({"date": day.isoformat(), "src": src, "low": round(math.exp(bm - bs), 1), "high": round(math.exp(bm + bs), 1)})
        out["trend"] = {"label": "7-day rolling average", "points": [t for t in trend if t["date"] in shown],
                        "band": [b for b in band if b["date"] in shown], "band_label": "normal range (60 days)",
                        "note": "Averaged on a log scale over 7 days (at least 3 readings), against your normal range — "
                                "because single mornings are noisy. The 7-day average follows sports-science guidance written for "
                                "RMSSD (Plews; AIS guide). Garmin records RMSSD overnight; Apple records SDNN, which that guidance "
                                "doesn't cover. The shaded band (±1 SD) is this app's choice, not a published threshold."}
        out["weekly"] = hrv_weekly_by_device(rows)
        if trend:
            last = trend[-1]
            out["facts"].append(f"Latest 7-day average {last['value']} ms from {last['n']} readings"
                                + (f"; day-to-day variation {last['cv']} %." if last.get('cv') is not None else "."))
    if key == "resting_hr" and len(series) >= 20:
        # Flag days well above your own recent baseline. Mishra et al. 2020 looked at
        # unusually high resting heart rate; 2 SD over six weeks is our own rule.
        flags = []
        srcs = [r[2] for r in rows]
        for i, (d, v) in enumerate(series):
            day = date.fromisoformat(d)
            prior = [x for j, (dd, x) in enumerate(series[max(0, i - 60):i], start=max(0, i - 60))
                     if 0 < (day - date.fromisoformat(dd)).days <= 42 and srcs[j] == srcs[i]]
            if len(prior) >= 14:
                m, sd = sum(prior) / len(prior), statistics.stdev(prior)
                if sd and v > m + 2 * sd:
                    flags.append({"date": d, "value": v, "baseline": round(m, 1), "above": round(v - m, 1)})
        out["flags"] = [f for f in flags if f["date"] in shown]
        out["flags_note"] = ("Days more than 2 SD above your previous six weeks: this app's own rule, inspired by "
                             "Mishra 2020 but not tested there. Illness, alcohol, heat, poor sleep, "
                             "travel or a hard session the day before can all do this; it's a nudge to notice, not a diagnosis.")
    if key == "weight" and len(series) >= 3:
        tr = _ewma(series, 0.1)
        out["trend"] = {"label": "trend", "points": [t for t in tr if t["date"] in shown], "band": [],
                        "note": "Exponentially smoothed (10 % per day, as in The Hacker's Diet) so day-to-day water "
                                "swings don't hide the real direction."}
        recent = [t for t in tr if (date.fromisoformat(tr[-1]["date"]) - date.fromisoformat(t["date"])).days <= 28]
        if len(recent) >= 2:
            span = (date.fromisoformat(recent[-1]["date"]) - date.fromisoformat(recent[0]["date"])).days or 1
            rate = (recent[-1]["value"] - recent[0]["value"]) / span * 7
            out["facts"].append(f"Trend {rate:+.2f} kg per week over the last {span} days — roughly "
                                f"{rate * 7700 / 7:+.0f} kcal a day of energy balance (≈ 7,700 kcal per kg).")
    if key == "field:hk.HeartRateRecoveryOneMinute" and len(series) >= 3:
        # Readings come after workouts, so they're irregular: average the last
        # five readings rather than a calendar window.
        tr = [{"date": d, "value": round(sum(v for _, v in series[max(0, i - 4):i + 1]) / len(series[max(0, i - 4):i + 1]), 1)}
              for i, (d, _) in enumerate(series)]
        out["trend"] = {"label": "average of last 5 readings", "points": [t for t in tr if t["date"] in shown], "band": [],
                        "note": "Readings only come after workouts, so this averages the last five instead of a set number of days."}
        last = date.fromisoformat(series[-1][0])
        recent = [v for d, v in series if (last - date.fromisoformat(d)).days < 30]
        prior = [v for d, v in series if 30 <= (last - date.fromisoformat(d)).days < 120]
        low = sum(1 for _, v in series if v <= 12)
        fact = f"Your heart rate drops about {sum(recent) / len(recent):.0f} bpm in the first minute after exercise ({len(recent)} readings in the last 30 days"
        fact += f"; {sum(prior) / len(prior):.0f} bpm in the 90 days before)." if len(prior) >= 3 else ")."
        out["facts"].append(fact)
        out["facts"].append(("None of your readings" if not low else f"{low} of {len(series)} readings") +
                            " were 12 bpm or less, which is 'abnormal' in clinical exercise tests (Cole 1999). Those tests stop at"
                            " peak effort; the watch measures after ordinary workouts, so treat the comparison loosely. Faster recovery"
                            " usually tracks better fitness.")
    if key == "exercise_minutes" and rows:
        out["facts"].append("Apple and Garmin each decide what counts as an active minute in their own way, so your usual "
                            "range and comparisons only use the device that took the latest reading.")
    if key == "vo2max" and series:
        v = series[-1][1]
        out["facts"].append(f"{v:.1f} ml/kg/min is {v / 3.5:.1f} METs. In large cohort studies each extra MET of fitness "
                            "went with roughly 11–17 % lower all-cause mortality (Lang 2024 overview).")
    return out


def training_load(conn, days: int = 180, sport: str | None = None) -> dict:
    """Long-term load (42-day), short-term load (7-day) and balance from daily
    effort, for one sport or all of them. A simplified form of Banister's model,
    not fitted to the person. Worked out on the whole history, then cut to
    `days`, so changing the period never changes a day's value."""
    every = scored_sessions(conn)
    scored = [s for s in every if sport in (None, s["sport"])]
    limits = max_heart_rates(conn)
    series = training.load_series(training.daily_points(scored), local_today(), (sport,) if sport else training.SPORTS)
    if not series:
        return {"found": False, "sport": sport, "coverage": training.coverage(scored), "max_hr": limits}
    shown = series[-days:]
    recent = [s for s in scored if s["start"][:10] >= shown[0]["date"]]
    building = [b for b in training.building(scored) if b["until"] >= shown[0]["date"]]
    kinds: dict[str, float] = defaultdict(float)          # what's in Other
    for s in recent:
        if s["sport"] == "other" and s["points"]:
            kinds[s["type"] or "other"] += s["points"]
    return {"found": True, "sport": sport, "series": shown, "coverage": training.coverage(recent),
            "building": building, "max_hr": {k: v for k, v in limits.items() if sport in (None, k)},
            "other_types": [{"type": k, "points": round(v)} for k, v in sorted(kinds.items(), key=lambda x: -x[1])],
            "flagged": [session_summary(s) for s in recent if s["flag"] or s["choice"]],
            "note": "Effort is minutes in each heart-rate zone (50, 60, 70, 80 and 90 % of maximum) × the zone number "
                    "(Edwards). Long-term load is its 42-day weighted average, short-term load the 7-day one, and "
                    "balance is yesterday's long-term minus yesterday's short-term load, so it shows how fresh you were "
                    "before today. Other apps call these fitness, fatigue and form. It's a simplified model based on "
                    "Banister's, with the same settings for everyone. It adds up heart-rate effort only: an hour of "
                    "running, cycling and swimming affects your body differently."}


def load_day(conn, day: str, sport: str | None = None) -> dict:
    """How one day's effort was worked out, session by session."""
    sessions = [session_summary(s) for s in scored_sessions(conn, day)
                if s["start"][:10] == day and sport in (None, s["sport"])]
    return {"date": day, "sport": sport, "sessions": sessions, "points": round(sum(s["points"] or 0 for s in sessions), 1)}


def efficiency_trend(conn) -> list[dict]:
    """Efficiency and decoupling for each outdoor run, worked out as they are in
    Trends. Either can be missing: decoupling needs a longer, steadier run."""
    ctx = training_context(conn, "running")
    out = []
    for s in ctx.sessions:
        if s["included"] and s["analysed"] and running_mod.good_track(s):
            grid = ctx.grid(s["id"])
            ef = running_mod.efficiency(grid)
            if ef is not None:
                out.append({"id": s["id"], "start": s["start"], "ef": ef, "decoupling": running_mod.decoupling(grid)})
    return out


def correlate(conn, a: str, b: str, lag: int) -> dict:
    """Pairs two daily series (b shifted by `lag` days) and reports Spearman's
    rank correlation — an association, not a cause."""
    if a not in SERIES or b not in SERIES:
        return {"error": "unknown metric"}
    # One device each, choosing the two that share the most days, so a change of
    # device can't look like a relationship. Unfinished days are left out.
    def by_device(key):
        out: dict[str, dict] = defaultdict(dict)
        for d, v, src, _ in finished(_combined(conn, SERIES[key]), SERIES[key]):
            out[src][d] = v
        return out

    pairs, sources = [], (None, None)
    for (src_a, sa), (src_b, sb) in itertools.product(by_device(a).items(), by_device(b).items()):
        found = [{"date": d, "a": v, "b": sb[_shift(d, lag)]} for d, v in sa.items() if _shift(d, lag) in sb]
        if len(found) > len(pairs):
            pairs, sources = found, (src_a, src_b)

    def ranks(xs):
        order = sorted(range(len(xs)), key=xs.__getitem__)
        r = [0.0] * len(xs)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r
    rho = None
    if len(pairs) >= 10:
        ra, rb = ranks([p["a"] for p in pairs]), ranks([p["b"] for p in pairs])
        ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
        num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
        den = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))
        rho = round(num / den, 3) if den else None
    ci = None
    if rho is not None:
        # Approximate 95 % interval (Fisher's z, with Fieller's adjustment for
        # Spearman). Nearby days aren't independent, so the truth is less certain.
        z, half = math.atanh(max(-.9999, min(.9999, rho))), 1.96 * math.sqrt(1.06 / (len(pairs) - 3))
        ci = [round(math.tanh(z - half), 2), round(math.tanh(z + half), 2)]
    strength = (None if rho is None else "no clear" if abs(rho) < .1 or ci[0] <= 0 <= ci[1]
                else "a weak" if abs(rho) < .3 else "a moderate" if abs(rho) < .5 else "a strong")
    return {"a": a, "b": b, "lag": lag, "n": len(pairs), "rho": rho, "ci": ci, "strength": strength,
            "a_source": sources[0], "b_source": sources[1],
            "a_label": SERIES[a]["label"], "b_label": SERIES[b]["label"],
            "a_unit": SERIES[a]["unit"], "b_unit": SERIES[b]["unit"], "pairs": pairs[-730:]}


# ----------------------------------------------------------------- group pages

GROUPS = {
    "mobility": {"title": "Mobility", "intro": "How you walk, measured by your iPhone and Watch as you move about. Slow changes over months matter more than any single day.",
                 "fields": [
        ("hk.WalkingSpeed", "Walking speed", "m/s", "higher", "In a study of 34,485 adults over 65, each extra 0.1 m/s went with about 12 % lower mortality (Studenski 2011).",
         [{"value": 1.0, "label": "1.0 m/s"}, {"value": 0.6, "label": "0.6 m/s"}]),
        ("hk.WalkingStepLength", "Step length", "cm", "higher", "Shorter steps over time can be an early sign of reduced mobility.", []),
        ("hk.WalkingDoubleSupportPercentage", "Double support", "%", "lower", "Share of each stride with both feet on the ground; rising values go with less stability and more fear of falling (Apple).", []),
        ("hk.WalkingAsymmetryPercentage", "Walking asymmetry", "%", "lower", "How unevenly your left and right steps are timed; often rises after a one-sided injury (Apple).", []),
        ("hk.AppleWalkingSteadiness", "Walking steadiness", "%", "higher", "Apple's 12-month fall-risk estimate from speed, step length, double support and asymmetry.", []),
        ("hk.StairAscentSpeed", "Stair speed up", "m/s", "higher", "Vertical speed climbing stairs — a strength and fitness signal.", []),
        ("hk.StairDescentSpeed", "Stair speed down", "m/s", "higher", "Vertical speed going down stairs — a balance and confidence signal.", []),
        ("hk.SixMinuteWalkTestDistance", "Six-minute walk", "m", "higher", "Apple's estimate of how far you could walk in six minutes on flat ground.", []),
    ]},
    "nutrition": {"title": "Nutrition", "intro": "What you logged eating. Only days with a log are counted, so averages describe logged days, not every day.",
                  "fields": [
        ("hk.DietaryEnergyConsumed", "Energy eaten", "kcal", None, "", []),
        ("hk.DietaryProtein", "Protein", "g", None, "", []), ("hk.DietaryCarbohydrates", "Carbohydrates", "g", None, "", []),
        ("hk.DietaryFatTotal", "Fat", "g", None, "", []), ("hk.DietaryFatSaturated", "Saturated fat", "g", None, "", []),
        ("hk.DietaryFatMonounsaturated", "Monounsaturated fat", "g", None, "", []), ("hk.DietaryFatPolyunsaturated", "Polyunsaturated fat", "g", None, "", []),
        ("hk.DietaryFiber", "Fibre", "g", None, "", []), ("hk.DietarySugar", "Sugar", "g", None, "", []),
        ("hk.DietarySodium", "Sodium", "mg", None, "", []), ("hk.DietaryCholesterol", "Cholesterol", "mg", None, "", []),
        ("hk.DietaryPotassium", "Potassium", "mg", None, "", []), ("hk.DietaryCalcium", "Calcium", "mg", None, "", []),
        ("hk.DietaryIron", "Iron", "mg", None, "", []), ("hk.DietaryVitaminC", "Vitamin C", "mg", None, "", []),
    ]},
    "hearing": {"title": "Hearing", "intro": "Sound levels your iPhone and Watch measured. The WHO's safe-listening guide is 80 dB for 40 hours a week; every 3 dB louder halves the safe time.",
                "fields": [
        ("hk.HeadphoneAudioExposure", "Headphone level", "dB", "lower", "Average level while listening through headphones.", [{"value": 80, "label": "80 dB WHO"}]),
        ("hk.HeadphoneAudioExposure.hours", "Headphone time", "h", None, "Hours of listening logged per day.", []),
        ("hk.EnvironmentalAudioExposure", "Environment level", "dB", "lower", "Average sound around you, measured by the Watch.", [{"value": 80, "label": "80 dB"}]),
        ("hk.EnvironmentalAudioExposure.hours", "Environment time", "h", None, "Hours the Watch measured surrounding sound.", []),
        ("hk.AudioExposureEvent.count", "Loud alerts", "events", "lower", "Times the Watch warned about loud surroundings.", []),
    ]},
}


def _field_series(conn, field: str) -> list[tuple[str, float]]:
    return conn.execute("SELECT date_key, value_num FROM daily_metrics WHERE field = ? AND metric = 'apple_health'"
                        " AND value_num IS NOT NULL AND length(date_key) = 10 ORDER BY date_key", (field,)).fetchall()


def group_summary(conn) -> dict:
    """Days with any data per group, so the Data tab can leave out empty ones."""
    out: dict = {}
    for name, g in GROUPS.items():
        fields = [f[0] for f in g["fields"]]
        q = ",".join("?" * len(fields))
        out[name] = conn.execute(f"SELECT COUNT(DISTINCT date_key) FROM daily_metrics WHERE metric = 'apple_health'"
                                 f" AND value_num IS NOT NULL AND length(date_key) = 10 AND field IN ({q})", fields).fetchone()[0]
    return {"groups": out, "garmin": garmin_mod.topic_summary(conn)}


def group_detail(conn, name: str) -> dict:
    if name.startswith("garmin."):
        return garmin_mod.topic_detail(conn, name.removeprefix("garmin."), local_today()) or {"error": "unknown group"}
    g = GROUPS.get(name)
    if not g:
        return {"error": "unknown group"}
    today = local_today()
    cut30, cut120 = (today - timedelta(days=30)).isoformat(), (today - timedelta(days=120)).isoformat()
    cards = []
    for field, label, unit, better, note, refs in g["fields"]:
        rows = _field_series(conn, field)
        if not rows:
            continue
        months: dict[str, list] = defaultdict(list)
        for d, v in rows:
            months[d[:7]].append(v)
        recent = [v for d, v in rows if d >= cut30]
        prior = [v for d, v in rows if cut120 <= d < cut30]
        change = None
        if len(recent) >= 5 and len(prior) >= 10:
            a, b = sum(recent) / len(recent), sum(prior) / len(prior)
            change = {"recent": round(a, 2), "prior": round(b, 2), "pct": round((a - b) / b * 100, 1) if b else None,
                      "favourable": None if not better or not b or a == b else ((a > b) == (better == "higher"))}
        vals = [v for _, v in rows]
        cards.append({"field": field, "label": label, "unit": unit, "better": better, "note": note, "refs": refs,
                      "latest": rows[-1][1], "latest_date": rows[-1][0], "days": len(rows), "first": rows[0][0],
                      "mean": round(sum(vals) / len(vals), 2), "min": min(vals), "max": max(vals), "change": change,
                      "points": [{"date": d, "value": round(v, 3)} for d, v in rows if d >= (today - timedelta(days=365)).isoformat()],
                      "monthly": [{"month": m, "value": round(sum(v) / len(v), 3), "days": len(v)} for m, v in sorted(months.items())]})
    out = {"name": name, "title": g["title"], "intro": g["intro"], "cards": cards}
    if name == "nutrition":
        out.update(_nutrition_extras(conn))
    if name == "hearing":
        out.update(_hearing_extras(conn))
    return out


def _nutrition_extras(conn) -> dict:
    """Macro split per logged day (protein 4, carbs 4, fat 9 kcal/g) and
    energy eaten against energy burned on days that have both."""
    by = {f: dict(_field_series(conn, f)) for f in ("hk.DietaryProtein", "hk.DietaryCarbohydrates", "hk.DietaryFatTotal", "hk.DietaryEnergyConsumed")}
    days = sorted(set(by["hk.DietaryProtein"]) | set(by["hk.DietaryCarbohydrates"]) | set(by["hk.DietaryFatTotal"]))
    macros = []
    for d in days:
        p, c, f = (by["hk.DietaryProtein"].get(d) or 0) * 4, (by["hk.DietaryCarbohydrates"].get(d) or 0) * 4, (by["hk.DietaryFatTotal"].get(d) or 0) * 9
        tot = p + c + f
        if tot > 0:
            macros.append({"date": d, "protein": round(p), "carbs": round(c), "fat": round(f), "kcal": round(tot),
                           "logged": by["hk.DietaryEnergyConsumed"].get(d)})
    burned = {d: v for d, v, _, _ in _combined(conn, SERIES["total_energy"])}
    balance = [{"date": d, "eaten": round(v), "burned": round(burned[d]), "diff": round(v - burned[d])}
               for d, v in sorted(by["hk.DietaryEnergyConsumed"].items()) if d in burned and v > 0]
    avg = (lambda k: round(sum(m[k] for m in macros) / sum(m["kcal"] for m in macros) * 100)) if macros else None
    return {"macros": macros, "balance": balance,
            "split": {"protein": avg("protein"), "carbs": avg("carbs"), "fat": avg("fat")} if macros else None}


def _hearing_extras(conn) -> dict:
    """Weekly share of the WHO allowance (80 dB for 40 h), Monday to Sunday."""
    weeks: dict[str, dict] = defaultdict(lambda: {"headphone": 0.0, "environment": 0.0})
    for key, field in (("headphone", "hk.HeadphoneAudioExposure.dose"), ("environment", "hk.EnvironmentalAudioExposure.dose")):
        for d, v in _field_series(conn, field):
            day = date.fromisoformat(d)
            weeks[(day - timedelta(days=day.weekday())).isoformat()][key] += v
    rows = [{"week": w, "headphone": round(v["headphone"], 1), "environment": round(v["environment"], 1)}
            for w, v in sorted(weeks.items())]
    last = rows[-52:]
    head_last = max((r["week"] for r in rows if r["headphone"] > 0), default=None)
    return {"dose_weeks": last, "weeks_over": sum(1 for r in last if r["headphone"] > 100),
            "weeks_over_env": sum(1 for r in last if r["environment"] > 100), "headphone_last_week": head_last,
            "dose_note": "Each sample's level and duration, converted to a share of the WHO weekly allowance "
                         "(equal-energy rule, 3 dB halves the time). An estimate: phone and Watch levels aren't calibrated meters."}


# ----------------------------------------------------------------- day / rhythm / sleep

HOURLY = {"steps": "totalSteps", "distance": "distanceMeters", "active_energy": "activeCalories",
          "exercise_minutes": "exerciseMinutes", "floors": "floorsClimbed", "heart_rate": "heartRate.avg"}


def _garmin_offset(payload: dict) -> int:
    """Local minus GMT, from a Garmin daily payload's paired timestamps."""
    for a, b in (("startTimestampLocal", "startTimestampGMT"), ("calendarDateLocal", None)):
        if b and payload.get(a) and payload.get(b):
            try:
                return int((datetime.fromisoformat(payload[a][:19]) -
                            datetime.fromisoformat(payload[b][:19])).total_seconds())
            except ValueError:
                pass
    return 0


def day_detail(conn, day: str) -> dict:
    """One day, hour by hour: movement, heart rate, workouts and sleep either side."""
    out = {"date": day, "hourly": {}, "intraday": {}, "totals": {}}
    if has_table(conn, "hourly_metrics"):
        for field, hour, value in conn.execute(
                "SELECT field, hour, value FROM hourly_metrics WHERE date_key = ?", (day,)):
            out["hourly"].setdefault(field, [None] * 24)[hour] = value
    for key, spec in SERIES.items():
        rows = {r[0]: r for r in _combined(conn, spec)}
        if day in rows:
            out["totals"][key] = {"value": rows[day][1], "source": rows[day][2],
                                  "label": spec["label"], "unit": spec["unit"]}
    out["workouts"] = activity_detail(conn, "all", None, False, day, day).get("items", [])
    # Garmin intraday timelines (minutes after local midnight). Some endpoints
    # store one day per row, others a multi-day list — find this day in either.
    def garmin_day(metric):
        for (payload,) in conn.execute(
                "SELECT payload FROM raw_json WHERE metric = ? AND (date_key = ? OR"
                " (date_key LIKE '%..%' AND substr(date_key, 1, 10) <= ? AND substr(date_key, -10) >= ?))"
                " ORDER BY fetched_at DESC", (metric, day, day, day)):
            try:
                pl = json.loads(payload)
            except ValueError:
                continue
            for item in (pl if isinstance(pl, list) else [pl]):
                if isinstance(item, dict) and (item.get("calendarDate") or item.get("date")) == day:
                    return item
        return None
    midnight = datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()
    for metric, key in (("heart_rate", "heartRateValues"), ("body_battery", "bodyBatteryValuesArray")):
        item = garmin_day(metric)
        arr = (item or {}).get(key) or []
        off = _garmin_offset(item or {})
        pts = [{"m": round((p[0] / 1000 + off - midnight) / 60), "v": p[1]}
               for p in arr if isinstance(p, list) and len(p) > 1 and isinstance(p[1], (int, float)) and p[1] >= 0]
        if len(pts) > 2:
            out["intraday"][metric] = pts
    st = garmin_day("stress")
    vals = (st or {}).get("values") or {}
    if any(vals.get(k) for k in ("restStressDuration", "lowStressDuration", "mediumStressDuration", "highStressDuration")):
        out["stress_breakdown"] = {k.replace("StressDuration", ""): vals.get(k) or 0
                                   for k in ("restStressDuration", "lowStressDuration",
                                             "mediumStressDuration", "highStressDuration")}
        out["stress_breakdown"]["overall"] = vals.get("overallStressLevel")
    out["sleep"] = {"last_night": _nights(conn, day, day), "tonight": _nights(conn, _shift(day, 1), _shift(day, 1))}
    near = conn.execute(
        "SELECT (SELECT MAX(date_key) FROM daily_metrics WHERE date_key < ? AND length(date_key) = 10),"
        " (SELECT MIN(date_key) FROM daily_metrics WHERE date_key > ? AND length(date_key) = 10)",
        (day, day)).fetchone()
    out["prev"], out["next"] = near
    return out


def _is_day(text: str) -> bool:
    """A real date as YYYY-MM-DD, with a day either side of it."""
    try:
        _shift(text, -1), _shift(text, 1)
    except (ValueError, OverflowError):
        return False
    return re.fullmatch(r"\d{4}-\d{2}-\d{2}", text, re.ASCII) is not None


def _shift(day: str, n: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def rhythm(conn, name: str, days: int | None) -> dict:
    """Average by hour of day x weekday — when in the week and day this happens."""
    field = HOURLY.get(name)
    if not field or not has_table(conn, "hourly_metrics"):
        return {"found": False}
    since = (local_today() - timedelta(days=days or 90)).isoformat()
    rows = conn.execute("SELECT date_key, hour, value FROM hourly_metrics WHERE field = ? AND date_key >= ?",
                        (field, since)).fetchall()
    if not rows:
        return {"found": False}
    days_seen = {r[0] for r in rows}
    cells = [[[] for _ in range(24)] for _ in range(7)]
    for d, h, v in rows:
        cells[date.fromisoformat(d).weekday()][h].append(v)
    # Counters: average over every day that had data (an hour with nothing = 0).
    # Heart rate: average of the hours that were measured.
    counter = name != "heart_rate"
    per_wd = [sum(1 for d in days_seen if date.fromisoformat(d).weekday() == w) or 1 for w in range(7)]
    grid = [[(sum(c) / per_wd[w] if counter else (sum(c) / len(c) if c else None))
             for c in cells[w]] for w in range(7)]
    hours = [sum((grid[w][h] or 0) for w in range(7)) / 7 if counter else
             (lambda xs: sum(xs) / len(xs) if xs else None)([grid[w][h] for w in range(7) if grid[w][h] is not None])
             for h in range(24)]
    return {"found": True, "field": name, "days": len(days_seen), "since": since,
            "grid": [[round(v, 1) if v is not None else None for v in row] for row in grid],
            "hours": [round(v, 1) if v is not None else None for v in hours], "counter": counter}


def _nights(conn, start: str, end: str) -> list[dict]:
    """Sleep nights between two dates (a night belongs to the morning it ends)."""
    if not has_table(conn, "sleep_intervals"):
        return []
    nights: dict[str, dict] = {}
    for night, st, en, stage, off in conn.execute(
            "SELECT night, start_epoch, end_epoch, stage, tz_offset FROM sleep_intervals"
            " WHERE night BETWEEN ? AND ? ORDER BY start_epoch", (start, end)):
        n = nights.setdefault(night, {"night": night, "segments": [], "offset": off or 0})
        # minutes relative to 18:00 local the evening before the night's date
        anchor = datetime.fromisoformat(night).replace(tzinfo=timezone.utc).timestamp() - 6 * 3600
        n["segments"].append({"stage": stage, "from": round((st + (off or 0) - anchor) / 60, 1),
                              "to": round((en + (off or 0) - anchor) / 60, 1)})
    out = []
    for n in nights.values():
        segs = n["segments"]
        asleep = [x for x in segs if x["stage"].startswith("Asleep")]
        bed, wake = min(x["from"] for x in segs), max(x["to"] for x in segs)
        mins_asleep = _covered(asleep) if asleep else None
        out.append({"night": n["night"], "bed": bed, "wake": wake, "in_bed_min": round(_covered(segs)),
                    "asleep_min": round(mins_asleep) if mins_asleep is not None else None,
                    "stages": sorted({x["stage"] for x in segs}),
                    "segments": segs, "source": "stages" if any(x["stage"] != "InBed" for x in segs) else "in bed"})
    return sorted(out, key=lambda x: x["night"])


def _covered(segs: list[dict]) -> float:
    """Minutes covered by possibly overlapping segments."""
    total, end = 0.0, None
    for x in sorted(segs, key=lambda x: x["from"]):
        a, b = x["from"], x["to"]
        if end is not None and a < end:
            a = end
        if b > a:
            total += b - a
            end = b if end is None else max(end, b)
    return total


def sleep_regularity(nights: list[dict]) -> dict | None:
    """Sleep Regularity Index (Phillips et al. 2017): the chance of being in the
    same state (asleep or awake) at two moments 24 h apart, scaled -100..100.
    Uses minute-by-minute state from each night's intervals; only pairs of
    consecutive nights that both have data count. Lying awake isn't sleep. If
    the nights only have time in bed, "basis" says so: that shows how regular
    your bedtimes are, not your sleep."""
    by_night = {n["night"]: n for n in nights}

    def state(n) -> tuple[str, list[bool]]:
        asleep = [x for x in n["segments"] if x.get("stage", "Asleep").startswith("Asleep")]
        minutes = [False] * 1440   # 18:00 -> 18:00, minute by minute
        for sgm in asleep or n["segments"]:
            for m in range(max(0, int(sgm["from"])), min(1440, int(sgm["to"]))):
                minutes[m] = True
        return ("asleep" if asleep else "in bed"), minutes

    tally = {"asleep": [0, 0], "in bed": [0, 0]}      # [minutes that agree, pairs of nights]
    for n in nights:
        nxt = by_night.get(_shift(n["night"], 1))
        if not nxt:
            continue
        (kind, a), (kind_next, b) = state(n), state(nxt)
        if kind == kind_next:                         # time asleep and time in bed aren't comparable
            tally[kind][0] += sum(x == y for x, y in zip(a, b))
            tally[kind][1] += 1
    for kind, (agree, pairs) in tally.items():        # real sleep first
        if pairs >= 5:
            out = {"sri": round(-100 + 200 * agree / (pairs * 1440), 1), "pairs": pairs}
            return out if kind == "asleep" else {**out, "basis": "in bed"}
    return None


GARMIN_STAGES = {"deep": "deepSleepSeconds", "light": "lightSleepSeconds", "rem": "remSleepSeconds", "awake": "awakeSleepSeconds"}
APPLE_STAGES = {"deep": "AsleepDeep", "light": "AsleepCore", "rem": "AsleepREM", "awake": "Awake"}


def stage_nights(conn) -> list[dict]:
    """Minutes in each sleep stage per night. Garmin only sends per-night
    totals; Apple Watch sends the timeline, so those nights also carry the
    segments for a hypnogram. Where both exist, Garmin's totals win (it's
    the current device) and Apple's timeline is dropped to avoid mixing."""
    out: dict[str, dict] = {}
    if has_table(conn, "sleep_intervals"):
        for n in _nights(conn, "0000-01-01", "9999-12-31"):
            segs = [x for x in n["segments"] if x["stage"] in APPLE_STAGES.values()]
            if not any(x["stage"] != "Awake" for x in segs):
                continue
            mins = {k: round(_covered([x for x in segs if x["stage"] == v])) for k, v in APPLE_STAGES.items()}
            out[n["night"]] = {"night": n["night"], "source": "Apple Watch", **mins,
                               "segments": sorted(segs, key=lambda x: x["from"])}
    rows: dict[str, dict] = defaultdict(dict)
    for metric, d, field, v in conn.execute(
            "SELECT metric, date_key, field, value_num FROM daily_metrics WHERE metric IN ('sleep', 'sleep_summaries')"
            " AND length(date_key) = 10 AND value_num IS NOT NULL AND (field IN (?, ?, ?, ?)"
            " OR field LIKE 'sleepScores.%Percentage.optimal%') ORDER BY metric DESC",
            (*GARMIN_STAGES.values(),)):
        rows[d].setdefault(field, v)
    for d, f in rows.items():
        mins = {k: round(f.get(v, 0) / 60) for k, v in GARMIN_STAGES.items()}
        if mins["deep"] + mins["light"] + mins["rem"] <= 0:
            continue
        target = {k: [f.get(f"sleepScores.{k}Percentage.optimalStart"), f.get(f"sleepScores.{k}Percentage.optimalEnd")]
                  for k in ("deep", "light", "rem")}
        out[d] = {"night": d, "source": "Garmin", **mins, "segments": None,
                  "target": {k: v for k, v in target.items() if None not in v} or None}
    return [out[k] for k in sorted(out)]


def sleep_detail(conn, days: int | None) -> dict:
    end = local_today().isoformat()
    start = (local_today() - timedelta(days=days or 90)).isoformat() if days else "0000-01-01"
    nights = _nights(conn, start, end)
    if not nights:
        return {"found": False}
    def stats(xs):
        xs = [x for x in xs if x is not None]
        if len(xs) < 2:
            return None
        m = sum(xs) / len(xs)
        return {"mean": round(m, 1), "sd": round((sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5, 1)}
    # Regularity month by month, so its trend is visible.
    months: dict[str, list] = defaultdict(list)
    for n in nights:
        months[n["night"][:7]].append(n)
    sri_months = [{"month": k, **r} for k, v in sorted(months.items()) if (r := sleep_regularity(v))]
    return {"found": True, "nights": nights[-120:], "count": len(nights),
            "first": nights[0]["night"], "last": nights[-1]["night"],
            "bed": stats([n["bed"] for n in nights[-60:]]), "wake": stats([n["wake"] for n in nights[-60:]]),
            "midpoint": stats([(n["bed"] + n["wake"]) / 2 for n in nights[-60:]]),
            "in_bed": stats([n["in_bed_min"] for n in nights[-60:]]),
            "regularity": sleep_regularity(nights[-60:]), "regularity_months": sri_months,
            "has_stages": any(n["source"] == "stages" for n in nights),
            "stage_nights": stage_nights(conn)[-60:]}


# Week recap: fixed rules over your own numbers. "Usual" is the median of the
# previous 8 weeks that have enough data, so one odd week doesn't move it.
WEEK_METRICS = [  # key, how a week is summarised
    ("steps", "per_day"), ("distance", "per_day"), ("active_energy", "per_day"), ("exercise_minutes", "per_day"),
    ("sleep_seconds", "mean"), ("hrv", "mean"), ("resting_hr", "mean"), ("walking_hr", "mean"), ("weight", "mean"),
]


def _week_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _week_value(vals: list[float], how: str) -> float | None:
    need = 3 if how == "per_day" else 2
    if len(vals) < need:
        return None
    return sum(vals) / len(vals)


def week_detail(conn, start: str | None) -> dict:
    today = local_today()
    try:
        monday = _week_of(date.fromisoformat(start)) if start else _week_of(today) - timedelta(days=7)
        _shift(monday.isoformat(), -366), _shift(monday.isoformat(), 366)   # room for the weeks around it
    except (ValueError, OverflowError):
        return {"error": "bad date"}
    sunday = monday + timedelta(days=6)
    days = [(monday + timedelta(days=i)).isoformat() for i in range(7)]
    metrics, sentences = [], []
    for key, how in WEEK_METRICS:
        spec = SERIES[key]
        rows = _combined(conn, spec)
        here = Counter(src for d, _, src, _ in rows if d in days)
        if here:                       # the usual week comes from the same device as this one
            main = here.most_common(1)[0][0]
            rows = [r for r in rows if r[2] == main]
        by_day = {d: v for d, v, *_ in rows}
        this = [by_day[d] for d in days if d in by_day]
        enough = _week_value(this, how)            # only compared when there's enough
        value = sum(this) / len(this) if this else None
        prior = []
        for i in range(1, 9):
            wk = [(monday - timedelta(days=7 * i - j)).isoformat() for j in range(7)]
            v = _week_value([by_day[d] for d in wk if d in by_day], how)
            if v is not None:
                prior.append(v)
        usual = statistics.median(prior) if len(prior) >= 3 else None
        pct = round((enough - usual) / usual * 100, 1) if enough is not None and usual else None
        better = None if pct is None or abs(pct) < 5 or key == "weight" else ((pct > 0) != bool(spec.get("lower_better")))
        if not this:
            continue
        metrics.append({"key": key, "label": spec["label"], "unit": spec.get("unit", ""), "how": how,
                        "value": round(value, 2) if value is not None else None, "days": len(this),
                        "total": round(sum(this), 1) if how == "per_day" else None,
                        "usual": round(usual, 2) if usual is not None else None, "usual_weeks": len(prior),
                        "pct": pct, "favourable": better, "daily": [by_day.get(d) for d in days]})
    # Workouts in the week (duplicates already merged; the device name is left out).
    workouts = []
    for r in conn.execute(f"SELECT {WORKOUT_COLS} FROM activities WHERE duplicate_of IS NULL"
                          " AND substr(start_time_local, 1, 10) BETWEEN ? AND ? ORDER BY start_time_local",
                          (days[0], days[-1])):
        w = _workout_row(r)
        workouts.append({k: w.get(k) for k in ("id", "name", "type", "start", "distance_m", "duration_s", "avg_hr", "calories")})
    counted = {s["id"]: s for s in scored_sessions(conn, days[0])}
    for w in workouts:
        s = counted.get(w["id"])
        w["left_out"] = bool(s and not s["included"])
        w["counted_s"] = s["counted_s"] if s else w["duration_s"] or 0
    by_type: dict[str, dict] = {}
    for w in workouts:
        t = by_type.setdefault(w["type"] or "other", {"type": w["type"] or "other", "count": 0, "duration_s": 0.0, "distance_m": 0.0})
        t["count"] += 1
        t["duration_s"] += w["counted_s"]
        t["distance_m"] += 0 if w["left_out"] else w["distance_m"] or 0
    # Training load across the week.
    load = None
    tl = training_load(conn, max(60, (today - monday).days + 60))
    if tl.get("found"):
        pts = {p["date"]: p for p in tl["series"]}
        inside = [pts[d] for d in days if d in pts]
        before = pts.get((monday - timedelta(days=1)).isoformat())
        if inside:
            load = {"effort": round(sum(p["load"] for p in inside)), "daily": [pts[d]["load"] if d in pts else None for d in days],
                    "fitness": inside[-1]["fitness"], "fatigue": inside[-1]["fatigue"], "form": inside[-1]["form"],
                    "fitness_change": round(inside[-1]["fitness"] - before["fitness"], 1) if before else None}
    # Resting-HR days well above your baseline, and the week's sleep timing.
    rhr_rows = _combined(conn, SERIES["resting_hr"])
    flags = metric_insights("resting_hr", rhr_rows, [{"date": d} for d in days]).get("flags", [])
    nights = _nights(conn, days[0], days[-1])
    sleep = None
    if nights:
        sleep = {"nights": len(nights), "bed": round(sum(n["bed"] for n in nights) / len(nights)),
                 "wake": round(sum(n["wake"] for n in nights) / len(nights)),
                 "bed_spread": round(max(n["bed"] for n in nights) - min(n["bed"] for n in nights))}
    # Sentences: the biggest moves first, then the standout days.
    words = {"steps": ("Steps", " a day", lambda v: f"{v:,.0f}"), "distance": ("Distance", " km a day", lambda v: f"{v / 1000:.1f}"),
             "active_energy": ("Active energy", " kcal a day", lambda v: f"{v:,.0f}"),
             "exercise_minutes": ("Active minutes", " a day", lambda v: f"{v:.0f}"),
             "sleep_seconds": ("Sleep", " a night", lambda v: f"{int(v // 3600)}h {int(v % 3600 // 60):02d}m"),
             "hrv": ("HRV", " ms", lambda v: f"{v:.0f}"), "resting_hr": ("Resting heart rate", " bpm", lambda v: f"{v:.0f}"),
             "walking_hr": ("Walking heart rate", " bpm", lambda v: f"{v:.0f}")}
    for m in sorted([m for m in metrics if m["pct"] is not None and abs(m["pct"]) >= 10 and m["key"] in words],
                    key=lambda m: -abs(m["pct"]))[:4]:
        name, unit, f = words[m["key"]]
        side = "above" if m["pct"] > 0 else "below"
        sentences.append({"text": f"{name} averaged {f(m['value'])}{unit}, {abs(m['pct']):.0f} % {side} your usual {f(m['usual'])}.",
                          "favourable": m["favourable"], "metric": m["key"]})
    pct = {m["key"]: m["pct"] for m in metrics if m["pct"] is not None}
    if pct.get("hrv", 0) <= -10 and pct.get("resting_hr", 0) >= 5:
        sentences.append({"text": "Lower HRV together with a higher resting heart rate often goes with short or poor sleep, illness, "
                                  "alcohol, heat or a hard block of training. A pattern to notice, not a diagnosis.", "favourable": False})
    steps = next((m for m in metrics if m["key"] == "steps"), None)
    if steps and any(v for v in steps["daily"] if v):
        i = max(range(7), key=lambda i: steps["daily"][i] or 0)
        sentences.append({"text": f"Busiest day: {(monday + timedelta(days=i)).strftime('%A')}, {steps['daily'][i]:,.0f} steps.",
                          "favourable": None, "day": days[i]})
    if workouts:
        longest = max(workouts, key=lambda w: w["counted_s"])
        sentences.append({"text": f"{len(workouts)} workout{'s' if len(workouts) != 1 else ''}, {sum(w['counted_s'] for w in workouts) / 3600:.1f} h in all; "
                                  f"the longest was {pretty_type(longest['type'])} on {date.fromisoformat(longest['start'][:10]).strftime('%A')}.",
                          "favourable": None, "workout": longest["id"]})
    for fl in flags:
        sentences.append({"text": f"Resting heart rate on {date.fromisoformat(fl['date']).strftime('%A')} was {fl['above']:.0f} bpm above your recent normal.",
                          "favourable": False, "day": fl["date"]})
    has_prev = conn.execute("SELECT 1 FROM daily_metrics WHERE date_key < ? AND length(date_key) = 10 LIMIT 1", (days[0],)).fetchone()
    return {"start": days[0], "end": days[-1], "days": days, "partial": sunday >= today,
            "prev": (monday - timedelta(days=7)).isoformat() if has_prev else None,
            "next": (monday + timedelta(days=7)).isoformat() if monday + timedelta(days=7) <= today else None,
            "metrics": metrics, "sentences": sentences, "workouts": workouts, "by_type": list(by_type.values()),
            "load": load, "flags": flags, "sleep": sleep}


def pretty_type(t: str | None) -> str:
    return (t or "workout").replace("_", " ").lower()


def build_summary() -> dict:
    if not DB_PATH.exists():
        return {"exists": False}
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        # SQLite creates the file before the first schema transaction commits.
        # Keep reporting job state during that window and during legacy upgrades.
        conn.execute("BEGIN")
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
        activity_columns = {row[1] for row in conn.execute("PRAGMA table_info(activities)")}
        if not ({"raw_json", "daily_metrics", "activities", "fetch_log"} <= tables
                and {"source", "source_name", "duplicate_of"} <= activity_columns):
            return {"exists": False}

        def scalar(sql, args=()):
            row = conn.execute(sql, args).fetchone()
            return row[0] if row else None

        recent = [_with_thumb(conn, _workout_row(r)) for r in conn.execute(
            f"SELECT {WORKOUT_COLS} FROM activities WHERE duplicate_of IS NULL"
            f" ORDER BY COALESCE(start_time_local, '') DESC LIMIT 8")]
        return {
            "exists": True,
            "last_sync": scalar("SELECT MAX(fetched_at) FROM raw_json"),
            "counts": {
                "fields": scalar("SELECT COUNT(DISTINCT field) FROM daily_metrics") or 0,
                "values": scalar("SELECT COUNT(*) FROM daily_metrics") or 0,
                "activities": scalar("SELECT COUNT(*) FROM activities"
                                     " WHERE duplicate_of IS NULL") or 0,
                "duplicates": scalar("SELECT COUNT(*) FROM activities"
                                     " WHERE duplicate_of IS NOT NULL") or 0,
                "routes": scalar("SELECT COUNT(*) FROM routes WHERE n_points > 0")
                          if has_table(conn, "routes") else 0,
                "days": scalar("SELECT COUNT(DISTINCT date_key) FROM daily_metrics"
                               " WHERE length(date_key) = 10") or 0,
            },
            "date_range": {
                "first": scalar("SELECT MIN(date_key) FROM daily_metrics WHERE length(date_key)=10"),
                "last": scalar("SELECT MAX(date_key) FROM daily_metrics WHERE length(date_key)=10"),
            },
            "series": {name: pick_series(conn, spec) for name, spec in SERIES.items()},
            "rings": build_rings(conn),
            "highlights": highlights(conn),
            "training": build_training(conn),
            "units": units_in_use(conn),
            "sports": sorted({training.sport_of(r[0]) for r in conn.execute(
                "SELECT DISTINCT type FROM activities WHERE duplicate_of IS NULL")}, key=training.SPORTS.index),
            "recent": recent,
            "sources": [
                {"source": row[0], "days": row[1], "first": row[2], "last": row[3]}
                for row in conn.execute(
                    "SELECT CASE WHEN metric='apple_health' THEN 'apple_health'"
                    " ELSE 'garmin' END AS src, COUNT(DISTINCT date_key), MIN(date_key),"
                    " MAX(date_key) FROM daily_metrics WHERE length(date_key) = 10"
                    " GROUP BY src ORDER BY 2 DESC")],
            "problems": [
                {"metric": row[0], "status": row[1], "n": row[2]}
                for row in conn.execute(
                    "SELECT metric, status, COUNT(*) FROM fetch_log"
                    " WHERE status NOT IN ('ok', 'empty')"
                    " AND run_at = (SELECT MAX(run_at) FROM fetch_log)"
                    " GROUP BY metric, status ORDER BY 3 DESC LIMIT 12")],
        }
    finally:
        conn.close()


# --------------------------------------------------------------------------
# portable health export
# --------------------------------------------------------------------------

CSV_COLUMNS = ("record_type", "date", "source", "dataset", "activity_id", "field", "label", "value", "unit", "details_json")
# Only health and workout tables. The API key, sync logs, rate budget and backup
# paths aren't part of the person's health history.
EXPORT_TABLES = ("daily_metrics", "hourly_metrics", "sleep_intervals", "activities", "routes",
                 "activity_analysis", "raw_json", "field_info", "user_notes", "user_settings")
EXPORT_JSON_FIELDS = {"payload", "bounds", "thumb", "track", "series", "splits", "efforts", "hr_hist", "sensors",
                      "info", "power", "swim", "grid"}
EXPORT_WORKOUT_FIELDS = {
    "distance_m": ("Distance", "m"), "duration_s": ("Duration", "s"), "moving_duration_s": ("Moving time", "s"),
    "calories": ("Calories", "kcal"), "avg_hr": ("Average heart rate", "bpm"), "max_hr": ("Maximum heart rate", "bpm"),
    "avg_speed_mps": ("Average speed", "m/s"), "elevation_gain_m": ("Elevation gain", "m"),
    "elevation_loss_m": ("Elevation loss", "m"),
}
EXPORT_ZONE_FIELDS = {
    "sample_s": ("Paired heart-rate sample time", "s"), "distance_sample_s": ("Paired distance sample time", "s"),
    "distance_m": ("Sampled distance", "m"), "distance_share_pct": ("Share of sampled distance", "%"),
    "speed_mps": ("Average sampled speed", "m/s"), "pace_s_per_km": ("Average sampled pace", "s/km"),
    "metres_per_beat": ("Sampled distance per heartbeat", "m/beat"),
    "avg_hr": ("Average sampled heart rate", "bpm"), "max_hr": ("Peak sampled heart rate", "bpm"),
    "avg_cadence": ("Average sampled cadence", "per min"), "avg_power_w": ("Average sampled power", "W"),
    "watts_per_bpm": ("Sampled power per bpm", "W/bpm"), "work_kj": ("Sampled mechanical work", "kJ"),
    "gain_m": ("Sampled elevation gain", "m"), "loss_m": ("Sampled elevation loss", "m"),
    "avg_stride_m": ("Average sampled stride length", "m"), "avg_ground_contact_ms": ("Average ground contact time", "ms"),
    "avg_vertical_oscillation_cm": ("Average vertical oscillation", "cm"),
}
EXPORT_SPORT_UNITS = {
    "distance": "m", "distance_m": "m", "duration": "s", "race_time": "s", "count": "count", "kcal": "kcal",
    "points": "points", "zones": "min", "pace": "s/km", "speed": "m/s", "climb": "m", "watts": "W", "wkg": "W/kg",
    "rpm": "rpm", "spm": "steps/min", "strokes_min": "strokes/min", "percent": "%", "change": "%",
    "ratio": "m/beat", "times": "ratio", "swolf": "score",
}


def csv_cell(value):
    # Guard spreadsheet users against text that would be interpreted as a formula.
    # The original value is still present in the JSON of a stored record.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export_health_csv(conn: sqlite3.Connection | None, handle, today: date) -> None:
    """Write all saved health records and the app's calculated trends in one CSV.

    Each row has a record type; numeric fields can be analysed directly, while
    structured records retain their full fields in details_json. The caller
    opens a read-only snapshot so an import cannot mix two versions of the data.
    """
    writer = csv.writer(handle)
    writer.writerow(CSV_COLUMNS)
    if conn is None:
        return

    def record(kind, day=None, source=None, dataset=None, activity_id=None, field=None, label=None,
               value=None, unit=None, details=None):
        writer.writerow([csv_cell(v) for v in (kind, day, source, dataset, activity_id, field, label, value, unit)]
                        + [json.dumps(details, ensure_ascii=False, separators=(",", ":")) if details is not None else ""])

    tables = {t for t in EXPORT_TABLES if has_table(conn, t)}
    workouts = {}
    if "activities" in tables:
        workouts = {i: (start, source) for i, start, source in conn.execute(
            "SELECT activity_id, start_time_local, source FROM activities")}
    apple_fields = {f: (label, unit) for f, label, unit in conn.execute(
        "SELECT field, label, unit FROM field_info")} if "field_info" in tables else {}

    # Source data is retained, including duplicate recordings (with their link),
    # zero values, unknown units and the complete Garmin replies. JSON columns
    # stay structured, so route samples and nested workout details aren't lost.
    for table in EXPORT_TABLES:
        if table not in tables:
            continue
        cursor = conn.execute(f"SELECT * FROM {table} ORDER BY rowid")
        columns = [c[0] for c in cursor.description]
        for values in cursor:
            row = dict(zip(columns, values))
            for key in EXPORT_JSON_FIELDS & row.keys():
                if row[key] is not None:
                    try:
                        row[key] = json.loads(row[key])
                    except (ValueError, TypeError):
                        pass  # retain even an older record with unrecognised JSON
            dataset = row.get("metric") or table
            field = row.get("field") or row.get("key")
            source = row.get("source") or ("apple_health" if dataset in ("apple_health", "apple_profile") else
                                           "garmin" if table in ("daily_metrics", "raw_json") else None)
            activity_id = row.get("activity_id")
            date_key = row.get("date_key") or row.get("night") or ""
            if date_key.startswith("id:") or dataset in (pull_mod.DETAIL, pull_mod.WORKOUTS):
                try:
                    activity_id = int(date_key.removeprefix("id:"))
                except ValueError:
                    pass
            start, workout_source = workouts.get(activity_id, (None, None))
            day = date_key[:10] if _is_day(date_key[:10]) else start[:10] if start else None
            value = row.get("value_num")
            if value is None:
                value = row.get("value_text", row.get("value"))
            label, unit = None, None
            if table == "daily_metrics" and field:
                if source == "apple_health":
                    label, unit = apple_fields.get(field, (field, ""))
                else:
                    info = garmin_mod.label_for(dataset, field)
                    label, unit = info["label"], info["unit"]
                    if row.get("value_num") is not None:
                        value = row["value_num"] * info["scale"]
            elif table == "hourly_metrics":
                label, unit = apple_fields.get(field, (field, ""))
            elif table == "activities":
                field, label = row.get("type"), row.get("name")
            elif table == "sleep_intervals":
                field, value = "stage", row.get("stage")
            record(table, day, source or workout_source, dataset, activity_id, field, label, value, unit, row)
            if table == "activities":
                for key, (title, units) in EXPORT_WORKOUT_FIELDS.items():
                    if row.get(key) is not None:
                        record("workout_measurement", day, source, row.get("type"), activity_id, key, title,
                               row[key], units, {"duplicate_of": row.get("duplicate_of"), "start": start})

    if "daily_metrics" in tables:
        for name, spec in SERIES.items():
            rows = _combined(conn, spec)
            for day, value, source, field in rows:
                record("daily_trend", day, "apple_health" if source == "apple" else source, "baseline", field=name, label=spec["label"],
                       value=value, unit=spec["unit"], details={"source_field": field, "so_far":
                           day == today.isoformat() and (spec["combine"] == "max" or bool(spec.get("changes_all_day")))})
            if rows:
                detail = metric_detail(conn, name, None)
                detail.pop("points", None)  # the complete daily series is above
                record("health_metric_summary", source="baseline", dataset="health", field=name,
                       label=spec["label"], unit=spec["unit"], details=detail)
        for night in _nights(conn, "0000-01-01", today.isoformat()):
            record("sleep_night", night["night"], night.get("source"), "sleep", details=night)
        for night in stage_nights(conn):
            record("sleep_stages", night["night"], night.get("source"), "sleep", details=night)
        sleep = sleep_detail(conn, None)
        sleep.pop("nights", None)
        sleep.pop("stage_nights", None)
        if sleep.get("found"):
            record("sleep_summary", source="baseline", dataset="sleep", details=sleep)

    recovery_data = recovery_snapshot(conn, today, datetime.now(timezone.utc))
    intensity_weeks = recovery.intensity_history(conn, today) if "daily_metrics" in tables else ()
    write_recovery_export(record, recovery_data, intensity_weeks)

    # A new database can exist before the first sync's migrations have finished.
    # The source records above are still exportable during that window.
    if not {"activities", "daily_metrics", "raw_json", "routes"} <= tables:
        return
    activity_columns = {r[1] for r in conn.execute("PRAGMA table_info(activities)")}
    route_columns = {r[1] for r in conn.execute("PRAGMA table_info(routes)")}
    if not {"source_name", "duplicate_of"} <= activity_columns or not {"efforts", "hr_hist", "sensors"} <= route_columns:
        return
    hist, joins = hr_hist_sql(conn)
    workouts_by_zone = conn.execute(
        f"SELECT a.activity_id, a.start_time_local, a.type, a.source, a.payload, a.duplicate_of, {hist}"
        f" FROM activities a {joins} ORDER BY a.activity_id")
    for aid, start, kind, source, payload, duplicate_of, route_hist in workouts_by_zone:
        sport = training.sport_of(kind)
        zones = workout_zones(conn, aid, sport, source, json.loads(payload or "{}"), analysis_mod.load(conn, aid),
                              json.loads(route_hist) if route_hist else None)
        if not zones:
            continue
        day, origin = start[:10] if start else None, zones["origin"]
        for zone in zones["zones"]:
            samples = zone["cross_engineered"] or {}
            details = {"zone": zone["zone"], "sport": sport, "duplicate_of": duplicate_of,
                       "from_bpm": zone["from"], "to_bpm": zone["to"],
                       "origin": origin, "zone_source": zones["source"], "method": zones["method"],
                       "sample_basis": zones["sample_basis"], "sample_s": samples.get("sample_s"),
                       "distance_sample_s": samples.get("distance_sample_s"), "zone_seconds": zone["seconds"]}
            record("cross_engineered" if origin == "samples" else "workout_zone", day,
                   "baseline" if origin == "samples" else "garmin", "heart_rate_zone", aid,
                   "zone_time_s", zone["name"], zone["seconds"], "s", details)
            record("cross_engineered", day, "baseline", "heart_rate_zone", aid,
                   "zone_share_pct", "Share of reported zone time", zone["pct"], "%", details)
            for key, value in samples.items():
                label, unit = EXPORT_ZONE_FIELDS[key]
                if key == "avg_cadence":
                    unit = {"running": "steps/min", "cycling": "rpm"}.get(sport, unit)
                record("cross_engineered", day, "baseline", "heart_rate_zone", aid, key, label, value, unit, details)
    scored = scored_sessions(conn)
    for session in scored:
        record("workout_effort", session["start"][:10], "baseline", session["sport"], session["id"],
               "effort", "Heart-rate effort", session["points"], "points", session_summary(session))
    for point in training.load_series(training.daily_points(scored), today):
        record("training_load", point["date"], "baseline", "all_sports", field="load",
               label="Daily effort", value=point["load"], unit="points", details=point)
    for sport in training.SPORTS:
        if not any(s["sport"] == sport for s in scored):
            continue
        ctx = training_context(conn, sport, scored)
        for metric in metrics_mod.METRICS:
            if sport not in metric.sports:
                continue
            for by in metric.by:
                detail = metrics_mod.detail(metric, ctx, by, None)
                if detail is None:
                    continue
                points = detail.pop("points")
                for point in points:
                    units = EXPORT_SPORT_UNITS.get(metric.fmt, "")
                    if metric.fmt == "pace_100":
                        units = f"s/100 {point.get('unit', 'm')}"
                    elif metric.fmt == "per_stroke":
                        units = f"{point.get('unit', 'm')}/stroke"
                    record("sport_trend", point.get("date"), "baseline", sport, point.get("id"),
                           metric.name, metric.label, point.get("value"), units, {"by": by, **point})
                    if sport == "running" and metric.name in ("week_structure", "zones"):
                        write_running_trend(record, metric.name, point, detail)
                record("sport_metric_summary", source="baseline", dataset=sport, field=metric.name,
                       label=metric.label, details=detail)


# --------------------------------------------------------------------------
# http
# --------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "GarminSync/1.0"

    def log_message(self, fmt, *args):  # quieter console
        if "/api/state" not in str(args):
            sys.stderr.write("  %s\n" % (fmt % args))

    # -- helpers ----------------------------------------------------------
    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _download_health_csv(self) -> None:
        today = local_today()
        # Size the attachment without holding years of data in memory or leaving
        # another copy of the person's health data on disk after the download.
        with tempfile.TemporaryFile(mode="w+b") as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8", newline="")
            try:
                if DB_PATH.exists():
                    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
                    try:
                        conn.execute("BEGIN")
                        export_health_csv(conn, text, today)
                    finally:
                        conn.close()
                else:
                    export_health_csv(None, text, today)
                text.flush()
                size = raw.tell()
            finally:
                text.detach()
            raw.seek(0)
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="baseline-export-{today.isoformat()}.csv"')
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                shutil.copyfileobj(raw, self.wfile)

    def _json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload).encode(), "application/json")

    def _authorized(self) -> bool:
        # As bytes: comparing text fails on anything that isn't plain ASCII.
        return secrets.compare_digest(
            self.headers.get("X-Sync-Token", "").encode(), TOKEN.encode()
        )

    def _receive_export(self) -> None:
        """Stream an Apple Health export (zip or xml) into the data folder.
        Only the latest uploaded copy is kept; files you placed yourself stay."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            self._json(411, {"ok": False, "message": "Empty upload."})
            return
        if length > MAX_UPLOAD:
            self.close_connection = True
            self._json(413, {"ok": False, "message": f"That file is over {MAX_UPLOAD // 10**9} GB."})
            return
        if JOB.running:
            self.close_connection = True
            self._json(409, {"ok": False, "message": "Wait for the current sync or import to finish."})
            return
        folder = DB_PATH.parent
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        tmp = folder / f".upload-{stamp}.part"
        got, ext = 0, None
        try:
            with open(tmp, "wb") as out:
                while got < length:
                    chunk = self.rfile.read(min(1 << 20, length - got))
                    if not chunk:
                        break
                    if ext is None:
                        head = chunk[:64].lstrip()
                        ext = ".zip" if chunk[:4] == b"PK\x03\x04" else ".xml" if head.startswith((b"<?xml", b"<HealthData")) else ""
                        if not ext:
                            break
                    out.write(chunk)
                    got += len(chunk)
            if not ext:
                self.close_connection = True
                tmp.unlink(missing_ok=True)
                self._json(400, {"ok": False, "message": "That isn't an Apple Health export (expected export.zip or export.xml)."})
                return
            if got != length:
                tmp.unlink(missing_ok=True)
                self._json(400, {"ok": False, "message": "The upload was cut short; try again."})
                return
            final = folder / f"export-upload-{stamp}{ext}"
            tmp.replace(final)
            for old in folder.glob("export-upload-*"):
                if old != final:
                    old.unlink(missing_ok=True)
        except OSError as e:
            tmp.unlink(missing_ok=True)
            self._json(500, {"ok": False, "message": f"Couldn't save the file: {e}"})
            return
        self._json(200, {"ok": True, "name": final.name, "mb": round(got / 1e6, 1)})

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length)) if length > 0 else {}
        except ValueError:
            return {}
        return body if isinstance(body, dict) else {}

    # -- routes -----------------------------------------------------------
    def _host_ok(self) -> bool:
        if host_allowed(self.headers.get("Host")):
            return True
        self._send(403, b"This address isn't allowed. Add it to ALLOWED_ORIGINS (see README).", "text/plain; charset=utf-8")
        return False

    def _reply_whatever_happens(self, handle) -> None:
        """An unexpected error still gets an answer, not a dropped connection."""
        try:
            handle()
        except ConnectionError:
            pass                                  # the browser went away
        except Exception:  # noqa: BLE001 - details go to the server's log, not the page
            traceback.print_exc()
            try:
                self._json(500, {"error": "Something went wrong. The details are in the app's log."})
            except OSError:
                pass

    def do_GET(self):  # noqa: N802
        self._reply_whatever_happens(self._get)

    def do_POST(self):  # noqa: N802
        self._reply_whatever_happens(self._post)

    def _get(self) -> None:
        if not self._host_ok():
            return
        route = urlparse(self.path)
        path = route.path

        if path == "/api/export.csv":
            self._download_health_csv()
            return

        if path in ("/", "/index.html"):
            page = WEB_DIR / "index.html"
            if not page.exists():
                self._send(500, b"web/index.html is missing", "text/plain")
                return
            html = page.read_text().replace("{{SYNC_TOKEN}}", TOKEN)
            self._send(200, html.encode(), "text/html; charset=utf-8")
            return

        if path.startswith("/static/"):
            name = path[len("/static/"):]
            target = (WEB_DIR / name).resolve()
            # Refuse anything that escapes web/ or isn't a known asset type.
            if WEB_DIR.resolve() not in target.parents or not target.is_file():
                self._send(404, b"not found", "text/plain")
                return
            types = {".js": "text/javascript; charset=utf-8",
                     ".css": "text/css; charset=utf-8",
                     ".svg": "image/svg+xml", ".json": "application/json",
                     ".png": "image/png", ".webmanifest": "application/manifest+json"}
            ctype = types.get(target.suffix)
            if not ctype:
                self._send(404, b"not found", "text/plain")
                return
            self._send(200, target.read_bytes(), ctype)
            return

        if path == "/api/metric-guide":
            if DB_PATH.exists():
                with closing(sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)) as conn:
                    conn.execute("BEGIN")
                    payload = dashboard_metric_guide(conn)
            else:
                payload = dashboard_metric_guide(None)
            self._json(200, payload)
            return

        if path == "/api/recovery":
            now = datetime.now(timezone.utc)
            today = local_today()
            if DB_PATH.exists():
                with closing(sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)) as conn:
                    conn.execute("BEGIN")
                    payload = recovery_snapshot(conn, today, now)
            else:
                payload = recovery_snapshot(None, today, now)
            self._json(200, payload)
            return

        if path in ("/api/metric", "/api/activities", "/api/workouts", "/api/workout",
                    "/api/catalog", "/api/day", "/api/rhythm", "/api/sleep", "/api/load",
                    "/api/load/day", "/api/trends", "/api/derived", "/api/training-settings", "/api/efficiency", "/api/correlate", "/api/group", "/api/week"):
            q = parse_qs(route.query)
            arg = lambda k, d="": (q.get(k) or [d])[0]
            try:
                days = max(0, min(int(arg("days", "0")), MAX_DAYS)) or None   # 0: everything
            except ValueError:
                days = None
            if not DB_PATH.exists():
                self._json(200, {"error": "no database yet"})
                return
            conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
            try:
                if path == "/api/metric":
                    payload = metric_detail(conn, arg("name") or None, days,
                                            field=arg("field") or None)
                elif path == "/api/workout":
                    try:
                        payload = workout_detail(conn, int(arg("id")))
                    except ValueError:
                        payload = {"error": "id must be an integer"}
                    except OverflowError:         # longer than any id SQLite can hold
                        payload = {"error": "no such workout"}
                elif path == "/api/catalog":
                    payload = catalog(conn)
                elif path == "/api/day":
                    d = arg("date") or local_today().isoformat()
                    payload = day_detail(conn, d) if _is_day(d) else {"error": "bad date"}
                elif path == "/api/rhythm":
                    payload = rhythm(conn, arg("name"), days)
                elif path == "/api/sleep":
                    payload = sleep_detail(conn, days)
                elif path in ("/api/load", "/api/load/day") and arg("sport") not in ("", *training.SPORTS):
                    self._json(400, {"error": f"sport must be one of: {', '.join(training.SPORTS)}"})
                    return
                elif path == "/api/load":
                    payload = training_load(conn, days or 180, arg("sport") or None)
                elif path == "/api/load/day":
                    if not _is_day(arg("date")):
                        self._json(400, {"error": "date must look like 2026-03-01"})
                        return
                    payload = load_day(conn, arg("date"), arg("sport") or None)
                elif path == "/api/trends":
                    if arg("sport", "overview") not in ("overview", *training.SPORTS):
                        self._json(400, {"error": f"sport must be overview, {', '.join(training.SPORTS)}"})
                        return
                    payload = trends_page(conn, arg("sport", "overview"))
                elif path == "/api/derived":
                    payload = derived(conn, arg("name"), arg("sport"), arg("by") or None, days)
                    if payload is None:
                        self._json(400, {"error": "There's no such metric for that sport."})
                        return
                elif path == "/api/training-settings":
                    payload = training_settings(conn)
                elif path == "/api/week":
                    payload = week_detail(conn, arg("start") or None)
                elif path == "/api/group":
                    payload = group_detail(conn, arg("name")) if arg("name") else group_summary(conn)
                elif path == "/api/efficiency":
                    payload = {"runs": efficiency_trend(conn)}
                elif path == "/api/correlate":
                    try:
                        lag = max(-3, min(3, int(arg("lag", "0"))))
                    except ValueError:
                        lag = 0
                    payload = correlate(conn, arg("a"), arg("b"), lag)
                else:
                    payload = activity_detail(conn, arg("type", "all"), days,
                                              arg("dupes", "0") == "1",
                                              arg("from") or None, arg("to") or None)
            finally:
                conn.close()
            self._json(200, payload)
            return

        if path == "/api/older":
            try:
                self._json(200, older_state((parse_qs(route.query).get("start") or [None])[0]))
            except ValueError as e:
                self._json(400, {"error": str(e)})
            return

        if path == "/api/state":
            try:
                since = int((parse_qs(route.query).get("since") or ["0"])[0])
            except ValueError:
                since = 0
            self._json(200, {
                "key_present": KEY_FILE.is_file() and KEY_FILE.stat().st_size > 0
                               or bool(os.environ.get("GARMIN_PERSONAL_API_KEY")),
                "key_file": str(KEY_FILE),
                "rate": rate_status(),
                "in_container": Path("/.dockerenv").exists(),
                "db_path": str(DB_PATH),
                "today": local_today().isoformat(),
                "sync": JOB.snapshot(since),
                "imports": find_exports(),
                "backups": backup_state(),
                "redo": redo_state(),
                "next_window": (lambda w: {"start": w[0].isoformat(), "end": w[1].isoformat(), "why": w[2]})(sync_window()),
                "auto_sync": auto_sync_state(),
                "summary": build_summary(),
            })
            return

        self._send(404, b"not found", "text/plain")

    def do_HEAD(self):  # noqa: N802
        self.do_GET()

    def _post(self) -> None:
        path = urlparse(self.path).path

        # Reject cross-origin posts outright, then require the startup token.
        if not self._host_ok():
            return
        if not origin_allowed(self.headers.get("Origin")):
            self._json(403, {"error": "cross-origin request refused"})
            return
        if not self._authorized():
            self._json(403, {"error": "bad or missing sync token"})
            return

        if path == "/api/sync":
            body = self._read_json()

            wait = round(_last_sync["started"] + SYNC_COOLDOWN - time.time())
            if wait > 0 and not JOB.running:
                self.send_response(429)
                self.send_header("Retry-After", str(wait))
                payload = json.dumps({"ok": False, "retry_after": wait,
                                      "message": f"Synced moments ago — try again in {wait}s."}).encode()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return

            ok, message, args, note = start_sync(body)
            self._json(200 if ok else 409, {"ok": ok, "message": message,
                                            "args": args, "window": note})
            return

        if path == "/api/import":
            body = self._read_json()
            wanted = str(body.get("file", ""))
            match = next((f for f in find_exports() if f["name"] == wanted), None)
            if not match:
                self._json(400, {"ok": False,
                                 "message": "No such export file in the data directory."})
                return
            args = ["import_apple_health.py", match["path"], "--db", str(DB_PATH)]
            saved = None if JOB.running else auto_backup("import")
            ok, message = JOB.start(args)
            if ok and saved:
                message = f"{saved} {message}"
            self._json(200 if ok else 409, {"ok": ok, "message": message})
            return

        if path == "/api/settings":
            body = self._read_json()
            try:
                autosync.save(DB_PATH, {k: body[k] for k in ("auto_sync", "auto_sync_time", "timezone") if k in body})
            except (ValueError, TypeError) as e:
                self._json(400, {"ok": False, "message": str(e)})
                return
            self._json(200, {"ok": True, "auto_sync": auto_sync_state()})
            return

        if path == "/api/older":
            # Never automatic: this can make thousands of requests, so someone has to ask for it.
            if not has_garmin_key():
                self._json(409, {"ok": False, "message": "Add your Garmin key first."})
                return
            if JOB.running:
                self._json(409, {"ok": False, "message": "Wait for the current sync or import to finish."})
                return
            try:
                todo = older_state(self._read_json().get("start"))
            except ValueError as e:
                self._json(400, {"ok": False, "message": str(e)})
                return
            if not todo["requests"] and not todo["workouts"]:
                self._json(200, {"ok": False, "message": "There's nothing left to fetch for those dates."})
                return
            try:
                backup_mod.make_backup(DB_PATH, reason="older")
            except Exception as e:  # noqa: BLE001 - without a backup, nothing is changed
                self._json(500, {"ok": False, "message": f"Nothing was changed, because the backup failed: {e}"})
                return
            ok, message = JOB.start(["pull.py", "--db", str(DB_PATH), "--older", "--start", todo["start"], "--end", todo["end"]],
                                    trigger="older")
            self._json(200 if ok else 409, {"ok": ok, "message": message})
            return

        if path == "/api/redo-workouts":
            # Never automatic: this downloads from Garmin, so someone has to ask for it.
            if not has_garmin_key():
                self._json(409, {"ok": False, "message": "Add your Garmin key first."})
                return
            if JOB.running:
                self._json(409, {"ok": False, "message": "Wait for the current sync or import to finish."})
                return
            if not redo_state()["garmin"]:
                self._json(200, {"ok": False, "message": "Every Garmin workout is already up to date."})
                return
            try:
                backup_mod.make_backup(DB_PATH, reason="redo")
            except Exception as e:  # noqa: BLE001 - without a backup, nothing is changed
                self._json(500, {"ok": False, "message": f"Nothing was changed, because the backup failed: {e}"})
                return
            ok, message = JOB.start(["pull.py", "--db", str(DB_PATH), "--redo-workouts"], trigger="redo")
            self._json(200 if ok else 409, {"ok": ok, "message": message})
            return

        if path == "/api/recovery":
            now = datetime.now(timezone.utc)
            try:
                changes = recovery.settings_changes(self._read_json(), now)
                if DB_PATH.exists():
                    conn = sqlite3.connect(DB_PATH, timeout=30)
                else:
                    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
                    conn = pull_mod.init_db(DB_PATH)
                with closing(conn):
                    UserPreferences(conn).save_settings(changes)
                    conn.execute("BEGIN")
                    snapshot = recovery_snapshot(conn, local_today(), now)
                self._json(200, {"ok": True, **snapshot})
            except ValueError as e:
                self._json(400, {"ok": False, "message": str(e)})
            except sqlite3.OperationalError:
                self._json(503, {"ok": False, "message": "The database is busy. Try again in a moment."})
            return

        if path in ("/api/activity-note", "/api/training-settings"):
            body = self._read_json()
            if not DB_PATH.exists():
                self._json(409, {"ok": False, "message": "There's no data yet. Sync or import first."})
                return
            conn = sqlite3.connect(DB_PATH, timeout=30)
            prefs = UserPreferences(conn)
            try:
                if path == "/api/training-settings":
                    prefs.save_settings(training_setting_changes(conn, body))
                    self._json(200, {"ok": True, **training_settings(conn)})
                else:
                    changes = training.clean_note(body)
                    if isinstance(body.get("id"), bool) or not isinstance(body.get("id"), int) or abs(body["id"]) >= 2 ** 63:
                        raise ValueError("id must be a workout's id")
                    prefs.save_note(body["id"], changes)
                    self._json(200, {"ok": True, "note": prefs.note(body["id"])})
            except ValueError as e:
                self._json(400, {"ok": False, "message": str(e)})
            except LookupError as e:
                self._json(404, {"ok": False, "message": str(e)})
            except sqlite3.OperationalError:
                self._json(503, {"ok": False, "message": "The database is busy. Try again in a moment."})
            finally:
                conn.close()
            return

        if path == "/api/upload":
            self._receive_export()
            return

        if path == "/api/backup":
            if JOB.running:
                self._json(409, {"ok": False, "message": "Wait for the current sync or import to finish."})
                return
            try:
                made = backup_mod.make_backup(DB_PATH, reason="manual")
            except Exception as e:  # noqa: BLE001
                self._json(500, {"ok": False, "message": f"Backup failed: {e}"})
                return
            self._json(200, {"ok": bool(made), "message": f"Backed up ({made.stat().st_size / 1e6:.1f} MB)" if made else "No database to back up yet.",
                             "backups": backup_state()})
            return

        if path == "/api/cancel":
            self._json(200, {"ok": JOB.cancel()})
            return

        self._json(404, {"error": "not found"})


def main() -> int:
    port = int(os.environ.get("PORT", "8765"))
    host = os.environ.get("HOST", "127.0.0.1")
    in_container = Path("/.dockerenv").exists()
    if not WEB_DIR.exists():
        sys.exit("web/ directory is missing from the project root")

    server = ThreadingHTTPServer((host, port), Handler)
    url = f"http://127.0.0.1:{port}/"
    has_key = has_garmin_key()

    print(f"\n  Athlete dashboard   {url}")
    print(f"  database            {DB_PATH}")
    print(f"  api key             {'found' if has_key else 'NOT FOUND'}")
    if host in ("127.0.0.1", "localhost", "::1"):
        print("\n  Bound to loopback only. Ctrl-C to stop.\n")
    elif in_container:
        print(f"\n  Listening on {host}:{port} inside the container.")
        print("  Reachable only via the published port. Ctrl-C to stop.\n")
    else:
        print(f"\n  WARNING: bound to {host} — reachable from your network.")
        print("  Unset HOST to go back to loopback only. Ctrl-C to stop.\n")

    if os.environ.get("AUTO_SYNC", "1") != "0":
        threading.Thread(target=auto_sync_loop, daemon=True, name="auto-sync").start()

    if os.environ.get("NO_BROWSER") != "1" and not in_container:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  stopped")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
