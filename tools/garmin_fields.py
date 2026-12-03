#!/usr/bin/env python3
"""Builds garmin_fields.json: a label, unit and kind for every field Garmin's
Personal API documents, so the app can show them properly.

Usage: python3 tools/garmin_fields.py SPEC.json

SPEC.json is the OpenAPI description behind Garmin's Swagger page
(https://developer.garmin.com/gc-developer-program/personal/swagger-docs/).
Only field names, types and the units their descriptions state are kept: no
descriptions, and no data.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from garmin import label  # noqa: E402 - the same names the app uses

OUT = Path(__file__).resolve().parents[1] / "garmin_fields.json"

# Garmin's path -> (this app's name for it, a wrapper to leave off). From pull.METRICS.
ENDPOINTS = {
    "/usersummary-service/v2/dailysummaries": ("daily_summaries", "data[]."),
    "/usersummary-service/stats/steps/daily/{startDate}/{endDate}": ("steps", ""),
    "/usersummary-service/stats/stress/daily/{startDate}/{endDate}": ("stress", ""),
    "/wellness-service/wellness/bodyBattery/reports/daily": ("body_battery", ""),
    "/sleep-service/sleep/dailySleepSummariesByDate": ("sleep_summaries", ""),
    "/usersummary-service/stats/hydration/daily/{startDate}/{endDate}": ("hydration", ""),
    "/hrv-service/hrv/daily/{fromDate}/{toDate}": ("hrv_summaries", "hrvSummaries[]."),
    "/metrics-service/metrics/maxmet/daily/{startDate}/{endDate}": ("vo2_max", ""),
    "/weight-service/weight/range/{startDate}/{endDate}": ("weight", "dailyWeightSummaries[]."),
    "/weight-service/weight/all/{startDate}/{endDate}": ("weight_all", ""),
    "/goal-service/goal/user/effective/weightgoal/{startDate}/{endDate}": ("weight_goals", ""),
    "/wellnessactivity-service/activity/summary/range/{fromDate}/{untilDate}": ("wellness_activity_summaries", ""),
    "/usersummary-service/usersummary/daily": ("user_summary", ""),
    "/sleep-service/sleep/dailySleep": ("sleep", ""),
    "/wellness-service/wellness/dailyHeartRate": ("heart_rate", ""),
    "/hrv-service/hrv/{calendarDate}": ("hrv", ""),
    "/wellness-service/wellness/daily/spo2acclimation/{calendarDate}": ("spo2", ""),
    "/fitnessage-service/fitnessage/v2/{calendarDate}": ("fitness_age", ""),
    "/nutrition-service/food/logs/{date}": ("food_logs", ""),
    "/periodichealth-service/menstrualcycle/summary/{calendarDate}": ("menstrual_cycle_summary", ""),
    "/periodichealth-service/menstrualcycle/dayview/{calendarDate}": ("menstrual_cycle_day_view", ""),
    "/userprofile-service/userprofile/settings": ("profile_settings", ""),
    "/biometric-service/heartRateZones/v2": ("heart_rate_zones", ""),
    "/activity-service/activity/{activityId}": ("activity_detail", ""),
    "/activity-service/activity/{activityId}/workouts": ("activity_workouts", ""),
    "/activitylist-service/activities/search/activities": ("activities", ""),
}

# (pattern in the description, pattern in the name, unit, scale to that unit)
UNITS = [
    (r"\bmilliseconds?\b|\bin ms\b", r"(Millis|InMs|Milliseconds|InMilliseconds)$", "s", 0.001),
    (r"\bin seconds\b|\bseconds\b", r"(Seconds|Secs|Sec|InSeconds|Duration)$", "s", 1),
    (r"\bin minutes\b|\bminutes since", r"(Minutes|Mins)$", "min", 1),
    (r"\bkilocalories\b|\bkcal\b", r"(Kilocalories|Calories|Kcal)$", "kcal", 1),
    # Garmin gives every weight except a weigh-in in grams: goals, packs, weights lifted.
    (r"weight[^.]*\bgrams\b|\bgrams\b[^.]*weight|target weight in grams", r"(Weight|WeightGoal)InGrams$", "kg", 0.001),
    (r"\bmilligrams\b|\(mg\)", r"", "mg", 1),
    (r"\bmicrograms\b|\(mcg\)", r"", "mcg", 1),
    (r"\bin grams\b|\(g\)|measured in grams", r"InGrams$", "g", 1),
    (r"\bkilograms\b(?! per)", r"", "kg", 1),
    (r"\bin centimeters\b|\bcentimetres\b", r"InCm$", "cm", 1),
    (r"meters per second", r"Speed$", "m/s", 1),
    (r"\bin meters\b|\bmetres\b|\bmeters\b", r"(Meters|Distance|InMeters)$", "m", 1),
    (r"\bmilliliters\b|\bin ml\b", r"(InML|Ml)$", "ml", 1),
    (r"\bwatts\b", r"Power$", "W", 1),
    (r"beats per minute|\bbpm\b", r"(HeartRate|Hr|HR|HeartRateValue)$", "bpm", 1),
    (r"breaths per minute", r"(Respiration|RespirationValue)$", "br/min", 1),
    (r"\bpercent(age)?\b|\b%", r"(Percent|Percentage|SpO2|SpO2Value)$", "%", 1),
]
def unit(path: str, desc: str, kind: str) -> tuple[str, float]:
    if kind not in ("integer", "number"):
        return "", 1
    last = path.split(".")[-1].replace("[]", "")
    for in_desc, in_name, u, scale in UNITS:
        if re.search(in_desc, desc, re.I) or (in_name and re.search(in_name, last)):
            return u, scale
    return "", 1


def leaves(sc: dict, ref: str, path: str = "", seen: tuple = ()):
    s = sc.get(ref.rsplit("/", 1)[-1], {})
    for k, v in (s.get("properties") or {}).items():
        r = v.get("$ref") or ((v.get("allOf") or [{}])[0].get("$ref"))
        item = v.get("items") or {}
        p = f"{path}.{k}" if path else k
        if r and r not in seen:
            yield from leaves(sc, r, p, (*seen, r))
        elif v.get("type") == "array" and item.get("$ref") and item["$ref"] not in seen:
            yield from leaves(sc, item["$ref"], p + "[]", (*seen, item["$ref"]))
        else:
            kind = "number" if v.get("type") in ("integer", "number") else "text" if v.get("type") in ("string", "boolean") else "other"
            yield p, kind, v.get("type") or "", v.get("description") or ""


def main(spec_path: str) -> None:
    spec = json.load(open(spec_path))
    sc = spec["components"]["schemas"]
    out: dict[str, dict] = {}
    for path, (metric, wrapper) in ENDPOINTS.items():
        schema = spec["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        ref = schema.get("$ref") or schema["items"]["$ref"]
        fields = {}
        for p, kind, raw, desc in leaves(sc, ref, seen=(ref,)):
            p = p.removeprefix(wrapper)
            u, scale = unit(p, desc, raw)
            fields[p] = [label(p), u, kind] + ([scale] if scale != 1 else [])
        out[metric] = dict(sorted(fields.items()))
    OUT.write_text(json.dumps({"source": "Garmin Connect Personal API " + spec["info"]["version"], "fields": out},
                              indent=0, ensure_ascii=False) + "\n")
    print(f"{OUT.name}: {sum(map(len, out.values()))} fields in {len(out)} data sets")


if __name__ == "__main__":
    main(*sys.argv[1:2] or sys.exit(__doc__))
