"""Cycling metrics. All of them need a power meter: speed depends too much on
hills, wind, drafting and the bike to say how strong someone is.

Power is only compared on the same meter, and handcycles and recumbents are
never compared with other bikes. The formulas and who they were studied on are
in metrics.py. Limits marked "our choice" aren't from a study.
"""

from __future__ import annotations

from datetime import date, timedelta

from baseline.training import rules as training

BEST = ((5, "5 seconds"), (60, "1 minute"), (300, "5 minutes"), (1200, "20 minutes"), (3600, "1 hour"))
THRESHOLD_S, THRESHOLD_SHARE = 1200, 0.95
RECENT_DAYS = 112               # 16 weeks, as for running (our choice here)
COVERAGE = 0.5                  # our choice: a ride's average needs power for at least half of it
WEIGHT_DAYS = 30                # our choice
CADENCE_S = 300                 # our choice


def bike(s: dict) -> str:
    """Handcycles and recumbents aren't compared with other bikes."""
    kind = s["type"] or ""
    return "Handcycling" if "hand_" in kind else "Recumbent" if "recumbent" in kind else "Cycling"


def powered(sessions: list[dict]) -> list[dict]:
    """Rides whose power says something about the rider: no e-bikes, and so on."""
    return [s for s in sessions if s["included"] and s["power"] and (s["type"] or "") not in training.TOTALS_ONLY]


def meters(rides: list[dict]) -> dict:
    """A readable name for each bike type and power meter, numbered by first use,
    so the names don't change as new rides arrive."""
    names: dict = {}
    for s in sorted(rides, key=lambda s: s["start"]):
        key = meter_key(s)
        if key in names:
            continue
        same_bike = [k for k in names if k[0] == key[0] and k[2]]
        label = f"Power meter {len(same_bike) + 1}" if key[2] else f"Unidentified power meter ({'Apple' if key[1] == 'apple' else 'Garmin'})"
        names[key] = label if key[0] == "Cycling" else f"{key[0]} · {label}"
    return names


def meter_key(s: dict) -> tuple:
    """A meter's own id is the same whatever recorded it. Without one, at least
    keep the two brands of device apart."""
    meter = s["power"].get("meter")
    return bike(s), None if meter else s["source"], meter


def mostly_covered(s: dict) -> bool:
    return bool(s["seconds"]) and s["power"]["seconds"] >= COVERAGE * s["seconds"]


def weight_on(weights: list[tuple[str, float]], day: str) -> float | None:
    """The latest weight from the 30 days up to a ride."""
    d = date.fromisoformat(day[:10])
    near = [(w_day, kg) for w_day, kg in weights if kg and 0 <= (d - date.fromisoformat(w_day)).days <= WEIGHT_DAYS]
    return max(near)[1] if near else None


def best_power(sessions: list[dict], today: date) -> tuple[list[dict], list[dict], list[str]]:
    """(fastest ever and recently, every ride's best, group order), for each length and meter."""
    rides = powered(sessions)
    names = meters(rides)
    since = (today - timedelta(days=RECENT_DAYS)).isoformat()
    latest = list(dict.fromkeys(names[meter_key(s)] for s in sorted(rides, key=lambda s: s["start"], reverse=True)))
    rows, points, order = [], [], []
    for meter in latest:
        for seconds, label in BEST:
            plain = len(latest) == 1 and meter == "Power meter 1"        # nothing to tell apart
            group = label if plain else f"{label} · {meter}"
            mine = [{"id": s["id"], "date": s["start"][:10], "start": s["start"][:19], "value": s["power"]["best"][str(seconds)], "group": group}
                    for s in rides if names[meter_key(s)] == meter and str(seconds) in s["power"]["best"]]
            if not mine:
                continue
            best = max(mine, key=lambda p: p["value"])
            recent = max((p for p in mine if p["date"] >= since), key=lambda p: p["value"], default=None)
            rows.append({"target": group, "fmt": "watts", "value": best["value"], "date": best["date"], "id": best["id"],
                         "recent": {"value": recent["value"], "date": recent["date"], "id": recent["id"]} if recent else None})
            points += mine
            order.append(group)
    return rows, sorted(points, key=lambda p: p["start"]), order


def threshold(rides: list[dict], group: str, today: date) -> dict:
    """The 20-minute estimate for one meter: 95 % of a recent 20-minute best."""
    since, until = (today - timedelta(days=RECENT_DAYS)).isoformat(), today.isoformat()
    recent = [{"id": s["id"], "date": s["start"][:10], "start": s["start"][:19], "watts": s["power"]["best"][str(THRESHOLD_S)],
               "marked": (s["note"] or {}).get("effort") in ("test", "all_out")}
              for s in rides if since <= s["start"][:10] <= until and str(THRESHOLD_S) in s["power"]["best"]]
    row = {"target": group, "kind": "estimate", "fmt": "watts", "value": None, "source": None}
    if not recent:
        return {**row, "state": "not_enough", "reason": "It needs a ride from the last 16 weeks with 20 minutes of power, without a break."}
    marked = [e for e in recent if e["marked"]]
    source = max(marked, key=lambda e: e["start"]) if marked else max(recent, key=lambda e: e["watts"])
    row |= {"value": round(source["watts"] * THRESHOLD_SHARE), "source": {**source, "fmt": "watts", "value": source["watts"], "over": "20 minutes"},
            "expires": (date.fromisoformat(source["date"]) + timedelta(days=RECENT_DAYS)).isoformat()}
    if not marked:
        return {**row, "state": "rough", "reason": "It's from a normal ride, so it's probably too low. For a better estimate, do a "
                                                   "20-minute all-out test and mark it on its workout page."}
    if any(e["start"] > source["start"] and e["watts"] > source["watts"] for e in recent):
        row["hint"] = "You've done more power for 20 minutes since that test."
    return {**row, "state": "reliable", "reason": "It's from an effort you marked as all-out or a test. It's still an estimate."}


def thresholds(sessions: list[dict], today: date) -> list[dict]:
    """One estimate for each meter used in the last 16 weeks, the latest first."""
    rides = powered(sessions)
    names = meters(rides)
    since = (today - timedelta(days=RECENT_DAYS)).isoformat()
    used = list(dict.fromkeys(names[meter_key(s)] for s in sorted(rides, key=lambda s: s["start"], reverse=True) if s["start"][:10] >= since))
    return [threshold([s for s in rides if names[meter_key(s)] == name], name, today) for name in used] or \
        [threshold([], "20-minute threshold", today)]


def threshold_history(sessions: list[dict], today: date) -> list[dict]:
    """How each meter's estimate changed."""
    rides = powered(sessions)
    names = meters(rides)
    out, last = [], {}
    for day in sorted({s["start"][:10] for s in rides}):
        d = date.fromisoformat(day)
        if d > today:
            break
        for name in {names[meter_key(s)] for s in rides if s["start"][:10] == day}:
            e = threshold([s for s in rides if names[meter_key(s)] == name], name, d)
            if e["value"] and last.get(name) != (e["value"], e["state"]):
                out.append({"date": day, "value": e["value"], "group": name, "state": e["state"], "id": e["source"]["id"],
                            "note": "more reliable" if e["state"] == "reliable" else "rough"})
            last[name] = (e["value"], e["state"])
    return out


def cadence(grid: dict | None) -> float | None:
    """Pedal turns a minute while pedalling. Coasting (0) isn't included."""
    if not grid or "cadence" not in grid:
        return None
    rows = [(c, secs) for c, secs in zip(grid["cadence"], grid["secs"]) if c]
    total = sum(secs for _, secs in rows)
    return round(sum(c * secs for c, secs in rows) / total) if total >= CADENCE_S else None
