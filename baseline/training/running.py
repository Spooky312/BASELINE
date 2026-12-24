"""Running metrics: race-time estimates, long runs, and pace against heart rate.

The formulas and who they were studied on are in metrics.py, next to each
metric. Limits marked "our choice" aren't from a study. Everything here works
the same for a first 5K and for a professional: only the data matters.
"""

from __future__ import annotations

import statistics
from datetime import date, timedelta

from baseline.training import rules as training

# ---------------------------------------------------------- race-time estimates

TARGETS = (("5K", 5000.0), ("10K", 10_000.0), ("Half marathon", 21_097.5), ("Marathon", 42_195.0))
RIEGEL = 1.07                        # Vickers & Vertosick 2016; they quote 1.05-1.08 for different runners
RIEGEL_RANGE = (1.05, 1.08)
SHORTEST_S, LONGEST_S = 210, 13_800  # Riegel's own range: 3.5 to 230 minutes
SHORTEST_M = 1600                    # our choice
TOO_FAR = 4.5                        # our choice: no estimate beyond this many times (or 1/this) the effort's distance
NEAR = (0.45, 2.2)                   # our choice: "more reliable" only this close to the effort's distance
RECENT_DAYS = 112                    # 16 weeks, the window in Smyth & Muniz-Pumares 2020
SAME_DISTANCE = 0.01                 # our choice: within 1 % of a race's distance is a result at that distance
MARATHON = 42_195.0


def within(value: float, low: float, high: float) -> bool:
    """Whether a ratio is inside its limits, including the limits themselves.
    Rounded first, because 5050 / 5000 - 1 is a hair over 0.01 to a computer."""
    return low <= round(value, 9) <= high


def predict(seconds: float, metres: float, target: float, k: float = RIEGEL) -> float:
    """Riegel: T2 = T1 x (D2 / D1) ^ k."""
    return seconds * (target / metres) ** k


def usable(metres: float | None, seconds: float | None) -> bool:
    return bool(metres and seconds and metres >= SHORTEST_M and SHORTEST_S <= seconds <= LONGEST_S)


def good_track(s: dict) -> bool:
    """An outdoor run whose GPS followed it, and agrees with the watch's distance."""
    return bool(not s["indoor"] and s["gps"] and s["gps"]["kind"] == "ok" and not s["gps"].get("distance_off")
                and (s["type"] or "") not in training.TOTALS_ONLY)


def marked_effort(s: dict) -> dict | None:
    """A run marked as a race, all-out effort or test. An official result beats
    GPS, and is the only way a treadmill run counts."""
    note = s["note"] or {}
    if note.get("effort") not in training.EFFORT_MARKS:
        return None
    metres, seconds, official = note.get("official_distance_m"), note.get("official_seconds"), True
    if not (metres and seconds):
        if not good_track(s):
            return None
        metres, seconds, official = s["meters"], s["seconds"], False
    if not metres or not seconds:
        return None
    return {"id": s["id"], "date": s["start"][:10], "start": s["start"][:19], "metres": metres, "seconds": seconds, "marked": note["effort"],
            "official": official}


def training_efforts(s: dict) -> list[dict]:
    """The fastest parts of an ordinary run, which may not have been all-out."""
    if not s["included"] or marked_effort(s) or not good_track(s):
        return []
    return [{"id": s["id"], "date": s["start"][:10], "start": s["start"][:19], "metres": e["metres"], "seconds": e["seconds"], "marked": None,
             "official": False} for e in s["efforts"] if usable(e["metres"], e["seconds"])]


def estimate(target: float, marked: list[dict], ordinary: list[dict]) -> dict:
    """One distance's estimate from recent efforts.

    state: "ok" is a real result at that distance; then "reliable", "rough" and
    "not_enough", always with the reason."""
    result = min((e for e in marked if within(e["metres"] / target - 1, -SAME_DISTANCE, SAME_DISTANCE)), key=lambda e: e["seconds"], default=None)
    if result:
        return {"state": "ok", "kind": "result", "seconds": round(result["seconds"]), "low": None, "high": None, "source": result,
                "reason": "Your result. This isn't an estimate."}

    def near_enough(e):
        return usable(e["metres"], e["seconds"]) and within(max(target / e["metres"], e["metres"] / target), 1, TOO_FAR)

    def distance_away(e):
        return round(max(target / e["metres"], e["metres"] / target), 6)

    chosen = [e for e in marked if near_enough(e)]
    if chosen:
        closest = min(map(distance_away, chosen))
        source = max((e for e in chosen if distance_away(e) == closest), key=lambda e: e["start"])
    else:
        source = min((e for e in ordinary if near_enough(e)), key=lambda e: predict(e["seconds"], e["metres"], target), default=None)
    if not source:
        shortest = max(SHORTEST_M, target / TOO_FAR)
        return {"state": "not_enough", "kind": "estimate", "seconds": None, "low": None, "high": None, "source": None, "needs_m": round(shortest),
                "reason": "It needs a recent outdoor run without long stops, with good GPS and far enough for this distance. "
                          "You can also mark a race and add its official result."}
    seconds = predict(source["seconds"], source["metres"], target)
    low, high = sorted(predict(source["seconds"], source["metres"], target, k) for k in RIEGEL_RANGE)
    ratio, why = target / source["metres"], []
    if not source["marked"]:
        why.append("It's from a training run. If that wasn't all-out, you may be faster.")
    if target >= MARATHON:
        why.append("Marathon estimates are always rough. In a study of recreational runners, half of those predicted this way "
                   "took at least 10:09 longer than predicted, and most of the others still took longer.")
    elif not within(ratio, *NEAR):
        why.append("The effort it's based on was a very different distance.")
    if seconds > LONGEST_S:
        why.append("It's over 3 h 50, which is longer than this formula was made for.")
    elif seconds < SHORTEST_S:
        why.append("It's under 3 min 30, which is shorter than this formula was made for.")
    out = {"state": "rough" if why else "reliable", "kind": "estimate", "seconds": round(seconds), "low": round(low), "high": round(high),
           "source": source, "reason": " ".join(why) or "It's from an effort you marked, at a similar distance. It's still an estimate."}
    if source["marked"] and any(e["start"] > source["start"] and near_enough(e)
                                and predict(e["seconds"], e["metres"], target) < seconds for e in ordinary):
        out["hint"] = "A newer training run suggests you could be faster now."
    return out


def race_times(sessions: list[dict], today: date) -> list[dict]:
    """Every distance's estimate on a given day, from the 16 weeks before it."""
    since, until = (today - timedelta(days=RECENT_DAYS)).isoformat(), today.isoformat()
    recent = [s for s in sessions if since <= s["start"][:10] <= until]
    marked = [e for s in recent if (e := marked_effort(s))]
    ordinary = [e for s in recent for e in training_efforts(s)]
    out = []
    for name, metres in TARGETS:
        got = {"target": name, "metres": metres, **estimate(metres, marked, ordinary)}
        if got["source"]:
            got["expires"] = (date.fromisoformat(got["source"]["date"]) + timedelta(days=RECENT_DAYS)).isoformat()
        out.append(got)
    return out


def race_time_history(sessions: list[dict], today: date) -> list[dict]:
    """How each estimate changed: one point whenever its time or level did."""
    out, last = [], {}
    days = sorted({s["start"][:10] for s in sessions if s["efforts"] or s["note"]})
    for day in days:
        if day > today.isoformat():
            break
        d = date.fromisoformat(day)
        around = [s for s in sessions if (d - timedelta(days=RECENT_DAYS)).isoformat() <= s["start"][:10] <= day]
        for e in race_times(around, d):
            now = (e["seconds"], e["state"])
            if e["seconds"] and last.get(e["target"]) != now:
                out.append({"date": day, "value": e["seconds"], "group": e["target"], "state": e["state"], "id": e["source"]["id"],
                            "note": {"ok": "your result", "reliable": "more reliable", "rough": "rough"}[e["state"]]})
            last[e["target"]] = now
    return out


def best_efforts(sessions: list[dict], today: date) -> tuple[list[dict], list[dict]]:
    """(fastest time at each distance, every run's time at each distance)."""
    since = (today - timedelta(days=RECENT_DAYS)).isoformat()
    points = [{"id": s["id"], "date": s["start"][:10], "start": s["start"][:19], "value": e["seconds"], "metres": e["metres"], "group": e["name"]}
              for s in sessions if s["included"] and good_track(s) for e in s["efforts"]]
    rows = []
    for name in dict.fromkeys(p["group"] for p in sorted(points, key=lambda p: p["metres"])):
        mine = [p for p in points if p["group"] == name]
        best = min(mine, key=lambda p: p["value"])
        recent = min((p for p in mine if p["date"] >= since), key=lambda p: p["value"], default=None)
        rows.append({"target": name, "metres": best["metres"], "seconds": best["value"], "date": best["date"], "id": best["id"],
                     "recent": {"seconds": recent["value"], "date": recent["date"], "id": recent["id"]} if recent else None})
    return rows, points


# ------------------------------------------------- critical speed (experimental)

CRITICAL_DISTANCES = (400, 800, 5000)        # predicted marathon times best in Smyth & Muniz-Pumares 2020


def critical_speed(sessions: list[dict], today: date) -> dict:
    """The slope through the fastest hill-adjusted 400, 800 and 5,000 m of the
    last 16 weeks. It's never more than rough, because nothing shows whether
    ordinary runs included all-out efforts."""
    since, until = (today - timedelta(days=RECENT_DAYS)).isoformat(), today.isoformat()
    recent = [s for s in sessions if s["included"] and since <= s["start"][:10] <= until and good_track(s)]
    row = {"target": "Critical speed", "kind": "estimate", "fmt": "pace", "value": None, "used": []}
    used = []
    for metres in CRITICAL_DISTANCES:
        best = min((s for s in recent if str(metres) in s["hill_efforts"]), key=lambda s: s["hill_efforts"][str(metres)], default=None)
        if not best:
            return {**row, "state": "not_enough", "reason": "It needs outdoor runs with good GPS and altitude from the last 16 weeks, and at "
                                                            "least one of 5 km or more. Older runs may need updating in Sources."}
        used.append({"id": best["id"], "date": best["start"][:10], "start": best["start"][:19], "distance": metres, "unit": "m",
                     "seconds": best["hill_efforts"][str(metres)]})
    speed = training.distance_time_slope(used)
    if speed is None:
        return {**row, "state": "not_enough", "reason": "Your longer efforts weren't slower than your shorter ones, so they can't all have "
                                                        "been all-out. Some faster 400 and 800 m efforts would help."}
    return {**row, "state": "rough", "value": round(1000 / speed, 1), "used": used,
            "expires": (date.fromisoformat(min(e["date"] for e in used)) + timedelta(days=RECENT_DAYS)).isoformat(),
            "reason": "This is experimental. It's from your fastest hill-adjusted efforts, but they may not have been all-out, and even a "
                      "good fit can't show whether they were."}


def critical_speed_history(sessions: list[dict], today: date) -> list[dict]:
    out, last = [], None
    for day in sorted({s["start"][:10] for s in sessions if s["hill_efforts"] and s["start"][:10] <= today.isoformat()}):
        e = critical_speed(sessions, date.fromisoformat(day))
        if e["value"] and e["value"] != last:
            out.append({"date": day, "value": e["value"], "state": e["state"], "id": max(e["used"], key=lambda u: u["start"])["id"], "note": "rough"})
        last = e["value"]
    return out


# ------------------------------------------------------------------ long runs

LONG_RUN_DAYS = 30


def long_runs(sessions: list[dict]) -> list[dict]:
    """How each run's distance compares with the longest run in the 30 days
    before it. It can't be worked out without 30 days of running history, or if
    any run in those days has no distance."""
    runs = sorted((s for s in sessions if s["included"]), key=lambda s: s["start"])
    out = []
    for i, s in enumerate(runs):
        day = date.fromisoformat(s["start"][:10])
        if not s["meters"] or (day - date.fromisoformat(runs[0]["start"][:10])).days < LONG_RUN_DAYS:
            continue
        before = [r for r in runs[:i] if r["start"] < s["start"] and (day - date.fromisoformat(r["start"][:10])).days <= LONG_RUN_DAYS]
        if before and all(r["meters"] for r in before):
            longest = max(before, key=lambda r: r["meters"])
            out.append({"id": s["id"], "date": s["start"][:10], "start": s["start"][:19], "metres": s["meters"], "longest": longest["meters"],
                        "value": round((s["meters"] / longest["meters"] - 1) * 100, 1)})
    return out


# ------------------------------------------------- pace against heart rate

WARM_UP_S = 600                      # our choice, for everything below
MOVING = 0.5                         # m/s; slower than this is standing still (as in routes.py)
BANDS = ("70–80 %", "60–70 %", "80–90 %")
BAND_S = 300                         # our choice
EFFICIENCY_S = 1200                  # our choice
DECOUPLING_S = 1800                  # our choice
STEADY = 0.10                        # our choice: how much speed can vary, minute to minute
RUNNING_CADENCE = 130                # our choice: steps a minute that count as running, not walking
CADENCE_S = 300                      # our choice


def steps(grid: dict | None, after: float = 0) -> list[dict]:
    """A run's 15-second steps, once `after` seconds have passed."""
    if not grid:
        return []
    out, clock = [], 0.0
    for i, secs in enumerate(grid["secs"]):
        if clock >= after and secs > 0:
            out.append({"secs": secs, **{k: grid[k][i] if k in grid else None for k in ("hr", "speed", "gap", "cadence", "power")}})
        clock += secs
    return out


def average(rows: list[dict], key: str) -> float:
    return sum(r[key] * r["secs"] for r in rows) / sum(r["secs"] for r in rows)


def adjusted_pace(grid: dict | None) -> float | None:
    """Hill-adjusted seconds per kilometre, while moving."""
    rows = [r for r in steps(grid) if r["gap"] is not None and (r["speed"] or 0) >= MOVING]
    speed = average(rows, "gap") if rows else 0
    return round(1000 / speed, 1) if speed else None


def pace_in_band(grid: dict | None, max_hr: float, band: str) -> float | None:
    """Average hill-adjusted pace while heart rate is in a band, after the warm-up."""
    low, high = (int(x) / 100 * max_hr for x in band.removesuffix(" %").split("–"))
    rows = [r for r in steps(grid, WARM_UP_S) if r["hr"] is not None and low <= r["hr"] < high
            and r["gap"] is not None and (r["speed"] or 0) >= MOVING]
    if sum(r["secs"] for r in rows) < BAND_S:
        return None
    return round(1000 / average(rows, "gap"), 1)


def _efficiency(rows: list[dict]) -> float:
    return average(rows, "gap") * 60 / average(rows, "hr")


def efficiency(grid: dict | None) -> float | None:
    """Hill-adjusted metres a minute for each heartbeat a minute, after the warm-up."""
    rows = [r for r in steps(grid, WARM_UP_S) if r["hr"] and r["gap"] is not None and (r["speed"] or 0) >= MOVING]
    return round(_efficiency(rows), 3) if sum(r["secs"] for r in rows) >= EFFICIENCY_S else None


def is_steady(rows: list[dict]) -> bool:
    """Whether hill-adjusted speed, minute to minute, varied by no more than STEADY."""
    minutes = [average(rows[i:i + 4], "gap") for i in range(0, len(rows) - 3, 4)]
    return len(minutes) > 1 and statistics.mean(minutes) > 0 and statistics.stdev(minutes) / statistics.mean(minutes) <= STEADY


def decoupling(grid: dict | None) -> float | None:
    """How much efficiency fell from the first half to the second, in %, on a
    steady run. Stops make a run unsteady, so they aren't skipped."""
    rows = steps(grid, WARM_UP_S)
    if any(r["gap"] is None or not r["hr"] for r in rows) or sum(r["secs"] for r in rows) < DECOUPLING_S or not is_steady(rows):
        return None
    half, so_far, first = sum(r["secs"] for r in rows) / 2, 0.0, []
    for r in rows:
        if so_far >= half:
            break
        first.append(r)
        so_far += r["secs"]
    before, after = _efficiency(first), _efficiency(rows[len(first):])
    return round((before - after) / before * 100, 1)


def cadence(grid: dict | None) -> tuple[float, float | None] | None:
    """(steps a minute, pace) while running. Walking breaks aren't included."""
    rows = [r for r in steps(grid) if r["cadence"] is not None and r["cadence"] >= RUNNING_CADENCE]
    if sum(r["secs"] for r in rows) < CADENCE_S:
        return None
    moving = [r for r in rows if r["speed"]]
    return round(average(rows, "cadence")), round(1000 / average(moving, "speed"), 1) if moving else None
