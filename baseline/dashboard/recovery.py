"""Source-aware inputs and local preferences for the Recovery tab."""

from __future__ import annotations

import math
import sqlite3
from datetime import date, datetime, timedelta, timezone

from baseline.storage import has_table
from baseline.training.metrics import monday

PREFIX = "recovery."
TIMER = PREFIX + "timer"
TIMER_LIMIT_HOURS = 96
INTENSITY_LIMIT_MINUTES = 7 * 24 * 60 * 2
SETTINGS = {
    "weekly_intensity_goal": (1, INTENSITY_LIMIT_MINUTES, True,
                              "Enter a weekly intensity goal of 1 to 20160 whole minutes."),
    "age": (18, 120, True, "Enter an age of 18 to 120 whole years."),
    "height_cm": (100, 250, False, "Enter a height of 100 to 250 cm."),
}
READINGS = ("sleep_seconds", "hrv", "resting_hr", "weight", "body_battery", "stress")

# The two daily summaries use different names for the same quantities. Keep
# each day's pair together and prefer the newer daily-summaries endpoint.
INTENSITY_FIELDS = {
    "daily_summaries": ("intensityMinutes.moderate", "intensityMinutes.vigorous"),
    "user_summary": ("moderateIntensityMinutes", "vigorousIntensityMinutes"),
}
WATER_FACTORS = {"ml": 1.0, "l": 1000.0, "fl_oz_us": 29.5735295625, "fl_oz_imp": 28.4130625}


def _in_range(value: object, minimum: float, maximum: float) -> bool:
    return type(value) in (int, float) and minimum <= value <= maximum


def settings_changes(body: dict, now: datetime) -> dict:
    """Validate the entire partial update before writing any preference."""
    if not body or set(body) - {*SETTINGS, "timer_hours"}:
        raise ValueError("Send a Recovery setting to change.")

    changes = {}
    for key, value in body.items():
        if key == "timer_hours":
            if value is not None and not _in_range(value, 0, TIMER_LIMIT_HOURS):
                raise ValueError("Enter 0 to 96 hours from your watch's recovery timer.")
            changes[TIMER] = None if value is None else {
                "duration_s": round(value * 3600),
                "entered_at": now.astimezone(timezone.utc).isoformat(timespec="seconds"),
            }
            continue

        minimum, maximum, whole, message = SETTINGS[key]
        if value is not None and (not _in_range(value, minimum, maximum) or (whole and type(value) is not int)):
            raise ValueError(message)
        changes[PREFIX + key] = value
    return changes


def settings_view(saved: dict) -> dict:
    return {key: saved.get(PREFIX + key) for key in SETTINGS}


def timer_snapshot(saved: dict, now: datetime) -> dict:
    """Time left on the watch value the user copied at the recorded UTC time."""
    missing = {"state": "missing", "seconds_left": None, "duration_s": None, "entered_at": None, "ends_at": None}
    item = saved.get(TIMER)
    if not isinstance(item, dict):
        return missing
    duration = item.get("duration_s")
    if type(duration) is not int or not _in_range(duration, 0, TIMER_LIMIT_HOURS * 3600):
        return missing

    try:
        entered = datetime.fromisoformat(item["entered_at"])
        if entered.tzinfo is None:
            return missing
        entered = entered.astimezone(timezone.utc)
        ends = entered + timedelta(seconds=duration)
    except (KeyError, TypeError, ValueError, OverflowError):
        return missing

    remaining = max(0, min(duration, math.ceil((ends - now).total_seconds())))
    return {"state": "counting" if remaining else "ended", "seconds_left": remaining,
            "duration_s": duration, "entered_at": entered.isoformat(), "ends_at": ends.isoformat()}


def _daily_intensity(conn: sqlite3.Connection | None, start: date, today: date) -> dict[date, tuple[float, float]]:
    if conn is None:
        return {}
    pairs = {}
    for day, dataset, field, value in conn.execute(
            "SELECT date_key, metric, field, value_num FROM daily_metrics "
            "WHERE length(date_key) = 10 AND date_key BETWEEN ? AND ? "
            "AND metric IN ('daily_summaries', 'user_summary') "
            "AND field IN ('intensityMinutes.moderate', 'intensityMinutes.vigorous', "
            "'moderateIntensityMinutes', 'vigorousIntensityMinutes') AND value_num BETWEEN 0 AND 1440",
            (start.isoformat(), today.isoformat())):
        try:
            actual_day = date.fromisoformat(day)
        except ValueError:
            continue
        pairs.setdefault(actual_day, {}).setdefault(dataset, {})[field] = value

    complete = {}
    for day, datasets in pairs.items():
        for dataset, (moderate, vigorous) in INTENSITY_FIELDS.items():
            row = datasets.get(dataset, {})
            if moderate in row and vigorous in row:
                complete[day] = row[moderate], row[vigorous]
                break
    return complete


def _intensity_week(start: date, today: date, covered: list[tuple[float, float]]) -> dict:
    end = start + timedelta(days=6)
    mod = sum(pair[0] for pair in covered) if covered else None
    vig = sum(pair[1] for pair in covered) if covered else None
    return {"weighted_minutes": mod + 2 * vig if covered else None, "moderate_minutes": mod,
            "vigorous_minutes": vig, "days": len(covered), "elapsed_days": (min(today, end) - start).days + 1,
            "start": start.isoformat(), "end": end.isoformat()}


def weekly_intensity(conn: sqlite3.Connection | None, today: date, goal: int | None) -> dict:
    start = monday(today)
    covered = list(_daily_intensity(conn, start, today).values())
    return {"goal_minutes": goal, **_intensity_week(start, today, covered)}


def intensity_history(conn: sqlite3.Connection, today: date) -> list[dict]:
    """All logged weeks with at least one complete Garmin intensity pair."""
    groups: dict[date, list[tuple[float, float]]] = {}
    for day, minutes in _daily_intensity(conn, date.min, today).items():
        groups.setdefault(monday(day), []).append(minutes)
    return [_intensity_week(start, today, groups[start]) for start in sorted(groups)]


def hydration(conn: sqlite3.Connection | None, today: date) -> dict:
    """Use one daily drink log. A goal is local to that Garmin day's entry."""
    day = today.isoformat()
    empty = {"value_ml": None, "goal_ml": None, "date": day, "source": None}
    if conn is None:
        return empty

    garmin = dict(conn.execute(
        "SELECT field, value_num FROM daily_metrics WHERE metric = 'hydration' "
        "AND date_key = ? AND field IN ('valueInML', 'goalInML')", (day,)))
    value, goal = garmin.get("valueInML"), garmin.get("goalInML")
    if type(value) in (int, float) and math.isfinite(value) and value >= 0:
        return {**empty, "value_ml": value, "source": "garmin",
                "goal_ml": goal if type(goal) in (int, float) and math.isfinite(goal) and goal > 0 else None}

    if not has_table(conn, "field_info"):
        return empty
    apple = conn.execute(
        "SELECT d.value_num, f.unit FROM daily_metrics d JOIN field_info f ON f.field = d.field "
        "WHERE d.metric = 'apple_health' AND d.date_key = ? "
        "AND (d.field = 'hk.DietaryWater' OR d.field GLOB 'hk.DietaryWater.*') AND d.value_num IS NOT NULL",
        (day,)).fetchall()
    # Older imports may leave one aggregate per unit. The original intervals
    # are no longer present, so we cannot tell whether those aggregates overlap.
    if len(apple) == 1:
        value, unit = apple[0]
        factor = WATER_FACTORS.get((unit or "").lower())
        if factor is not None and type(value) in (int, float) and value >= 0 and math.isfinite(value * factor):
            return {**empty, "value_ml": round(value * factor, 3), "source": "apple"}
    return empty


def garmin_status_series(conn: sqlite3.Connection, fields: list[str], through: str) -> list[tuple[str, float, str, str]]:
    """A Garmin status of zero is possible. Exclude negative missing sentinels."""
    marks = ",".join("?" for _ in fields)
    priority = {f: i for i, f in enumerate(fields)}
    values = {}
    for day, value, field in conn.execute(
            f"SELECT date_key, value_num, field FROM daily_metrics WHERE metric IN ('daily_summaries', 'user_summary', 'stress') "
            f"AND length(date_key) = 10 AND date_key <= ? AND field IN ({marks}) AND value_num BETWEEN 0 AND 100 "
            "ORDER BY CASE metric WHEN 'daily_summaries' THEN 0 WHEN 'user_summary' THEN 1 ELSE 2 END",
            (through, *fields)):
        if day not in values or priority[field] < priority[values[day][3]]:
            values[day] = (day, value, "garmin", field)
    return [values[day] for day in sorted(values)]
