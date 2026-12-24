"""When to sync Garmin by itself.

Pure decision logic plus a small JSON settings file, so the rules can be
tested on a fake clock. The server owns the thread that asks `decide()` once a
minute and starts the normal sync when it says so.

Rules:
- off, or no Garmin key → never
- something already running → wait
- started one in the last hour → wait; a failure is retried hourly, at most 3 times a day
- nothing synced for 20 h or more → catch up now (e.g. the computer was asleep at the set time)
- the set time has passed and today's run hasn't happened → run. A sync of
  yours that finished within 2 h before the set time (or any time after it)
  counts as today's run
"""
from __future__ import annotations

import json
import os
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULTS = {"auto_sync": True, "auto_sync_time": "06:30", "timezone": None}
CATCH_UP_AFTER = timedelta(hours=20)
RETRY_AFTER = timedelta(hours=1)
RECENT_ENOUGH = timedelta(hours=2)


def settings_path(db_path: Path) -> Path:
    return Path(db_path).parent / "settings.json"


def load(db_path: Path) -> dict:
    try:
        saved = json.loads(settings_path(db_path).read_text())
    except (OSError, ValueError):
        saved = {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS or k.startswith("auto_")}}


def save(db_path: Path, changes: dict) -> dict:
    current = load(db_path)
    if "auto_sync" in changes:
        current["auto_sync"] = bool(changes["auto_sync"])
    if "auto_sync_time" in changes:
        current["auto_sync_time"] = parse_hhmm(str(changes["auto_sync_time"])).strftime("%H:%M")
    if "timezone" in changes and changes["timezone"]:
        current["timezone"] = zone(str(changes["timezone"])).key
    for k in ("auto_last_attempt", "auto_last_result", "auto_last_finished", "auto_failures"):
        if k in changes:
            current[k] = changes[k]
    path = settings_path(db_path)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(current, indent=2))
    os.replace(tmp, path)
    return current


def parse_hhmm(text: str) -> time:
    h, m = text.strip().split(":")
    t = time(int(h), int(m))
    return t


def zone(name: str | None):
    if name:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"unknown time zone: {name}") from None
    return datetime.now().astimezone().tzinfo


def scheduled_today(now: datetime, settings: dict) -> datetime:
    local = now.astimezone(zone(settings.get("timezone")))
    t = parse_hhmm(settings.get("auto_sync_time") or DEFAULTS["auto_sync_time"])
    return local.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)


MAX_FAILURES_A_DAY = 3


def _done_today(at: datetime, last_sync: datetime | None) -> bool:
    """Today's run is covered by any successful sync (yours or automatic)
    that finished within 2 h before the set time, or after it."""
    return bool(last_sync and last_sync >= at - RECENT_ENOUGH)


def next_run(now: datetime, settings: dict, last_sync: datetime | None) -> datetime:
    """When the next scheduled run will happen (for display)."""
    at = scheduled_today(now, settings)
    return at + timedelta(days=1) if _done_today(at, last_sync) else max(at, now)


def decide(now: datetime, settings: dict, *, has_key: bool, running: bool, last_sync: datetime | None,
           last_attempt: datetime | None, failures_today: int = 0) -> tuple[bool, str]:
    """last_sync: the last successful Garmin sync. last_attempt: the last
    automatic start, whatever happened. failures_today: automatic runs that
    failed since local midnight."""
    if not settings.get("auto_sync"):
        return False, "off"
    if not has_key:
        return False, "no Garmin key"
    if running:
        return False, "busy"
    if last_attempt and now - last_attempt < RETRY_AFTER:
        return False, "tried recently"
    if failures_today >= MAX_FAILURES_A_DAY:
        return False, "failed 3 times today"
    if last_sync is None or now - last_sync >= CATCH_UP_AFTER:
        return True, "catch-up"
    at = scheduled_today(now, settings)
    if now < at:
        return False, "not yet"
    if _done_today(at, last_sync):
        return False, "done today"
    return True, "scheduled"
