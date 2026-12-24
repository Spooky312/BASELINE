"""Pull Garmin Connect Personal API data into a local SQLite database.

Requires a Garmin Personal API key, created here:
    https://connect.garmin.com/app/settings/personalApiToken

The key is discovered in this order:
    1. --api-key-file PATH
    2. $GARMIN_PERSONAL_API_KEY
    3. ~/.config/garmin/connect-personal-api-key

Everything Garmin returns is stored verbatim in the `raw_json` table, so no
data is ever lost to a parsing assumption. Scalars are additionally flattened
into `daily_metrics` for easy querying.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import logging
import re
import sqlite3
import sys
import time
import zipfile
from collections import Counter, namedtuple
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from baseline.training import analysis, routes
from baseline.training import rules as training

try:
    import requests                 # the SDK's own HTTP library
    from garmin_personal_api import (
        GarminPersonalApiClient,
        GarminPersonalApiError,
        HttpError,
        PersonalApiAuthenticator,
        resolve_api_key,
    )
except ImportError:
    sys.exit(
        "The Garmin SDK is not installed in this environment.\n\n"
        "    python3 -m venv .venv\n"
        "    source .venv/bin/activate\n"
        "    python -m pip install -r requirements.txt\n"
    )

LOG = logging.getLogger("garmin-pull")

# Fields computed from others so Garmin and Apple measure the same thing.
# Apple's "exercise minutes" are plain minutes of brisk movement; Garmin splits
# them into moderate and vigorous (and its own score double-counts vigorous).
DERIVED_FIELDS = {
    "intensityMinutes.total": ("intensityMinutes.moderate", "intensityMinutes.vigorous"),
}

# Route files downloaded per sync, so a first sync of a long history doesn't
# hammer the API. Later syncs pick up the rest.
MAX_ROUTE_DOWNLOADS = 40

# The days a routine sync can reach. Older ones are fetched only when asked for.
RECENT_DAYS = 30

# A watch can upload days late, and people add things to past days. So recent
# days are checked again, and a day isn't final until it's at least this old.
RECHECK_DAYS = max(0, int(os.environ.get("SYNC_OVERLAP_DAYS") or "14"))     # our choice

# Requests that failed are tried again by later syncs. All our choice.
GIVE_UP_DAYS = 7                # stop once it has failed on this many different days in a row
MAX_RETRIES = 100               # the most in one sync
QUICK_TRIES = 2                 # each is tried this many times, not six, so a sync isn't held up
ENOUGH_FAILURES = 2             # then that data set waits for the next sync

# Older data, fetched only when asked for. All our choice, except REFUSED.
OLDER_BLOCK_DAYS = 28
OLDER_SHARE = 0.8               # of the hourly limit, so normal syncs still have room
OLDER_TRIES = 3
OLDER_FAILURES = 10             # this many in a row, and it stops
REFUSED = ("http_400", "http_403")      # an answer for an old day. Signing in again could change a 401

# What each workout needs, as named in fetch_log with the key "id:<its id>".
FILE, DETAIL, WORKOUTS = "activity_file", "activity_detail", "activity_workouts"
NOT_WORKING = 5                 # this many errors in a row, and it's probably Garmin

# The workouts in a period. It was called "activities" before, when long lists
# could be cut short, so those days don't count as fetched.
ACTIVITY_LIST = "activity_list"

# Lists longer than this are kept in raw_json but not flattened, so that
# sample-level series (HR samples, body-battery chunks) don't swamp the
# queryable table.
MAX_LIST_FLATTEN = 200

# Garmin's usersummary/stats endpoints return HTTP 400 for ranges longer
# than 28 days, so range requests are split into windows of at most this.
MAX_RANGE_DAYS = 28

# max_days is the widest window Garmin accepts per request, taken from the
# Personal API OpenAPI spec. Where the spec states no limit, 28 is used: it's
# the tightest limit any range endpoint documents, so it's always accepted.
Metric = namedtuple("Metric", "name kind fn default max_days", defaults=(28,))

METRICS = [
    # ---- range: one request per window of up to max_days ----
    Metric("daily_summaries", "range", lambda c, s, e: c.get_daily_summaries(s, e), True, 365),
    Metric("steps", "range", lambda c, s, e: c.get_daily_steps(s, e), True, 28),
    Metric("stress", "range", lambda c, s, e: c.get_daily_stress(s, e), True, 28),
    Metric("body_battery", "range", lambda c, s, e: c.get_daily_body_battery(s, e), True, 31),
    Metric("sleep_summaries", "range", lambda c, s, e: c.get_daily_sleep_summaries(s, e), True, 31),
    Metric("hydration", "range", lambda c, s, e: c.get_daily_hydration(s, e), True, 31),
    Metric("hrv_summaries", "range", lambda c, s, e: c.get_daily_hrv_summaries(s, e), True),
    Metric("vo2_max", "range", lambda c, s, e: c.get_daily_vo2_max(s, e), True),
    Metric("weight", "range", lambda c, s, e: c.get_weight_measurements(s, e), True),
    Metric("weight_all", "range",
           lambda c, s, e: c.get(f"/weight-service/weight/all/{s}/{e}"), True, 364),
    Metric("weight_goals", "range", lambda c, s, e: c.get_effective_weight_goals(s, e), True),
    Metric("wellness_activity_summaries", "range",
           lambda c, s, e: c.get_wellness_activity_summaries(s, e), True),

    # ---- daily: one request per calendar date ----
    Metric("user_summary", "daily",
           lambda c, d: c.get("/usersummary-service/usersummary/daily",
                              params={"calendarDate": d}), True),
    Metric("sleep", "daily", lambda c, d: c.get_daily_sleep(d), True),
    Metric("heart_rate", "daily", lambda c, d: c.get_daily_heart_rate(d), True),
    Metric("hrv", "daily", lambda c, d: c.get_daily_hrv(d), True),
    Metric("spo2", "daily", lambda c, d: c.get_daily_spo2(d), True),
    Metric("fitness_age", "daily", lambda c, d: c.get_fitness_age(d), True),
    Metric("food_logs", "daily", lambda c, d: c.get_daily_food_logs(d), True),
    # Women's health endpoints return nothing for accounts not tracking a
    # cycle, and empty responses are recorded as "empty", not errors.
    Metric("menstrual_cycle_summary", "daily",
           lambda c, d: c.get_menstrual_cycle_summary(d), True),
    Metric("menstrual_cycle_day_view", "daily",
           lambda c, d: c.get(f"/periodichealth-service/menstrualcycle/dayview/{d}",
                              params={"todayDate": date.today().isoformat(), "includeAnalysis": "true"}), True),

    # ---- once: reference data ----
    Metric("profile_settings", "once", lambda c: c.get_user_profile_settings(), True),
    Metric("heart_rate_zones", "once", lambda c: c.get_heart_rate_zones(), True),
    Metric("activity_types", "once", lambda c: c.get_activity_types(), True),
]

METRICS_BY_NAME = {m.name: m for m in METRICS}

SCHEMA = """
CREATE TABLE IF NOT EXISTS raw_json (
    metric      TEXT NOT NULL,
    date_key    TEXT NOT NULL,
    payload     TEXT NOT NULL,
    fetched_at  TEXT NOT NULL,
    PRIMARY KEY (metric, date_key)
);

CREATE TABLE IF NOT EXISTS daily_metrics (
    metric      TEXT NOT NULL,
    date_key    TEXT NOT NULL,
    field       TEXT NOT NULL,
    value_num   REAL,
    value_text  TEXT,
    PRIMARY KEY (metric, date_key, field)
);
CREATE INDEX IF NOT EXISTS idx_daily_field ON daily_metrics (field);
CREATE INDEX IF NOT EXISTS idx_daily_date ON daily_metrics (date_key);

CREATE TABLE IF NOT EXISTS activities (
    activity_id       INTEGER PRIMARY KEY,
    name              TEXT,
    type              TEXT,
    start_time_local  TEXT,
    start_time_gmt    TEXT,
    distance_m        REAL,
    duration_s        REAL,
    moving_duration_s REAL,
    calories          REAL,
    avg_hr            REAL,
    max_hr            REAL,
    avg_speed_mps     REAL,
    elevation_gain_m  REAL,
    elevation_loss_m  REAL,
    payload           TEXT,
    fetched_at        TEXT,
    source            TEXT
);

CREATE TABLE IF NOT EXISTS fetch_log (
    run_at    TEXT NOT NULL,
    metric    TEXT NOT NULL,
    date_key  TEXT NOT NULL,
    status    TEXT NOT NULL,
    detail    TEXT
);
"""


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def flatten(obj, prefix: str = "") -> dict:
    """Flatten nested JSON into {dotted.path: scalar}."""
    out: dict = {}
    if isinstance(obj, dict):
        for key, value in obj.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            out.update(flatten(value, path))
    elif isinstance(obj, list):
        if len(obj) > MAX_LIST_FLATTEN:
            out[f"{prefix}[len]" if prefix else "[len]"] = len(obj)
            return out
        for index, value in enumerate(obj):
            out.update(flatten(value, f"{prefix}[{index}]"))
    else:
        out[prefix or "value"] = obj
    return out


def dig(payload, path: str):
    """Fetch a dotted path from nested dicts, tolerating absent keys."""
    current = payload
    for part in path.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def guess_date(record: dict) -> str | None:
    """Find the calendar date inside a Garmin record, whatever it calls it."""
    candidates = (
        "calendarDate",
        "date",
        "statisticsStartDate",
        "startDate",
        "summaryDate",
        "measurementDate",
        "wellnessStartDate",
    )
    for key in candidates:
        value = record.get(key)
        if isinstance(value, str) and value[:4].isdigit():
            return value[:10]
    # VO2 max nests its date one level down: {"generic": {"calendarDate": ...}}.
    # Only when the record has no date field of its own — an empty placeholder
    # ("calendarDate": null) mustn't borrow a date from a nested object.
    if any(key in record for key in candidates):
        return None
    for value in record.values():
        if isinstance(value, dict):
            for key in candidates:
                inner = value.get(key)
                if isinstance(inner, str) and inner[:4].isdigit():
                    return inner[:10]
    return None


def date_range(start: date, end: date):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


# --------------------------------------------------------------------------
# storage
# --------------------------------------------------------------------------

def init_db(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    try:
        with conn:
            # Put BEGIN in the script so executescript does not commit the DDL
            # separately. A concurrent writer must wait before checking columns.
            conn.executescript("BEGIN IMMEDIATE;\n" + SCHEMA + routes.ROUTES_SCHEMA)
            for table, columns in (
                    ("activities", (("source", "TEXT"), ("source_name", "TEXT"),
                                    ("duplicate_of", "INTEGER"), ("observed_at", "TEXT"))),
                    ("daily_metrics", (("observed_at", "TEXT"),)),
                    ("raw_json", (("observed_at", "TEXT"),)),
                    ("routes", (("observed_at", "TEXT"), ("efforts", "TEXT"), ("hr_hist", "TEXT"),
                                ("gap_pace", "REAL"), ("sensors", "TEXT")))):
                existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
                for column, decl in columns:
                    if column not in existing:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
        refile_range_rows(conn)
    except BaseException:
        conn.close()
        raise
    return conn



# Two recordings of the same session start within this many seconds of each
# other. Wider than it sounds: apps stamp the start when you tap, not when the
# sensor engages, so a few minutes of drift is normal.
DUPLICATE_WINDOW_SECONDS = 15 * 60
# Stricter when one of them says "other" (our choice): started within a minute
# of each other, and the shorter is at least 75 % as long as the longer.
CROSS_SPORT_SECONDS = 60
CROSS_SPORT_LENGTH = 0.75


def _source_rank(source: str | None, source_name: str | None) -> int:
    """Lower is more trustworthy: a device's own recording beats a copy."""
    if not source or source == "garmin":
        return 0                      # Garmin's own device, straight from its API
    low = (source_name or "").lower()
    if "watch" in low:
        return 0                      # Apple Watch
    if "iphone" in low or "ipad" in low:
        return 1
    return 2                          # Strava, Nike, Hevy — synced copies


def mark_duplicates(conn: sqlite3.Connection) -> int:
    """Flag sessions that are the same workout recorded by two apps.

    Nothing is deleted. The loser keeps its row and points at the winner via
    duplicate_of, so aggregates can skip it and the UI can still show it.
    """
    rows = conn.execute(
        "SELECT activity_id, type, start_time_local, duration_s, source, source_name"
        " FROM activities WHERE start_time_local IS NOT NULL"
        " ORDER BY type, start_time_local").fetchall()

    def epoch(stamp: str) -> float:
        try:
            return datetime.strptime(stamp[:19], "%Y-%m-%d %H:%M:%S").timestamp()
        except ValueError:
            return 0.0

    parent: dict[int, int] = {}

    def find(x: int) -> int:
        while parent.get(x, x) != x:
            parent[x] = parent.get(parent[x], parent[x])
            x = parent[x]
        return x

    # Pairwise within a sport: same type, starts close together, and recorded
    # by different apps. Two sessions from the SAME app are left alone — those
    # are genuine back-to-back workouts.
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if a[1] != b[1]:
                break
            gap = abs(epoch(b[2]) - epoch(a[2]))
            if gap > DUPLICATE_WINDOW_SECONDS:
                break
            if (a[5] or "") == (b[5] or ""):
                continue
            ra, rb = find(a[0]), find(b[0])
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)

    # Across sports: one app calls it "other" and another names the sport. They
    # must start almost together and last about as long, because two different
    # sessions can follow each other closely.
    by_start = sorted(rows, key=lambda r: epoch(r[2]))
    for i, a in enumerate(by_start):
        for b in by_start[i + 1:]:
            if epoch(b[2]) - epoch(a[2]) > CROSS_SPORT_SECONDS:
                break
            short, long = sorted((a[3] or 0, b[3] or 0))
            if (a[1] == b[1] or "other" not in (a[1], b[1]) or (a[5] or "") == (b[5] or "")
                    or not long or short / long < CROSS_SPORT_LENGTH):
                continue
            ra, rb = find(a[0]), find(b[0])
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)

    by_id = {r[0]: r for r in rows}
    groups: dict[int, list[int]] = {}
    for aid in by_id:
        root = find(aid)
        groups.setdefault(root, []).append(aid)

    marked = 0
    for members in groups.values():
        if len(members) < 2:
            continue
        # Winner: a named sport over "other", then the most trustworthy source,
        # then the longest recording.
        def key(aid: int):
            r = by_id[aid]
            return (r[1] == "other", _source_rank(r[4], r[5]), -(r[3] or 0), aid)
        winner, *losers = sorted(members, key=key)
        conn.execute("UPDATE activities SET duplicate_of = NULL WHERE activity_id = ?",
                     (winner,))
        for loser in losers:
            conn.execute("UPDATE activities SET duplicate_of = ? WHERE activity_id = ?",
                         (winner, loser))
            marked += 1
    conn.commit()
    return marked


def log_fetch(conn, run_at, metric, date_key, status, detail=None) -> None:
    conn.execute(
        "INSERT INTO fetch_log (run_at, metric, date_key, status, detail)"
        " VALUES (?, ?, ?, ?, ?)",
        (run_at, metric, date_key, status, detail),
    )


def log_days(key: str) -> list[str]:
    """The days a fetch_log key covers: one, a range, or none ("static", "id:101")."""
    first, _, last = key.partition("..")
    try:
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", first):
            return []
        return [d.isoformat() for d in date_range(date.fromisoformat(first), date.fromisoformat(last or first))]
    except ValueError:
        return []


def failures(conn) -> dict[tuple[str, str], tuple[str, set[str]]]:
    """What failed last time it was tried: {(data set, day or "id:…"): (the last
    run that tried it, the dates it has failed on since it last worked)}.
    The least recently tried comes first. A 404 means there was nothing there."""
    out: dict[tuple[str, str], tuple[str, set[str]]] = {}
    for run_at, metric, key, status in conn.execute("SELECT run_at, metric, date_key, status FROM fetch_log ORDER BY rowid"):
        for item in ([key] if key.startswith("id:") else log_days(key)):
            _, dates = out.pop((metric, item), (None, set()))
            if status not in ("ok", "empty", "http_404"):
                out[(metric, item)] = (run_at, dates | {run_at[:10]})
    return out


def windows(days, max_days: int) -> list[tuple[date, date]]:
    """Days, in any order, as the fewest (first, last) requests of up to max_days."""
    out: list[tuple[date, date]] = []
    for day in sorted(days):
        if out and (day - out[-1][1]).days == 1 and (day - out[-1][0]).days < max_days:
            out[-1] = (out[-1][0], day)
        else:
            out.append((day, day))
    return out


def longest(name: str) -> int:
    """The most days one request for this data set can cover."""
    metric = METRICS_BY_NAME.get(name)
    return 1 if metric and metric.kind == "daily" else metric.max_days if metric else RECENT_DAYS


def missed(conn, names, run_at: str) -> list[tuple[str, date, date]]:
    """Requests from earlier syncs that failed and are worth trying again, as
    (data set, first day, last day). The least recently tried come first."""
    order: dict[tuple[str, date], int] = {}
    for n, ((name, day), (last_run, dates)) in enumerate(failures(conn).items()):
        if name in names and not day.startswith("id:") and last_run != run_at and len(dates) < GIVE_UP_DAYS:
            order[(name, date.fromisoformat(day))] = n
    found = [(name, *w) for name in {n for n, _ in order}
             for w in windows([d for n, d in order if n == name], longest(name))]
    return sorted(found, key=lambda f: order[(f[0], f[1])])


# ---------------------------------------------------------------- writes
#
# Every row carries observed_at: when its source produced the value (the
# Apple export's own timestamp, or the moment Garmin answered). A write only
# lands if it is at least as new as what's stored, so re-importing an older
# Apple export, or replaying an old payload, can never overwrite newer data.
# Primary keys make every write an upsert, so nothing is ever stored twice.

def upsert_metric(conn, metric: str, date_key: str, field: str,
                  num: float | None, text: str | None, observed_at: str) -> bool:
    cur = conn.execute(
        "INSERT INTO daily_metrics (metric, date_key, field, value_num, value_text, observed_at)"
        " VALUES (?,?,?,?,?,?)"
        " ON CONFLICT(metric, date_key, field) DO UPDATE SET"
        "   value_num = excluded.value_num, value_text = excluded.value_text,"
        "   observed_at = excluded.observed_at"
        " WHERE daily_metrics.observed_at IS NULL"
        "    OR excluded.observed_at >= daily_metrics.observed_at",
        (metric, date_key, field, num, text, observed_at))
    return cur.rowcount > 0


def upsert_raw(conn, metric: str, date_key: str, payload, observed_at: str) -> bool:
    cur = conn.execute(
        "INSERT INTO raw_json (metric, date_key, payload, fetched_at, observed_at)"
        " VALUES (?,?,?,?,?)"
        " ON CONFLICT(metric, date_key) DO UPDATE SET"
        "   payload = excluded.payload, fetched_at = excluded.fetched_at,"
        "   observed_at = excluded.observed_at"
        " WHERE raw_json.observed_at IS NULL OR excluded.observed_at >= raw_json.observed_at",
        (metric, date_key, payload if isinstance(payload, str) else json.dumps(payload, default=str),
         now_iso(), observed_at))
    return cur.rowcount > 0


ACTIVITY_COLS = ("name", "type", "start_time_local", "start_time_gmt", "distance_m",
                 "duration_s", "moving_duration_s", "calories", "avg_hr", "max_hr",
                 "avg_speed_mps", "elevation_gain_m", "elevation_loss_m", "payload",
                 "source", "source_name")


def upsert_activity(conn, activity_id: int, values: dict, observed_at: str) -> bool:
    """Insert or refresh a workout without losing what's already known.

    Newer data wins, but a field the new record leaves empty keeps its stored
    value (e.g. heart rate filled in from the activity detail endpoint), and
    duplicate_of is left for mark_duplicates to manage.
    """
    cols = [c for c in ACTIVITY_COLS if c in values]
    names = ", ".join(["activity_id", *cols, "fetched_at", "observed_at"])
    marks = ", ".join("?" * (len(cols) + 3))
    sets = ", ".join(f"{c} = COALESCE(excluded.{c}, activities.{c})" for c in cols)
    cur = conn.execute(
        f"INSERT INTO activities ({names}) VALUES ({marks})"
        f" ON CONFLICT(activity_id) DO UPDATE SET {sets},"
        f"   fetched_at = excluded.fetched_at, observed_at = excluded.observed_at"
        f" WHERE activities.observed_at IS NULL OR excluded.observed_at >= activities.observed_at",
        (activity_id, *[values[c] for c in cols], now_iso(), observed_at))
    return cur.rowcount > 0


WRAPPERS = ("data", "values", "items", "results", "dailySummaries")


def split_records(payload, date_key: str) -> list[tuple[str, object]]:
    """Split a range response into (day, record) pairs, so each day lands on
    its own date_key instead of being frozen under the request's range."""
    # Some endpoints wrap the per-day list in an envelope ({"hrvSummaries": [...]},
    # {"dailyWeightSummaries": [...]}); unwrap it.
    if isinstance(payload, dict):
        named = [payload.get(w) for w in WRAPPERS]
        dated = [v for v in payload.values()
                 if isinstance(v, list) and v and isinstance(v[0], dict) and guess_date(v[0])]
        inner = next((v for v in named if isinstance(v, list) and v and isinstance(v[0], dict)), None)
        if inner is None and len(dated) == 1 and ".." in date_key:   # range requests only:
            inner = dated[0]                                          # a day's own lists stay put
        if inner is not None:
            payload = inner
    if isinstance(payload, list):
        return [((guess_date(item) or date_key) if isinstance(item, dict) else date_key, item)
                for item in payload]
    return [(date_key, payload)]


def refile_range_rows(conn) -> int:
    """Move values stored under a request range ("2026-11-26..2026-11-28")
    onto the days their records name. Older versions missed dates nested one
    level down or behind an unfamiliar envelope. Only ranges that still have
    rows are touched, so after the first run this costs one query."""
    stuck = conn.execute(
        "SELECT r.metric, r.date_key, r.payload, r.observed_at FROM raw_json r"
        " WHERE r.date_key LIKE '%..%' AND EXISTS (SELECT 1 FROM daily_metrics m"
        "   WHERE m.metric = r.metric AND m.date_key = r.date_key)").fetchall()
    moved = 0
    for metric, key, payload, observed_at in stuck:
        try:
            data = json.loads(payload)
        except ValueError:
            continue
        if not any(day != key for day, _ in split_records(data, key)):
            continue                        # nothing in it has a day of its own
        conn.execute("DELETE FROM daily_metrics WHERE metric = ? AND date_key = ?", (metric, key))
        store(conn, metric, key, data, observed_at=observed_at)
        moved += 1
    conn.commit()
    return moved


def store(conn, metric: str, date_key: str, payload, observed_at: str | None = None) -> int:
    """Store a payload verbatim, then flatten its scalars. Returns row count."""
    observed_at = observed_at or now_iso()
    upsert_raw(conn, metric, date_key, payload, observed_at)
    rows = 0
    records = split_records(payload, date_key)
    # Garmin also sends the last weigh-in before the dates asked for. It's that
    # day's latest, so it's saved on its own day.
    before = payload.get("previousDateWeight") if metric == "weight" and isinstance(payload, dict) else None
    if isinstance(before, dict) and log_days(str(before.get("calendarDate"))):
        records = [(before["calendarDate"], {"latestWeight": before}), *records]
    for record_date, record in records:
        flat = flatten(record)
        for target, parts in DERIVED_FIELDS.items():
            vals = [flat.get(k) for k in parts]
            if all(isinstance(v, (int, float)) for v in vals):
                flat[target] = sum(vals)
        for field, value in flat.items():
            if value is None:
                continue
            if isinstance(value, bool):
                num, text = float(value), None
            elif isinstance(value, (int, float)):
                num, text = float(value), None
            else:
                num, text = None, str(value)
            if upsert_metric(conn, metric, record_date, field, num, text, observed_at):
                rows += 1
    return rows


def store_activity(conn, activity: dict, observed_at: str | None = None) -> None:
    activity_id = activity.get("activityId")
    if activity_id is None:
        return
    upsert_activity(conn, activity_id, {
        "name": activity.get("activityName"),
        "type": dig(activity, "activityType.typeKey"),
        "start_time_local": activity.get("startTimeLocal"),
        "start_time_gmt": activity.get("startTimeGMT"),
        "distance_m": activity.get("distance"),
        "duration_s": activity.get("duration"),
        "moving_duration_s": activity.get("movingDuration"),
        "calories": activity.get("calories"),
        "avg_hr": activity.get("averageHR"),
        "max_hr": activity.get("maxHR"),
        "avg_speed_mps": activity.get("averageSpeed"),
        "elevation_gain_m": activity.get("elevationGain"),
        "elevation_loss_m": activity.get("elevationLoss"),
        "payload": json.dumps(activity, default=str),
        "source": "garmin",
        "source_name": "Garmin Connect",
    }, observed_at or now_iso())


# --------------------------------------------------------------------------
# pulling
# --------------------------------------------------------------------------

class RateLimiter:
    """Client-side limit on requests to Garmin, shared across runs.

    Garmin doesn't publish its limits; it answers HTTP 429 once you've made a
    few hundred requests in quick succession. Rather than waiting to be told
    off, this paces requests up front:

      * a token bucket — short bursts up to `burst`, then a steady
        `per_minute` rate;
      * an hourly cap, so a long backfill can't run away;
      * state kept in the database, so two syncs in a row share one budget
        instead of each starting fresh;
      * after a 429 the rate halves for ten minutes.
    """

    SLOWDOWN_SECONDS = 600

    def __init__(self, conn, per_minute: float = 90, per_hour: int = 1500,
                 burst: int = 10, clock=time.time, sleep=time.sleep) -> None:
        self.conn, self.clock, self.sleep = conn, clock, sleep
        self.per_minute, self.per_hour, self.burst = per_minute, per_hour, burst
        conn.execute("CREATE TABLE IF NOT EXISTS rate_limit (name TEXT PRIMARY KEY,"
                     " tokens REAL, updated REAL, hour_start REAL, hour_count INTEGER,"
                     " slow_until REAL)")
        row = conn.execute("SELECT tokens, updated, hour_start, hour_count, slow_until"
                           " FROM rate_limit WHERE name = 'garmin'").fetchone()
        now = clock()
        if row:
            self.tokens, self.updated, self.hour_start, self.hour_count, self.slow_until = row
        else:
            self.tokens, self.updated, self.hour_start, self.hour_count, self.slow_until = (
                float(burst), now, now, 0, 0.0)
        self.requests = 0
        self.waited = 0.0

    def rate(self) -> float:
        """Tokens per second right now."""
        r = self.per_minute / 60.0
        return r / 2 if self.clock() < self.slow_until else r

    def _refill(self, now: float) -> None:
        self.tokens = min(float(self.burst),
                          self.tokens + max(0.0, now - self.updated) * self.rate())
        self.updated = now

    def _pause(self, seconds: float, why: str) -> None:
        if seconds <= 0:
            return
        if seconds >= 5:
            LOG.info("rate limit: %s — waiting %.0fs", why, seconds)
        self.sleep(seconds)
        self.waited += seconds

    def acquire(self) -> None:
        """Block until one more request is allowed, then spend it."""
        now = self.clock()
        if now - self.hour_start >= 3600:
            self.hour_start, self.hour_count = now, 0
        if self.hour_count >= self.per_hour:
            self._pause(self.hour_start + 3600 - now,
                        f"hourly budget of {self.per_hour} requests used")
            now = self.clock()
            self.hour_start, self.hour_count = now, 0
        self._refill(now)
        if self.tokens < 1:
            self._pause((1 - self.tokens) / self.rate(), "pacing")
            self._refill(self.clock())
        self.tokens -= 1
        self.hour_count += 1
        self.requests += 1
        self._save()

    def penalize(self) -> None:
        """Garmin said slow down: halve the rate for a while and drain the burst."""
        self.slow_until = self.clock() + self.SLOWDOWN_SECONDS
        self.tokens = min(self.tokens, 0.0)
        self._save()

    def _save(self) -> None:
        self.conn.execute(
            "INSERT INTO rate_limit (name, tokens, updated, hour_start, hour_count, slow_until)"
            " VALUES ('garmin',?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET"
            " tokens=excluded.tokens, updated=excluded.updated, hour_start=excluded.hour_start,"
            " hour_count=excluded.hour_count, slow_until=excluded.slow_until",
            (self.tokens, self.updated, self.hour_start, self.hour_count, self.slow_until))
        self.conn.commit()


class ConnectionLost(Exception):
    """Garmin can't be reached. This stops the sync on purpose: the next one
    starts from each data set's newest good day, so carrying on past a missed
    day would mean it's never fetched."""


class KeepsFailing(Exception):
    """So much of the older data failed in a row that carrying on is pointless."""


class Throttle:
    """Every Garmin call goes through here: paced by the RateLimiter before it is
    sent, and retried with exponential backoff if Garmin still answers 429 or a
    5xx (which also tells the limiter to slow down), if the connection drops, or
    if the reply can't be read."""

    RETRYABLE = (429, 500, 502, 503, 504)
    CONNECTION_TRIES = 3            # each can take 30 s to time out

    def __init__(self, pause: float = 0.0, limiter: RateLimiter | None = None) -> None:
        self.pause = pause
        self.limiter = limiter
        self.backoffs = 0

    def call(self, fn, tries: int = 6):
        delay = 5.0
        for attempt in range(tries):
            if self.limiter:
                self.limiter.acquire()
            try:
                return fn()
            except HttpError as exc:
                if exc.status_code not in self.RETRYABLE or attempt + 1 == tries:
                    raise
                self.backoffs += 1
                if self.limiter:
                    self.limiter.penalize()
                    LOG.warning("HTTP %s — waiting %.0fs; rate halved to %.0f/min for 10 min",
                                exc.status_code, delay, self.limiter.rate() * 60)
                else:
                    self.pause = min(max(self.pause * 2, 0.5), 5.0)
                    LOG.warning("HTTP %s — waiting %.0fs, then slowing to %.1fs/request",
                                exc.status_code, delay, self.pause)
            except requests.RequestException as exc:
                # Only the error's name is logged: its text can hold full addresses.
                problem = type(exc).__name__
                if attempt + 1 >= min(tries, self.CONNECTION_TRIES):
                    if isinstance(exc, requests.JSONDecodeError):
                        raise GarminPersonalApiError("Garmin's reply couldn't be read") from exc
                    raise ConnectionLost(problem) from exc
                LOG.warning("%s — trying again in %.0fs", problem, delay)
            time.sleep(delay)
            delay = min(delay * 2, 80.0)

    def wait(self) -> None:
        """Optional fixed gap on top of the limiter (--pause, default none)."""
        if self.pause:
            time.sleep(self.pause)


def pull_metric(conn, client, metric: Metric, start: date, end: date,
                run_at: str, throttle: "Throttle", counts: Counter, tries: int = 6) -> bool:
    """Pull one metric, swallowing per-request failures. Returns whether every
    request worked. The ones that didn't are tried again by later syncs."""
    worked = True
    if metric.kind == "range":
        jobs = []
        window_start = start
        while window_start <= end:
            window_end = min(end, window_start + timedelta(days=metric.max_days - 1))
            jobs.append((
                f"{window_start.isoformat()}..{window_end.isoformat()}",
                (lambda s, e: lambda: metric.fn(client, s.isoformat(), e.isoformat()))(
                    window_start, window_end),
            ))
            window_start = window_end + timedelta(days=1)
    elif metric.kind == "daily":
        jobs = [
            (day.isoformat(), (lambda d: lambda: metric.fn(client, d.isoformat()))(day))
            for day in date_range(start, end)
        ]
    else:
        jobs = [("static", lambda: metric.fn(client))]

    for date_key, call in jobs:
        try:
            payload = throttle.call(call, tries)
        except HttpError as exc:
            worked = worked and exc.status_code == 404
            # 404 just means "nothing recorded that day" for most endpoints.
            level = LOG.debug if exc.status_code in (204, 404) else LOG.warning
            level("%s %s -> HTTP %s", metric.name, date_key, exc.status_code)
            log_fetch(conn, run_at, metric.name, date_key,
                      f"http_{exc.status_code}", (exc.response_text or "")[:500])
            counts[f"{metric.name}:error"] += 1
            throttle.wait()
            continue
        except GarminPersonalApiError as exc:
            worked = False
            LOG.warning("%s %s -> %s", metric.name, date_key, exc)
            log_fetch(conn, run_at, metric.name, date_key, "error", str(exc)[:500])
            counts[f"{metric.name}:error"] += 1
            continue

        if payload is None or payload == [] or payload == {}:
            log_fetch(conn, run_at, metric.name, date_key, "empty")
            counts[f"{metric.name}:empty"] += 1
        else:
            rows = store(conn, metric.name, date_key, payload)
            log_fetch(conn, run_at, metric.name, date_key, "ok", f"{rows} fields")
            counts[f"{metric.name}:ok"] += 1
            LOG.info("%s %s -> %s fields", metric.name, date_key, rows)

        conn.commit()
        throttle.wait()
    return worked


def retry_missed(conn, client, selected: list[Metric], activities: bool,
                 run_at: str, throttle: "Throttle", counts: Counter) -> None:
    """Try again what failed in earlier syncs. Without this, a day that failed
    was skipped for good as soon as a later day worked."""
    chosen = {m.name: m for m in selected}
    names = {*chosen, ACTIVITY_LIST} if activities else set(chosen)
    failed: Counter = Counter()
    for name, first, last in missed(conn, names, run_at)[:MAX_RETRIES]:
        if failed[name] >= ENOUGH_FAILURES:
            continue
        if name == ACTIVITY_LIST:
            worked = pull_activities(conn, client, first, last, run_at, None, throttle, counts, QUICK_TRIES)
        else:
            worked = pull_metric(conn, client, chosen[name], first, last, run_at, throttle, counts, QUICK_TRIES)
        failed[name] = 0 if worked else failed[name] + 1
        counts["earlier failures:" + ("filled in" if worked else "still failing")] += 1


def settled(conn) -> dict[str, set[str]]:
    """The days of each data set that won't change any more. An answer from
    soon after a day isn't final, even an empty one, because data can arrive late."""
    out: dict[str, set[str]] = {}
    for run_at, metric, key, status in conn.execute("SELECT run_at, metric, date_key, status FROM fetch_log"):
        days = log_days(key) if status in ("ok", "empty", "http_404", *REFUSED) else []
        if days:
            final = (date.fromisoformat(run_at[:10]) - timedelta(days=RECHECK_DAYS)).isoformat()
            out.setdefault(metric, set()).update(d for d in days if d <= final)
    for (metric, day), (_, dates) in failures(conn).items():
        if len(dates) >= GIVE_UP_DAYS:
            out.setdefault(metric, set()).add(day)
    return out


def older_jobs(conn, names, start: date, end: date) -> list[tuple[str, date, date]]:
    """The requests still needed for a period, as (data set, first day, last
    day). Newest first, so the most useful data arrives first, and worked out
    from what's already saved, so it can be stopped and carried on.

    The data sets take turns, so one that always fails can't look like Garmin
    not working at all."""
    have = settled(conn)
    daily = [n for n in names if longest(n) == 1]
    jobs = []
    while start <= end:
        first = max(start, end - timedelta(days=OLDER_BLOCK_DAYS - 1))
        days = list(date_range(first, end))
        for name in names:
            if name not in daily:
                jobs += [(name, *w) for w in windows([d for d in days if d.isoformat() not in have.get(name, ())], longest(name))]
        jobs += [(name, day, day) for day in reversed(days) for name in daily if day.isoformat() not in have.get(name, ())]
        end = first - timedelta(days=1)
    return jobs


def older_names(selected: list[Metric], activities: bool = True) -> list[str]:
    """What older data includes. Settings such as zones don't belong to a day."""
    return [m.name for m in selected if m.kind != "once"] + ([ACTIVITY_LIST] if activities else [])


def pull_older(conn, client, selected: list[Metric], activities: bool, start: date, end: date,
               run_at: str, throttle: "Throttle", counts: Counter) -> None:
    """Fetch data from before the days a normal sync covers, then the files and
    details of every workout that's missing them."""
    chosen = {m.name: m for m in selected}
    jobs = older_jobs(conn, older_names(selected, activities), start, end)
    in_a_row = 0
    for n, (name, first, last) in enumerate(jobs, 1):
        if name == ACTIVITY_LIST:
            worked = pull_activities(conn, client, first, last, run_at, None, throttle, counts, OLDER_TRIES)
            mark_duplicates(conn)               # now, in case it's stopped before the end
        else:
            worked = pull_metric(conn, client, chosen[name], first, last, run_at, throttle, counts, OLDER_TRIES)
        in_a_row = 0 if worked else in_a_row + 1
        if in_a_row >= OLDER_FAILURES:
            raise KeepsFailing
        if n % 25 == 0 or n == len(jobs):
            LOG.info("older data: %d of %d requests done, back to %s", n, len(jobs), first)
    while activities and pull_routes(conn, client, run_at, throttle, counts):
        pass


def pull_activities(conn, client, start: date, end: date, run_at: str,
                    max_activities: int | None, throttle: "Throttle", counts: Counter, tries: int = 6) -> bool:
    """List the workouts in a period. Returns whether all of them were listed.

    Garmin leaves out the legs of a multisport workout unless they're asked
    for, which the SDK's own search can't do."""
    period, offset, seen, status = f"{start}..{end}", 0, set(), "ok"
    while True:
        limit = min(100, max_activities - len(seen)) if max_activities else 100
        if limit <= 0:
            status = "partial"
            LOG.warning("activities: stopped at %s, so there may be more", len(seen))
            break
        params = {"start": offset, "limit": limit, "startDate": start.isoformat(), "endDate": end.isoformat(),
                  "excludeChildren": "false"}
        try:
            page = throttle.call(lambda params=params: client.get(
                "/activitylist-service/activities/search/activities", params=params), tries)
        except (HttpError, GarminPersonalApiError) as exc:
            LOG.warning("activities offset %s -> %s", offset, exc)
            log_fetch(conn, run_at, ACTIVITY_LIST, period, "error", str(exc)[:500])
            conn.commit()
            return False

        if isinstance(page, dict):
            page = page.get("activityList") or page.get("activities")
        found = [a for a in page or [] if isinstance(a, dict)]
        for activity in found:
            store_activity(conn, activity)
        conn.commit()
        # Only a page with nothing new is the end: Garmin may return fewer than it was asked for.
        new = {a.get("activityId") for a in found} - seen
        if not new:
            break
        seen |= new
        counts["activities:ok"] += len(new)
        LOG.info("activities: stored %s (offset %s)", len(found), offset)
        offset += len(page)
        throttle.wait()

    log_fetch(conn, run_at, ACTIVITY_LIST, period, status, f"{len(seen)} activities")
    conn.commit()
    return status == "ok"


def enrich_activity(conn, activity_id: int) -> None:
    """Fill activity columns the list endpoint leaves empty, from its detail."""
    row = conn.execute("SELECT payload FROM raw_json WHERE metric='activity_detail'"
                       " AND date_key=?", (str(activity_id),)).fetchone()
    if not row:
        return
    detail = json.loads(row[0])
    summary = detail.get("summaryDTO") or detail
    def pick(*keys):
        for k in keys:
            v = summary.get(k)
            if isinstance(v, (int, float)):
                return v
        return None
    conn.execute(
        "UPDATE activities SET"
        " avg_hr = COALESCE(avg_hr, ?), max_hr = COALESCE(max_hr, ?),"
        " elevation_gain_m = COALESCE(elevation_gain_m, ?),"
        " elevation_loss_m = COALESCE(elevation_loss_m, ?),"
        " calories = COALESCE(calories, ?), moving_duration_s = COALESCE(moving_duration_s, ?)"
        " WHERE activity_id = ?",
        (pick("averageHR", "averageHeartRate"), pick("maxHR", "maxHeartRate"),
         pick("elevationGain"), pick("elevationLoss"), pick("calories"),
         pick("movingDuration"), activity_id))


def original_folder(conn) -> Path | None:
    """Where Garmin's original files are kept, beside the database. Keeping them
    means a better calculation later doesn't need another download."""
    path = next((row[2] for row in conn.execute("PRAGMA database_list") if row[1] == "main"), "")
    return Path(path).parent / "fit" if path else None


ORIGINALS = ("zip", "fit", "tcx", "gpx")


def kind_of(blob: bytes) -> str:
    """The kind of file a download is, from what's in it."""
    start = blob[:2000].lstrip()
    if start[:1] != b"<":
        return "zip" if blob[:2] == b"PK" else "fit"
    return "tcx" if b"TrainingCenterDatabase" in start else "gpx"


def keep_original(conn, activity_id: int, blob: bytes) -> None:
    folder = original_folder(conn)
    if folder is None:
        return
    try:
        folder.mkdir(exist_ok=True)
        part = folder / f"{activity_id}.part"
        part.write_bytes(blob)
        part.replace(folder / f"{activity_id}.{kind_of(blob)}")
    except OSError as exc:                  # a full disk mustn't stop the sync
        LOG.warning("couldn't keep the original of %s: %s", activity_id, exc)


def kept_original(conn, activity_id: int) -> bytes | None:
    folder = original_folder(conn)
    for ext in ORIGINALS:
        try:
            return (folder / f"{activity_id}.{ext}").read_bytes() if folder else None
        except OSError:
            continue
    return None


def leg_of(conn, activity_id: int) -> tuple[int, float, float] | None:
    """(the whole workout's id, start, end) if this is one leg of a multisport workout."""
    row = conn.execute("SELECT payload, start_time_gmt, duration_s FROM activities WHERE activity_id = ?", (activity_id,)).fetchone()
    try:
        info = json.loads(row[0])
        parent, seconds = info.get("parentId"), info.get("elapsedDuration") or row[2]
        start = datetime.strptime(row[1][:19].replace("T", " "), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        return (int(parent), start, start + seconds) if parent and seconds else None
    except (TypeError, ValueError, AttributeError):
        return None


def activity_file(blob: bytes) -> tuple[str, bytes] | None:
    """The activity file itself, whether Garmin sent it inside a ZIP or directly."""
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            member = next((m for m in z.namelist() if m.lower().endswith((".fit", ".gpx", ".tcx"))), None)
            return (member, z.read(member)) if member else None
    except zipfile.BadZipFile:
        return f"activity.{kind_of(blob)}", blob


def whole_race(points: list[dict], leg: tuple[int, float, float] | None) -> bool:
    if not leg:
        return False
    times = [p["t"] for p in points if p.get("t") is not None]
    return bool(times and (min(times) < leg[1] - training.EDGE or max(times) > leg[2] + training.EDGE))


def kept_watch_hr_zones(conn, activity_id: int) -> dict | None:
    """Read the watch's zone data from recordings saved before the app kept it."""
    blob = kept_original(conn, activity_id)
    if not blob:
        return None
    try:
        file = activity_file(blob)
        if not file or not file[0].lower().endswith(".fit"):
            return None
        fit = routes.read_fit(file[1])
        watch = fit["session"].get("watch_hr_zones")
        if not watch or whole_race(fit["points"], leg_of(conn, activity_id)):
            return None
        points = sorted((p for p in fit["points"] if p.get("t") is not None), key=lambda p: p["t"])
        return {**watch, "samples": analysis.watch_zone_metrics(points, analysis.timer_times(points, fit["pauses"]), watch["high"])}
    except Exception:  # noqa: BLE001 - an unreadable original must not hide the Garmin summary or samples
        return None


def read_download(activity_id: int, blob: bytes, leg: tuple[int, float, float] | None = None,
                  ) -> tuple[dict | None, dict | None, str | None]:
    """(map and track, sensor analysis, file name) from a downloaded activity.
    Any of them can be None, and a damaged file is logged, never fatal.

    Garmin might send the whole race's file for one of its legs. Then only the
    heart rate during that leg is used, because it means the same in any sport."""
    def read(name: str, data: bytes):
        if name.lower().endswith(".gpx"):
            fit = {"points": routes.parse_gpx(data), "pauses": None, "sports": 1}
        elif name.lower().endswith(".tcx"):
            points, sports = routes.read_tcx(data)
            fit = {"points": points, "pauses": None, "sports": sports}
        else:
            fit = routes.read_fit(data)
        if whole_race(fit["points"], leg):
            during = [{"t": p["t"], "hr": p.get("hr")} for p in fit["points"] if p.get("t") is not None and leg[1] <= p["t"] <= leg[2]]
            return None, analysis.analyse(during, pauses=fit["pauses"]), name
        if "session" not in fit:
            return routes.process_track(fit["points"]), analysis.analyse(fit["points"], sports=fit["sports"]), name
        result = analysis.analyse(fit["points"], pauses=fit["pauses"], lengths=fit["lengths"],
                                  session=fit["session"], meter=fit["meter"], sports=fit["sports"])
        return routes.process_track(fit["points"], fit["pauses"]), result, name

    try:
        file = activity_file(blob)
        return read(*file) if file else (None, None, None)
    except Exception as exc:  # noqa: BLE001 - logged, never fatal
        LOG.warning("route %s unreadable: %s", activity_id, exc)
        return None, None, None


def save_download(conn, activity_id: int, blob: bytes, counts: Counter, keep: bool = True) -> bool:
    """Work out and save everything from one activity's file. Returns whether it could be read."""
    track, result, name = read_download(activity_id, blob, leg_of(conn, activity_id))
    if keep and name:
        keep_original(conn, activity_id, blob)
    routes.store_route(conn, activity_id, "garmin", name, track)
    analysis.store(conn, activity_id, "garmin", name, result)
    counts["routes:mapped" if track else "routes:no_gps"] += 1
    counts["workouts:analysed" if result else "workouts:nothing to analyse"] += 1
    return bool(name)


def to_redo(conn) -> list[int]:
    """Garmin activities whose sensors haven't been worked out by this version,
    or whose file an earlier version couldn't read, such as a TCX. Newest
    first. Apple's (negative ids) come from its export instead."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='activity_analysis'").fetchone():
        return [r[0] for r in conn.execute("SELECT activity_id FROM activities WHERE activity_id > 0 ORDER BY start_time_local DESC")]
    return [r[0] for r in conn.execute(
        "SELECT a.activity_id FROM activities a LEFT JOIN activity_analysis x ON x.activity_id = a.activity_id"
        " WHERE a.activity_id > 0 AND (x.calc_version IS NULL OR x.calc_version < ? OR (x.file IS NULL AND 'id:' || a.activity_id"
        " NOT IN (SELECT date_key FROM fetch_log WHERE metric = ? AND status IN ('ok', 'empty'))))"
        " ORDER BY a.start_time_local DESC", (analysis.CALC_VERSION, FILE))]


def redo_workouts(conn, client, throttle: "Throttle", counts: Counter) -> None:
    """Work out old activities again, using the kept file or downloading it.

    It's only run when someone asks, a batch at a time. Each one is saved as it
    finishes, so it can be stopped and carried on later. One that can't be
    downloaded keeps its old values and is tried again next time."""
    todo = to_redo(conn)
    for n, activity_id in enumerate(todo[:MAX_ROUTE_DOWNLOADS], 1):
        blob = kept_original(conn, activity_id)
        fetched = blob is None
        if fetched:
            try:
                blob = throttle.call(lambda: client.download_activity(activity_id))
            except (HttpError, GarminPersonalApiError) as exc:
                LOG.warning("workout %s -> %s", activity_id, exc)
                counts["workouts:error"] += 1
                continue
        read = save_download(conn, activity_id, blob, counts, keep=fetched)
        log_fetch(conn, now_iso(), FILE, f"id:{activity_id}", "ok" if read else "empty")
        conn.commit()
        LOG.info("workout %d of %d", n, min(len(todo), MAX_ROUTE_DOWNLOADS))
        if fetched:
            throttle.wait()
    counts["workouts:still to do"] = len(to_redo(conn))


def unfinished(conn, run_at: str) -> list[tuple[int, list[str]]]:
    """Garmin workouts still missing something, and what. Ones never tried come
    first, newest first, then the least recently tried, so a few that keep
    failing can't block the rest."""
    failed = failures(conn)
    place = {item: n for n, item in enumerate(failed, 1)}
    answered = set(conn.execute("SELECT metric, date_key FROM fetch_log WHERE date_key LIKE 'id:%'"
                                " AND status IN ('ok', 'empty', 'http_404')"))
    saved = set(conn.execute("SELECT metric, date_key FROM raw_json WHERE metric IN (?, ?)", (DETAIL, WORKOUTS)))
    saved |= {(FILE, str(r[0])) for r in conn.execute("SELECT activity_id FROM routes")}
    out = []
    for (activity_id,) in conn.execute("SELECT activity_id FROM activities WHERE activity_id > 0 ORDER BY start_time_local DESC"):
        parts, tried = [], 0
        for part in (FILE, DETAIL, WORKOUTS):
            item = (part, f"id:{activity_id}")
            last_run, dates = failed.get(item, ("", ()))
            if (part, str(activity_id)) in saved or (item in answered and item not in failed) \
                    or last_run == run_at or len(dates) >= GIVE_UP_DAYS:
                continue
            parts.append(part)
            tried = max(tried, place.get(item, 0))
        if parts:
            out.append((tried, activity_id, parts))
    return [(activity_id, parts) for _, activity_id, parts in sorted(out, key=lambda o: o[0])]


def pull_routes(conn, client, run_at: str, throttle: "Throttle", counts: Counter) -> int:
    """Fetch what Garmin workouts are still missing: the recording, the full
    record (splits, measurements) and any structured workout. Each part is
    asked for separately, so one that fails doesn't lose the others. Returns how
    many workouts got something."""
    fetch = {FILE: client.download_activity, DETAIL: client.get_activity, WORKOUTS: client.get_activity_workouts}
    progress, in_a_row = 0, 0
    for activity_id, parts in unfinished(conn, run_at)[:MAX_ROUTE_DOWNLOADS]:
        if in_a_row >= NOT_WORKING:
            LOG.warning("Garmin keeps failing, so the remaining workouts will wait for the next sync")
            break
        got_any = False
        for part in parts:
            payload, status = None, "empty"
            try:
                payload = throttle.call(lambda part=part: fetch[part](activity_id))
            except HttpError as exc:
                status = f"http_{exc.status_code}"
            except GarminPersonalApiError:
                status = "error"
            if part == FILE and status in ("http_400", "http_403", "http_404"):
                # One leg may have no file of its own. Another's may just not be ready yet.
                leg = leg_of(conn, activity_id)
                payload = kept_original(conn, leg[0]) if leg else None
                status = "empty" if payload else "no_file"
            in_a_row = in_a_row + 1 if status == "error" or status in {f"http_{s}" for s in throttle.RETRYABLE} else 0
            if status != "empty":
                LOG.log(logging.WARNING if part == FILE else logging.DEBUG, "%s %s -> %s", part, activity_id, status)
                counts["routes:error" if part == FILE else f"{part}:error"] += 1
            elif payload and part == FILE:
                status = "ok" if save_download(conn, activity_id, payload, counts) else "empty"
            elif payload:
                upsert_raw(conn, part, str(activity_id), payload, now_iso())
                counts[f"{part}:ok"] += 1
                status = "ok"
            got_any = got_any or status in ("ok", "empty")
            log_fetch(conn, run_at, part, f"id:{activity_id}", status)
            conn.commit()
            throttle.wait()
        enrich_activity(conn, activity_id)   # no-op when there's no detail
        conn.commit()
        progress += got_any
    return progress


# --------------------------------------------------------------------------
# csv export
# --------------------------------------------------------------------------

def export_csv(conn, out_dir: Path, pivot_fields: int) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []

    for table in ("daily_metrics", "activities", "fetch_log"):
        cursor = conn.execute(f"SELECT * FROM {table}")
        columns = [d[0] for d in cursor.description]
        target = out_dir / f"{table}.csv"
        with target.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            writer.writerows(cursor)
        written.append(target)

    # Wide daily view of the most consistently populated numeric fields.
    top = conn.execute(
        "SELECT metric || '.' || field AS col FROM daily_metrics"
        " WHERE value_num IS NOT NULL AND length(date_key) = 10"
        " GROUP BY col ORDER BY COUNT(DISTINCT date_key) DESC, col LIMIT ?",
        (pivot_fields,),
    ).fetchall()
    columns = [row[0] for row in top]

    if columns:
        dates = [
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT date_key FROM daily_metrics"
                " WHERE length(date_key) = 10 ORDER BY date_key"
            )
        ]
        grid = {d: {} for d in dates}
        for date_key, col, value in conn.execute(
            "SELECT date_key, metric || '.' || field, value_num FROM daily_metrics"
            " WHERE value_num IS NOT NULL AND length(date_key) = 10"
        ):
            if date_key in grid and col in set(columns):
                grid[date_key][col] = value

        target = out_dir / "daily_wide.csv"
        with target.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["date"] + columns)
            for date_key in dates:
                writer.writerow([date_key] + [grid[date_key].get(c) for c in columns])
        written.append(target)

    return written


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Pull Garmin Personal API data into SQLite and CSV.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--days", type=int, default=30,
                        help="Number of days back from today to pull")
    parser.add_argument("--start", help="Start date YYYY-MM-DD (overrides --days)")
    parser.add_argument("--end", help="End date YYYY-MM-DD")
    parser.add_argument("--db", default="garmin.db", help="SQLite database path")
    parser.add_argument("--csv-dir", default=None,
                        help="Also export CSVs to this directory (e.g. csv)")
    parser.add_argument("--pivot-fields", type=int, default=60,
                        help="Columns in daily_wide.csv")
    parser.add_argument("--metrics", default=None,
                        help="Comma-separated metrics to pull (default: the "
                             "standard set). Use --list-metrics to see names.")
    parser.add_argument("--skip-metrics", default="",
                        help="Comma-separated metrics to exclude")
    parser.add_argument("--no-activities", action="store_true",
                        help="Skip the activity list")
    parser.add_argument("--redo-workouts", action="store_true",
                        help="Only work out old activities again, up to "
                             f"{MAX_ROUTE_DOWNLOADS} at a time, downloading those that weren't kept")
    parser.add_argument("--older", action="store_true",
                        help="Only fetch what's missing from --start to --end (by default, "
                             f"up to {RECENT_DAYS} days ago), newest first. It can be stopped and carried on")
    parser.add_argument("--max-activities", type=int, default=0,
                        help="Stop listing activities after this many (0 = no limit)")
    parser.add_argument("--rate-per-minute", type=float,
                        default=float(os.environ.get("GARMIN_RATE_PER_MINUTE", 90)),
                        help="Steady request rate to Garmin")
    parser.add_argument("--rate-per-hour", type=int,
                        default=int(os.environ.get("GARMIN_RATE_PER_HOUR", 1500)),
                        help="Hard cap on requests per hour")
    parser.add_argument("--rate-burst", type=int,
                        default=int(os.environ.get("GARMIN_RATE_BURST", 10)),
                        help="Requests allowed back-to-back before pacing starts")
    parser.add_argument("--pause", type=float, default=0.0,
                        help="Seconds between requests (rate limits are undocumented)")
    parser.add_argument("--api-key-file", default=None, help="Path to key file")
    parser.add_argument("--list-metrics", action="store_true",
                        help="List metric names and exit")
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)-7s %(message)s",
        stream=sys.stderr,
    )

    if args.list_metrics:
        for metric in METRICS:
            flag = "default" if metric.default else "opt-in"
            print(f"{metric.name:32} {metric.kind:6} {flag}")
        return 0

    if args.older and not args.start:
        sys.exit("--older needs --start")
    end = (date.fromisoformat(args.end) if args.end
           else date.today() - timedelta(days=RECENT_DAYS if args.older else 0))
    start = (date.fromisoformat(args.start) if args.start
             else end - timedelta(days=args.days - 1))
    if start > end:
        sys.exit(f"--start ({start}) is after --end ({end})")

    if args.metrics:
        names = [n.strip() for n in args.metrics.split(",") if n.strip()]
        unknown = [n for n in names if n not in METRICS_BY_NAME]
        if unknown:
            sys.exit(f"Unknown metric(s): {', '.join(unknown)}\n"
                     f"Run --list-metrics to see valid names.")
        selected = [METRICS_BY_NAME[n] for n in names]
    else:
        selected = [m for m in METRICS if m.default]

    skip = {n.strip() for n in args.skip_metrics.split(",") if n.strip()}
    selected = [m for m in selected if m.name not in skip]

    try:
        api_key = resolve_api_key(key_file=args.api_key_file) if args.api_key_file \
            else resolve_api_key()
    except Exception as exc:
        sys.exit(
            f"Could not find a Garmin Personal API key ({exc}).\n\n"
            "Create one at https://connect.garmin.com/app/settings/personalApiToken\n"
            "then save it:\n\n"
            "    mkdir -p ~/.config/garmin\n"
            "    printf '%s' 'YOUR_KEY' > ~/.config/garmin/connect-personal-api-key\n"
            "    chmod 600 ~/.config/garmin/connect-personal-api-key\n"
        )

    if args.redo_workouts:
        LOG.info("Working out old workouts again in %s", args.db)
    else:
        LOG.info("Pulling %s .. %s into %s", start, end, args.db)

    try:
        with PersonalApiAuthenticator() as authenticator:
            token = authenticator.obtain_token(api_key)
    except GarminPersonalApiError as exc:
        sys.exit(f"Could not exchange the API key for a token: {exc}\n"
                 "If the key expired, create a new one in Garmin Connect.")
    except requests.RequestException as exc:
        sys.exit(f"Could not reach Garmin ({type(exc).__name__}). Check the internet connection.")

    conn = init_db(Path(args.db))
    run_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")    # tells this run from any other
    counts: Counter = Counter()

    try:
        per_hour = max(1, int(args.rate_per_hour * OLDER_SHARE)) if args.older else args.rate_per_hour
        limiter = RateLimiter(conn, args.rate_per_minute, per_hour, args.rate_burst)
        throttle = Throttle(args.pause, limiter)
        order = {"once": 0, "range": 1, "daily": 2}
        with GarminPersonalApiClient(token.access_token) as client:
            if args.redo_workouts:
                redo_workouts(conn, client, throttle, counts)
                selected = []
            elif args.older:
                pull_older(conn, client, selected, not args.no_activities, start, end, run_at, throttle, counts)
                selected = []
            for metric in sorted(selected, key=lambda m: order[m.kind]):
                pull_metric(conn, client, metric, start, end, run_at, throttle, counts)
            if not args.redo_workouts and not args.older:
                retry_missed(conn, client, selected, not args.no_activities, run_at, throttle, counts)
            if not args.no_activities and not args.redo_workouts and not args.older:
                pull_activities(conn, client, start, end, run_at,
                                args.max_activities, throttle, counts)
                pull_routes(conn, client, run_at, throttle, counts)
        print(f"\n  rate limiter: {limiter.requests} requests at up to "
              f"{args.rate_per_minute:.0f}/min, {limiter.hour_count}/{per_hour} used"
              f" this hour, {limiter.waited:.0f}s spent pacing", file=sys.stderr)
        if throttle.backoffs:
            print(f"  Garmin still answered 429 {throttle.backoffs}x — rate halved for 10 min",
                  file=sys.stderr)
        conn.commit()
    except ConnectionLost as exc:
        conn.commit()
        sys.exit(f"Lost the connection to Garmin ({exc}). What arrived is saved, and the next sync"
                 " carries on from here.")
    except KeepsFailing:
        conn.commit()
        sys.exit("Garmin kept failing, so this stopped. What arrived is saved. Try again later, and it"
                 " carries on from here.")

    marked = mark_duplicates(conn)
    if marked:
        print(f"\n  flagged {marked} duplicate recording(s)", file=sys.stderr)

    print("\n=== Pull summary ===", file=sys.stderr)
    for key in sorted(counts):
        print(f"  {key:46} {counts[key]}", file=sys.stderr)

    fields = conn.execute("SELECT COUNT(*) FROM daily_metrics").fetchone()[0]
    activities = conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0]
    print(f"\n  daily_metrics rows: {fields}", file=sys.stderr)
    print(f"  activities rows:    {activities}", file=sys.stderr)
    print(f"  database:           {Path(args.db).resolve()}", file=sys.stderr)

    if args.csv_dir:
        written = export_csv(conn, Path(args.csv_dir), args.pivot_fields)
        print("\n  CSV written:", file=sys.stderr)
        for path in written:
            print(f"    {path}", file=sys.stderr)

    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
