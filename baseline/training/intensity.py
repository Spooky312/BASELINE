"""Running intensity with one set of BPM floors across the whole history."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from baseline.training import rules

REFERENCE_KEY = "running_zone_reference"
MIN_PAIRED_SHARE = 0.5


def valid_floors(value: object) -> tuple[float, ...] | None:
    """Accept five finite positive BPM floors in strictly increasing order."""
    if (isinstance(value, (list, tuple)) and len(value) == 5
            and all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in value)
            and all(a < b for a, b in zip(value, value[1:]))):
        return tuple(value)
    return None


@dataclass(frozen=True)
class ZoneReference:
    """A local snapshot of the running thresholds and their provenance."""

    floors: tuple[float, ...]
    source: str
    saved_at: str

    @classmethod
    def from_saved(cls, data: object) -> ZoneReference | None:
        if not isinstance(data, dict) or (floors := valid_floors(data.get("floors"))) is None:
            return None
        source, saved_at = data.get("source"), data.get("saved_at")
        if not (isinstance(source, str) and source and isinstance(saved_at, str) and saved_at):
            return None
        return cls(floors, source, saved_at)

    def as_dict(self) -> dict:
        return {"floors": list(self.floors), "source": self.source, "saved_at": self.saved_at}


def _paired_distance(grid: dict | None, floors: Sequence[float]) -> tuple[list[float], float]:
    """Estimate metres only in recorded windows that have both HR and speed."""
    grid = grid or {}
    metres = [0.0] * 6
    paired_s = 0.0
    for seconds, bpm, speed in zip(grid.get("secs") or (), grid.get("hr") or (), grid.get("speed") or ()):
        if (seconds > 0 and bpm is not None and bpm > 0 and math.isfinite(bpm)
                and speed is not None and speed >= 0 and math.isfinite(speed)):
            metres[rules.zone_of(bpm, floors)] += seconds * speed
            paired_s += seconds
    return metres, paired_s


def _shares(parts: list[float], total: float) -> list[float] | None:
    return [round(100 * part / total, 1) for part in parts] if total else None


def summarise_week(runs: list[dict], floors: Sequence[float], get_grid: Callable) -> dict:
    """Keep separate time and distance denominators for the included runs."""
    time = [0.0] * 6
    distance = [0.0] * 6
    hr_runs, distance_runs = 0, 0
    distance_sample_s = 0.0
    for run in runs:
        hist = run.get("hist") or {}
        if any(seconds > 0 for seconds in hist.values()):
            hr_runs += 1
            for bpm, seconds in hist.items():
                if seconds > 0:
                    time[rules.zone_of(float(bpm), floors)] += seconds

        duration = run.get("seconds")
        if duration is None or duration <= 0:
            continue
        metres, paired_s = _paired_distance(get_grid(run["id"]), floors)
        if paired_s >= MIN_PAIRED_SHARE * duration:
            distance_runs += 1
            distance_sample_s += paired_s
            distance = [total + run_metres for total, run_metres in zip(distance, metres)]

    total_s, total_m = sum(time), sum(distance)
    time_known = bool(hr_runs) or not runs
    parts = [round(seconds / 60, 1) for seconds in time] if time_known else None
    return {
        "parts": parts, "value": round(sum(parts), 1) if parts is not None else None,
        "time_s": round(total_s, 1) if time_known else None,
        "time_parts_s": [round(seconds, 1) for seconds in time] if time_known else None,
        "time_share_pct": _shares(time, total_s), "hr_runs": hr_runs,
        "distance_m": round(total_m, 1) if distance_runs else None,
        "distance_parts_m": [round(metres, 1) for metres in distance] if distance_runs else None,
        "distance_share_pct": _shares(distance, total_m), "distance_runs": distance_runs,
        "distance_sample_s": round(distance_sample_s, 1),
    }
