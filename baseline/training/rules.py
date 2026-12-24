"""Training calculations: which sport a workout belongs to, how hard it was, and
what that adds up to. No database or web code, so every rule can be tested alone.

The same rules apply to everyone, from a first run to a professional's. Nothing
here guesses someone's age, sex or ability, and a missing value stays missing.
Limits marked "our choice" aren't from a study.
"""

from __future__ import annotations

import bisect
import math
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime, timedelta

SPORTS = ("running", "cycling", "swimming", "other")

# Garmin's names for each sport, and Apple's once imported. Anything else is "other".
SPORT_TYPES = {
    "running": {"running", "street_running", "track_running", "trail_running", "treadmill_running", "indoor_running",
                "virtual_run", "ultra_run", "obstacle_run", "canicross"},
    "cycling": {"cycling", "road_biking", "mountain_biking", "gravel_cycling", "cyclocross", "track_cycling",
                "downhill_biking", "enduro_mtb", "bmx", "recumbent_cycling", "indoor_cycling", "virtual_ride",
                "hand_cycling", "indoor_hand_cycling", "e_bike_fitness", "e_bike_mountain", "e_enduro_mtb"},
    "swimming": {"swimming", "lap_swimming", "open_water_swimming"},
}
_SPORT_OF = {t: sport for sport, types in SPORT_TYPES.items() for t in types}

# These count towards a sport's totals and load, but not its performance or
# records: a motor, gravity, obstacles or a dog changes what the speed means.
TOTALS_ONLY = {"e_bike_fitness", "e_bike_mountain", "e_enduro_mtb", "downhill_biking", "enduro_mtb", "bmx",
               "obstacle_run", "canicross"}

# Distance on these comes from the machine or software, not the ground covered.
INDOOR_DISTANCE = {"treadmill_running", "indoor_running", "virtual_run", "indoor_cycling", "virtual_ride", "indoor_hand_cycling"}

MULTISPORT = "multi_sport"          # Garmin's parent recording, with each sport also saved separately

# Usually done in one place, so a very long one is probably a watch left running.
IN_ONE_PLACE = {"strength_training", "core_training", "functional_strength_training", "yoga", "pilates", "hiit",
                "mobility", "breathwork", "meditation", "indoor_cardio", "cardio", "indoor_climbing", "jump_rope"}


def sport_of(activity_type: str | None) -> str:
    return _SPORT_OF.get((activity_type or "").lower(), "other")


# ------------------------------------------------------------------- effort

ZONE_STARTS = (0.5, 0.6, 0.7, 0.8, 0.9)        # Edwards' zones, as shares of maximum heart rate


def effort_floors(max_hr: float | None) -> list[float] | None:
    """Where Edwards' five zones start. They don't depend on the zones set in
    Garmin Connect, so editing those can't change past training load."""
    return [max_hr * share for share in ZONE_STARTS] if max_hr else None


def zone_of(bpm: float, floors: Sequence[float]) -> int:
    """0 below zone 1, otherwise 1-5."""
    return sum(1 for f in floors if bpm >= f)


def session_effort(hist: dict | None, avg_hr: float | None, seconds: float | None,
                   floors: list | None) -> tuple:
    """Edwards' training load: minutes in each heart-rate zone times the zone
    number, so an hour easy scores 60-120 and an hour hard 240-300.

    Uses every heart-rate sample when there are any; otherwise the session's
    average heart rate for its whole duration (an estimate, and labelled so).
    Returns (points, "samples" | "average" | None)."""
    if not floors:
        return None, None
    if hist:
        return round(sum(t / 60.0 * zone_of(float(b), floors) for b, t in hist.items()), 1), "samples"
    if avg_hr and seconds:
        return round(seconds / 60.0 * zone_of(avg_hr, floors), 1), "average"
    return None, None


# -------------------------------------------------------- maximum heart rate

PEAK_SECONDS = 10           # our choice: a real peak lasts at least this long...
PEAK_AGREEMENT = 5          # ...and another workout gets within this many bpm of it


def held_peak(hist: dict | None) -> float | None:
    """The highest heart rate with at least PEAK_SECONDS at or above it."""
    total = 0.0
    for bpm, secs in sorted(((float(b), t) for b, t in (hist or {}).items()), reverse=True):
        total += secs
        if total >= PEAK_SECONDS:
            return bpm
    return None


def reliable_peak(sessions: list[dict]) -> float | None:
    """The highest heart rate that another workout agrees with, so one bad
    sensor reading can't move every zone."""
    peaks = sorted((p for s in sessions if (p := held_peak(s.get("hist")) if s.get("hist") else s.get("max_hr"))), reverse=True)
    return next((a for a, b in zip(peaks, peaks[1:]) if a - b <= PEAK_AGREEMENT), None)


def max_hr_by_sport(saved: dict, garmin: dict, sessions: list[dict]) -> dict[str, dict]:
    """Each sport's maximum heart rate and where it came from. Never from an age
    formula: those are too inaccurate for one person.

    saved and garmin are {"running": 190, ..., "general": 188}; any can be missing.
    "for_sport" is False when the number wasn't measured for that sport: people
    often reach a lower maximum when swimming, so effort may read too low."""
    sources = [(saved.get("general"), "the general maximum you set"),
               (garmin.get("general"), "Garmin Connect")]
    if not any(v for v, _ in sources):
        sources.append(next(((v, f"Garmin Connect ({k})") for k, v in garmin.items() if k != "general" and v), (None, None)))
    out: dict[str, dict] = {}
    peak = None
    for sport in SPORTS:
        own = [(saved.get(sport), f"the {sport} maximum you set"), (garmin.get(sport), f"Garmin Connect ({sport})")]
        found = next(({"bpm": v, "source": why, "for_sport": True, "estimated": False} for v, why in own if v), None) or \
            next(({"bpm": v, "source": why, "for_sport": False, "estimated": False} for v, why in sources if v), None)
        if not found:
            if peak is None:
                peak = reliable_peak(sessions) or 0
            found = {"bpm": peak or None, "for_sport": False, "estimated": bool(peak),
                     "source": "the highest heart rate seen in at least two workouts" if peak else None}
        out[sport] = found
    return out


# ------------------------------------------------- which time really counts

HR_COVERAGE = 0.5                  # our choice: samples must cover at least half of a session to speak for it


def has_samples(s: dict) -> bool:
    """Whether heart-rate samples cover enough of a session. A watch left
    running can pick up a few from something else, such as a run during it."""
    return bool(s.get("hist")) and sum(s["hist"].values()) >= HR_COVERAGE * (s.get("seconds") or 0)


LONG_IN_ONE_PLACE = 4 * 3600       # our choice
LONG_WITHOUT_HR = 12 * 3600        # our choice
EDGE = 60                          # seconds of slack when matching a multisport's parts


def _span(s: dict) -> tuple[float, float] | None:
    try:
        start = datetime.fromisoformat(str(s.get("start"))[:19].replace("T", " "))
    except ValueError:
        return None
    seconds = s.get("seconds") or 0
    begin = (start - datetime(1970, 1, 1)).total_seconds()
    return (begin, begin + seconds) if seconds > 0 else None


def check_session(s: dict, others: list[dict]) -> dict | None:
    """Whether a recording looks like a mistake, judged on its full length.

    Being long is never enough on its own: ultras and all-day rides are real.
    Returns None, or {"reason", "left_out"}. "left_out" is the default, which
    the person can change."""
    me = _span(s)
    if not me:
        return None
    if (s.get("type") or "") == MULTISPORT:
        inside = [o for o in others if o is not s and (b := _span(o)) and o.get("type") != MULTISPORT
                  and me[0] - EDGE <= b[0] and b[1] <= me[1] + EDGE]
        return {"reason": "Counted as its separate sports instead.", "left_out": True} if inside else None
    hours, sampled = (me[1] - me[0]) / 3600, has_samples(s)
    if me[1] - me[0] > LONG_IN_ONE_PLACE and not s.get("meters"):
        during = any(o is not s and (b := _span(o)) and b[0] < me[1] and b[1] > me[0]
                     and (o.get("type") or "") not in (s.get("type") or "", MULTISPORT) for o in others)
        if during:
            return {"reason": f"{hours:.0f} hours with no distance, and another sport was recorded during it. "
                              "It was probably left running.", "left_out": True}
        if not sampled and (s.get("type") or "") in IN_ONE_PLACE:
            return {"reason": f"{hours:.0f} hours with no distance or heart-rate samples. It was probably left running.",
                    "left_out": True}
    if not sampled and me[1] - me[0] > LONG_WITHOUT_HR:
        return {"reason": f"{hours:.0f} hours with no heart-rate samples. It still counts, but check it's right.",
                "left_out": False}
    return None


def _free(span: tuple[float, float], taken: list[tuple[float, float]]) -> float:
    """Seconds of a span that nothing else has already counted."""
    left, at = 0.0, span[0]
    for a, b in taken:                       # sorted, and never overlapping
        if b <= at:
            continue
        if a >= span[1]:
            break
        left += max(0.0, a - at)
        at = max(at, b)
    return left + max(0.0, span[1] - at)


def _take(span: tuple[float, float], taken: list[tuple[float, float]]) -> None:
    """Mark a span as counted, joining any it touches."""
    i = bisect.bisect_left(taken, span)
    if i and taken[i - 1][1] >= span[0]:
        i -= 1
    j = i
    a, b = span
    while j < len(taken) and taken[j][0] <= b:
        a, b = min(a, taken[j][0]), max(b, taken[j][1])
        j += 1
    taken[i:j] = [(a, b)]


def score(sessions: list[dict], max_hr: dict[str, dict], choices: dict | None = None) -> list[dict]:
    """Work out what each session adds to training time and load.

    A session needs id, type, start (local), seconds, and, if known, meters,
    hist ({bpm: seconds}), avg_hr and max_hr. `choices` is
    {id: "include" | "exclude"}, the person's own decisions.

    Each minute counts once. When sessions overlap, the one with heart-rate
    samples comes first, then the shorter (usually the more specific) one.
    Adds sport, counted_s, points, how, share, flag, included and max_hr_used."""
    choices = choices or {}
    out = []
    sessions = [s if has_samples(s) else {**s, "hist": None} for s in sessions]
    order = sorted(sessions, key=lambda s: (_span(s) or (0, 0))[0])
    starts = [(_span(s) or (0, 0))[0] for s in order]
    longest = max((s.get("seconds") or 0 for s in order), default=0) + EDGE
    for s in order:
        span = _span(s)
        near = order[bisect.bisect_left(starts, span[0] - longest):bisect.bisect_right(starts, span[1] + EDGE)] if span else []
        flag = check_session(s, near)
        choice = choices.get(s["id"])
        included = choice == "include" or (choice != "exclude" and not (flag and flag["left_out"]))
        out.append({**s, "sport": sport_of(s.get("type")), "flag": flag, "choice": choice, "included": included,
                    "counted_s": 0.0, "share": 0.0, "points": None, "how": "left out"})

    taken: list[tuple[float, float]] = []
    for s in sorted((s for s in out if s["included"]), key=lambda s: (not s.get("hist"), s.get("seconds") or 0, str(s["id"]))):
        span = _span(s)
        if span:
            s["counted_s"] = _free(span, taken)
            s["share"] = s["counted_s"] / (span[1] - span[0])
            _take(span, taken)
        else:
            s["share"] = 1.0
        limit = max_hr.get(s["sport"]) or {}
        s["max_hr_used"] = limit.get("bpm")
        points, how = session_effort(s.get("hist"), s.get("avg_hr"), s.get("seconds"), effort_floors(limit.get("bpm")))
        s["points"] = round(points * s["share"], 1) if points is not None else None
        s["how"] = how or "no heart rate"
    return out


# --------------------------------------------------------------------- load

LONG_DAYS, SHORT_DAYS = 42, 7
BUILDING_DAYS = 84                 # by then a 42-day average holds about 87 % of a steady load
HR_GAP_DAYS = 42                   # our choice


def coverage(scored: list[dict]) -> dict:
    """How many sessions had the heart rate that load is worked out from."""
    out = {"sessions": 0, "samples": 0, "average": 0, "none": 0, "left_out": 0}
    for s in scored:
        out["sessions"] += 1
        out["none" if s["how"] == "no heart rate" else "left_out" if s["how"] == "left out" else s["how"]] += 1
    return out


def building(scored: list[dict]) -> list[dict]:
    """When load is still filling up, as [{"from", "until"}].

    It starts again only after HR_GAP_DAYS in which workouts were recorded but
    none had heart rate. A real break doesn't count: load is meant to fall."""
    usable = sorted({s["start"][:10] for s in scored if s["points"] is not None})
    without = sorted({s["start"][:10] for s in scored if s["how"] == "no heart rate"})
    starts: list[str] = []
    for i, day in enumerate(usable):
        if not i:
            starts.append(day)
            continue
        gap = (date.fromisoformat(day) - date.fromisoformat(usable[i - 1])).days
        if gap >= HR_GAP_DAYS and any(usable[i - 1] < d < day for d in without):
            starts.append(day)
    return [{"from": d, "until": (date.fromisoformat(d) + timedelta(days=BUILDING_DAYS - 1)).isoformat()} for d in starts]


def daily_points(scored: list[dict]) -> dict[str, dict[str, float]]:
    """{sport: {day: points}}"""
    out: dict[str, dict[str, float]] = {sport: defaultdict(float) for sport in SPORTS}
    for s in scored:
        if s["points"]:
            out[s["sport"]][s["start"][:10]] += s["points"]
    return out


def load_series(points: dict[str, dict[str, float]], end: date, sports: tuple = SPORTS) -> list[dict]:
    """Day by day from the first effort to `end`: effort, long-term load (42-day
    average), short-term load (7-day) and balance.

    Balance is yesterday's long-term load minus yesterday's short-term load: how
    fresh you were before today's training. Every sport is worked out the same
    way, so `by_sport` adds up to the total."""
    first = min((d for sport in sports for d in points.get(sport, {})), default=None)
    if first is None:
        return []
    long = dict.fromkeys(sports, 0.0)
    short = dict.fromkeys(sports, 0.0)
    out, day = [], date.fromisoformat(first)
    while day <= end:
        balance = sum(long.values()) - sum(short.values())
        key, today = day.isoformat(), {}
        for sport in sports:
            today[sport] = points.get(sport, {}).get(key, 0.0)
            long[sport] += (today[sport] - long[sport]) / LONG_DAYS
            short[sport] += (today[sport] - short[sport]) / SHORT_DAYS
        out.append({"date": key, "load": round(sum(today.values()), 1),
                    "fitness": round(sum(long.values()), 2), "fatigue": round(sum(short.values()), 2),
                    "form": round(balance, 2),
                    "by_sport": {s: {"load": round(today[s], 1), "fitness": round(long[s], 2), "fatigue": round(short[s], 2)}
                                 for s in sports}})
        day += timedelta(days=1)
    return out


# --------------------------------------------------------------------- ACWR

ACUTE_DAYS, EARLIER_DAYS = 7, 21


def acwr(amounts: dict[str, float], unknown: set[str], first: str, end: date) -> list[dict]:
    """The last 7 days compared with the weekly average of the 21 days before
    them. The two periods never overlap. One point for each full day.

    There's no point until there are 28 days of history, if any of those days
    has a workout with no value, or if nothing was done in the earlier 21 days.
    It only compares amounts: it says nothing about injuries."""
    out = []
    day = date.fromisoformat(first) + timedelta(days=ACUTE_DAYS + EARLIER_DAYS - 1)
    while day <= end:
        days = [(day - timedelta(days=i)).isoformat() for i in range(ACUTE_DAYS + EARLIER_DAYS)]
        if not unknown.intersection(days):
            week = sum(amounts.get(d, 0.0) for d in days[:ACUTE_DAYS])
            usual = sum(amounts.get(d, 0.0) for d in days[ACUTE_DAYS:]) / (EARLIER_DAYS / 7)
            if usual > 0:
                out.append({"date": day.isoformat(), "value": round(week / usual, 2), "week": round(week, 1), "usual": round(usual, 1)})
        day += timedelta(days=1)
    return out


# ----------------------------------------------------------- critical speed

def distance_time_slope(efforts: list[dict]) -> float | None:
    """Critical speed: how much further each extra second takes you, from a
    straight line through distance against time. None if a longer effort wasn't
    at a slower pace, because then they can't both have been all-out."""
    efforts = sorted(efforts, key=lambda e: e["distance"])
    if any(round(b["seconds"] / b["distance"] - a["seconds"] / a["distance"], 9) <= 0 for a, b in zip(efforts, efforts[1:])):
        return None
    t = sum(e["seconds"] for e in efforts) / len(efforts)
    d = sum(e["distance"] for e in efforts) / len(efforts)
    return sum((e["seconds"] - t) * (e["distance"] - d) for e in efforts) / sum((e["seconds"] - t) ** 2 for e in efforts)


# ------------------------------------------------- what people can tell us

EFFORT_MARKS = ("race", "all_out", "test")
HR_RANGE = (80, 250)
UNITS = ("metric", "imperial")


def _number(value, low: float, high: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{name} must be a number from {low:g} to {high:g}")
    return float(value)


def clean_note(body: dict) -> dict:
    """Check what someone says about a workout. Only what they sent is changed,
    and None clears it. Raises ValueError with a message they can act on."""
    out: dict = {}
    if "effort" in body:
        if body["effort"] not in (None, *EFFORT_MARKS):
            raise ValueError(f"effort must be one of {', '.join(EFFORT_MARKS)}, or null")
        out["effort"] = body["effort"]
    if "counting" in body:
        if body["counting"] not in ("include", "exclude", "auto"):
            raise ValueError("counting must be include, exclude or auto")
        out["counting"] = None if body["counting"] == "auto" else body["counting"]
    if ("official_distance_m" in body) != ("official_seconds" in body):
        raise ValueError("an official result needs both a distance and a time")
    if "official_distance_m" in body:
        metres, seconds = body["official_distance_m"], body["official_seconds"]
        if (metres is None) != (seconds is None):
            raise ValueError("an official result needs both a distance and a time")
        out["official_distance_m"] = None if metres is None else _number(metres, 25, 1_000_000, "the distance in metres")
        out["official_seconds"] = None if seconds is None else _number(seconds, 5, 14 * 86400, "the time in seconds")
    if not out:
        raise ValueError("nothing to change")
    return out


def clean_settings(body: dict) -> dict:
    """Check units and maximum heart rates ({"max_hr": {"running": 190, ...}})."""
    out: dict = {}
    if "units" in body:
        if body["units"] not in (None, *UNITS):
            raise ValueError("units must be metric or imperial")
        out["units"] = body["units"]
    if "max_hr" in body:
        if not isinstance(body["max_hr"], dict) or not body["max_hr"]:
            raise ValueError("max_hr must list at least one sport")
        for sport, bpm in body["max_hr"].items():
            if sport not in ("general", "running", "cycling", "swimming"):
                raise ValueError(f"unknown sport: {sport}")
            out[f"max_hr.{sport}"] = None if bpm is None else round(_number(bpm, *HR_RANGE, "maximum heart rate"))
    if not out:
        raise ValueError("nothing to change")
    return out
