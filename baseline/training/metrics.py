"""Every calculated training metric: what it's called, where it's shown, what it
needs, and how it's worked out. The server and the pages both use this list, so
they can't disagree about what applies to which sport.

A metric that can't apply (no power meter, say) is hidden. One that has some
data but not enough says what's missing. Missing is never shown as 0.
There are no skill levels: what's shown depends only on what's been recorded.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import groupby

from baseline.training import cycling
from baseline.training import intensity
from baseline.training import running
from baseline.training import swimming
from baseline.training import rules as training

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
    by: tuple[str, ...] = ("week",)  # "week", "session" or "day"; the first is the default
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
    running_zone_reference: intensity.ZoneReference | None = None


# ------------------------------------------------------------------ helpers

def ready(points: list[dict], **more) -> dict:
    return {"state": "ok", "points": points, **more}


def not_enough(reason: str, have: int | None = None, need: int | None = None, **more) -> dict:
    return {"state": "not_enough", "points": [], "reason": reason,
            "progress": None if need is None else {"have": min(have or 0, need), "need": need}, **more}


def monday(day: str | date) -> date:
    d = date.fromisoformat(day[:10]) if isinstance(day, str) else day
    return d - timedelta(days=d.weekday())


def week_groups(ctx: Context, rows: list[dict]) -> Iterator[tuple[date, list[dict]]]:
    """Group rows by local week, including empty weeks since the first session."""
    if not ctx.sessions:
        return
    groups: dict[date, list[dict]] = {}
    for session in rows:
        groups.setdefault(monday(session["start"]), []).append(session)
    week, this = monday(ctx.sessions[0]["start"]), monday(ctx.today)
    while week <= this:
        yield week, groups.get(week, [])
        week += timedelta(days=7)


def weekly(ctx: Context, rows: list[dict], combine: Callable, unknown: Callable | None = None) -> list[dict]:
    """One point a week, from the first session in the sport to this week.
    `combine` turns a week's rows into a value; None means it can't be worked
    out. `unknown` says which sessions should have had a value but don't: a week
    with only those is left out, because unknown isn't 0. A week without any
    workouts is a real 0. The current week is marked, because it isn't finished."""
    unsure = {monday(s["start"]) for s in counted(ctx) if unknown and unknown(s)}
    out, this = [], monday(ctx.today)
    for week, sessions in week_groups(ctx, rows):
        if week in unsure and not sessions:
            continue
        out.append({"date": week.isoformat(), "end": (week + timedelta(days=6)).isoformat(),
                    "value": combine(sessions), "n": len(sessions), "so_far": week == this})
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

def _complete_distance(sessions: list[dict]) -> float | None:
    metres = [session["meters"] for session in sessions]
    return sum(metres) if all(d is not None and d >= 0 for d in metres) else None


def _week_structure_point(week: date, sessions: list[dict], today: date) -> dict:
    run_days = {session["start"][:10] for session in sessions}
    dates = [week + timedelta(days=i) for i in range(7)]
    days = [day.isoformat() in run_days if day <= today else None for day in dates]
    outdoor = [session for session in sessions if not session["indoor"]]
    indoor = [session for session in sessions if session["indoor"]]
    outdoor_distance = _complete_distance(outdoor)
    indoor_distance = _complete_distance(indoor)
    longest = max(outdoor, key=lambda session: session["meters"]) if outdoor and outdoor_distance is not None else None
    seconds = round(sum(session["counted_s"] for session in sessions)) if all((s["seconds"] or 0) > 0 for s in sessions) else None
    return {
        "date": week.isoformat(),
        "end": dates[-1].isoformat(),
        "so_far": today <= dates[-1],
        "value": len(run_days),
        "n": len(sessions),
        "days": days,
        "gap_days": max((sum(1 for _ in gap) for flag, gap in groupby(days) if flag is False), default=0),
        "seconds": seconds,
        "outdoor_distance_m": round(outdoor_distance, 1) if outdoor_distance is not None else None,
        "indoor_distance_m": round(indoor_distance, 1) if indoor_distance is not None else None,
        "longest_run_m": round(longest["meters"], 1) if longest else None,
        "longest_run_id": longest["id"] if longest else None,
        "longest_share_pct": round(100 * longest["meters"] / outdoor_distance, 1) if outdoor_distance else None,
    }


def build_week_structure(ctx: Context, by: str) -> dict | None:
    today = ctx.today.isoformat()
    rows = [session for session in counted(ctx) if session["start"][:10] <= today]
    points = [_week_structure_point(week, sessions, ctx.today) for week, sessions in week_groups(ctx, rows)]
    return ready(points) if points else None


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


def build_speed(ctx: Context, by: str) -> dict | None:
    """Metres a second."""
    rows = comparable(ctx)
    if not rows:
        return None
    if by == "session":
        return grouped(per_session(rows, lambda s: round(s["meters"] / s["seconds"], 3), group=cycling.bike))
    points = []
    for name in dict.fromkeys(map(cycling.bike, rows)):
        mine = [s for s in rows if cycling.bike(s) == name]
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


def build_intensity_mix(ctx: Context, by: str) -> dict | None:
    """Weekly running time and distance compared against the same reference."""
    if not ctx.sessions:
        return None
    through = ctx.today.isoformat()
    runs = [s for s in counted(ctx) if s["start"][:10] <= through]
    current = intensity.valid_floors(ctx.zones[0])
    reference = ctx.running_zone_reference
    floors = reference.floors if reference else current
    zones = {"floors": list(floors) if floors else None, "zones_from": reference.source if reference else ctx.zones[2],
             "reference": reference.as_dict() if reference else None, "current_floors": list(current) if current else None}
    if not floors:
        if not any(s["hist"] for s in runs):
            return None
        return not_enough("It needs heart-rate zones from Garmin, or your maximum heart rate. You can add it in Sources.", **zones)
    weeks = weekly(ctx, runs, lambda sessions: intensity.summarise_week(sessions, floors, ctx.grid))
    return ready([{**week, **week["value"]} for week in weeks], **zones)


# ------------------------------------------------------------------ running

def build_race_times(ctx: Context, by: str) -> dict | None:
    """Always shown to runners, because everyone can work towards them."""
    return ready(running.race_time_history(ctx.sessions, ctx.today), groups=[name for name, _ in running.TARGETS],
                 rows=running.race_times(ctx.sessions, ctx.today)) if ctx.sessions else None


def build_best_efforts(ctx: Context, by: str) -> dict | None:
    rows, points = running.best_efforts(ctx.sessions, ctx.today)
    return ready(points, groups=[r["target"] for r in rows], rows=rows) if rows else None


def build_long_run(ctx: Context, by: str) -> dict | None:
    if not any(s["meters"] for s in ctx.sessions):
        return None
    points = running.long_runs(ctx.sessions)
    if not points:
        history = (ctx.today - date.fromisoformat(ctx.sessions[0]["start"][:10])).days
        if history < running.LONG_RUN_DAYS:
            return not_enough("It needs 30 days of running history.", history, running.LONG_RUN_DAYS)
        return not_enough("It needs a run with a distance, and at least one other run in the 30 days before it. Every run in those "
                          "30 days needs a distance.")
    return ready(points, refs=[{"value": 10, "label": "10 %: the cut-off in the study"}])


def build_critical_speed(ctx: Context, by: str) -> dict | None:
    if not any(running.good_track(s) for s in counted(ctx)):
        return None
    return ready(running.critical_speed_history(ctx.sessions, ctx.today), rows=[running.critical_speed(ctx.sessions, ctx.today)])


def from_timelines(ctx: Context, value: Callable, what: str, **extra) -> dict | None:
    """One point for each outdoor run with good GPS, worked out from its timeline."""
    runs = [s for s in counted(ctx) if running.good_track(s)]
    if not runs:
        return None
    points = per_session(runs, lambda s: value(ctx.grid(s["id"])) if s["analysed"] else None, **extra)
    if points:
        return ready(points)
    old = sum(not s["analysed"] for s in runs)
    return not_enough(what + (f" {old} of your runs need updating first. You can do that in Sources, under Older workouts." if old else ""))


def build_gap(ctx: Context, by: str) -> dict | None:
    return from_timelines(ctx, running.adjusted_pace, "It needs an outdoor run with GPS and altitude.")


def build_efficiency(ctx: Context, by: str) -> dict | None:
    return from_timelines(ctx, running.efficiency, "It needs an outdoor run with GPS, altitude and heart rate, lasting at least 30 minutes.")


def build_decoupling(ctx: Context, by: str) -> dict | None:
    return from_timelines(ctx, running.decoupling, "It needs a steady outdoor run with GPS, altitude and heart rate throughout, "
                                                   "lasting at least 40 minutes.")


def build_steady_pace(ctx: Context, by: str) -> dict | None:
    runs = [s for s in counted(ctx) if running.good_track(s)]
    if not runs or not any(s["hist"] or s["avg_hr"] for s in runs):
        return None
    limit = (ctx.max_hr or {}).get("bpm")
    if not limit:
        return not_enough("It needs your maximum heart rate. You can add it in Sources.")
    points = []
    grids = {s["id"]: ctx.grid(s["id"]) for s in runs if s["analysed"]}
    for band in running.BANDS:
        points += [{**p, "group": band} for p in per_session(runs, lambda s, b=band: running.pace_in_band(grids.get(s["id"]), limit, b))]
    if not points:
        return from_timelines(ctx, lambda _grid: None, "It needs at least 5 minutes in one heart-rate range, after the first 10 minutes of a run.")
    return ready(sorted(points, key=lambda p: p["start"]), groups=list(running.BANDS))


def build_cadence(ctx: Context, by: str) -> dict | None:
    """Doesn't need GPS, so treadmill runs count too."""
    found = {s["id"]: running.cadence(ctx.grid(s["id"])) for s in counted(ctx) if s["analysed"]}
    points = per_session(counted(ctx), lambda s: (found.get(s["id"]) or (None,))[0], pace=lambda s: found[s["id"]][1], group=device)
    return grouped(points) if points else None


def device(s: dict) -> str:
    return "Apple" if s["source"] == "apple" else "Garmin"


FORM_RUNS = 5                          # our choice


def build_form(read: Callable) -> Callable:
    """Running form and power: each device on its own, after FORM_RUNS runs."""
    def build(ctx: Context, by: str) -> dict | None:
        points = per_session(counted(ctx), read, group=device)
        if not points:
            return None
        enough = {g for g in {p["group"] for p in points} if sum(p["group"] == g for p in points) >= FORM_RUNS}
        if not enough:
            most = max(sum(p["group"] == g for p in points) for g in {p["group"] for p in points})
            return not_enough("It needs a few more runs recorded by the same device.", most, FORM_RUNS)
        return grouped([p for p in points if p["group"] in enough])
    return build


def sensor(key: str) -> Callable:
    return lambda s: (s["sensors"].get(key) or {}).get("avg")


# ------------------------------------------------------------------ cycling

def build_power(read: Callable, whole_ride: bool = True) -> Callable:
    """A power value for each ride, one meter at a time. Hidden without a power meter."""
    def build(ctx: Context, by: str) -> dict | None:
        rides = cycling.powered(ctx.sessions)
        if not rides:
            return None
        names = cycling.meters(rides)
        usable = [s for s in rides if not whole_ride or cycling.mostly_covered(s)]
        points = per_session(usable, lambda s: read(s, ctx), group=lambda s: names[cycling.meter_key(s)])
        return grouped(points) if points else None
    return build


def weight_adjusted(s: dict, ctx: Context) -> float | None:
    watts, kg = s["power"]["best"].get(str(cycling.THRESHOLD_S)), cycling.weight_on(ctx.weights, s["start"])
    return round(watts / kg, 2) if watts and kg else None


def build_best_power(ctx: Context, by: str) -> dict | None:
    rows, points, order = cycling.best_power(ctx.sessions, ctx.today)
    return ready(points, groups=order, rows=rows) if rows else None


def build_threshold(ctx: Context, by: str) -> dict | None:
    if not cycling.powered(ctx.sessions):
        return None
    rows, points = cycling.thresholds(ctx.sessions, ctx.today), cycling.threshold_history(ctx.sessions, ctx.today)
    order = list(dict.fromkeys([r["target"] for r in rows if r["value"]] + [p["group"] for p in reversed(points)]))
    return ready(points, groups=order, rows=rows)


def build_pedalling(ctx: Context, by: str) -> dict | None:
    """E-bikes count: how fast someone pedals doesn't depend on the motor's power."""
    rides = [s for s in counted(ctx) if s["analysed"]]
    found = {s["id"]: cycling.cadence(ctx.grid(s["id"])) for s in rides}
    points = per_session(rides, lambda s: found[s["id"]],
                         group=lambda s: device(s) if cycling.bike(s) == "Cycling" else f"{cycling.bike(s)} · {device(s)}")
    return grouped(points) if points else None


# ----------------------------------------------------------------- swimming

def build_best_swims(ctx: Context, by: str) -> dict | None:
    rows, points, order = swimming.best_swims(ctx.sessions, ctx.today)
    return ready(points, groups=order, rows=rows) if rows else None


def build_critical_swim_speed(ctx: Context, by: str) -> dict | None:
    """Shown once there's a pool swim with lengths. Open water doesn't have any."""
    if not swimming.pool_swims(ctx.sessions):
        return None
    rows, points = swimming.critical_speeds(ctx.sessions, ctx.today), swimming.critical_speed_history(ctx.sessions, ctx.today)
    order = list(dict.fromkeys([r["target"] for r in rows if r["value"]] + [p["group"] for p in reversed(points)]))
    return ready(points, groups=order, rows=rows)


def build_technique(key: str) -> Callable:
    def build(ctx: Context, by: str) -> dict | None:
        points = swimming.technique(ctx.sessions, key)
        return grouped(points) if points else None
    return build


# --------------------------------------------------------------------- ACWR

ACWR_WARNING = ("Not an injury predictor. This only compares how much you did in the last 7 days with your weekly average over the 21 days "
                "before. Research hasn't shown that changing this number prevents injuries, and in one study of 5,205 runners, higher "
                "ratios went with fewer injuries. Don't use it to decide whether it's safe to train. If something hurts, talk to a "
                "health professional.")
NOT_RUNNING = " That study was of runners, not this sport."


def build_acwr(amount: Callable, counts: Callable, amount_fmt: str) -> Callable:
    """Up to yesterday, because today isn't over. The warning is always part of
    the result, so it can't be shown without it."""
    def build(ctx: Context, by: str) -> dict | None:
        rows = [s for s in counted(ctx) if counts(s)]
        if not any(amount(s) for s in rows):
            return None
        warning = ACWR_WARNING + ("" if ctx.sport == "running" else NOT_RUNNING)
        days: dict[str, float] = {}
        for s in rows:
            days[s["start"][:10]] = days.get(s["start"][:10], 0.0) + (amount(s) or 0)
        yesterday, first = ctx.today - timedelta(days=1), rows[0]["start"][:10]
        points = training.acwr(days, {s["start"][:10] for s in rows if not amount(s)}, first, yesterday)
        if points and points[-1]["date"] == yesterday.isoformat():
            return ready(points, warning=warning, amount_fmt=amount_fmt)
        need = training.ACUTE_DAYS + training.EARLIER_DAYS
        history = (yesterday - date.fromisoformat(first)).days + 1
        if history < need:
            return not_enough("It needs 28 full days of history.", history, need, warning=warning)
        return not_enough("It needs some training in the 21 days before the last 7, and every workout in all 28 days needs a value.",
                          warning=warning)
    return build


EDWARDS = ("Edwards' zones, as used in Shaw 2020", "https://www.frontiersin.org/journals/physiology/articles/10.3389/fphys.2020.00480/full")

RIEGEL = ("Vickers & Vertosick 2016", "https://pmc.ncbi.nlm.nih.gov/articles/PMC5000509")
MINETTI = ("Minetti 2002", "https://pubmed.ncbi.nlm.nih.gov/12183501/")
HILLS = ("Hills are adjusted with a curve from 10 runners on a treadmill, which is least reliable on downhills. It may suit newer "
         "runners less well.")

ACWR_STUDIED = ("In 5,205 runners, higher ratios went with fewer injuries. That doesn't prove they protect you. A 2020 review found no "
                "evidence for using this ratio to plan training to reduce injuries.")
ACWR_LIMITS = ("It can't tell you whether training is safe. There's no “safe” range, because the research doesn't support one. Dividing "
               "two numbers also adds noise, especially after easy weeks.")
ACWR_SOURCES = (("Schuster Brandt Frandsen 2025", "https://pure.au.dk/portal/en/publications/how-much-running-is-too-much-identifying-high-risk-running-sessio/"),
                ("Impellizzeri 2020", "https://pubmed.ncbi.nlm.nih.gov/32502973/"))
ACWR_HOW = ("The last 7 full days ÷ the weekly average of the 21 days before them. The two periods don't overlap, and today isn't included. "
            "It's left out if any workout in those 28 days has no value.")

SAME_METER = "Power meters don't all read the same, so each one is kept separate. Handcycles and recumbents are also kept separate."
NO_EBIKES = "E-bike, downhill, enduro and BMX rides are left out."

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
    Metric("week_structure", "Week structure", "Overview", ("running",), "count", "How your running is spread across the week.",
           "Count distinct run days and workouts in each Monday–Sunday week. Add the counted time, keeping indoor and outdoor "
           "distances separate. Divide the longest outdoor run by the week's outdoor distance for its share.", build_week_structure,
           limits="Gaps are days without a logged run in the selected week. The current week counts through today. Totals are blank "
                  "when any included run in the group has an unreported measurement."),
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
    Metric("race_times", "Race times", "Performance", ("running",), "race_time",
           "What you might run for 5K, 10K, a half marathon and a marathon today.",
           "Riegel's formula: your time × (new distance ÷ your distance) ^ 1.07. The range uses 1.05 to 1.08. It shows how much the "
           "formula varies, and isn't the chance of a result. It uses your closest race, all-out effort or test from the last 16 "
           "weeks. If you haven't marked one, it uses your best training effort. Mark one on its workout page, and add the official "
           "distance and time if you have them.", build_race_times, ("session",),
           studied="2,303 recreational runners in an online survey. It was well calibrated on average for 10K and the half marathon, "
                   "but too fast for the marathon. The 1.05–1.08 range comes from elite runners and recreational men aged "
                   "40–70. The parts we read give no separate figure for women, new runners or other groups.",
           limits="These are estimates, not promises. Heat, hills, pacing and how you feel on the day aren't included. A training run "
                  "may not have been all-out, which makes the estimate too slow.",
           choices="Efforts must be at least 1.6 km, with GPS within 2 % of your watch, or have an official result. Nothing is "
                   "estimated past 4.5 times an effort's distance, or under 1/4.5 of it. “More reliable” needs a marked effort between "
                   "0.45 and 2.2 times as far as the race. Using 16 weeks is also our choice; it's from a study of a different measure.",
           sources=(RIEGEL,)),
    Metric("best_efforts", "Best efforts", "Performance", ("running",), "race_time", "Your fastest times, found inside your outdoor runs.",
           "The fastest continuous stretch at each distance, by the clock, so stops count. “Recent” means the last 16 weeks.",
           build_best_efforts, ("session",),
           limits="GPS isn't exact. Treadmill runs are left out, and so are runs where GPS is more than 2 % off your watch.",
           choices="The 2 % limit and 16 weeks are our choice."),
    Metric("gap", "Grade-adjusted pace", "Performance", ("running",), "pace", "What your pace would have been on flat ground.",
           "Each part of a run is adjusted for how steep it was, while you were moving. Paused time is left out.", build_gap, ("session",),
           studied="10 runners on a treadmill, on slopes from −45 % to +45 %.",
           limits="It's least reliable on downhills, where the study predicted faster speeds than people reach in races. Its runners used "
                  "about 40 % less energy downhill than published figures for sedentary people, so it may suit newer runners less "
                  "well. Your watch may use a different method.", sources=(MINETTI,)),
    Metric("steady_pace", "Pace at a steady heart rate", "Performance", ("running",), "pace",
           "How fast you run when your heart is working equally hard.",
           "Your average grade-adjusted pace while your heart rate is in one range, after the first 10 minutes. Getting faster in the same "
           "range often means you're getting fitter. Choose a range you often run in.", build_steady_pace, ("session",),
           studied="This is this app's own measure. It's based on a field test that found speed at 90 % of maximum heart rate was the most "
                   "sensitive sign of endurance gains. These are everyday runs at lower heart rates, so it isn't that test.",
           limits="Heat, tiredness, caffeine and heart-rate sensor errors also change it. " + HILLS,
           choices="The ranges, the 10-minute warm-up, and at least 5 minutes in the range.",
           sources=(("Vesterinen, field running test", "https://jyx.jyu.fi/jyx/Record/jyx_123456789_49827"), MINETTI)),
    Metric("efficiency", "Running efficiency", "Performance", ("running",), "ratio", "How far you go for each heartbeat.",
           "Grade-adjusted metres a minute ÷ average heart rate, after the first 10 minutes, while you're moving.", build_efficiency, ("session",),
           studied="This is a common coaching measure. It isn't from one study, so compare it only with your own similar runs.",
           limits="How hard you run changes it, so compare runs with a similar effort. Heat and sensor errors change it too. " + HILLS,
           choices="The 10-minute warm-up, and at least 20 minutes after it.", sources=(MINETTI,)),
    Metric("avg_power", "Average power", "Performance", ("cycling",), "watts", "How much power you put out, including coasting.",
           "The average of every second of power, counting time at 0 W. Paused time and missing readings aren't counted. " + NO_EBIKES,
           build_power(lambda s, _ctx: s["power"]["avg"]), ("session",), limits=SAME_METER,
           choices="Power must be recorded for at least half of the ride. A reading stands for up to 10 seconds."),
    Metric("weighted_power", "Weighted power", "Performance", ("cycling",), "watts",
           "An average that gives hard efforts more weight, because they're more tiring.",
           "A 30-second rolling average, to the 4th power, averaged, then the 4th root. Rides need at least 10 minutes of power. " + NO_EBIKES,
           build_power(lambda s, _ctx: s["power"]["weighted"]), ("session",),
           studied="This is a widely used training method rather than the result of one study. Some of its values are a judgement call.",
           limits="It's less useful for short rides. " + SAME_METER, choices="Power must be recorded for at least half of the ride.",
           sources=(("How it's calculated", "https://www.trainingpeaks.com/coach-blog/normalized-power-how-coaches-use/"),)),
    Metric("best_power", "Best power", "Performance", ("cycling",), "watts", "The most power you've held for different lengths of time.",
           "Your highest average over 5 seconds, 1, 5 and 20 minutes and 1 hour, without a pause or gap. “Recent” means the last 16 "
           "weeks. " + NO_EBIKES, build_best_power, ("session",),
           studied="A study of 3,336 ride files found that bests of 5 minutes or longer, from training and races together, reflect what a "
                   "cyclist can do. Shorter efforts, or training rides alone, may need proper tests.",
           limits="If you haven't gone all-out, your real best is higher. " + SAME_METER,
           choices="The 5-second best needs a power reading at least every 2 seconds. The other bests need one at least every 10.",
           sources=(("Best power from 3,336 rides", "https://pubmed.ncbi.nlm.nih.gov/35894875/"),)),
    Metric("threshold", "20-minute threshold estimate", "Performance", ("cycling",), "watts",
           "An estimate of your threshold power, often called FTP.",
           "95 % of your best 20-minute power from the last 16 weeks, for each power meter. A ride you mark as all-out or a test is "
           "used first. " + NO_EBIKES, build_threshold, ("session",),
           studied="Small studies of 11 to 20 cyclists, mostly trained. At least three were men only, and none tested complete beginners. "
                   "The results are mixed. One found 95 % was 1.4 % off a lab measure on average, but the gap for each rider varied widely. "
                   "Another found it differed by 12 watts. Another found differences from −45 to +51 watts.",
           limits="This isn't power you can necessarily hold for an hour: in one study, riders lasted about 34 minutes. It may be too "
                  "low for recreational riders. It isn't the same as a lab test. " + SAME_METER,
           choices="Using 16 weeks, and only treating a marked all-out effort or test as more reliable.",
           sources=(("How long FTP lasted, 2022", "https://pubmed.ncbi.nlm.nih.gov/36803419/"),
                    ("Trained cyclists, 2019", "https://pubmed.ncbi.nlm.nih.gov/30676826/"), ("Lillo-Beviá 2022", "https://pubmed.ncbi.nlm.nih.gov/31714462/"),
                    ("Jeffries 2021", "https://pubmed.ncbi.nlm.nih.gov/31269000/"),
                    ("Recreational and trained cyclists, 2018", "https://pubmed.ncbi.nlm.nih.gov/29745765/"))),
    Metric("weight_power", "20-minute power for your weight", "Performance", ("cycling",), "wkg",
           "Your best 20-minute power on each ride, divided by your body weight.",
           "Best 20-minute power ÷ your latest weight from the 30 days up to that ride. Without one, the ride is left out. "
           + NO_EBIKES, build_power(weight_adjusted, whole_ride=False), ("session",),
           limits="It mostly matters on climbs, and a higher number isn't a reason to lose weight. If you're worried about your weight or "
                  "eating, talk to a health professional. " + SAME_METER, choices="Using a weight from the last 30 days."),
    Metric("best_swims", "Best swims", "Performance", ("swimming",), "race_time",
           "Your fastest swims in a pool, without stopping to rest.",
           "Your fastest continuous 50, 100, 200, 400, 800 and 1500 in the pool's own units, if the pool can measure them. They can be "
           "part of a longer swim. Drills aren't included. “Recent” means the last 16 weeks.", build_best_swims, ("session",),
           limits="Watches can miscount lengths or mix up strokes, so check anything that looks too fast. Each pool length and stroke is "
                  "kept separate. A swim that changes stroke counts as mixed strokes.",
           choices="More than 3 seconds between two lengths counts as a rest."),
    Metric("critical_swim_speed", "Critical swim speed", "Performance", ("swimming",), "pace_100",
           "An estimate of the fastest pace you could hold for a longer swim.",
           "The slope of a straight line through the distance and time of your 200, 400 and 800 swims. With only 200 and 400, it's the "
           "extra distance ÷ the extra time. It uses one pool and one stroke, from the last 16 weeks. Swims marked as all-out must be "
           "exactly those distances.", build_critical_swim_speed, ("session",),
           studied="32 national-level swimmers, using 200 and 400 m. Their results were repeatable, but that doesn't mean they were "
                   "accurate. In a study of 10 boys aged about 11 and 10 adolescents aged about 16, it was close to their lab measure on average, but "
                   "not everyone could hold it for 30 minutes. We found no study of new adult swimmers.",
           limits="It isn't a lactate threshold. Using only 200 and 400 usually makes it too fast, and adding an 800 should make it more "
                  "accurate. The studies used metres, so yard pools always stay rough. Watches can also miscount lengths.",
           choices="Using 16 weeks, and only “more reliable” with marked, all-out 200, 400 and 800 m swims.",
           sources=(("Critical speed in 32 national-level swimmers", "https://pmc.ncbi.nlm.nih.gov/articles/PMC10875687"),
                    ("Critical speed in young swimmers, 2019", "https://pmc.ncbi.nlm.nih.gov/articles/PMC6359490"))),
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
    Metric("long_run", "Long run vs the last 30 days", "Training load", ("running",), "change",
           "How each run compares with your longest run in the 30 days before it.",
           "This run's distance ÷ the longest earlier run in the previous 30 days, as a % change. Treadmill runs count.",
           build_long_run, ("session",),
           studied="5,205 adult runners (average age 45.8, 22 % women) over 18 months. Overuse injuries were more common after runs more "
                   "than 10 % longer. Compared with smaller changes, the rate was 1.64 times as high for 10–30 % longer, 1.52 times for "
                   "30–100 %, and 2.28 times for more than 100 %.",
           limits="This isn't an injury prediction, and the study can't prove that longer runs cause injuries. The injuries were "
                  "self-reported, and the authors want other studies to confirm the result. Most runs over 10 % don't end in an injury, "
                  "and shorter ones aren't always safe. If something hurts, talk to a health professional.",
           sources=(("Schuster Brandt Frandsen 2025", "https://pure.au.dk/portal/en/publications/how-much-running-is-too-much-identifying-high-risk-running-sessio/"),)),
    Metric("zones", "Intensity mix", "Training load", ("running",), "zones",
           "Sampled time and estimated distance in each running heart-rate zone.",
           "Heart-rate samples give time in each zone. Distance adds up speed × recorded seconds in 15-second windows "
           "with both readings. Each share uses the total for its own samples. A saved BPM reference applies to every week. "
           "The preview uses your current running zones, general Garmin zones or maximum heart rate.",
           build_intensity_mix,
           limits="The distance covers qualifying windows and may differ from workout distance. Window averages can smooth short "
                  "efforts and zone crossings.",
           choices="A run contributes distance when windows with both readings cover at least half its recorded duration."),
    Metric("zones", "Time in heart-rate zones", "Training load", ("cycling", "swimming"), "zones", "How long you spent at each intensity.",
           "Minutes in each zone, from heart-rate samples. It uses this sport's Garmin zones, then your general Garmin zones, then 50, 60, "
           "70, 80 and 90 % of your maximum.", build_zones,
           limits="It's only as good as your zones, which can be wrong for anyone. There's no target mix: studies disagree on what's best, "
                  "and these zones aren't the ones most studies use. Heart rate is also less certain in water.",
           sources=(("Intensity mix, 2024 review", "https://link.springer.com/content/pdf/10.1007/s40279-024-02034-z.pdf"),)),
    Metric("cadence", "Cadence", "Technique", ("running",), "spm", "How many steps you take each minute while running.",
           "Your average steps a minute, counting only the parts where you were running. Each point also shows your pace, because faster "
           "running usually means more steps.", build_cadence, ("session",),
           studied="45 healthy recreational runners on a treadmill. Running 5–10 % above each person's own usual cadence reduced the "
                   "energy absorbed at the knee.",
           limits="There's no target, because no one number suits everyone. That study doesn't show that changing cadence prevents injuries.",
           choices="At least 130 steps a minute counts as running, for at least 5 minutes in all.",
           sources=(("Heiderscheit 2011", "https://pubmed.ncbi.nlm.nih.gov/20581720/"),)),
    Metric("stroke_rate", "Stroke rate", "Technique", ("swimming",), "strokes_min", "How many strokes you take each minute.",
           "Strokes ÷ swimming time, without rests or drills. Each point also shows your distance per stroke, because they work together.",
           build_technique("rate"), ("session",),
           studied="In 38 young sprint swimmers, the link between stroke rate, stroke length and speed was different for girls and boys.",
           limits="There's no single best rate. Brands may count strokes differently, such as both arms or only one, so each brand, "
                  "stroke and pool length is kept separate.",
           choices="At least 4 lengths of a stroke in one swim.",
           sources=(("Stroke rate and length in young swimmers", "https://pmc.ncbi.nlm.nih.gov/articles/PMC9094697"),)),
    Metric("stroke_distance", "Distance per stroke", "Technique", ("swimming",), "per_stroke", "How far each stroke takes you.",
           "Pool distance ÷ strokes, without drills. Each point also shows your stroke rate. It includes pushing off the wall, so it's "
           "higher in shorter pools.", build_technique("per_stroke"), ("session",),
           studied="In 38 young sprint swimmers, the link between stroke rate, stroke length and speed was different for girls and boys.",
           limits="Longer strokes aren't always better: you can glide further and swim slower. Height matters too. Each brand, stroke and "
                  "pool length is kept separate.", choices="At least 4 lengths of a stroke in one swim.",
           sources=(("Stroke rate and length in young swimmers", "https://pmc.ncbi.nlm.nih.gov/articles/PMC9094697"),)),
    Metric("cadence", "Pedal cadence", "Technique", ("cycling",), "rpm", "How fast you turn the pedals.",
           "Your average pedal turns a minute while pedalling. Coasting isn't counted. E-bike rides are included.", build_pedalling,
           ("session",), limits="There's no target, because what works best depends on you, your effort, your bike and the road. Each brand "
                                "of device is kept separate, and so are handcycles and recumbents.", choices="At least 5 minutes of pedalling."),
    *(Metric(name, label, "Technique", ("running",), fmt, what, how, build_form(read), ("session",),
             limits="Devices measure this differently, so each brand is kept separate. There's no target: pace, height and shoes all "
                    "change it, and higher or lower isn't simply better.",
             choices="At least 5 runs recorded by the same brand of device.")
      for name, label, fmt, what, how, read in (
          ("run_power", "Running power", "watts", "Your watch's estimate of how hard you're pushing.",
           "Average power, including time at 0 W.", lambda s: (s["power"] or {}).get("avg")),
          ("ground_contact", "Ground contact time", "ms", "How long each foot stays on the ground.",
           "The average of your device's readings during the run.", sensor("gct")),
          ("vertical_oscillation", "Vertical oscillation", "cm", "How much you move up and down with each step.",
           "The average of your device's readings during the run.", sensor("vosc")),
          ("stride", "Stride length", "metres", "How far you travel with each step.",
           "The average of your device's readings during the run.", sensor("stride")))),
    Metric("critical_speed", "Critical speed (experimental)", "Advanced", ("running",), "pace",
           "An experimental estimate of the pace where running starts to become hard to sustain.",
           "The slope of a straight line through the distance and time of your fastest hill-adjusted 400, 800 and 5,000 m efforts from "
           "the last 16 weeks.", build_critical_speed, ("session",),
           studied="More than 25,000 recreational runners training for a marathon. Of the distances tested, these three predicted "
                   "marathon times best, with an average error of 7.67 %. The study found differences by sex, age and speed. It didn't "
                   "include runners who weren't training for a marathon.",
           limits="It's always rough. The study's authors say ordinary training data can't show whether an effort was all-out. If yours "
                  "weren't, this is probably wrong. A straight line can look like a good fit either way. It isn't used to predict your race "
                  "times, and the short-effort reserve (D′) isn't shown because it's much less certain. We couldn't check that study's "
                  "exact hill adjustment, so ours may be different. " + HILLS,
           choices="GPS must be within 2 % of your watch.",
           sources=(("Smyth & Muniz-Pumares 2020", "https://uhra.herts.ac.uk/id/eprint/8225/1/Calculation_of_Critical_Speed_from_Raw_Training.96275.pdf"),
                    MINETTI)),
    *(Metric("acwr", "Acute:chronic workload ratio (ACWR)", "Advanced", (sport,), "times",
             f"How your last 7 days of {what} compare with the 3 weeks before. It doesn't predict injuries.",
             f"{ACWR_HOW} It uses {which}.", build_acwr(amount, counts, amount_fmt), ("day",),
             studied=ACWR_STUDIED + ("" if sport == "running" else " We didn't look for injury research in this sport."),
             limits=ACWR_LIMITS + more, sources=ACWR_SOURCES)
      for sport, what, which, amount, counts, amount_fmt, more in (
          ("running", "running distance", "outdoor distance", lambda s: s["meters"], lambda s: not s["indoor"], "distance",
           " Treadmill runs aren't included, so switching between the treadmill and outdoors changes it."),
          ("cycling", "cycling time", "time, so indoor rides count too", lambda s: s["counted_s"], lambda s: True, "duration", ""),
          ("swimming", "swimming distance", "pool and open water distance", lambda s: s["meters"], lambda s: True, "distance_m", ""))),
    Metric("swolf", "SWOLF", "Advanced", ("swimming",), "swolf", "The time and strokes for one length, added together.",
           "Average seconds + average strokes for each length, without rests or drills.", build_technique("swolf"), ("session",),
           studied="This is a coaching measure. We found no study showing that it measures how efficiently you swim.",
           limits="A lower score isn't always better. It depends on your height, stroke, pool length and how your device counts strokes. "
                  "Don't compare it with anyone else's. Each brand, stroke and pool length is kept separate.",
           choices="At least 4 lengths of a stroke in one swim.",
           sources=(("SWOLF's limits (a coaching site)", "https://www.swimsmooth.com/free-resources/2017/09/is-swolf-or-swim-golf-really-true.html"),)),
    Metric("decoupling", "Aerobic decoupling", "Advanced", ("running",), "percent",
           "How much harder your heart worked in the second half of a steady run.",
           "How much your efficiency fell from the first half to the second, after the first 10 minutes. It only uses steady runs.",
           build_decoupling, ("session",),
           studied="In 82,303 recreational marathon runners, a similar measure was compared with each runner's own 5–10 km. Less change "
                   "went with better results. This is a different measure, on shorter runs.",
           limits="Coaches often use 5 % as a rough guide, but that isn't a proven cut-off. Heat and dehydration raise it. " + HILLS,
           choices="The 10-minute warm-up, at least 30 minutes after it, and a speed that varies by 10 % or less from minute to minute.",
           sources=(("Smyth 2022", "https://uhra.herts.ac.uk/handle/2299/26897"), MINETTI)),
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
