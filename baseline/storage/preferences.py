"""User-entered preferences and workout notes in the local SQLite database.

Syncs and imports leave these tables alone, and database backups include them.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from baseline.storage import has_table

USER_TABLES = """
CREATE TABLE IF NOT EXISTS user_settings (key TEXT PRIMARY KEY, value TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS user_notes (
    activity_id INTEGER PRIMARY KEY, effort TEXT, official_distance_m REAL,
    official_seconds REAL, counting TEXT, updated_at TEXT);
"""
NOTE_FIELDS = ("effort", "official_distance_m", "official_seconds", "counting")


class UserPreferences:
    """Read and write preferences through the caller's database connection."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def settings(self) -> dict:
        if not has_table(self._conn, "user_settings"):
            return {}
        return {key: json.loads(value) for key, value in self._conn.execute("SELECT key, value FROM user_settings")}

    def notes(self) -> dict[int, dict]:
        if not has_table(self._conn, "user_notes"):
            return {}
        rows = self._conn.execute(f"SELECT activity_id, {', '.join(NOTE_FIELDS)} FROM user_notes")
        return {row[0]: dict(zip(NOTE_FIELDS, row[1:])) for row in rows}

    def note(self, activity_id: int) -> dict | None:
        if not has_table(self._conn, "user_notes"):
            return None
        row = self._conn.execute(f"SELECT {', '.join(NOTE_FIELDS)} FROM user_notes WHERE activity_id = ?",
                                 (activity_id,)).fetchone()
        return dict(zip(NOTE_FIELDS, row)) if row is not None else None

    def save_settings(self, changes: dict) -> None:
        self._conn.executescript(USER_TABLES)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._conn:
            for key, value in changes.items():
                if value is None:
                    self._conn.execute("DELETE FROM user_settings WHERE key = ?", (key,))
                else:
                    self._conn.execute("INSERT INTO user_settings VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET"
                                       " value = excluded.value, updated_at = excluded.updated_at", (key, json.dumps(value), now))

    def save_note(self, activity_id: int, changes: dict) -> None:
        """Change only what was sent. Raises LookupError if there's no such workout."""
        if not self._conn.execute("SELECT 1 FROM activities WHERE activity_id = ?", (activity_id,)).fetchone():
            raise LookupError("no such workout")
        self._conn.executescript(USER_TABLES)
        with self._conn:
            # Lock before reading, so concurrent partial edits use the latest note.
            self._conn.execute("BEGIN IMMEDIATE")
            note = {**dict.fromkeys(NOTE_FIELDS), **(self.note(activity_id) or {}), **changes}
            self._conn.execute("DELETE FROM user_notes WHERE activity_id = ?", (activity_id,))
            if any(value is not None for value in note.values()):
                now = datetime.now(timezone.utc).isoformat(timespec="seconds")
                self._conn.execute(f"INSERT INTO user_notes (activity_id, {', '.join(NOTE_FIELDS)}, updated_at) VALUES (?,?,?,?,?,?)",
                                   (activity_id, *(note[field] for field in NOTE_FIELDS), now))
