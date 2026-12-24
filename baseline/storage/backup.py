"""Automatic, rotating copies of the database.

A copy is taken just before anything that writes a lot (an Apple Health
import, a Garmin sync), using SQLite's online backup so the copy is
consistent even while the app is reading. Only files this module made
(``auto-*.db``) are ever rotated away; copies you made by hand are left alone.

    python backup.py                 make a copy now
    python backup.py --list          show the copies
    python backup.py --restore NAME  put a copy back (the current file is kept
                                     as a copy first, so this is undoable)
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from baseline import PROJECT_DIR

PREFIX = "auto-"
KEEP = int(os.environ.get("BASELINE_BACKUPS_KEEP", "10"))


# ---- off-machine copies ------------------------------------------------------
# BACKUP_MIRROR names a folder somewhere else — iCloud Drive, an external
# disk, a NAS. Each new backup is also copied there. In Docker the folder is
# mounted at BACKUP_MIRROR_MOUNT (/mirror); run locally, the path is used as is.

def mirror_dir() -> Path | None:
    host = (os.environ.get("BACKUP_MIRROR") or "").strip()
    if not host:
        return None
    inside = (os.environ.get("BACKUP_MIRROR_MOUNT") or "").strip()
    return Path(inside) if inside else Path(host).expanduser()


def _status_file(db_path: Path) -> Path:
    return backup_dir(db_path) / "mirror-status.json"


def mirror_status(db_path: Path) -> dict:
    target = mirror_dir()
    try:
        saved = json.loads(_status_file(db_path).read_text())
    except (OSError, ValueError):
        saved = {}
    copies = sorted(target.glob(f"{PREFIX}*.db"), reverse=True) if target and target.is_dir() else []
    return {"configured": target is not None, "where": os.environ.get("BACKUP_MIRROR") or None,
            "reachable": bool(target and target.is_dir()), "copies": len(copies),
            "latest": copies[0].name if copies else None, **saved}


def _record(db_path: Path, **fields) -> None:
    path = _status_file(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        old = json.loads(path.read_text())
    except (OSError, ValueError):
        old = {}
    path.write_text(json.dumps({**old, **fields}, indent=2))


def mirror_copy(db_path: Path, backup: Path, keep: int = KEEP, now: datetime | None = None) -> Path | None:
    """Copy one backup to the mirror and check it. Never raises: a missing,
    unplugged or full mirror is recorded and the local backup stands."""
    target = mirror_dir()
    if target is None:
        return None
    stamp = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    part = None
    try:
        if not target.is_dir():
            raise OSError(f"{os.environ.get('BACKUP_MIRROR')} isn't there (disk unplugged or folder moved?)")
        dest = target / backup.name
        part = dest.with_suffix(".part")
        shutil.copyfile(backup, part)
        if part.stat().st_size != backup.stat().st_size:
            raise OSError("the copy came out a different size")
        con = sqlite3.connect(f"file:{part}?mode=ro", uri=True)
        try:
            if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise OSError("the copy failed its integrity check")
        finally:
            con.close()
        part.replace(dest)
        for old in sorted(target.glob(f"{PREFIX}*.db"), reverse=True)[max(1, keep):]:
            old.unlink(missing_ok=True)
        _record(db_path, last_ok=stamp, last_copy=dest.name, last_error=None, last_error_at=None)
        return dest
    except (OSError, sqlite3.Error) as e:
        if part is not None:
            try:
                part.unlink(missing_ok=True)
            except OSError:
                pass
        _record(db_path, last_error=str(e), last_error_at=stamp)
        return None


def backup_dir(db_path: Path) -> Path:
    return Path(db_path).parent / "backups"


def list_backups(db_path: Path) -> list[dict]:
    folder = backup_dir(db_path)
    if not folder.is_dir():
        return []
    out = []
    for f in sorted(folder.glob(f"{PREFIX}*.db"), reverse=True):
        st = f.stat()
        out.append({"name": f.name, "path": str(f), "mb": round(st.st_size / 1e6, 1),
                    "made": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(timespec="seconds"),
                    "reason": f.stem.split("-", 3)[3] if f.stem.count("-") >= 3 else ""})
    return out


def make_backup(db_path: Path, reason: str = "manual", keep: int = KEEP,
                min_age_hours: float = 0, now: datetime | None = None) -> Path | None:
    """Copy the database into backups/. Returns the new file, or None when
    there's nothing to copy or the newest copy is younger than min_age_hours."""
    db_path = Path(db_path)
    if not db_path.is_file() or db_path.stat().st_size == 0:
        return None
    now = now or datetime.now(timezone.utc)
    existing = list_backups(db_path)
    if min_age_hours and existing:
        newest = datetime.fromisoformat(existing[0]["made"])
        if (now - newest).total_seconds() < min_age_hours * 3600:
            return None
    folder = backup_dir(db_path)
    folder.mkdir(parents=True, exist_ok=True)
    safe = "".join(c for c in reason.lower() if c.isalnum() or c == "_")[:24] or "manual"
    target = folder / f"{PREFIX}{now:%Y%m%d-%H%M%S}-{safe}.db"
    n = 1
    while target.exists():
        target = folder / f"{PREFIX}{now:%Y%m%d-%H%M%S}-{safe}{n}.db"
        n += 1
    tmp = target.with_suffix(".part")
    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
            ok = dst.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally:
            dst.close()
    finally:
        src.close()
    if not ok:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("backup copy failed its integrity check")
    tmp.replace(target)
    os.utime(target, (now.timestamp(), now.timestamp()))
    prune(db_path, keep)
    mirror_copy(db_path, target, keep=keep, now=now)
    return target


def prune(db_path: Path, keep: int = KEEP) -> list[str]:
    removed = []
    for b in list_backups(db_path)[max(1, keep):]:
        Path(b["path"]).unlink(missing_ok=True)
        removed.append(b["name"])
    return removed


def restore(db_path: Path, name: str) -> Path:
    """Replace the database with a backup. The current file is backed up first."""
    db_path = Path(db_path)
    match = next((b for b in list_backups(db_path) if b["name"] == name), None)
    mirrored = mirror_dir() / name if mirror_dir() else None
    if not match and mirrored and mirrored.is_file():
        match = {"path": str(mirrored)}         # restore straight from the off-machine copy
    if not match:
        raise FileNotFoundError(f"no backup called {name}")
    make_backup(db_path, reason="before_restore", keep=KEEP + 1)
    src = sqlite3.connect(f"file:{match['path']}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(db_path)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    return Path(match["path"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    default_db = os.environ.get("GARMIN_DB") or str(PROJECT_DIR / "garmin.db")
    ap.add_argument("--db", default=default_db)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--restore", metavar="NAME")
    ap.add_argument("--keep", type=int, default=KEEP)
    a = ap.parse_args(argv)
    db = Path(a.db)
    if a.list:
        for b in list_backups(db):
            print(f"{b['name']}  {b['mb']} MB")
        m = mirror_dir()
        if m and m.is_dir():
            print(f"\nOff-machine copies in {m}:")
            for f in sorted(m.glob(f"{PREFIX}*.db"), reverse=True):
                print(f"{f.name}  {f.stat().st_size / 1e6:.1f} MB")
        return 0
    if a.restore:
        restore(db, a.restore)
        print(f"Restored {a.restore}. The previous database was kept as a backup.")
        return 0
    made = make_backup(db, keep=a.keep)
    print(f"Backed up to {made}" if made else "Nothing to back up.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
