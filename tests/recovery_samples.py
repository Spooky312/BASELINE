"""Synthetic Garmin replies shared by the Recovery API and browser tests."""
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import garmin_samples
from baseline.ingest import pull


def add_recovery_days(db: Path, today: date) -> None:
    now = today.isoformat()
    last_week = (today - timedelta(days=7)).isoformat()
    with closing(pull.init_db(db)) as conn, conn:
        pull.store(conn, "daily_summaries", now, {
            "calendarDate": now, "intensityMinutes": {"moderate": 30, "vigorous": 10},
            "heartRate": {"restingValue": 56}, "bodyBattery": {"latestValue": 68}, "stress": {"avgLevel": 24},
        })
        pull.store(conn, "daily_summaries", last_week, {
            "calendarDate": last_week, "intensityMinutes": {"moderate": 20, "vigorous": 5},
        })
        pull.store(conn, "hydration", f"{now}..{now}", garmin_samples.hydration(now, 0))
        pull.store(conn, "weight", f"{now}..{now}", garmin_samples.weight(now, 72))
        pull.store(conn, "sleep", now, garmin_samples.sleep(now, 0))
        for offset in range(8):
            day = (today - timedelta(days=offset)).isoformat()
            pull.store(conn, "hrv", day, {"hrvSummary": {"lastNightAvg": 52 + offset}})
