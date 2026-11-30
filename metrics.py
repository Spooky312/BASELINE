"""Every calculated training metric: what it's called, where it's shown, what it
needs, and how it's worked out. The server and the pages both use this list, so
they can't disagree about what applies to which sport.

A metric that can't apply (no power meter, say) is hidden. One that has some
data but not enough says what's missing. Missing is never shown as 0.
There are no skill levels: what's shown depends only on what's been recorded.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

import training

SECTIONS = ("Overview", "Performance", "Training load", "Technique", "Advanced")
WORKOUT_SPORTS = ("running", "cycling", "swimming")


@dataclass(frozen=True)
class Metric:
    name: str
    label: str
    section: str
    sports: tuple[str, ...]
    fmt: str                         # how the page shows values, including their units
    what: str                        # one plain sentence
    how: str                         # how it's worked out
    build: Callable                  # (Context, by) -> result, or None to hide it
    by: tuple[str, ...] = ("week",)  # the first is the default
    studied: str = "This is added up from your own workouts, so it doesn't depend on a study."
    limits: str = ""
    choices: str = ""                # limits that are this app's own choice
    sources: tuple[tuple[str, str], ...] = ()


@dataclass
class Context:
    """What a metric is worked out from. Sessions are for one sport, in order."""
    sport: str
    sessions: list[dict]
    today: date
    zones: tuple = (None, None, None)          # floors, maximum, where they came from
    max_hr: dict = field(default_factory=dict)
    weights: list[tuple[str, float]] = field(default_factory=list)
    grid: Callable = lambda _id: None          # a session's 15-second timeline, only read when needed


# ------------------------------------------------------------------ helpers

def ready(points: list[dict], **more) -> dict:
    return {"state": "ok", "points": points, **more}


def not_enough(reason: str, have: int | None = None, need: int | None = None, **more) -> dict:
    return {"state": "not_enough", "points": [], "reason": reason,
            "progress": None if need is None else {"have": min(have or 0, need), "need": need}, **more}


def monday(day: str | date) -> date:
    d = date.fromisoformat(day[:10]) if isinstance(day, str) else day
    return d - timedelta(days=d.weekday())


def weekly(ctx: Context, rows: list[dict], combine: Callable, unknown: Callable | None = None) -> list[dict]:
    """One point a week, from the first session in the sport to this week.
    `combine` turns a week's rows into a value; None means it can't be worked
    out. `unknown` says which sessions should have had a value but don't: a week
    with only those is left out, because unknown isn't 0. A week without any
    workouts is a real 0. The current week is marked, because it isn't finished."""
    if not ctx.sessions:
        return []
    groups: dict[date, list] = {}
    for s in rows:
        groups.setdefault(monday(s["start"]), []).append(s)
    unsure = {monday(s["start"]) for s in counted(ctx) if unknown and unknown(s)}
    out, week, this = [], monday(ctx.sessions[0]["start"]), monday(ctx.today)
    while week <= this:
        if week in unsure and week not in groups:
            week += timedelta(days=7)
            continue
        out.append({"date": week.isoformat(), "end": (week + timedelta(days=6)).isoformat(),
                    "value": combine(groups.get(week, [])), "n": len(groups.get(week, [])), "so_far": week == this})
        week += timedelta(days=7)
    return [p for p in out if p["value"] is not None]


def per_session(rows: list[dict], value: Callable, **extra) -> list[dict]:
    out = []
    for s in rows:
        v = value(s)
        if v is not None:
            out.append({"id": s["id"], "date": s["start"][:10], "start": s["start"][:19], "value": v,
                        **{k: f(s) for k, f in extra.items()}})
    return out


def counted(ctx: Context) -> list[dict]:
    return [s for s in ctx.sessions if s["included"]]


def outdoors(ctx: Context) -> list[dict]:
    """Sessions whose distance was really covered."""
    return [s for s in counted(ctx) if not s["indoor"] and s["meters"]]


def comparable(ctx: Context) -> list[dict]:
    """Outdoor sessions whose speed says something: no motors, and so on."""
    return [s for s in outdoors(ctx) if (s["type"] or "") not in training.TOTALS_ONLY and s["seconds"]]


def ratio(rows: list[dict], top: str, bottom: str, scale: float = 1.0) -> float | None:
    above, below = sum(s[top] for s in rows), sum(s[bottom] for s in rows)
    return round(above / below * scale, 4) if above and below else None


# ----------------------------------------------------------------- overview

def build_distance(ctx: Context, by: str) -> dict | None:
    rows = outdoors(ctx)
    if not rows:
        return None
    if by == "session":
        return ready(per_session(rows, lambda s: s["meters"]))
    return ready(weekly(ctx, rows, lambda week: round(sum(s["meters"] for s in week), 1), lambda s: not s["indoor"] and not s["meters"]))


def build_indoor_distance(ctx: Context, by: str) -> dict | None:
    rows = [s for s in counted(ctx) if s["indoor"] and s["meters"]]
    return ready(weekly(ctx, rows, lambda week: round(sum(s["meters"] for s in week), 1),
                        lambda s: s["indoor"] and not s["meters"])) if rows else None


def build_time(ctx: Context, by: str) -> dict | None:
    return ready(weekly(ctx, counted(ctx), lambda week: round(sum(s["counted_s"] for s in week)))) if ctx.sessions else None


def build_sessions(ctx: Context, by: str) -> dict | None:
    return ready(weekly(ctx, ctx.sessions, len)) if ctx.sessions else None


def build_calories(ctx: Context, by: str) -> dict | None:
    rows = [s for s in counted(ctx) if s["calories"]]
    return ready(weekly(ctx, rows, lambda week: round(sum(s["calories"] for s in week)), lambda s: not s["calories"])) if rows else None


def build_pace(ctx: Context, by: str) -> dict | None:
    """Seconds a kilometre: all the time divided by all the distance."""
    rows = comparable(ctx)
    if not rows:
        return None
    if by == "session":
        return ready(per_session(rows, lambda s: round(s["seconds"] / s["meters"] * 1000, 1)))
    return ready(weekly(ctx, rows, lambda week: ratio(week, "seconds", "meters", 1000)))


def bike_group(s: dict) -> str:
    """Handcycles and recumbents aren't compared with other bikes."""
    kind = s["type"] or ""
    return "Handcycling" if "hand_" in kind else "Recumbent" if "recumbent" in kind else "Cycling"


def build_speed(ctx: Context, by: str) -> dict | None:
    """Metres a second."""
    rows = comparable(ctx)
    if not rows:
        return None
    if by == "session":
        return grouped(per_session(rows, lambda s: round(s["meters"] / s["seconds"], 3), group=bike_group))
    points = []
    for name in dict.fromkeys(map(bike_group, rows)):
        mine = [s for s in rows if bike_group(s) == name]
        points += [{**p, "group": name} for p in weekly(ctx, mine, lambda week: ratio(week, "meters", "seconds"))]
    return grouped(sorted(points, key=lambda p: p["date"]))


def build_climb(ctx: Context, by: str) -> dict | None:
    rows = [s for s in counted(ctx) if not s["indoor"] and s["climb"] is not None]
    return ready(weekly(ctx, rows, lambda week: round(sum(s["climb"] for s in week)),
                        lambda s: not s["indoor"] and s["climb"] is None)) if rows else None


def swim_group(s: dict) -> str:
    """Pools, open water and recordings without lengths are never compared."""
    if s["swim"]:
        return s["swim"]["pool"]["group"]
    return "open water" if s["open_water"] else "total time, with rests"


def swim_pace(s: dict) -> float | None:
    """Seconds per 100 of the pool's own unit, without rests where they're known."""
    if s["swim"]:
        return s["swim"]["pace_100"]
    return round(s["seconds"] / s["meters"] * 100, 1) if s["seconds"] and s["meters"] else None


def build_swim_distance(ctx: Context, by: str) -> dict | None:
    """Pool and open water distance together, in metres."""
    rows = [s for s in counted(ctx) if s["meters"]]
    if not rows:
        return None
    if by == "session":
        return ready(per_session(rows, lambda s: s["meters"], where=swim_group))
    return ready(weekly(ctx, rows, lambda week: round(sum(s["meters"] for s in week), 1), lambda s: not s["meters"]))


def build_swim_pace(ctx: Context, by: str) -> dict | None:
    points = per_session(counted(ctx), swim_pace, group=swim_group,
                         unit=lambda s: s["swim"]["pool"]["unit"] if s["swim"] else "m")
    return grouped(points) if points else None


def grouped(points: list[dict], **more) -> dict:
    """Points that must be shown one group at a time, the most recent first."""
    order = list(dict.fromkeys(p["group"] for p in reversed(points)))
    return ready(points, groups=order, **more)


# ------------------------------------------------------------ training load

def build_effort(ctx: Context, by: str) -> dict | None:
    rows = [s for s in counted(ctx) if s["points"] is not None]
    if not ctx.sessions:
        return None
    if not rows:
        if not (ctx.max_hr or {}).get("bpm") and any(s["hist"] or s["avg_hr"] for s in ctx.sessions):
            return not_enough("It needs your maximum heart rate. Add it in Sources, or it's worked out once two workouts"
                              " reach nearly the same peak.")
        return not_enough("None of these workouts have enough heart rate yet.", 0, 1)
    if by == "session":
        return ready(per_session(rows, lambda s: s["points"], how=lambda s: s["how"]))
    return ready(weekly(ctx, rows, lambda week: round(sum(s["points"] for s in week), 1), lambda s: s["points"] is None),
                 coverage=training.coverage(ctx.sessions))


def build_zones(ctx: Context, by: str) -> dict | None:
    """Minutes in each heart-rate zone, from samples only. Index 0 is below zone 1."""
    rows = [s for s in counted(ctx) if s["hist"]]
    floors = ctx.zones[0]
    if not rows:
        return None
    if not floors:
        return not_enough("It needs heart-rate zones from Garmin, or your maximum heart rate. You can add it in Sources.")

    def minutes(sessions):
        out = [0.0] * 6
        for s in sessions:
            for bpm, secs in s["hist"].items():
                out[training.zone_of(float(bpm), floors)] += secs / 60
        return [round(m, 1) for m in out]

    weeks = weekly(ctx, rows, minutes, lambda s: not s["hist"])
    for w in weeks:
        w["parts"], w["value"] = w["value"], round(sum(w["value"]), 1)
    return ready(weeks, floors=[round(f) for f in floors], zones_from=ctx.zones[2])


EDWARDS = ("Edwards' zones, as used in Shaw 2020", "https://www.frontiersin.org/journals/physiology/articles/10.3389/fphys.2020.00480/full")

METRICS: list[Metric] = [
    Metric("distance", "Distance", "Overview", ("running", "cycling"), "distance", "How far you went outdoors.",
           "Your watch's distance for each outdoor workout, added up. Treadmill and virtual distance is shown separately, because "
           "it's an estimate.", build_distance, ("week", "session")),
    Metric("swim_distance", "Distance", "Overview", ("swimming",), "distance_m", "How far you swam, in pools and open water.",
           "Pool distance is lengths × pool length. Yards are converted to metres so every swim can be added together.",
           build_swim_distance, ("week", "session"), limits="Watches can miscount lengths, and GPS is unreliable in open water."),
    Metric("time", "Time", "Overview", ("running", "cycling", "swimming", "other"), "duration", "How long you trained.",
           "Your watch's workout time, added up. When workouts overlap, each minute counts once, and likely mistakes are left out.",
           build_time),
    Metric("sessions", "Workouts", "Overview", ("running", "cycling", "swimming", "other"), "count", "How often you trained.",
           "The number of workouts. The same workout saved by two apps counts once.", build_sessions),
    Metric("calories", "Workout energy", "Overview", ("other",), "kcal", "The energy your devices estimate you used.",
           "Each workout's energy from your watch or app, added up.", build_calories,
           limits="Devices estimate energy in their own ways, so don't compare different devices."),
    Metric("pace", "Average pace", "Overview", ("running",), "pace", "Your average time for each kilometre or mile, outdoors.",
           "Total time ÷ total distance, not an average of paces. Obstacle and dog runs are left out.", build_pace, ("session", "week"),
           limits="Hills, heat, wind, stops and how hard you meant to run all change pace."),
    Metric("speed", "Average speed", "Overview", ("cycling",), "speed", "Your average speed outdoors.",
           "Total distance ÷ total time. E-bike, downhill, enduro and BMX rides are left out. "
           "Handcycling and recumbent rides are kept separate.", build_speed, ("session", "week"),
           limits="Hills, wind, traffic, drafting and your bike all change speed, so a faster ride doesn't have to mean better fitness."),
    Metric("swim_pace", "Pace per 100", "Overview", ("swimming",), "pace_100", "How long each 100 metres or yards took you.",
           "Swimming time ÷ distance. Pool rests are left out where your watch records them. Each pool size and open water is kept "
           "separate, because turns change your time. Swims without lengths use their total time, so rests are included.",
           build_swim_pace, ("session",), limits="Your stroke and how hard you meant to swim also change pace."),
    Metric("indoor_distance", "Indoor and virtual distance", "Overview", ("running", "cycling"), "distance",
           "Distance from treadmills, indoor bikes and virtual rides or runs.",
           "The distance recorded by your watch, machine or app, added up.", build_indoor_distance,
           limits="Machines and apps measure this differently, so it's never added to outdoor distance."),
    Metric("climb", "Climb", "Overview", ("running", "cycling"), "climb", "How much you climbed.",
           "Your watch's elevation gain, or GPS elevation if it doesn't record any, added up.", build_climb,
           limits="Devices measure climb differently, and GPS elevation can be well out on flat ground."),
    Metric("effort", "Effort", "Training load", ("running", "cycling", "swimming", "other"), "points",
           "How hard your heart worked, combining time and intensity.",
           "Minutes in each heart-rate zone (50, 60, 70, 80 and 90 % of your maximum) × the zone number. It uses heart-rate samples "
           "where they cover at least half the workout; otherwise it's estimated from the average. An easy hour scores about 60–120, "
           "and a hard one 240–300.", build_effort, ("week", "session"),
           studied="The zones come from a study of professional ballet dancers. The app uses them as a formula. That study doesn't "
                   "show how well they work for your sport.",
           limits="Heart rate misses much of what makes strength training and sprints hard. It's also less certain in water, and an hour "
                  "of each sport affects your body differently. Workouts without heart rate add nothing, which doesn't mean they were easy.",
           choices="Samples must cover at least half of a workout. Time below 50 % of your maximum scores 0.", sources=(EDWARDS,)),
    Metric("zones", "Time in heart-rate zones", "Training load", WORKOUT_SPORTS, "zones", "How long you spent at each intensity.",
           "Minutes in each zone, from heart-rate samples. It uses this sport's Garmin zones, then your general Garmin zones, then 50, 60, "
           "70, 80 and 90 % of your maximum.", build_zones,
           limits="It's only as good as your zones, which can be wrong for anyone. There's no target mix: studies disagree on what's best, "
                  "and these zones aren't the ones most studies use. Heart rate is also less certain in water.",
           sources=(("Intensity mix, 2024 review", "https://link.springer.com/content/pdf/10.1007/s40279-024-02034-z.pdf"),)),
]


def find(name: str, sport: str) -> Metric | None:
    """Two sports can share a metric's name, each with its own rules."""
    return next((m for m in METRICS if m.name == name and sport in m.sports), None)


def describe(m: Metric) -> dict:
    return {"name": m.name, "label": m.label, "section": m.section, "fmt": m.fmt, "by": list(m.by), "what": m.what,
            "how": {"method": m.how, "studied": m.studied, "limits": m.limits, "choices": m.choices,
                    "sources": [{"title": t, "url": u} for t, u in m.sources]}}


def detail(m: Metric, ctx: Context, by: str, days: int | None) -> dict | None:
    """One metric's graph. It's worked out on the whole history, then cut to the
    period, so changing the period never changes a value. None means hidden."""
    result = m.build(ctx, by)
    if result is None:
        return None
    out = {**describe(m), "sport": ctx.sport, "shown_by": by, "total": len(result["points"]), **result}
    if days and out["points"]:
        since = ctx.today - timedelta(days=days - 1)
        first = monday(since) if by == "week" else since
        out["points"] = [p for p in out["points"] if p["date"] >= first.isoformat()]
        if not out["points"] and out["state"] != "not_enough":
            out["state"] = "no_period"
    return out


def card(m: Metric, ctx: Context) -> dict | None:
    """A metric's card: its latest value and a few points for a small chart."""
    by = m.by[0]
    result = m.build(ctx, by)
    if result is None:
        return None
    points = result.pop("points")
    if result.get("groups"):
        points = [p for p in points if p["group"] == result["groups"][0]]
    out = {**describe(m), "shown_by": by, **result, "recent": points[-14:]}
    if points and by == "week":
        out["latest"] = points[-1]
        out["previous"] = points[-2] if len(points) > 1 and points[-1]["so_far"] else None
    elif points:
        out["latest"] = points[-1]
    return out


def page(ctx: Context) -> list[dict]:
    """One sport's cards, in sections. Empty sections are left out."""
    cards = [c for m in METRICS if ctx.sport in m.sports and (c := card(m, ctx))]
    return [{"section": name, "cards": rows} for name in SECTIONS if (rows := [c for c in cards if c["section"] == name])]
