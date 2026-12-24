"""Portable calculations from the Recovery view."""
from collections.abc import Callable, Iterable

from baseline.dashboard.recovery_evidence import weight_screening


INTENSITY_FIELDS = {
    "weighted_minutes": ("Credited intensity minutes", "min"),
    "moderate_minutes": ("Moderate intensity minutes", "min"),
    "vigorous_minutes": ("Vigorous intensity minutes", "min"),
    "days": ("Days with both intensity values", "days"),
    "elapsed_days": ("Elapsed calendar days", "days"),
}
SCREENING_FIELDS = {
    "bmi": ("Adult BMI screening value", "kg/m²"),
    "lower_weight_kg": ("Lower adult BMI screening weight", "kg"),
    "upper_weight_kg_exclusive": ("Upper adult BMI screening weight (exclusive)", "kg"),
}


def write_recovery_export(record: Callable, snapshot: dict, weeks: Iterable[dict]) -> None:
    """Include historical weekly totals and the current readings-based calculations."""
    current = snapshot["intensity"]
    for week in weeks:
        details = {
            "end": week["end"], "coverage_days": week["days"], "elapsed_days": week["elapsed_days"],
            "goal_minutes": current["goal_minutes"] if week["start"] == current["start"] else None,
            "basis": "Garmin moderate minutes + 2 × vigorous minutes, complete pairs only",
        }
        for key, (label, unit) in INTENSITY_FIELDS.items():
            record("cross_engineered", week["start"], "baseline", "recovery_intensity",
                   field=key, label=label, value=week[key], unit=unit, details=details)

    timer = snapshot["timer"]
    if timer["state"] != "missing":
        record("cross_engineered", snapshot["today"], "baseline", "recovery_timer",
               field="seconds_left", label="Watch recovery timer remaining", value=timer["seconds_left"], unit="s",
               details={**timer, "as_of": snapshot["as_of"], "basis": "Watch estimate entered by user"})

    hydration = snapshot["hydration"]
    if hydration["value_ml"] is not None:
        record("cross_engineered", hydration["date"], "baseline", "recovery_hydration", field="value_ml",
               label="Logged fluid in Recovery", value=hydration["value_ml"], unit="ml",
               details={"source": hydration["source"], "same_day_goal_ml": hydration["goal_ml"],
                        "basis": "Single-source fluid log converted to millilitres"})

    settings = snapshot["settings"]
    weight = snapshot["readings"]["weight"] or {}
    screening = weight_screening(settings["age"], settings["height_cm"], weight.get("value"))
    if screening:
        details = {"height_cm": settings["height_cm"], "age_years": settings["age"], "weight_kg": weight.get("value"),
                   "weight_source": weight.get("source"), "basis": "CDC adult BMI screening categories"}
        for key, (label, unit) in SCREENING_FIELDS.items():
            record("cross_engineered", weight.get("date") or snapshot["today"], "baseline", "recovery_screening",
                   field=key, label=label, value=round(screening[key], 3) if screening[key] is not None else None,
                   unit=unit, details=details)
