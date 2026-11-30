"""Swimming metrics. Turns change how fast a swim is, so nothing is compared
across pool lengths, or across strokes. Open water has no lengths, so it only
has the pace and distance worked out in metrics.py.

The formulas and who they were studied on are in metrics.py. Limits marked "our
choice" aren't from a study.
"""

from __future__ import annotations

from datetime import date, timedelta

RECENT_DAYS = 112                  # 16 weeks, as for running (our choice here)
CSS_DISTANCES = (200, 400, 800)    # in the pool's own units
ALL_OUT = ("race", "all_out", "test")
MIN_LENGTHS = 4                    # our choice: fewer lengths of a stroke say little about technique


def pool_name(swim: dict) -> str:
    group = swim["pool"]["group"]
    return f"{group.removeprefix('other (').removesuffix(')')} pool"


def stroke_name(stroke: str) -> str:
    return {"mixed": "Mixed strokes"}.get(stroke, stroke.replace("_", " ").capitalize())


def pool_swims(sessions: list[dict]) -> list[dict]:
    return sorted((s for s in sessions if s["included"] and s["swim"]), key=lambda s: s["start"])


def best_swims(sessions: list[dict], today: date) -> tuple[list[dict], list[dict], list[str]]:
    """(fastest ever and recently, every swim's best, group order). One group for
    each distance, stroke and pool. The pool and stroke swum last come first."""
    swims, since = pool_swims(sessions), (today - timedelta(days=RECENT_DAYS)).isoformat()
    points: dict[tuple, list[dict]] = {}
    for s in swims:
        unit, pool = s["swim"]["pool"]["unit"], pool_name(s["swim"])
        for stroke, found in s["swim"]["best"].items():
            for distance, seconds in found.items():
                points.setdefault((pool, stroke, int(distance)), []).append({
                    "id": s["id"], "date": s["start"][:10], "start": s["start"][:19], "value": seconds,
                    "group": f"{distance} {unit} · {stroke_name(stroke)} · {pool}"})
    last = {}
    for (pool, stroke, _), found in points.items():
        last[(pool, stroke)] = max(last.get((pool, stroke), ""), found[-1]["start"])
    order = sorted(points, key=lambda k: k[2])
    order.sort(key=lambda k: (last[k[:2]], k[:2]), reverse=True)        # keeps the distances in order
    rows = []
    for key in order:
        best = min(points[key], key=lambda p: p["value"])
        recent = min((p for p in points[key] if p["date"] >= since), key=lambda p: p["value"], default=None)
        rows.append({"target": best["group"], "seconds": best["value"], "date": best["date"], "id": best["id"],
                     "recent": {"seconds": recent["value"], "date": recent["date"], "id": recent["id"]} if recent else None})
    return rows, sorted((p for found in points.values() for p in found), key=lambda p: p["start"]), [r["target"] for r in rows]


# -------------------------------------------------------- critical swim speed

def slope(swims: list[dict]) -> float | None:
    """Critical speed: how much further each extra second takes you, from a
    straight line through distance against time. None if a longer swim wasn't
    at a slower pace, because then they can't both have been all-out."""
    swims = sorted(swims, key=lambda e: e["distance"])
    if any(round(b["seconds"] / b["distance"] - a["seconds"] / a["distance"], 9) <= 0 for a, b in zip(swims, swims[1:])):
        return None
    t = sum(e["seconds"] for e in swims) / len(swims)
    d = sum(e["distance"] for e in swims) / len(swims)
    return sum((e["seconds"] - t) * (e["distance"] - d) for e in swims) / sum((e["seconds"] - t) ** 2 for e in swims)


def css(swims: list[dict], stroke: str, today: date) -> dict:
    """The estimate for one pool and one stroke, from the last 16 weeks."""
    since, until = (today - timedelta(days=RECENT_DAYS)).isoformat(), today.isoformat()
    recent = [s for s in swims if since <= s["start"][:10] <= until]
    unit = swims[0]["swim"]["pool"]["unit"]
    row = {"target": f"{stroke_name(stroke)} · {pool_name(swims[0]['swim'])}", "kind": "estimate", "fmt": "pace_100", "unit": unit,
           "value": None, "used": []}

    def efforts(part, distance, marked):
        return [{"id": s["id"], "date": s["start"][:10], "start": s["start"][:19], "distance": distance, "unit": unit,
                 "seconds": s["swim"][part][stroke][str(distance)], "marked": marked} for s in recent
                if str(distance) in (s["swim"].get(part) or {}).get(stroke, {})
                and (not marked or (s["note"] or {}).get("effort") in ALL_OUT)]

    # All-out swims have to be exactly that distance. The newest of each is used.
    all_out = [max(found, key=lambda e: e["start"]) for d in CSS_DISTANCES if (found := efforts("whole", d, True))]
    chosen = all_out if len(all_out) == 3 else [e for e in all_out if e["distance"] < 800]
    if len(chosen) < 2:
        chosen = [min(found, key=lambda e: e["seconds"]) for d in CSS_DISTANCES[:2] if (found := efforts("best", d, False))]
    if len(chosen) < 2:
        return {**row, "state": "not_enough", "reason": f"It needs 200 and 400 {unit} in this pool and stroke from the last 16 weeks, "
                                                        "each without a rest. They can be from different swims."}
    speed = slope(chosen)
    if speed is None:
        return {**row, "state": "not_enough", "reason": "Your longer swim wasn't slower per 100 than your shorter one, so at least one "
                                                        "wasn't all-out. Try again with all-out swims."}
    why = []
    if not all(e["marked"] for e in chosen):
        why.append("It's from normal swims, which may not have been all-out.")
    elif len(chosen) < 3:
        why.append("It's only from 200 and 400. Using only those usually makes it too fast.")
    if unit == "yd":
        why.append("It's from a yard pool, and the studies used metres.")
    if why:
        why.append(f"For a better estimate, mark all-out 200, 400 and 800 {unit} swims." if unit == "m"
                   else "Marking all-out 200, 400 and 800 yd swims will improve it, but it stays rough.")
    return {**row, "state": "rough" if why else "reliable", "value": round(100 / speed, 1), "used": chosen,
            "expires": (date.fromisoformat(min(e["date"] for e in chosen)) + timedelta(days=RECENT_DAYS)).isoformat(),
            "reason": " ".join(why) or "It's from all-out 200, 400 and 800 m swims that you marked. It's still an estimate."}


def css_groups(sessions: list[dict]) -> dict[tuple[str, str], list[dict]]:
    """{(pool, stroke): swims}, the one swum last first. Mixed strokes aren't
    used, because they can't be compared."""
    out: dict[tuple[str, str], list[dict]] = {}
    for s in pool_swims(sessions):
        for stroke, found in s["swim"]["best"].items():
            if stroke != "mixed" and any(str(d) in found for d in CSS_DISTANCES):
                out.setdefault((pool_name(s["swim"]), stroke), []).append(s)
    return dict(sorted(out.items(), key=lambda kv: kv[1][-1]["start"], reverse=True))


def critical_speeds(sessions: list[dict], today: date) -> list[dict]:
    since = (today - timedelta(days=RECENT_DAYS)).isoformat()
    return [css(swims, stroke, today) for (_, stroke), swims in css_groups(sessions).items() if swims[-1]["start"][:10] >= since] or [
        {"target": "Critical swim speed", "kind": "estimate", "fmt": "pace_100", "value": None, "used": [], "state": "not_enough",
         "reason": "It needs 200 and 400 in the same pool and stroke from the last 16 weeks, each without a rest."}]


def critical_speed_history(sessions: list[dict], today: date) -> list[dict]:
    """How each pool and stroke's estimate changed."""
    out = []
    for (_, stroke), swims in css_groups(sessions).items():
        last = None
        for day in sorted({s["start"][:10] for s in swims if s["start"][:10] <= today.isoformat()}):
            e = css(swims, stroke, date.fromisoformat(day))
            if e["value"] and last != (e["value"], e["state"]):
                out.append({"date": day, "value": e["value"], "unit": e["unit"], "group": e["target"], "state": e["state"],
                            "id": max(e["used"], key=lambda u: u["start"])["id"], "note": "more reliable" if e["state"] == "reliable" else "rough"})
            last = (e["value"], e["state"])
    return sorted(out, key=lambda p: p["date"])


# ------------------------------------------------------------------ technique

def technique(sessions: list[dict], key: str) -> list[dict]:
    """One point for each stroke in each pool swim. Devices count strokes
    differently, so each brand is kept separate as well as each pool and stroke."""
    out = []
    for s in pool_swims(sessions):
        for stroke, found in s["swim"]["strokes"].items():
            if found["lengths"] >= MIN_LENGTHS:
                out.append({"id": s["id"], "date": s["start"][:10], "start": s["start"][:19], "value": found[key],
                            "unit": s["swim"]["pool"]["unit"], "rate": found["rate"], "per_stroke": found["per_stroke"],
                            "group": f"{stroke_name(stroke)} · {pool_name(s['swim'])} · {'Apple' if s['source'] == 'apple' else 'Garmin'}"})
    return out
