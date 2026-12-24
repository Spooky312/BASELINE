"""Typed CSV rows for the calculated Running Trends views."""
from __future__ import annotations

from collections.abc import Callable


WEEK_FIELDS = {
    "value": ("run_days", "Days with a logged run", "days"),
    "n": ("run_count", "Included runs", "count"),
    "gap_days": ("gap_days", "Longest gap without a logged run", "days"),
    "seconds": ("time_s", "Counted running time", "s"),
    "outdoor_distance_m": ("outdoor_distance_m", "Outdoor distance", "m"),
    "indoor_distance_m": ("indoor_distance_m", "Indoor distance", "m"),
    "longest_run_m": ("longest_run_m", "Longest outdoor run", "m"),
    "longest_share_pct": ("longest_share_pct", "Longest run share of outdoor distance", "%"),
}
INTENSITY_FIELDS = {
    "n": ("run_count", "Included runs", "count"),
    "hr_runs": ("hr_runs", "Runs with usable heart-rate samples", "count"),
    "distance_runs": ("distance_runs", "Runs with qualifying heart-rate and speed windows", "count"),
    "distance_sample_s": ("distance_sample_s", "Duration of qualifying windows", "s"),
    "time_s": ("time_s", "Total classified heart-rate time", "s"),
    "distance_m": ("distance_m", "Total estimated distance in qualifying windows", "m"),
}
ZONE_FIELDS = {
    "time_parts_s": ("zone_time_s", "Heart-rate time", "s"),
    "time_share_pct": ("zone_time_share_pct", "Share of classified heart-rate time", "%"),
    "distance_parts_m": ("zone_distance_m", "Estimated distance", "m"),
    "distance_share_pct": ("zone_distance_share_pct", "Share of estimated distance", "%"),
}


def write_running_trend(record: Callable, name: str, point: dict, metric: dict) -> None:
    """Export scalar values with the dates, reference and coverage used on screen."""
    details = {"by": "week", "end": point["end"], "so_far": point["so_far"]}
    if name == "week_structure":
        details.update(run_days=point["days"], longest_run_id=point["longest_run_id"])
        for key, (field, label, unit) in WEEK_FIELDS.items():
            record("cross_engineered", point["date"], "baseline", "running_week_structure",
                   field=field, label=label, value=point[key], unit=unit, details=details)
        return

    floors = metric["floors"]
    details.update(floors=floors, zones_from=metric["zones_from"], reference=metric["reference"],
                   hr_runs=point["hr_runs"], distance_runs=point["distance_runs"], run_count=point["n"],
                   distance_sample_s=point["distance_sample_s"], distance_basis="15-second HR and speed estimates")
    for key, (field, label, unit) in INTENSITY_FIELDS.items():
        record("cross_engineered", point["date"], "baseline", "running_intensity_mix",
               field=field, label=label, value=point[key], unit=unit, details=details)
    for zone in range(6):
        bounds = {**details, "zone": zone, "from_bpm": floors[zone - 1] if zone else None,
                  "to_bpm_exclusive": floors[zone] if zone < len(floors) else None}
        for key, (field, label, unit) in ZONE_FIELDS.items():
            values = point[key]
            record("cross_engineered", point["date"], "baseline", "running_intensity_mix",
                   field=field, label=label, value=values[zone] if values is not None else None,
                   unit=unit, details=bounds)
