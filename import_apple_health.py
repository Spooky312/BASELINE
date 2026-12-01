#!/usr/bin/env python3
"""Import an Apple Health export into the same SQLite database as pull.py.

On your iPhone: Health app → tap your photo (top right) → Export All Health
Data → save the zip. Drop it in ./data and run:

    python import_apple_health.py data/export.zip

Daily metrics are written with the same field names Garmin uses, so the
dashboard picks them up with no extra work. Where both sources have a value for
the same day, Garmin wins and Apple fills the gaps.

The export is parsed as a stream, so a multi-gigabyte file is fine.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import time
import zipfile
import re
from array import array
import calendar
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pull  # noqa: E402  (shares init_db / schema / helpers)
import analysis  # noqa: E402
import routes  # noqa: E402  (GPS route processing)

SOURCE = "apple_health"

# Apple type -> (our field name, how to combine a day's samples)
DAILY = {
    "HKQuantityTypeIdentifierStepCount": ("totalSteps", "sum"),
    "HKQuantityTypeIdentifierDistanceWalkingRunning": ("distanceMeters", "sum"),
    "HKQuantityTypeIdentifierActiveEnergyBurned": ("activeCalories", "sum"),
    "HKQuantityTypeIdentifierBasalEnergyBurned": ("restingCalories", "sum"),
    "HKQuantityTypeIdentifierFlightsClimbed": ("floorsClimbed", "sum"),
    "HKQuantityTypeIdentifierAppleExerciseTime": ("exerciseMinutes", "sum"),
    "HKQuantityTypeIdentifierRestingHeartRate": ("restingHeartRate", "avg"),
    "HKQuantityTypeIdentifierWalkingHeartRateAverage": ("walkingHeartRate", "avg"),
    "HKQuantityTypeIdentifierHeartRateVariabilitySDNN": ("lastNightAvg", "avg"),
    "HKQuantityTypeIdentifierVO2Max": ("vo2Max", "avg"),
    "HKQuantityTypeIdentifierOxygenSaturation": ("spo2", "avg"),
    "HKQuantityTypeIdentifierRespiratoryRate": ("respiratoryRate", "avg"),
    "HKQuantityTypeIdentifierBodyMass": ("weightKg", "avg"),
    "HKQuantityTypeIdentifierBodyFatPercentage": ("bodyFatPercent", "avg"),
    "HKQuantityTypeIdentifierHeartRate": ("heartRateAvg", "avg"),
}

# Unit conversions to the units Garmin reports in.
TO_METRES = {"km": 1000.0, "mi": 1609.344, "m": 1.0, "ft": 0.3048, "yd": 0.9144}
TO_KG = {"kg": 1.0, "lb": 0.45359237, "st": 6.35029318, "g": 0.001}
TO_KCAL = {"kcal": 1.0, "cal": 0.001, "kJ": 0.239006, "J": 0.000239006}


def convert(field: str, value: float, unit: str | None) -> float:
    u = (unit or "").strip()
    if field == "distanceMeters":
        return value * TO_METRES.get(u, 1.0)
    if field == "weightKg":
        return value * TO_KG.get(u, 1.0)
    if field in ("activeCalories", "restingCalories"):
        return value * TO_KCAL.get(u, 1.0)
    if field in ("spo2", "bodyFatPercent") and (u == "%" or value <= 1.0):
        return value * 100.0        # HealthKit stores percentages as fractions
    return value


# Every other HealthKit type is imported generically. Types that accumulate
# through the day are summed; anything else is a point-in-time reading, kept as
# the day's average plus its minimum and maximum.
CUMULATIVE_HINTS = ("Dietary", "Distance", "EnergyBurned", "StepCount",
                    "FlightsClimbed", "ExerciseTime", "StandTime", "MoveTime",
                    "TimeInDaylight", "NumberOf", "PushCount", "StrokeCount",
                    "Water", "InhalerUsage", "AlcoholicBeverages")
TYPE_PREFIXES = ("HKQuantityTypeIdentifier", "HKCategoryTypeIdentifier",
                 "HKDataType", "HKCorrelationTypeIdentifier")


def short_name(rtype: str) -> str:
    for prefix in TYPE_PREFIXES:
        if rtype.startswith(prefix):
            return rtype[len(prefix):]
    return rtype


def label_of(name: str) -> str:
    """'WalkingDoubleSupportPercentage' -> 'Walking Double Support Percentage'."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name).strip()


def normalise(value: float, unit: str | None) -> tuple[float, str]:
    """Bring a reading into one unit per kind so a day never mixes units."""
    u = (unit or "").strip()
    if u in ("g", "mg", "mcg", "µg"):
        return value, u      # nutrition stays in the units people read it in
    if u in TO_METRES:
        return value * TO_METRES[u], "m"
    if u in TO_KG:
        return value * TO_KG[u], "kg"
    if u in TO_KCAL:
        return value * TO_KCAL[u], "kcal"
    if u == "degF":
        return (value - 32.0) * 5.0 / 9.0, "°C"
    if u == "degC":
        return value, "°C"
    if u in ("km/hr", "km/h"):
        return value / 3.6, "m/s"
    if u in ("mi/hr", "mph"):
        return value * 0.44704, "m/s"
    if u == "%":
        return value * 100.0, "%"
    return value, u


def parse_quantity(text: str | None) -> float | None:
    """Metadata like '2500 cm' or '84.2 degF' -> metres / celsius / number."""
    if not text:
        return None
    m = re.match(r"\s*(-?[0-9.]+)\s*([A-Za-z%/]*)", text)
    if not m:
        return None
    try:
        value, unit = float(m.group(1)), m.group(2)
    except ValueError:              # "1.2.3"
        return None
    if unit == "cm":
        return value / 100.0
    if unit in TO_METRES:
        return value * TO_METRES[unit]
    return normalise(value, unit)[0]


def epoch_of(stamp: str | None) -> float | None:
    """'2026-11-27 07:14:00 +0900' -> seconds since 1970 (UTC)."""
    try:
        sign = 1 if stamp[20] == "+" else -1
        offset = sign * (int(stamp[21:23]) * 3600 + int(stamp[23:25]) * 60)
        return calendar.timegm((int(stamp[0:4]), int(stamp[5:7]), int(stamp[8:10]),
                                int(stamp[11:13]), int(stamp[14:16]), int(stamp[17:19]))) - offset
    except (TypeError, ValueError, IndexError):
        return None


def iso_utc(stamp: str | None) -> str | None:
    """Apple timestamp -> the UTC ISO form used for observed_at everywhere."""
    t = epoch_of(stamp)
    if t is None:
        return None
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------- de-duplicating sources
#
# An Apple export holds every device's raw samples. Carry an iPhone and wear
# an Apple Watch and both count the same walk, so summing them roughly doubles
# your steps. Apple Health avoids that with a source priority; this does the
# same, interval by interval: a sample only counts for the part of its time
# span not already covered by a higher-priority device.

STREAM_TYPES = {
    "HKQuantityTypeIdentifierStepCount": "cadence",
    "HKQuantityTypeIdentifierRunningPower": "power",
    "HKQuantityTypeIdentifierCyclingPower": "power",
    "HKQuantityTypeIdentifierCyclingCadence": "bike_cadence",
    "HKQuantityTypeIdentifierRunningStrideLength": "stride",
    "HKQuantityTypeIdentifierRunningGroundContactTime": "gct",
    "HKQuantityTypeIdentifierRunningVerticalOscillation": "vosc",
}


def streams_for(sport: str | None) -> set[str]:
    """Which sensor streams belong to a sport. Step counts are cadence on foot,
    but not when pedalling or swimming."""
    if sport in ("cycling", "hand_cycling"):
        return {"power", "bike_cadence"}
    return set() if sport == "swimming" else set(STREAM_TYPES.values()) - {"bike_cadence"}


def sensor_points(w: dict, hr: tuple, streams: dict) -> list[dict]:
    """A workout's sensor readings as points in time, for workouts without GPS.

    A workout that was never ended can finish hours or days after its recorded
    time, so readings after twice that time are left alone (our choice)."""
    start, end = w.get("start_epoch"), w.get("end_epoch")
    if start is None or end is None or not w.get("seconds"):
        return []
    end = min(end, start + 2 * w["seconds"])
    points: dict[float, dict] = {}
    hr_t, hr_v = hr
    for i in range(bisect_left(hr_t, start), bisect_right(hr_t, end)):
        points.setdefault(hr_t[i], {"t": hr_t[i]})["hr"] = hr_v[i]
    wanted = streams_for(w["type"]) & {"power", "bike_cadence"}
    for key in wanted:
        st, _, va = streams[key]
        for i in range(bisect_left(st, start), bisect_right(st, end)):
            points.setdefault(st[i], {"t": st[i]})["cadence" if key == "bike_cadence" else key] = va[i]
    return [points[t] for t in sorted(points)]


def rank_of(el) -> int:
    """0 = Apple Watch, 1 = iPhone, 2 = anything else (apps, other devices).

    Decided by the device model, not its name — device names are whatever you
    called your phone or watch."""
    device = el.get("device") or ""
    if "model:Watch" in device:
        return 0
    if "model:iPhone" in device:
        return 1
    name = (el.get("sourceName") or "").lower()
    if "watch" in name:
        return 0
    if "iphone" in name:
        return 1
    return 2


class Samples:
    """Compact store of (start, end, value, rank) for one field on one day."""
    __slots__ = ("s", "e", "v", "r")

    def __init__(self):
        self.s, self.e, self.v, self.r = array("d"), array("d"), array("d"), array("b")

    def add(self, start, end, value, rank):
        self.s.append(start if start is not None else -1.0)
        self.e.append(end if end is not None else -1.0)
        self.v.append(value)
        self.r.append(rank)

    def __len__(self):
        return len(self.v)


def dedup_total(samples: Samples, parts: list | None = None) -> float:
    """Sum samples, counting each moment once, best source first.

    With `parts`, also collects (start, end, counted value) for every sample
    that contributed, so totals can be split into hours afterwards."""
    order = sorted(range(len(samples)), key=lambda i: (samples.r[i], samples.s[i]))
    starts: list[float] = []   # covered time, as sorted disjoint intervals
    ends: list[float] = []
    total = 0.0
    for i in order:
        s, e, v = samples.s[i], samples.e[i], samples.v[i]
        if s < 0 or e < 0:                       # no usable timestamps
            total += v
            continue
        if e <= s:                               # an instant: counted unless covered
            k = bisect_right(starts, s) - 1
            if not (k >= 0 and ends[k] > s):
                total += v
                if parts is not None:
                    parts.append((s, s, v))
            continue
        lo = bisect_right(ends, s)               # first interval ending after s
        hi = bisect_left(starts, e)              # first interval starting at/after e
        overlap = sum(min(ends[k], e) - max(starts[k], s) for k in range(lo, hi))
        counted = v * max(0.0, 1.0 - overlap / (e - s))
        total += counted
        if parts is not None and counted > 0:
            parts.append((s, e, counted))
        new_s = min(s, starts[lo]) if lo < hi else s
        new_e = max(e, ends[hi - 1]) if lo < hi else e
        starts[lo:hi] = [new_s]
        ends[lo:hi] = [new_e]
    return total


HOURLY_FIELDS = ("totalSteps", "distanceMeters", "activeCalories", "exerciseMinutes", "floorsClimbed")

HOURLY_SCHEMA = """
CREATE TABLE IF NOT EXISTS hourly_metrics (
    source TEXT, date_key TEXT, hour INTEGER, field TEXT, value REAL, observed_at TEXT,
    PRIMARY KEY (source, date_key, hour, field));
CREATE TABLE IF NOT EXISTS sleep_intervals (
    source TEXT, night TEXT, start_epoch REAL, end_epoch REAL, stage TEXT,
    tz_offset INTEGER, observed_at TEXT,
    PRIMARY KEY (source, start_epoch, stage));
"""


SOUND_TYPES = {"HeadphoneAudioExposure": "Headphone", "EnvironmentalAudioExposure": "Environmental sound"}
SAFE_DB, SAFE_HOURS = 80.0, 40.0     # WHO-ITU safe listening, adults: 80 dB(A) for 40 h a week


def sound_dose(level_db: float, seconds: float) -> float:
    """Share of the WHO weekly allowance (80 dB for 40 h) used by one exposure, in %.
    Equal-energy rule: every +3 dB halves the safe time (10^(ΔL/10))."""
    return seconds / 3600.0 * 10 ** ((level_db - SAFE_DB) / 10.0) / SAFE_HOURS * 100.0


def add_sound_dose(cumulative, field_info, name: str, day: str, el, level: float) -> None:
    """Exposure time and dose per day, de-duplicated across devices like steps."""
    start, end = epoch_of(el.get("startDate")), epoch_of(el.get("endDate"))
    if start is None or end is None or end <= start:
        return
    secs, label = end - start, SOUND_TYPES[name]
    cumulative[(f"hk.{name}.dose", day)].add(start, end, sound_dose(level, secs), rank_of(el))
    cumulative[(f"hk.{name}.hours", day)].add(start, end, secs / 3600.0, rank_of(el))
    field_info.setdefault(f"hk.{name}.dose", {"label": f"{label} dose", "unit": "% of weekly limit", "kind": "sum"})
    field_info.setdefault(f"hk.{name}.hours", {"label": f"{label} time", "unit": "h", "kind": "sum"})


def offset_of(stamp: str | None) -> int | None:
    """Seconds east of UTC from an Apple stamp's '+0900' suffix."""
    if not stamp or len(stamp) < 5 or stamp[-5] not in "+-":
        return None
    try:
        sign = 1 if stamp[-5] == "+" else -1
        return sign * (int(stamp[-4:-2]) * 3600 + int(stamp[-2:]) * 60)
    except ValueError:
        return None


def spread_hours(s: float, e: float, value: float, offset: int, out: dict) -> None:
    """Split a counted sample across the local clock hours it spans."""
    ls, le = s + offset, e + offset
    if le <= ls:
        key = time.strftime("%Y-%m-%d", time.gmtime(ls)), int(ls // 3600 % 24)
        out[key] = out.get(key, 0.0) + value
        return
    t = ls
    while t < le:
        boundary = (t // 3600 + 1) * 3600
        seg = min(le, boundary) - t
        key = time.strftime("%Y-%m-%d", time.gmtime(t)), int(t // 3600 % 24)
        out[key] = out.get(key, 0.0) + value * seg / (le - ls)
        t = boundary


def day_of(stamp: str | None) -> str | None:
    """Apple stamps look like '2026-11-27 07:14:00 +0900' — already local."""
    if not stamp or len(stamp) < 10 or not stamp[:4].isdigit():
        return None
    return stamp[:10]


def night_of(end: str | None) -> str | None:
    """The night a sleep segment belongs to: the morning it leads to. The
    sleep day runs 18:00 to 18:00, so a segment ending at 23:40 belongs to
    the next morning's night, not the evening it started in."""
    day = day_of(end)
    if not day:
        return None
    try:
        hour = int(end[11:13])
    except (ValueError, TypeError):
        return day
    return (date.fromisoformat(day) + timedelta(days=1)).isoformat() if hour >= 18 else day


def seconds_between(start: str, end: str) -> float:
    a, b = epoch_of(start), epoch_of(end)
    return (b - a) if a is not None and b is not None else 0.0


def activity_id(key: str) -> int:
    """Stable negative id, so Apple workouts can't collide with Garmin ones."""
    digest = hashlib.sha1(key.encode()).hexdigest()[:12]
    return -(int(digest, 16) % 10**12 + 1)


def open_export(path: Path):
    """Yield a readable stream of export.xml from a zip or a bare xml file."""
    if path.suffix.lower() == ".zip":
        zf = zipfile.ZipFile(path)
        names = [n for n in zf.namelist()
                 if n.endswith("export.xml") and not n.endswith("export_cda.xml")]
        if not names:
            raise SystemExit(
                f"No export.xml inside {path}.\n"
                f"Members found: {', '.join(zf.namelist()[:8]) or '(none)'}")
        # Prefer the shallowest match (apple_health_export/export.xml).
        name = sorted(names, key=lambda n: n.count("/"))[0]
        print(f"  reading {name} from the zip", file=sys.stderr)
        return zf.open(name), zf
    return path.open("rb"), None


ACTIVITY_NAMES = {
    "HKWorkoutActivityTypeRunning": "running",
    "HKWorkoutActivityTypeWalking": "walking",
    "HKWorkoutActivityTypeCycling": "cycling",
    "HKWorkoutActivityTypeSwimming": "swimming",
    "HKWorkoutActivityTypeHiking": "hiking",
    "HKWorkoutActivityTypeTraditionalStrengthTraining": "strength_training",
    "HKWorkoutActivityTypeFunctionalStrengthTraining": "strength_training",
    "HKWorkoutActivityTypeHighIntensityIntervalTraining": "hiit",
    "HKWorkoutActivityTypeYoga": "yoga",
    "HKWorkoutActivityTypeElliptical": "elliptical",
    "HKWorkoutActivityTypeRowing": "rowing",
    "HKWorkoutActivityTypeCoreTraining": "core_training",
    "HKWorkoutActivityTypeMixedCardio": "cardio",
    "HKWorkoutActivityTypeStairClimbing": "stair_climbing",
}


def nice_type(raw: str | None) -> str:
    if not raw:
        return "other"
    if raw in ACTIVITY_NAMES:
        return ACTIVITY_NAMES[raw]
    return raw.replace("HKWorkoutActivityType", ""). \
        replace("HK", "").strip() \
        .replace(" ", "_").lower() or "other"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("export", help="Path to export.zip or export.xml")
    ap.add_argument("--db", default="garmin.db", help="SQLite database to write into")
    ap.add_argument("--since", help="Only import days on or after YYYY-MM-DD")
    ap.add_argument("--no-workouts", action="store_true", help="Skip workouts")
    args = ap.parse_args(argv)

    path = Path(args.export).expanduser()
    if not path.is_file():
        raise SystemExit(f"Not found: {path}")

    print(f"Reading {path.name} ({path.stat().st_size / 1e6:.1f} MB)", file=sys.stderr)
    stream, zf = open_export(path)

    # day -> field -> list of values
    buckets: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    # (field, day) -> samples that are summed with cross-device de-duplication
    cumulative: dict[tuple[str, str], Samples] = defaultdict(Samples)
    raw_sum: dict[tuple[str, str], float] = defaultdict(float)   # naive sum, for the report
    export_date: str | None = None
    rings: dict[str, dict[str, float]] = {}
    generic: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    field_info: dict[str, dict] = {}            # field -> label, unit, kind
    hr_t, hr_v = array("d"), array("d")         # heart-rate samples for routes
    # Watch-recorded running dynamics, matched onto GPS points like heart rate.
    # Each is (start, end, value) so a point can take the sample covering it.
    streams = {k: (array("d"), array("d"), array("d")) for k in STREAM_TYPES.values()}
    hr_by_day: dict[str, list] = defaultdict(list)   # for a time-weighted daily mean
    day_offset: dict[str, int] = {}                  # local UTC offset seen each day
    sleep_raw: dict[str, list] = defaultdict(list)   # night -> (start, end, stage, rank, offset)
    profile: dict[str, str] = {}
    workouts: list[dict] = []
    seen_types: set[str] = set()
    records = 0

    try:
        for event, el in ET.iterparse(stream, events=("end",)):
            tag = el.tag

            if tag == "ExportDate":
                export_date = el.get("value")

            elif tag == "Record":
                records += 1
                rtype = el.get("type", "")
                seen_types.add(rtype)

                if rtype == "HKQuantityTypeIdentifierHeartRate":
                    t = epoch_of(el.get("startDate"))
                    try:
                        if t is not None:
                            bpm = float(el.get("value"))
                            hr_t.append(t)
                            hr_v.append(bpm)
                            hday = day_of(el.get("startDate"))
                            hr_by_day[hday].append((t, bpm))
                            if hday not in day_offset:
                                off = offset_of(el.get("startDate"))
                                if off is not None:
                                    day_offset[hday] = off
                    except (TypeError, ValueError):
                        pass

                skey = STREAM_TYPES.get(rtype)
                if skey and rank_of(el) == 0:
                    s0, s1 = epoch_of(el.get("startDate")), epoch_of(el.get("endDate"))
                    try:
                        sv = float(el.get("value"))
                    except (TypeError, ValueError):
                        sv = None
                    if s0 is not None and s1 is not None and sv is not None:
                        if skey == "stride" and (el.get("unit") or "") == "cm":
                            sv = sv / 100.0
                        if sv is not None:
                            sa = streams[skey]
                            sa[0].append(s0); sa[1].append(max(s1, s0)); sa[2].append(sv)

                if rtype == "HKCategoryTypeIdentifierSleepAnalysis":
                    value = el.get("value", "")
                    start, end = el.get("startDate"), el.get("endDate")
                    # A night is attributed to the morning you woke up.
                    day = night_of(end)
                    if day and start and end:
                        s, e, rank = epoch_of(start), epoch_of(end), rank_of(el)
                        secs = (e - s) if s is not None and e is not None else 0.0
                        stage = value.replace("HKCategoryValueSleepAnalysis", "")
                        cumulative[(f"sleepStage.{stage}", day)].add(s, e, secs, rank)
                        if s is not None and e is not None:
                            sleep_raw[day].append((s, e, stage, rank, offset_of(end) or 0))
                        # Count only actual sleep, not time in bed or awake.
                        if "Asleep" in value:
                            cumulative[("sleepTimeSeconds", day)].add(s, e, secs, rank)
                            raw_sum[("sleepTimeSeconds", day)] += secs

                elif rtype in DAILY:
                    field, how = DAILY[rtype]
                    day = day_of(el.get("startDate"))
                    raw = el.get("value")
                    if day and raw is not None:
                        try:
                            v = convert(field, float(raw), el.get("unit"))
                        except ValueError:
                            v = None
                        if v is not None:
                            if day not in day_offset:
                                off = offset_of(el.get("startDate"))
                                if off is not None:
                                    day_offset[day] = off
                            if how == "sum":
                                cumulative[(field, day)].add(
                                    epoch_of(el.get("startDate")), epoch_of(el.get("endDate")),
                                    v, rank_of(el))
                                raw_sum[(field, day)] += v
                            else:
                                buckets[day][field].append(v)

                else:
                    day = day_of(el.get("startDate"))
                    name = short_name(rtype)
                    raw = el.get("value")
                    if day and name:
                        if rtype.startswith("HKCategoryTypeIdentifier"):
                            # Events: how many, and how long they lasted.
                            if name == "AppleStandHour" and "Stood" not in (raw or ""):
                                pass
                            else:
                                f_count = f"hk.{name}.count"
                                generic[day][f_count].append(1.0)
                                field_info.setdefault(f_count, {
                                    "label": label_of(name), "unit": "events", "kind": "sum"})
                                secs = seconds_between(el.get("startDate") or "",
                                                       el.get("endDate") or "")
                                if secs > 0:
                                    f_min = f"hk.{name}.minutes"
                                    cumulative[(f_min, day)].add(
                                        epoch_of(el.get("startDate")), epoch_of(el.get("endDate")),
                                        secs / 60.0, rank_of(el))
                                    field_info.setdefault(f_min, {
                                        "label": label_of(name) + " time", "unit": "min",
                                        "kind": "sum"})
                        elif raw is not None:
                            try:
                                value, unit = normalise(float(raw), el.get("unit"))
                            except ValueError:
                                value = None
                            if value is not None:
                                field = f"hk.{name}"
                                known = field_info.get(field)
                                if known and known["unit"] != unit:
                                    field = f"hk.{name}.{unit or 'value'}"
                                kind = ("sum" if any(h in name for h in CUMULATIVE_HINTS)
                                        else "avg")
                                field_info.setdefault(field, {
                                    "label": label_of(name), "unit": unit, "kind": kind})
                                if kind == "sum":
                                    cumulative[(field, day)].add(
                                        epoch_of(el.get("startDate")), epoch_of(el.get("endDate")),
                                        value, rank_of(el))
                                    raw_sum[(field, day)] += value
                                else:
                                    generic[day][field].append(value)
                                if name in SOUND_TYPES and value > 0:
                                    add_sound_dose(cumulative, field_info, name, day, el, value)

            elif tag == "Me":
                profile = {short_name(k.replace("HKCharacteristicTypeIdentifier", "")): v
                           for k, v in el.attrib.items()}

            elif tag == "ActivitySummary":
                day = el.get("dateComponents")
                if day and len(day) == 10:
                    def num(name):
                        try:
                            return float(el.get(name) or 0)
                        except ValueError:
                            return 0.0
                    unit = el.get("activeEnergyBurnedUnit") or "kcal"
                    ring = {
                        "ring.move": convert("activeCalories", num("activeEnergyBurned"), unit),
                        "ring.exercise": num("appleExerciseTime"),
                        "ring.stand": num("appleStandHours"),
                    }
                    # A goal of 0 means "not set up yet", not "a target of zero".
                    for key, attr in (("ring.moveGoal", "activeEnergyBurnedGoal"),
                                      ("ring.exerciseGoal", "appleExerciseTimeGoal"),
                                      ("ring.standGoal", "appleStandHoursGoal")):
                        goal = num(attr)
                        if goal > 0:
                            ring[key] = (convert("activeCalories", goal, unit)
                                         if key == "ring.moveGoal" else goal)
                    rings[day] = ring

            elif tag == "Workout" and not args.no_workouts:
                start, end = el.get("startDate"), el.get("endDate")
                raw_type = el.get("workoutActivityType")
                # Apple's `duration` attribute is the real recorded time. The
                # end date can be hours or days later when a workout was never
                # properly ended, so it is only a fallback.
                seconds = 0.0
                try:
                    stated = float(el.get("duration") or 0)
                except ValueError:
                    stated = 0.0
                if stated > 0:
                    unit = (el.get("durationUnit") or "min").lower()
                    seconds = stated * {"min": 60.0, "sec": 1.0, "s": 1.0,
                                        "hr": 3600.0, "h": 3600.0}.get(unit, 60.0)
                if not seconds:
                    seconds = seconds_between(start or "", end or "")

                metres = energy = None
                # Newer exports put totals in child WorkoutStatistics elements.
                for stat in el.findall("WorkoutStatistics"):
                    st, total = stat.get("type", ""), stat.get("sum")
                    if total is None:
                        continue
                    try:
                        val = float(total)
                    except ValueError:
                        continue
                    if "Distance" in st:
                        metres = convert("distanceMeters", val, stat.get("unit"))
                    elif st.endswith("ActiveEnergyBurned"):
                        energy = convert("activeCalories", val, stat.get("unit"))
                # Older exports used attributes.
                if metres is None and el.get("totalDistance"):
                    try:
                        metres = convert("distanceMeters",
                                         float(el.get("totalDistance")),
                                         el.get("totalDistanceUnit"))
                    except (ValueError, TypeError):
                        metres = None
                if energy is None and el.get("totalEnergyBurned"):
                    try:
                        energy = convert("activeCalories",
                                         float(el.get("totalEnergyBurned")),
                                         el.get("totalEnergyBurnedUnit"))
                    except (ValueError, TypeError):
                        energy = None

                stats, meta = {}, {}
                for stat in el.findall("WorkoutStatistics"):
                    entry = {k: stat.get(k) for k in ("sum", "average", "minimum",
                                                      "maximum", "unit") if stat.get(k)}
                    stats[short_name(stat.get("type", ""))] = entry
                for m in el.findall("MetadataEntry"):
                    key = (m.get("key") or "").replace("HKMetadataKey", "").replace("HK", "")
                    if key:
                        meta[key] = m.get("value")
                hr = stats.get("HeartRate", {})
                def as_float(v):
                    try:
                        return float(v) if v is not None else None
                    except ValueError:
                        return None

                if start:
                    workouts.append({
                        "avg_hr": as_float(hr.get("average")),
                        "max_hr": as_float(hr.get("maximum")),
                        "elev_gain": parse_quantity(meta.get("ElevationAscended")),
                        "indoor": meta.get("IndoorWorkout") == "1",
                        "temp_c": parse_quantity(meta.get("WeatherTemperature")),
                        "stats": stats, "meta": meta,
                        "end": (end or "")[:19],
                        "start_epoch": epoch_of(start),
                        "end_epoch": epoch_of(end),
                        "id": activity_id(f"{start}|{raw_type}"),
                        "type": nice_type(raw_type),
                        "start": start[:19],
                        "seconds": seconds or None,
                        "metres": metres,
                        "calories": energy,
                        "source_name": el.get("sourceName") or "",
                        "route_file": next(
                            (fr.get("path") for fr in el.iter("FileReference")
                             if (fr.get("path") or "").lower().endswith(".gpx")), None),
                    })

            if tag in ("Record", "Workout", "ActivitySummary", "Correlation", "Me", "ExportDate"):
                el.clear()
    finally:
        stream.close()
        if zf:
            zf.close()

    # The same session is often recorded twice — once by the watch and again
    # when a service like Strava syncs it back. They share a start time and
    # type, so collapse them and keep the device's own recording, which is the
    # original sensor data rather than a derived copy.
    def source_rank(name: str) -> int:
        low = (name or "").lower()
        if "watch" in low:
            return 0
        if "iphone" in low or "ipad" in low:
            return 1
        return 2

    deduped: dict[int, dict] = {}
    collapsed = 0
    for w in workouts:
        existing = deduped.get(w["id"])
        if existing is None:
            deduped[w["id"]] = w
        else:
            collapsed += 1
            if source_rank(w["source_name"]) < source_rank(existing["source_name"]):
                if not w.get("route_file"):
                    w["route_file"] = existing.get("route_file")
                deduped[w["id"]] = w
            elif not existing.get("route_file"):
                existing["route_file"] = w.get("route_file")
    workouts = list(deduped.values())

    print(f"  parsed {records:,} records, {len(workouts):,} workouts"
          + (f" ({collapsed} duplicate recording(s) collapsed)" if collapsed else ""),
          file=sys.stderr)

    conn = pull.init_db(Path(args.db))
    ensure_source_column(conn)
    run_at = pull.now_iso()
    # Everything in this export is stamped with the moment Apple produced it,
    # so an older export can never overwrite what a newer one already stored.
    observed = iso_utc(export_date)
    if not observed:
        observed = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
        print(f"  no ExportDate in the file; using its modified time {observed}", file=sys.stderr)
    newer = conn.execute("SELECT MAX(observed_at) FROM daily_metrics WHERE metric = ?",
                         (SOURCE,)).fetchone()[0]
    if newer and newer > observed:
        print(f"  note: this export ({observed}) is older than data already stored ({newer});"
              " newer values are kept and only missing ones are filled in.", file=sys.stderr)
    written = skipped = 0

    # Summed types: count each moment once, preferring Watch > iPhone > others.
    totals: dict[str, dict[str, float]] = defaultdict(dict)
    inflated = 0.0
    hourly: dict[str, dict] = defaultdict(dict)       # field -> {(date, hour): value}
    for (field, day), samples in cumulative.items():
        parts = [] if field in HOURLY_FIELDS else None
        total = dedup_total(samples, parts)
        totals[day][field] = total
        if parts:
            off = day_offset.get(day, 0)
            for ps, pe, pv in parts:
                spread_hours(ps, pe, pv, off, hourly[field])
        if field == "totalSteps":
            inflated += raw_sum[(field, day)] - total

    # Every day any source touched, written in one pass.
    all_days = set(buckets) | set(generic) | set(totals) | set(rings)
    how_of = {f: h for _, (f, h) in DAILY.items()}
    for day in sorted(all_days):
        if args.since and day < args.since:
            continue
        payload: dict[str, float] = {}

        for field, values in buckets.get(day, {}).items():
            if not values:
                continue
            if how_of[field] == "sum":
                payload[field] = sum(values)
            else:
                payload[field] = sum(values) / len(values)
                payload[f"{field}.min"] = min(values)
                payload[f"{field}.max"] = max(values)

        for field, values in generic.get(day, {}).items():
            if not values:
                continue
            if field_info[field]["kind"] == "sum":
                payload[field] = sum(values)
            else:
                payload[field] = sum(values) / len(values)
                payload[f"{field}.min"] = min(values)
                payload[f"{field}.max"] = max(values)

        # Apple samples heart rate every few seconds in a workout but every few
        # minutes at rest, so a plain mean of samples is mostly workout. Weight
        # each sample by the time it represents (capped at 15 minutes).
        if day in hr_by_day and len(hr_by_day[day]) > 1:
            samples = sorted(hr_by_day[day])
            num = den = 0.0
            for (t, v), nxt in zip(samples, samples[1:] + [(samples[-1][0] + 60, None)]):
                w = min(max(nxt[0] - t, 1.0), 900.0)
                num += v * w
                den += w
            payload["heartRateAvg"] = num / den

        payload.update(totals.get(day, {}))
        if "activeCalories" in payload and "restingCalories" in payload:
            payload["totalKilocalories"] = payload["activeCalories"] + payload["restingCalories"]
        payload.update(rings.get(day, {}))

        if not payload:
            continue
        payload = {k: round(v, 3) for k, v in payload.items()}
        pull.upsert_raw(conn, SOURCE, day, payload, observed)
        for field, value in payload.items():
            if pull.upsert_metric(conn, SOURCE, day, field, float(value), None, observed):
                written += 1
            else:
                skipped += 1

    # Hourly totals and heart rate, for day views and time-of-day patterns.
    conn.executescript(HOURLY_SCHEMA)
    for day, pts in hr_by_day.items():
        off = day_offset.get(day, 0)
        per_hour: dict[tuple, list] = defaultdict(list)
        for t, bpm in pts:
            lt = t + off
            per_hour[(time.strftime("%Y-%m-%d", time.gmtime(lt)), int(lt // 3600 % 24))].append(bpm)
        for key, vals in per_hour.items():
            hourly["heartRate.avg"][key] = sum(vals) / len(vals)
            hourly["heartRate.min"][key] = min(vals)
            hourly["heartRate.max"][key] = max(vals)
    guard = (" ON CONFLICT(source, date_key, hour, field) DO UPDATE SET value = excluded.value,"
             " observed_at = excluded.observed_at WHERE hourly_metrics.observed_at IS NULL"
             " OR excluded.observed_at >= hourly_metrics.observed_at")
    rows = [(SOURCE, d, h, field, round(v, 3), observed)
            for field, cells in hourly.items() for (d, h), v in cells.items()
            if not (args.since and d < args.since)]
    conn.executemany("INSERT INTO hourly_metrics (source, date_key, hour, field, value, observed_at)"
                     " VALUES (?,?,?,?,?,?)" + guard, rows)

    # Sleep as intervals from the best device each night (watch > phone > apps),
    # so bed and wake times, stages and regularity can be drawn.
    sleep_rows = []
    for night, items in sleep_raw.items():
        if args.since and night < args.since:
            continue
        best = min(r for _, _, _, r, _ in items)
        for st, en, stage, r, off in items:
            if r == best and en > st:
                sleep_rows.append((SOURCE, night, st, en, stage, off, observed))
    conn.executemany(
        "INSERT INTO sleep_intervals (source, night, start_epoch, end_epoch, stage, tz_offset, observed_at)"
        " VALUES (?,?,?,?,?,?,?) ON CONFLICT(source, start_epoch, stage) DO UPDATE SET"
        " end_epoch = excluded.end_epoch, night = excluded.night, tz_offset = excluded.tz_offset,"
        " observed_at = excluded.observed_at WHERE sleep_intervals.observed_at IS NULL"
        " OR excluded.observed_at >= sleep_intervals.observed_at", sleep_rows)
    conn.commit()

    # Labels and units for every field, so the dashboard can show any of them.
    conn.execute("CREATE TABLE IF NOT EXISTS field_info (field TEXT PRIMARY KEY,"
                 " label TEXT, unit TEXT, kind TEXT, source TEXT)")
    catalogue = dict(field_info)
    core = {
        "totalSteps": ("Steps", "steps"), "distanceMeters": ("Walking + Running Distance", "m"),
        "activeCalories": ("Active Energy", "kcal"), "restingCalories": ("Resting Energy", "kcal"),
        "floorsClimbed": ("Flights Climbed", "floors"), "exerciseMinutes": ("Exercise Minutes", "min"),
        "restingHeartRate": ("Resting Heart Rate", "bpm"),
        "walkingHeartRate": ("Walking Heart Rate", "bpm"),
        "lastNightAvg": ("Heart Rate Variability", "ms"),
        "vo2Max": ("Cardio Fitness (VO₂ max)", "ml/kg/min"), "spo2": ("Blood Oxygen", "%"),
        "respiratoryRate": ("Respiratory Rate", "br/min"), "weightKg": ("Weight", "kg"),
        "bodyFatPercent": ("Body Fat", "%"), "heartRateAvg": ("Heart Rate", "bpm"),
    }
    for _, (field, how) in DAILY.items():
        label, unit = core.get(field, (None, None))
        catalogue[field] = {"label": label, "unit": unit, "kind": how}
    catalogue["sleepTimeSeconds"] = {"label": "Sleep", "unit": "s", "kind": "sum"}
    catalogue["totalKilocalories"] = {"label": "Total Energy", "unit": "kcal", "kind": "sum"}
    for stage in {f.split(".", 1)[1] for f, _ in cumulative if f.startswith("sleepStage.")}:
        catalogue[f"sleepStage.{stage}"] = {"label": f"Sleep: {label_of(stage)}",
                                            "unit": "s", "kind": "sum"}
    for key in ("ring.move", "ring.moveGoal", "ring.exercise", "ring.exerciseGoal",
                "ring.stand", "ring.standGoal"):
        catalogue[key] = {"label": "Apple daily summary: " + label_of(key[5:]).lower(),
                          "unit": "kcal" if "move" in key else
                                  ("min" if "exercise" in key else "hours"),
                          "kind": "avg"}
    for field, meta in catalogue.items():
        conn.execute("INSERT OR REPLACE INTO field_info VALUES (?,?,?,?,?)",
                     (field, meta.get("label"), meta.get("unit"), meta.get("kind"), SOURCE))
        if meta.get("kind") == "avg":
            for suffix, word in ((".min", "lowest"), (".max", "highest")):
                conn.execute("INSERT OR REPLACE INTO field_info VALUES (?,?,?,?,?)",
                             (field + suffix,
                              f"{meta.get('label') or field} ({word})",
                              meta.get("unit"), "avg", SOURCE))

    if profile:
        pull.upsert_raw(conn, "apple_profile", "profile", profile, observed)

    kept = 0
    for w in workouts:
        if args.since and w["start"][:10] < args.since:
            continue
        pull.upsert_activity(conn, w["id"], {
            "name": w["type"].replace("_", " ").title(), "type": w["type"],
            "start_time_local": w["start"], "distance_m": w["metres"],
            "duration_s": w["seconds"], "moving_duration_s": w["seconds"],
            "calories": w["calories"], "avg_hr": w.get("avg_hr"), "max_hr": w.get("max_hr"),
            "elevation_gain_m": w.get("elev_gain"), "payload": json.dumps(w, default=str),
            "source": SOURCE, "source_name": w.get("source_name"),
        }, observed)
        kept += 1

    for key, (st, en, va) in list(streams.items()):
        if st:
            order = sorted(range(len(st)), key=st.__getitem__)
            streams[key] = (array("d", (st[i] for i in order)), array("d", (en[i] for i in order)),
                            array("d", (va[i] for i in order)))
    if hr_t:
        order = sorted(range(len(hr_t)), key=hr_t.__getitem__)
        hr_t = array("d", (hr_t[i] for i in order))
        hr_v = array("d", (hr_v[i] for i in order))

    # GPS routes live as GPX files inside the zip, referenced from each workout.
    mapped = no_gps = missing = mismatched = 0
    analysed: set[int] = set()
    parsed: dict[str, list] = {}   # one parse per file, even when shared
    if path.suffix.lower() == ".zip" and not args.no_workouts:
        conn.executescript(routes.ROUTES_SCHEMA)
        with zipfile.ZipFile(path) as zroutes:
            members = {n.split("/workout-routes/")[-1]: n
                       for n in zroutes.namelist() if "/workout-routes/" in n}
            for w in workouts:
                ref = w.get("route_file")
                if not ref or (args.since and w["start"][:10] < args.since):
                    continue
                member = members.get(ref.rsplit("/", 1)[-1])
                if not member:
                    missing += 1
                    continue
                if member not in parsed:
                    try:
                        parsed[member] = routes.parse_gpx(zroutes.read(member))
                    except ET.ParseError:
                        parsed[member] = []
                pts = [dict(pt) for pt in parsed[member]]

                # Apple names route files by when they were written, so routes
                # synced in a batch can collide on one name and the export keeps
                # only one file. Only attach a track that actually overlaps the
                # workout in time (5 minutes' grace either side).
                times = [pt["t"] for pt in pts if pt.get("t") is not None]
                ws, we = w.get("start_epoch"), w.get("end_epoch")
                if times and ws is not None and we is not None:
                    if not (min(times) < we + 300 and max(times) > ws - 300):
                        mismatched += 1
                        continue
                # GPX from Apple carries no heart rate; borrow the watch's own
                # samples, matched to each point within 30 seconds.
                if hr_t and pts:
                    for pt in pts:
                        t = pt.get("t")
                        if t is None:
                            continue
                        i = bisect_left(hr_t, t)
                        best = None
                        for j in (i - 1, i):
                            if 0 <= j < len(hr_t) and abs(hr_t[j] - t) <= 30:
                                if best is None or abs(hr_t[j] - t) < abs(hr_t[best] - t):
                                    best = j
                        if best is not None:
                            pt["hr"] = hr_v[best]
                for key, (st, en, va) in streams.items():
                    if not st or not pts or key not in streams_for(w["type"]):
                        continue
                    for pt in pts:
                        t = pt.get("t")
                        if t is None:
                            continue
                        if key == "cadence":
                            # Watch step samples are 2-3 s long; steps per minute over
                            # a rolling 30 s window is steady enough to read.
                            lo, hi = t - 15.0, t + 15.0
                            i = max(0, bisect_left(st, lo - 600))
                            steps = covered = 0.0
                            while i < len(st) and st[i] < hi:
                                a, b = max(st[i], lo), min(en[i], hi)
                                if b > a and en[i] > st[i]:
                                    f = (b - a) / (en[i] - st[i])
                                    steps += va[i] * f
                                    covered += b - a
                                i += 1
                            if covered >= 20:
                                pt[key] = steps / covered * 60.0
                            continue
                        i = bisect_left(st, t + 1e-6) - 1     # last sample starting at or before t
                        if i >= 0 and en[i] + 5 >= t and t - st[i] <= 120:
                            pt["cadence" if key == "bike_cadence" else key] = va[i]
                computed = routes.process_track(pts) if pts else None
                if computed and "bike_cadence" in streams_for(w["type"]) and "cadence" in computed["sensors"]:
                    computed["sensors"]["cadence"]["unit"] = "rpm"
                result = analysis.analyse(pts) if pts else None
                if result:
                    analysis.store(conn, w["id"], SOURCE, member.rsplit("/", 1)[-1], result, observed_at=observed)
                    analysed.add(w["id"])
                routes.store_route(conn, w["id"], SOURCE, member.rsplit("/", 1)[-1], computed,
                                   observed_at=observed)
                if computed:
                    mapped += 1
                else:
                    no_gps += 1
        conn.commit()

    # Workouts without a usable track still have heart rate, and some have power.
    for w in workouts:
        if w["id"] in analysed or args.no_workouts or (args.since and w["start"][:10] < args.since):
            continue
        # Saved even when there's nothing, so the app knows it has been looked at.
        analysis.store(conn, w["id"], SOURCE, None, analysis.analyse(sensor_points(w, (hr_t, hr_v), streams)), observed_at=observed)
    conn.commit()

    pull.log_fetch(conn, run_at, SOURCE, "import", "ok",
                   f"{written} fields, {kept} workouts, {mapped} routes")
    conn.commit()

    flagged = pull.mark_duplicates(conn)

    days = conn.execute(
        "SELECT COUNT(DISTINCT date_key), MIN(date_key), MAX(date_key)"
        " FROM daily_metrics WHERE metric = ?", (SOURCE,)).fetchone()

    print("\n=== Apple Health import ===", file=sys.stderr)
    print(f"  days imported   {days[0]}", file=sys.stderr)
    print(f"  date range      {days[1]} → {days[2]}", file=sys.stderr)
    print(f"  metric values   {written}", file=sys.stderr)
    print(f"  workouts        {kept}", file=sys.stderr)
    print(f"  duplicates hidden {flagged}", file=sys.stderr)
    print(f"  routes mapped   {mapped}"
          + (f" ({missing} referenced but not in the zip)" if missing else "")
          + (f" ({no_gps} without usable GPS)" if no_gps else "")
          + (f" ({mismatched} rejected: file belongs to a different time)"
             if mismatched else ""), file=sys.stderr)
    print(f"  ring days       {len(rings)}", file=sys.stderr)
    print(f"  record types    {len(seen_types)} seen, all imported", file=sys.stderr)
    print(f"  export taken    {observed}", file=sys.stderr)
    if inflated > 0:
        print(f"  steps de-duplicated: {inflated:,.0f} counted twice by phone + watch removed",
              file=sys.stderr)
    if skipped:
        print(f"  kept newer data {skipped} values (this export is older for those)", file=sys.stderr)
    print(f"  fields          {len(catalogue)} distinct", file=sys.stderr)
    print(f"  heart samples   {len(hr_t):,} (matched onto GPS routes)", file=sys.stderr)
    print(f"  database        {Path(args.db).resolve()}", file=sys.stderr)

    conn.close()
    return 0


def ensure_source_column(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(activities)")}
    if "source" not in cols:
        conn.execute("ALTER TABLE activities ADD COLUMN source TEXT")
        conn.commit()


if __name__ == "__main__":
    raise SystemExit(main())
