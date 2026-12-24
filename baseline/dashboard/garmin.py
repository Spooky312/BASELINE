"""Garmin's own data, by topic.

Every field Garmin's Personal API documents has a label, unit and kind in
garmin_fields.json (built by tools/garmin_fields.py from Garmin's API
description). A topic page shows everything its data sets hold: a card with a
trend for each number, the latest of each status, each list's latest day,
and settings. Only what has data is shown.

Garmin's own scores, such as sleep score, Body Battery and training effect, are
Garmin's calculations. They're shown as Garmin gives them, not checked here.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# Missing, every label and unit would be wrong without a sign, so it's an error instead.
FIELDS_FILE = Path(__file__).with_name("garmin_fields.json")
FIELDS: dict[str, dict[str, list]] = json.loads(FIELDS_FILE.read_text())["fields"]

# Bookkeeping, not measurements: ids, clocks, time zones and versions.
NOISE = re.compile(r"(Pk$|PK$|Id$|Ids?\b|Uuid|uuid|[Vv]ersion|Timestamp|timestamp|Gmt|GMT|Local$|[Oo]ffset|calendarDate|"
                   r"userProfile|deviceId|^date$|\.date$|\.localDate$|Time\.(hour|minute|second|nano)$|displayName|"
                   r"[Uu]rl$|imageType|languageCode|regionCode|includes|rule|Rule|educationContent|index$|\[len\]$|"
                   r"optimalStart$|optimalEnd$)")   # Garmin's target band for a sleep stage: shown on Sleep's stage chart
# Text worth showing: short codes such as a status or rating, never notes or names.
STATE = re.compile(r"(status|Status|qualifierKey|[Ff]eedback|[Pp]hase|[Ss]everity|[Cc]lassifier|cycleType|"
                   r"breathingDisruption|sleepResultType|sleepQualityType|[Ii]nsight)$")
CODE = re.compile(r"^[A-Za-z0-9_ ./-]{1,48}$")
# A list that only names the columns of a reading list, such as spO2HourlyAveragesDescriptorList for
# spO2HourlyAverages. Not worth a table of its own: it's used to label the readings instead.
DESCRIBES = re.compile(r"(Value)?Descriptors?(DTO)?(List)?$")
# Columns of reading lists, by the name the column list gives them. Garmin gives no unit for the level.
READINGS = {"spo2Level": ("SpO₂", "%", "higher"), "monitoringEnvironmentLevel": ("Acclimation level", "", None),
            "bodyBatteryLevel": ("Body Battery", "", "higher"), "heartrate": ("Heart rate", "bpm", None),
            "stressLevel": ("Stress", "", "lower")}
READING_LISTS = {"spO2HourlyAverages": "Hourly SpO₂", "monitoringEnvironmentValues": "Acclimation readings",
                 "bodyBatteryValuesArray": "Body Battery readings", "heartRateValues": "Heart-rate readings",
                 "stressValuesArray": "Stress readings"}


def _key(field: str) -> str:
    return re.sub(r"\[\d+\]", "[]", field)


# ----------------------------------------------------------------- labels
# Readable names from Garmin's field names, also for fields its docs leave out.

WORDS = {"hrv": "HRV", "spo2": "SpO₂", "spo2hr": "SpO₂ heart rate", "bmr": "BMR", "vo2": "VO₂", "vo2max": "VO₂ max", "bmi": "BMI",
         "avg": "average", "max": "maximum", "min": "minimum", "hr": "heart rate", "rem": "REM", "sec": "seconds",
         "secs": "seconds", "mins": "minutes", "num": "number", "dto": "", "dtos": "", "gmt": "UTC"}
WRAPPERS = {"dailySleepDTO", "dailyNutritionContent", "summaryDTO", "metadataDTO"}
GENERIC = {"value", "values", "qualifierKey", "optimalStart", "optimalEnd", "baseline", "actual", "feedback", "status",
           "average", "min", "max", "total", "goal", "low", "high"}


TOKENS = [(r"(?i)spo2", " Qspo "), (r"(?i)vo2", " Qvo "), (r"(\d+)Min(?=[A-Z]|$)", r" \1-minute "),
          (r"(?i)hrv", " Qhrv "), (r"(?i)bmr", " Qbmr "), (r"(?i)bmi", " Qbmi "), (r"SWOLF", " Qswolf ")]
DONE = {"qspo": "SpO₂", "qvo": "VO₂", "qhrv": "HRV", "qbmr": "BMR", "qbmi": "BMI", "qswolf": "SWOLF"}
# Said by the unit instead, or adding nothing.
DROP = r"\b(in (seconds|milliseconds|minutes|meters|grams|ml|millis)|seconds|secs|sec|milliseconds|millis|in ml|value|values|in cm)$"


def words(name: str) -> str:
    for pattern, sub in TOKENS:
        name = re.sub(pattern, sub, name)
    parts = re.findall(r"\d+-minute|Q[a-z]+|[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", name.replace("_", " "))
    out = [DONE.get(p.lower()) or WORDS.get(p.lower(), p.lower()) for p in parts]
    text = re.sub(r"\s+", " ", " ".join(w for w in out if w)).strip()
    return re.sub(DROP, "", text).strip() or text


def label(path: str) -> str:
    """A readable name: the last part, with the part before it when that alone says little."""
    parts = [p.replace("[]", "") for p in path.split(".") if p.replace("[]", "") not in WRAPPERS]
    if not parts:
        return words(path)
    if len(parts) > 1 and parts[-1] in ("value", "values"):       # sleepScores.overall.value: the score itself
        text = words(parts[-2])
        return text[:1].upper() + text[1:]
    text = words(parts[-1])
    if len(parts) > 1 and (parts[-1] in GENERIC or len(text.split()) < 2):
        text = f"{words(parts[-2])}: {text}"
    return text[:1].upper() + text[1:]




def describe(metric: str, field: str) -> dict:
    """{label, unit, kind, scale} for one stored field. Garmin sometimes wraps a
    reply in more than its docs show (dailySleepDTO), so the wrapper is ignored."""
    known = FIELDS.get(metric, {})
    parts = _key(field).split(".")
    for i in range(len(parts)):
        hit = known.get(".".join(parts[i:]))
        if hit:
            return {"label": hit[0], "unit": hit[1], "kind": hit[2], "scale": hit[3] if len(hit) > 3 else 1}
    return {"label": label(_key(field)), "unit": "", "kind": "number", "scale": 1}


def fmt(value, unit: str) -> str:
    """A value as text, for tables and settings."""
    if isinstance(value, bool) or value is None:
        return {True: "yes", False: "no", None: ""}[value]
    if isinstance(value, str):
        return pretty(value)
    if unit == "s":
        s = round(value)
        return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"
    text = f"{value:,.2f}".rstrip("0").rstrip(".") if isinstance(value, float) else f"{value:,}"
    return f"{text} {unit}".strip()


def pretty(code: str) -> str:
    """GOOD_SLEEP -> Good sleep. Free text is left as it is."""
    if re.fullmatch(r"[A-Z0-9_]+", code or ""):
        code = code.replace("_", " ").lower()
        return code[:1].upper() + code[1:]
    return code


# The parts of Garmin's sleep score, named as on its cards and ratings.
SCORE_PARTS = {"totalDuration": "duration", "deepPercentage": "deep sleep", "remPercentage": "REM sleep",
               "lightPercentage": "light sleep", "restlessness": "restlessness", "awakeCount": "times awake", "stress": "stress"}

# Cards first in each topic, with our own wording. (field ends with, label, unit, better, note).
# A field that isn't here still gets a card, after these.
K = tuple
TOPICS: dict[str, dict] = {
    "sleep": {
        "title": "Sleep", "icon": "moon", "color": "var(--c-blue)", "metrics": ["sleep", "sleep_summaries"],
        "intro": "Garmin's sleep tracking: its score, how your night was spent, what your body needed, and naps.",
        "key": [K(("sleepScores.overall.value", "Sleep score", "", "higher", "Garmin's score out of 100.")),
                K(("sleepTimeSeconds", "Sleep", "s", None, "Measured sleep, without naps.")),
                K(("sleepNeed.actual", "Sleep need", "s", None, "What Garmin suggested for that night, after recent sleep, training and HRV.", 60)),
                K(("sleepNeed.baseline", "Usual sleep need", "s", None, "", 60)),
                K(("deepSleepSeconds", "Deep sleep", "s", None, "")), K(("remSleepSeconds", "REM sleep", "s", None, "")),
                K(("lightSleepSeconds", "Light sleep", "s", None, "")), K(("awakeSleepSeconds", "Awake", "s", None, "")),
                K(("awakeCount", "Times awake", "", "lower", "")), K(("avgSleepStress", "Stress during sleep", "", "lower", "")),
                K(("napTimeSeconds", "Naps", "s", None, "")),
                *[K((f"sleepScores.{part}.value", f"Sleep score: {name}", "", "higher", "")) for part, name in SCORE_PARTS.items()]]},
    "heart": {
        "title": "Heart and HRV", "icon": "heart", "color": "var(--c-red)", "metrics": ["heart_rate", "hrv", "hrv_summaries"],
        "intro": "Heart rate through the day and heart rate variability overnight, with Garmin's own HRV status.",
        "key": [K(("restingHeartRate", "Resting heart rate", "bpm", "lower", "")),
                K(("lastSevenDaysAvgRestingHeartRate", "Resting heart rate, 7-day average", "bpm", "lower", "")),
                K(("lastNightAvg", "HRV last night", "ms", None, "Garmin's overnight average.")),
                K(("weeklyAvg", "HRV 7-day average", "ms", None, "")),
                K(("lastNight5MinHigh", "HRV highest 5 minutes", "ms", None, "")),
                K(("baseline.balancedLow", "HRV usual range: low", "ms", None, "Garmin's balanced range for you.")),
                K(("baseline.balancedUpper", "HRV usual range: high", "ms", None, "")),
                K(("maxHeartRate", "Highest heart rate", "bpm", None, "")), K(("minHeartRate", "Lowest heart rate", "bpm", None, ""))]},
    "stress": {
        "title": "Stress and Body Battery", "icon": "battery", "color": "var(--c-green)", "metrics": ["stress", "body_battery"],
        "intro": "Garmin's stress level and Body Battery, from heart rate variability through the day. Both are Garmin's estimates.",
        "key": [K(("values.overallStressLevel", "Average stress", "", "lower", "Garmin's 0 to 100 scale.")),
                K(("values.highStressDuration", "High stress", "s", "lower", "")),
                K(("values.mediumStressDuration", "Medium stress", "s", None, "")),
                K(("values.lowStressDuration", "Low stress", "s", None, "")),
                K(("values.restStressDuration", "Rest", "s", "higher", "")),
                K(("charged", "Body Battery charged", "", None, "")), K(("drained", "Body Battery drained", "", None, ""))]},
    "breathing": {
        "title": "Breathing and blood oxygen", "icon": "lungs", "color": "var(--c-lightblue)", "metrics": ["spo2"],
        "intro": "Blood oxygen (SpO₂) and how you adjusted to altitude. A wrist reading isn't a medical test.",
        "key": [K(("averageSpO2", "Average SpO₂", "%", None, "")), K(("lowestSpO2", "Lowest SpO₂", "%", None, "")),
                K(("avgSleepSpO2", "SpO₂ during sleep", "%", None, ""))]},
    "activity": {
        "title": "Daily activity", "icon": "walk", "color": "var(--c-green)", "metrics": ["user_summary", "steps", "wellness_activity_summaries"],
        "intro": "Garmin's whole-day totals: steps, floors, intensity minutes and calories, and activities it found by itself.",
        "key": [K(("totalSteps", "Steps", "", "higher", "")), K(("dailyStepGoal", "Step goal", "", None, "")),
                K(("moderateIntensityMinutes", "Moderate intensity", "min", "higher", "")),
                K(("vigorousIntensityMinutes", "Vigorous intensity", "min", "higher", "Garmin counts these twice towards its weekly goal.")),
                K(("intensityMinutesGoal", "Intensity minutes goal", "min", None, "")),
                K(("floorsAscended", "Floors up", "", None, "")), K(("floorsDescended", "Floors down", "", None, "")),
                K(("activeKilocalories", "Active calories", "kcal", None, "")), K(("bmrKilocalories", "Resting calories (BMR)", "kcal", None, "")),
                K(("highlyActiveSeconds", "Highly active", "s", None, "")), K(("activeSeconds", "Active", "s", None, "")),
                K(("sedentarySeconds", "Sitting", "s", "lower", "")), K(("averageStressLevel", "Average stress", "", "lower", "")),
                K(("bodyBatteryHighestValue", "Body Battery high", "", None, "")), K(("bodyBatteryLowestValue", "Body Battery low", "", None, "")),
                K(("averageWakingRespirationValue", "Breathing rate awake", "br/min", None, "")),
                K(("averageSpo2", "Average SpO₂", "%", None, ""))]},
    "fitness": {
        "title": "Fitness", "icon": "gauge", "color": "var(--c-blue)", "metrics": ["vo2_max", "fitness_age"],
        "intro": "Garmin's VO₂ max estimates and fitness age. Both are estimates from workouts and your profile.",
        "key": [K(("generic.vo2MaxPreciseValue", "VO₂ max, running", "ml/kg/min", "higher", "")),
                K(("cycling.vo2MaxPreciseValue", "VO₂ max, cycling", "ml/kg/min", "higher", "")),
                K(("fitnessAge", "Fitness age", "years", "lower", "")), K(("achievableFitnessAge", "Achievable fitness age", "years", None, "")),
                K(("chronologicalAge", "Age", "years", None, ""))]},
    "body": {
        "title": "Body", "icon": "scale", "color": "var(--c-blue)", "metrics": ["weight", "weight_all"],
        "intro": "Weigh-ins from a Garmin scale or Garmin Connect, and the body composition a smart scale estimates.",
        "snapshot": ["weight_goals"],
        "key": [K(("latestWeight.weight", "Weight", "kg", None, "")), K(("latestWeight.bodyFat", "Body fat", "", None, "")),
                K(("latestWeight.muscleMass", "Muscle mass", "", None, ""))]},
    "food": {
        "title": "Food and water", "icon": "leaf", "color": "var(--c-green)", "metrics": ["food_logs", "hydration"],
        "intro": "What you logged in Garmin Connect. Averages only count days with a log.",
        "key": [K(("dailyNutritionContent.calories", "Energy eaten", "kcal", None, "")),
                K(("dailyNutritionContent.protein", "Protein", "g", None, "")), K(("dailyNutritionContent.carbs", "Carbohydrates", "g", None, "")),
                K(("dailyNutritionContent.fat", "Fat", "g", None, "")), K(("dailyNutritionGoals.calories", "Energy goal", "kcal", None, "")),
                K(("valueInML", "Water", "ml", None, "")), K(("goalInML", "Water goal", "ml", None, "")),
                K(("sweatLossInML", "Sweat loss", "ml", None, "Garmin's estimate."))]},
    "cycle": {
        "title": "Cycle", "icon": "calendar", "color": "var(--c-red)", "metrics": ["menstrual_cycle_summary", "menstrual_cycle_day_view"],
        "intro": "Cycle and pregnancy tracking from Garmin Connect, including Garmin's own analysis. Only shown if you track it.",
        "key": [K(("dayInCycle", "Day of cycle", "", None, "")), K(("predictedCycleLength", "Predicted cycle length", "days", None, "")),
                K(("periodLength", "Period length", "days", None, "")), K(("medianCycleLength", "Usual cycle length", "days", None, ""))]},
    "summary": {
        "title": "Garmin's daily summary", "icon": "grid", "color": "var(--c-lightblue)", "metrics": ["daily_summaries"],
        "intro": "Garmin's newer all-in-one daily summary. Much of it repeats the other topics, in Garmin's newer layout, "
                 "and it adds a few things, such as jet lag.",
        "key": []},
    "workouts": {
        "title": "Garmin's workout scores", "icon": "run", "color": "var(--c-red)", "metrics": [], "workouts": True,
        "intro": "Garmin's own figures for each workout, per day: training effect, its training load and more. They're "
                 "Garmin's calculations, separate from this app's effort and load.",
        "key": []},
    "settings": {
        "title": "Garmin settings", "icon": "sliders", "color": "var(--c-blue)", "metrics": [],
        "snapshot": ["profile_settings", "heart_rate_zones"],
        "intro": "Your Garmin Connect profile and heart-rate zones, as Garmin last sent them.", "key": []},
}

# Per workout, from Garmin's list of workouts, added up for each day.
# (field, label, unit, how a day combines them, better)
WORKOUT_FIELDS = [
    ("activityTrainingLoad", "Garmin training load", "", "sum", None),
    ("aerobicTrainingEffect", "Aerobic training effect", "", "max", None),
    ("anaerobicTrainingEffect", "Anaerobic training effect", "", "max", None),
    ("vO2MaxValue", "VO₂ max after the workout", "ml/kg/min", "last", "higher"),
    ("differenceBodyBattery", "Body Battery used", "", "sum", None),
    ("moderateIntensityMinutes", "Moderate intensity", "min", "sum", None),
    ("vigorousIntensityMinutes", "Vigorous intensity", "min", "sum", None),
    ("waterEstimated", "Water lost (estimate)", "ml", "sum", None),
    ("avgRespirationRate", "Average breathing rate", "br/min", "mean", None),
    ("avgStress", "Average stress", "", "mean", None),
    ("calories", "Calories", "kcal", "sum", None),
    ("lactateThresholdBpm", "Lactate threshold heart rate", "bpm", "last", None),
]


def _cards_query(conn, metrics: list[str]) -> list[tuple]:
    marks = ",".join("?" * len(metrics))
    return conn.execute(
        f"SELECT field, metric, COUNT(DISTINCT date_key) FROM daily_metrics WHERE metric IN ({marks})"
        " AND value_num IS NOT NULL AND length(date_key) = 10 AND field NOT LIKE '%[%' GROUP BY field, metric", metrics).fetchall()


def _series(conn, field: str, metrics: list[str], scale: float) -> list[tuple[str, float]]:
    marks = ",".join("?" * len(metrics))
    order = " ".join(f"WHEN '{m}' THEN {i}" for i, m in enumerate(metrics) if re.fullmatch(r"[a-z_0-9]+", m))
    rows = conn.execute(
        f"SELECT date_key, value_num FROM daily_metrics WHERE field = ? AND metric IN ({marks}) AND value_num IS NOT NULL"
        f" AND length(date_key) = 10 ORDER BY date_key, CASE metric {order} ELSE 99 END", (field, *metrics)).fetchall()
    out: dict[str, float] = {}
    for d, v in rows:
        out.setdefault(d, v * scale)
    return sorted(out.items())


def _card(field: str, label: str, unit: str, better, note: str, rows: list[tuple[str, float]], today: date) -> dict:
    cut30, cut120 = (today - timedelta(days=30)).isoformat(), (today - timedelta(days=120)).isoformat()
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
    return {"field": field, "label": label, "unit": unit, "better": better, "note": note, "refs": [],
            "latest": rows[-1][1], "latest_date": rows[-1][0], "days": len(rows), "first": rows[0][0],
            "mean": round(sum(vals) / len(vals), 2), "min": min(vals), "max": max(vals), "change": change,
            "points": [{"date": d, "value": round(v, 3)} for d, v in rows if d >= (today - timedelta(days=365)).isoformat()],
            "monthly": [{"month": m, "value": round(sum(v) / len(v), 3), "days": len(v)} for m, v in sorted(months.items())]}


def _cards(conn, topic: dict, today: date) -> list[dict]:
    metrics = topic["metrics"]
    if not metrics:
        return []
    found: dict[str, tuple[str, int]] = {}
    for field, metric, days in _cards_query(conn, metrics):
        if NOISE.search(field) or describe(metric, field)["kind"] != "number":
            continue
        if field not in found or days > found[field][1]:
            found[field] = (metric, days)
    keys = topic["key"]
    order = {f: n for n, f in enumerate(found)}

    def rank(field: str) -> tuple:
        k = next((i for i, key in enumerate(keys) if field == key[0] or field.endswith("." + key[0])), None)
        return (0, k) if k is not None else (1, -found[field][1], order[field])

    cards, labels = [], set()
    for field in sorted(found, key=rank):
        metric = found[field][0]
        info = describe(metric, field)
        key = next((key for key in keys if field == key[0] or field.endswith("." + key[0])), None)
        label, unit, better, note = (key[1], key[2], key[3], key[4]) if key else (info["label"], info["unit"], None, "")
        if (label, unit) in labels:              # the same thing in two places, such as v1 and v2 summaries
            continue
        rows = _series(conn, field, metrics, key[5] if key and len(key) > 5 else info["scale"])
        if rows:
            labels.add((label, unit))
            cards.append(_card(field, label, unit, better, note, rows, today))
    return cards


def _workout_cards(conn, today: date) -> list[dict]:
    rows = conn.execute("SELECT substr(start_time_local, 1, 10), payload FROM activities WHERE activity_id > 0"
                        " AND duplicate_of IS NULL AND start_time_local IS NOT NULL ORDER BY start_time_local").fetchall()
    per: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for day, payload in rows:
        try:
            p = json.loads(payload or "{}")
        except ValueError:
            continue
        for field, *_ in WORKOUT_FIELDS:
            v = p.get(field)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                per[field][day].append(v)
    how = {"sum": sum, "max": max, "last": lambda xs: xs[-1], "mean": lambda xs: sum(xs) / len(xs)}
    cards = []
    for field, label, unit, combine, better in WORKOUT_FIELDS:
        series = sorted((d, how[combine](vs)) for d, vs in per[field].items())
        if series:
            note = {"sum": "Added up for each day.", "max": "The highest of the day's workouts.",
                    "last": "From the day's last workout.", "mean": "Averaged over the day's workouts."}[combine]
            cards.append(_card("workout:" + field, label, unit, better, note, series, today))
    return cards


def _states(conn, metrics: list[str], today: date) -> list[dict]:
    """The latest of each short text value, such as HRV status, with the last 30 days' counts."""
    if not metrics:
        return []
    marks = ",".join("?" * len(metrics))
    rows = conn.execute(
        f"SELECT field, metric, date_key, value_text FROM daily_metrics WHERE metric IN ({marks}) AND value_text IS NOT NULL"
        " AND length(date_key) = 10 AND field NOT LIKE '%[%' ORDER BY date_key", metrics).fetchall()
    by: dict[str, list] = defaultdict(list)
    for field, metric, d, text in rows:
        if STATE.search(field) and not NOISE.search(field) and CODE.match(text):
            by[field].append((metric, d, text))
    out, seen = [], set()
    since = (today - timedelta(days=30)).isoformat()
    for field, items in by.items():
        parts = _key(field).split(".")
        if field.endswith("qualifierKey"):            # sleepScores.overall.qualifierKey: Garmin's word for that score
            name = "Sleep score" if parts[-2] == "overall" else f"Sleep score: {SCORE_PARTS.get(parts[-2]) or words(parts[-2]).lower()}"
            label = f"{name} rating"
        else:
            label = describe(items[-1][0], field)["label"]
        if label in seen:
            continue
        seen.add(label)
        counts = Counter(pretty(t) for _, d, t in items if d >= since)
        out.append({"field": field, "label": label, "latest": pretty(items[-1][2]), "date": items[-1][1],
                    "recent": [{"value": v, "days": n} for v, n in counts.most_common(6)]})
    return sorted(out, key=lambda s: s["label"])


def _lists(conn, metrics: list[str]) -> list[dict]:
    """Each list (Body Battery events, naps, meals…) on the latest day it has entries."""
    if not metrics:
        return []
    marks = ",".join("?" * len(metrics))
    latest = conn.execute(
        f"SELECT metric, substr(field, 1, instr(field, '[') - 1) AS list, MAX(date_key) FROM daily_metrics"
        f" WHERE metric IN ({marks}) AND field LIKE '%[%' AND length(date_key) = 10 GROUP BY metric, list", metrics).fetchall()
    out = []
    for metric, name, day in latest:
        if not name or NOISE.search(name) or DESCRIBES.search(name):
            continue
        rows = conn.execute("SELECT field, value_num, value_text FROM daily_metrics WHERE metric = ? AND date_key = ?"
                            " AND field LIKE ? ESCAPE '\\' ORDER BY rowid", (metric, day, name.replace("_", "\\_") + "[%")).fetchall()
        items: dict[int, dict] = defaultdict(dict)
        columns: Counter = Counter()
        details = {}
        for field, num, text in rows:
            m = re.match(re.escape(name) + r"\[(\d+)\]\.(.+)$", field)
            if not m or NOISE.search(m.group(2)) or "[" in m.group(2):
                continue
            info = describe(metric, field)
            value = num * info["scale"] if num is not None else text
            if text is not None and not CODE.match(text) and len(text) > 80:
                continue
            col = column(name, info["label"])
            items[int(m.group(1))][col] = fmt(value, info["unit"])
            columns[col] += 1
            details.setdefault(col, {"field": _key(field), "unit": info["unit"], "kind": "status" if num is None else "number"})
        cols = [c for c, _ in columns.most_common(8)]
        if items and cols:
            out.append({"title": label(name), "date": day, "columns": cols, "column_info": [details[c] for c in cols],
                        "rows": [[items[i].get(c, "") for c in cols] for i in sorted(items)][:50]})
    return out


def column(name: str, text: str) -> str:
    """A table's column, without the list's own name in front of it."""
    prefix = label(name) + ": "
    rest = text[len(prefix):] if text.startswith(prefix) else text
    return rest[:1].upper() + rest[1:]


def _like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _readings(conn, metrics: list[str]) -> list[dict]:
    """Garmin's reading lists, such as hourly SpO₂: rows of bare numbers, with a second list naming each column.
    Only lists kept in full; long ones, such as heart rate every two minutes, are on the day view instead."""
    out = []
    for metric in metrics:
        described = conn.execute(
            "SELECT substr(field, 1, instr(field, '[') - 1) AS name, MAX(date_key) FROM daily_metrics WHERE metric = ?"
            " AND field LIKE '%Descriptor%[%' AND length(date_key) = 10 GROUP BY name", (metric,)).fetchall()
        for desc, day in described:
            found = DESCRIBES.search(desc)
            if not found:
                continue
            entries: dict[int, dict] = defaultdict(dict)
            for field, num, text in conn.execute(
                    "SELECT field, value_num, value_text FROM daily_metrics WHERE metric = ? AND date_key = ?"
                    " AND field LIKE ? ESCAPE '\\'", (metric, day, _like(desc) + "[%")):
                m = re.match(re.escape(desc) + r"\[(\d+)\]\.(\w+)$", field)
                if m:
                    entries[int(m.group(1))][m.group(2)] = text if text is not None else num
            columns = {}
            for e in entries.values():
                key = next((v for k, v in e.items() if k.lower().endswith("key") and isinstance(v, str)), None)
                at = next((v for k, v in e.items() if k.lower().endswith("index") and isinstance(v, (int, float))), None)
                if key and at is not None:
                    columns[int(at)] = key
            prefix = desc[:found.start()]
            arrays = [a for (a,) in conn.execute(
                "SELECT DISTINCT substr(field, 1, instr(field, '[') - 1) FROM daily_metrics WHERE metric = ?"
                " AND field LIKE ? ESCAPE '\\' AND field LIKE '%][%'", (metric, _like(prefix) + "%[%"))
                if not DESCRIBES.search(a)]
            name = prefix if prefix in arrays else arrays[0] if len(arrays) == 1 else None
            if not name or not columns:
                continue
            # Lists over 200 readings are kept as a count only. An average of the days that fit would come
            # from part-days alone, such as heart rate on a day the watch was off for hours.
            cut = conn.execute(
                "SELECT 1 FROM daily_metrics WHERE metric = ? AND field = ? AND date_key NOT IN (SELECT date_key FROM"
                " daily_metrics WHERE metric = ? AND field LIKE ? ESCAPE '\\') LIMIT 1",
                (metric, name + "[len]", metric, _like(name) + "[0][%")).fetchone()
            if not cut:
                last = conn.execute("SELECT MAX(date_key) FROM daily_metrics WHERE metric = ? AND field LIKE ? ESCAPE '\\'"
                                    " AND length(date_key) = 10", (metric, _like(name) + "[%][%")).fetchone()[0]
                out.append({"metric": metric, "name": name, "day": last, "columns": columns})
    return out


def _reading_label(key: str) -> tuple[str, str, str | None]:
    return READINGS.get(key) or (words(key)[:1].upper() + words(key)[1:], "", None)


def _reading_title(name: str) -> str:
    return READING_LISTS.get(name) or label(name)


def _reading_cards(conn, readings: list[dict], today: date) -> list[dict]:
    """Each day's average of each reading, so it has a trend."""
    cards = []
    for r in readings:
        for at, key in sorted(r["columns"].items()):
            if NOISE.search(key) or re.search(r"(?i)status|version", key):
                continue
            rows = conn.execute(
                "SELECT date_key, AVG(value_num) FROM daily_metrics WHERE metric = ? AND field LIKE ? ESCAPE '\\'"
                " AND value_num IS NOT NULL AND length(date_key) = 10 GROUP BY date_key ORDER BY date_key",
                (r["metric"], _like(r["name"]) + f"[%][{at}]")).fetchall()
            if rows:
                name, unit, better = _reading_label(key)
                cards.append(_card(f"reading:{r['metric']}.{r['name']}.{key}", f"{name}, daily average", unit, better,
                                   f"Averaged over each day's readings in {_reading_title(r['name'])}.", rows, today))
    return cards


def _local_shift(conn, metric: str, day: str) -> timedelta | None:
    """How far the day's local clock was from UTC, from a pair such as startTimestampLocal and startTimestampGMT."""
    times = dict(conn.execute("SELECT field, value_text FROM daily_metrics WHERE metric = ? AND date_key = ?"
                              " AND value_text IS NOT NULL AND (field LIKE '%TimestampLocal' OR field LIKE '%TimestampGMT')",
                              (metric, day)).fetchall())
    for field, local in sorted(times.items()):
        utc = times.get(field[:-len("Local")] + "GMT") if field.endswith("Local") else None
        if utc:
            try:
                return datetime.fromisoformat(local) - datetime.fromisoformat(utc)
            except ValueError:
                continue
    return None


def _reading_tables(conn, readings: list[dict]) -> list[dict]:
    """The latest day's readings, one row each."""
    out = []
    for r in readings:
        rows: dict[int, dict[int, float]] = defaultdict(dict)
        for field, num in conn.execute(
                "SELECT field, value_num FROM daily_metrics WHERE metric = ? AND date_key = ? AND field LIKE ? ESCAPE '\\'"
                " AND value_num IS NOT NULL", (r["metric"], r["day"], _like(r["name"]) + "[%][%")):
            m = re.match(re.escape(r["name"]) + r"\[(\d+)\]\[(\d+)\]$", field)
            if m:
                rows[int(m.group(1))][int(m.group(2))] = num
        shift = _local_shift(conn, r["metric"], r["day"])
        keep = [(at, key) for at, key in sorted(r["columns"].items()) if not re.search(r"(?i)status|version", key)]
        keep.sort(key=lambda c: c[1] != "timestamp")                 # the time first
        columns, cells, details = [], [], []
        for at, key in keep:
            if key == "timestamp":
                columns.append("Time" if shift is not None else "Time (UTC)")
                details.append({"field": key, "kind": "status"})
                cells.append(lambda v, s=shift: (datetime.fromtimestamp(v / 1000 if v > 1e11 else v, timezone.utc)
                                                 + (s or timedelta())).strftime("%H:%M"))
            else:
                name, unit, _ = _reading_label(key)
                columns.append(name)
                details.append({"field": key, "unit": unit, "kind": "number"})
                cells.append(lambda v, u=unit: fmt(v, u))
        used = [n for n, (at, _) in enumerate(keep) if any(at in row for row in rows.values())]   # Garmin may send nulls
        columns = [columns[n] for n in used]
        pairs = [(keep[n][0], cells[n]) for n in used]
        table = [[cell(rows[i][at]) if at in rows[i] else "" for at, cell in pairs] for i in sorted(rows)]
        if table and len(columns) > 1:
            out.append({"title": _reading_title(r["name"]), "date": r["day"], "columns": columns,
                        "column_info": [details[n] for n in used], "rows": table[:50]})
    return out


def _snapshot(conn, metrics: list[str]) -> list[dict]:
    """Settings: the latest reply, every value, labelled."""
    from baseline.ingest import pull  # noqa: PLC0415 - flatten is shared, and pull is heavy to load

    out = []
    for metric in metrics:
        row = conn.execute("SELECT payload FROM raw_json WHERE metric = ? ORDER BY fetched_at DESC LIMIT 1", (metric,)).fetchone()
        if not row:
            continue
        try:
            flat = pull.flatten(json.loads(row[0]), "")
        except ValueError:
            continue
        rows = []
        for field, value in flat.items():
            if value is None or value == "" or NOISE.search(field):
                continue
            info = describe(metric, field)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                value = value * info["scale"]
            rows.append({"label": info["label"], "value": fmt(value, info["unit"]), "field": field, "unit": info["unit"],
                         "kind": "number" if type(value) in (int, float) else "status"})
        if rows:
            out.append({"title": {"weight_goals": "Weight goals", "profile_settings": "Profile",
                                  "heart_rate_zones": "Heart-rate zones"}.get(metric, label(metric)), "rows": rows[:200]})
    return out


def _tables(conn) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def topic_detail(conn, slug: str, today: date) -> dict | None:
    topic = TOPICS.get(slug)
    if not topic:
        return None
    if not {"daily_metrics", "raw_json", "activities"} <= _tables(conn):       # Apple Health only, or nothing yet
        return {"name": "garmin." + slug, "title": topic["title"], "intro": topic["intro"], "icon": topic["icon"],
                "color": topic["color"], "cards": [], "states": [], "lists": [], "snapshot": []}
    cards = _workout_cards(conn, today) if topic.get("workouts") else _cards(conn, topic, today)
    readings = _readings(conn, topic["metrics"])
    shown = {c["label"] for c in cards}
    cards += [c for c in _reading_cards(conn, readings, today) if c["label"] not in shown and not shown.add(c["label"])]
    return {"name": "garmin." + slug, "title": topic["title"], "intro": topic["intro"], "icon": topic["icon"],
            "color": topic["color"], "cards": cards, "states": _states(conn, topic["metrics"], today),
            "lists": _lists(conn, topic["metrics"]) + _reading_tables(conn, readings),
            "snapshot": _snapshot(conn, topic.get("snapshot", []))}


def _shown(field: str, number: bool, metric: str) -> bool:
    """Would this field show anywhere on its topic's page: a card, a status or a table?"""
    if NOISE.search(field):
        return False
    if "[" in field:
        name = field.split("[", 1)[0]
        return bool(name) and not NOISE.search(name) and not DESCRIBES.search(name)
    return describe(metric, field)["kind"] == "number" if number else bool(STATE.search(field))


def _days(conn, metrics: list[str]) -> int:
    """Days with something to show. Garmin sends a day's dates and clocks even when nothing was logged."""
    marks = ",".join("?" * len(metrics))
    fields = [f for f, metric, number in conn.execute(
        f"SELECT field, MIN(metric), MAX(value_num IS NOT NULL) FROM daily_metrics WHERE metric IN ({marks})"
        " AND length(date_key) = 10 GROUP BY field", metrics) if _shown(f, number, metric)]
    days: set[str] = set()
    for i in range(0, len(fields), 500):
        part = fields[i:i + 500]
        days.update(d for (d,) in conn.execute(
            f"SELECT DISTINCT date_key FROM daily_metrics WHERE metric IN ({marks}) AND length(date_key) = 10"
            f" AND field IN ({','.join('?' * len(part))})", (*metrics, *part)))
    return len(days)


def topic_summary(conn) -> list[dict]:
    """Which topics have anything to show, with how many days."""
    out: list[dict] = []
    if not {"daily_metrics", "raw_json", "activities"} <= _tables(conn):
        return out
    for slug, topic in TOPICS.items():
        days = 0
        if topic["metrics"]:
            days = _days(conn, topic["metrics"])
        if topic.get("workouts"):
            days = conn.execute("SELECT COUNT(DISTINCT substr(start_time_local, 1, 10)) FROM activities WHERE activity_id > 0"
                                " AND payload LIKE '%TrainingEffect%'").fetchone()[0]
        if not days and topic.get("snapshot"):
            marks = ",".join("?" * len(topic["snapshot"]))
            days = conn.execute(f"SELECT COUNT(*) FROM raw_json WHERE metric IN ({marks})", topic["snapshot"]).fetchone()[0]
        if days:
            out.append({"name": "garmin." + slug, "title": topic["title"], "icon": topic["icon"], "color": topic["color"],
                        "days": days})
    return out


ZONE_METHODS = {
    "HR_MAX": "Maximum heart rate", "percent_max_hr": "Maximum heart rate",
    "HR_RESERVE": "Heart-rate reserve", "percent_hrr": "Heart-rate reserve",
    "LACTATE_THRESHOLD": "Lactate threshold", "percent_lthr": "Lactate threshold",
    "CUSTOM": "Custom", "custom": "Custom",
}


def workout_zone_seconds(payload: dict) -> list[float] | None:
    """Garmin's reported activity times, without guessing its historical BPM limits."""
    seconds = [payload.get(f"hrTimeInZone_{i}") for i in range(1, 6)]
    valid = all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in seconds)
    return [0.0, *seconds] if valid and sum(seconds) > 0 else None


def workout_extras(conn, activity_id: int, payload: dict) -> tuple[list[dict], list[dict]]:
    """Garmin's own figures for one workout, labelled, and its lists: splits,
    strength sets and structured workout steps."""
    from baseline.ingest import pull  # noqa: PLC0415

    record: list[dict] = []
    seen: set[str] = set()
    sources = [("activities", payload if isinstance(payload, dict) else {})]
    detail = conn.execute("SELECT payload FROM raw_json WHERE metric = 'activity_detail' AND date_key = ?", (str(activity_id),)).fetchone()
    detail_payload = {}
    if detail:
        try:
            detail_payload = json.loads(detail[0])
        except ValueError:
            pass
        sources.insert(0, ("activity_detail", detail_payload))
    lists: list[dict] = []
    for metric, data in sources:
        flat = pull.flatten({k: v for k, v in data.items() if not isinstance(v, list)}, "")
        for field, value in flat.items():
            if value is None or value == "" or NOISE.search(field) or "[" in field:
                continue
            info = describe(metric, field)
            if info["label"] in seen or (isinstance(value, str) and not CODE.match(value)):
                continue
            seen.add(info["label"])
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                value = value * info["scale"]
            record.append({"group": "Garmin", "label": info["label"], "value": fmt(value, info["unit"]), "field": field,
                           "unit": info["unit"], "kind": "number" if type(value) in (int, float) else "status"})
        for name, items in data.items():
            if isinstance(items, list) and items and all(isinstance(i, dict) for i in items) and not NOISE.search(name):
                lists.append(_table(metric, name, items))
    workouts = conn.execute("SELECT payload FROM raw_json WHERE metric = 'activity_workouts' AND date_key = ?", (str(activity_id),)).fetchone()
    if workouts:
        try:
            steps = json.loads(workouts[0])
        except ValueError:
            steps = None
        for w in (steps if isinstance(steps, list) else [steps] if isinstance(steps, dict) else []):
            if isinstance(w, dict) and isinstance(w.get("steps"), list) and w["steps"]:
                lists.append(_table("activity_workouts", "steps", w["steps"], title=w.get("workoutName") or "Workout steps"))
    return record, [t for t in lists if t["rows"]]


def _table(metric: str, name: str, items: list[dict], title: str | None = None) -> dict:
    from baseline.ingest import pull  # noqa: PLC0415

    rows, columns, details = [], Counter(), {}
    for item in items[:200]:
        flat = pull.flatten({k: v for k, v in item.items() if not isinstance(v, list)}, "")
        row = {}
        for field, value in flat.items():
            if value is None or value == "" or NOISE.search(field) or (isinstance(value, str) and not CODE.match(value)):
                continue
            info = describe(metric, f"{name}[].{field}")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                value = value * info["scale"]
            col = column(name, info["label"])
            row[col] = fmt(value, info["unit"])
            columns[col] += 1
            details.setdefault(col, {"field": f"{name}[].{field}", "unit": info["unit"],
                                     "kind": "number" if type(value) in (int, float) else "status"})
        rows.append(row)
    cols = [c for c, _ in columns.most_common(10)]
    return {"title": title or {"splitSummaries": "Splits", "summarizedExerciseSets": "Strength sets"}.get(name, label(name)),
            "columns": cols, "column_info": [details[c] for c in cols],
            "rows": [[r.get(c, "") for c in cols] for r in rows if any(r.get(c) for c in cols)]}


def label_for(metric: str, field: str) -> dict:
    """The same label and unit a topic card uses, for the Data page and a field's own page."""
    info = describe(metric, field)
    for topic in TOPICS.values():
        if metric in topic["metrics"]:
            for key in topic["key"]:
                if field == key[0] or field.endswith("." + key[0]):
                    return {**info, "label": key[1], "unit": key[2], "scale": key[5] if len(key) > 5 else info["scale"]}
    return info


def field_info(conn: sqlite3.Connection, field: str) -> dict | None:
    """Label and unit for a Garmin field's own page."""
    row = conn.execute("SELECT metric FROM daily_metrics WHERE field = ? AND metric <> 'apple_health' LIMIT 1", (field,)).fetchone()
    info = label_for(row[0], field) if row else None
    return info if info and info["kind"] == "number" else None
