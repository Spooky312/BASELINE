"""backup.py: copies, rotation, off-machine copies and restoring."""
from __future__ import annotations

import contextlib
import io
import os
import sqlite3
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from common import TempDirTest

from baseline.storage import backup

NOW = datetime(2026, 3, 1, 6, 30, tzinfo=timezone.utc)


class BackupTest(TempDirTest):
    def setUp(self):
        super().setUp()
        self.write("first")

    def write(self, text: str) -> None:
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            c.executescript("CREATE TABLE IF NOT EXISTS t (v TEXT); DELETE FROM t;")
            c.execute("INSERT INTO t VALUES (?)", (text,))
            c.commit()

    def read(self, path: Path | None = None) -> str:
        with contextlib.closing(sqlite3.connect(path or self.db)) as c:
            return c.execute("SELECT v FROM t").fetchone()[0]

    def names(self) -> list[str]:
        return [b["name"] for b in backup.list_backups(self.db)]

    def mirror(self, make=True) -> Path:
        path = self.tmp / "mirror"
        if make:
            path.mkdir()
        p = mock.patch.dict(os.environ, BACKUP_MIRROR=str(path))
        p.start()
        self.addCleanup(p.stop)
        return path


class Making(BackupTest):
    def test_nothing_to_copy(self):
        self.assertIsNone(backup.make_backup(self.tmp / "missing.db"))
        (self.tmp / "empty.db").touch()
        self.assertIsNone(backup.make_backup(self.tmp / "empty.db"))
        self.assertEqual(backup.list_backups(self.tmp / "nowhere" / "x.db"), [])

    def test_a_reason_cant_choose_the_folder(self):
        made = backup.make_backup(self.db, reason="../../Evil Reason!", now=NOW)
        self.assertEqual((made.parent, made.name), (self.tmp / "backups", "auto-20260301-063000-evilreason.db"))
        self.assertTrue(backup.make_backup(self.db, reason="!!!", now=NOW).name.endswith("-manual.db"))

    def test_same_second_keeps_both(self):
        self.assertEqual(len({backup.make_backup(self.db, now=NOW) for _ in range(3)}), 3)

    def test_minimum_age(self):
        backup.make_backup(self.db, now=NOW)
        for hours, made in ((19.9, False), (20, True)):
            got = backup.make_backup(self.db, min_age_hours=20, now=NOW + timedelta(hours=hours))
            self.assertEqual(bool(got), made, hours)

    def test_always_keeps_at_least_one(self):
        for i in range(3):
            backup.make_backup(self.db, keep=0, now=NOW + timedelta(hours=i))
        self.assertEqual(self.names(), ["auto-20260301-083000-manual.db"])

    def test_copies_a_database_thats_open_for_writing(self):
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            c.execute("INSERT INTO t VALUES ('not saved yet')")
            made = backup.make_backup(self.db)
            c.rollback()
        with contextlib.closing(sqlite3.connect(made)) as c:
            self.assertEqual(c.execute("SELECT v FROM t").fetchall(), [("first",)])


class Mirror(BackupTest):
    def test_off_by_default(self):
        made = backup.make_backup(self.db)
        self.assertIsNone(backup.mirror_copy(self.db, made))
        self.assertFalse(backup.mirror_status(self.db)["configured"])

    def test_docker_uses_the_mounted_folder(self):
        with mock.patch.dict(os.environ, BACKUP_MIRROR="/Volumes/Disk", BACKUP_MIRROR_MOUNT="/mirror"):
            self.assertEqual(backup.mirror_dir(), Path("/mirror"))
        with mock.patch.dict(os.environ, BACKUP_MIRROR="~/Copies"):
            self.assertEqual(backup.mirror_dir(), Path.home() / "Copies")

    def test_a_bad_copy_is_thrown_away_and_the_last_good_one_kept(self):
        folder = self.mirror()
        good = backup.make_backup(self.db, now=NOW)

        def cut_short(src, dst):
            Path(dst).write_bytes(Path(src).read_bytes()[:100])

        def scrambled(src, dst):
            Path(dst).write_bytes(b"x" * Path(src).stat().st_size)

        for i, (copy, why) in enumerate(((cut_short, "different size"), (scrambled, "not a database")), 1):
            with self.subTest(why=why), mock.patch.object(backup.shutil, "copyfile", copy):
                made = backup.make_backup(self.db, now=NOW + timedelta(hours=i))
                self.assertTrue(made.is_file(), "the local backup must still be made")
                self.assertIn(why, backup.mirror_status(self.db)["last_error"])
                self.assertEqual([f.name for f in folder.iterdir()], [good.name])
        backup.make_backup(self.db, now=NOW + timedelta(hours=5))
        self.assertIsNone(backup.mirror_status(self.db)["last_error"], "a good copy clears the error")

    def test_unplugged_disk_is_reported(self):
        self.mirror(make=False)
        self.assertTrue(backup.make_backup(self.db).is_file())
        status = backup.mirror_status(self.db)
        self.assertEqual((status["configured"], status["reachable"]), (True, False))
        self.assertIn("isn't there", status["last_error"])


class Restoring(BackupTest):
    def test_brings_back_the_data_and_saves_what_it_replaces(self):
        old = backup.make_backup(self.db, now=NOW).name
        self.write("second")
        backup.restore(self.db, old)
        self.assertEqual(self.read(), "first")
        saved = next(n for n in self.names() if "before_restore" in n)
        backup.restore(self.db, saved)
        self.assertEqual(self.read(), "second")

    def test_unknown_name_changes_nothing(self):
        self.mirror()
        with self.assertRaises(FileNotFoundError):
            backup.restore(self.db, "nope.db")
        self.assertEqual((self.read(), self.names()), ("first", []))

    def test_restores_from_the_mirror_when_the_local_copy_is_gone(self):
        self.mirror()
        made = backup.make_backup(self.db, now=NOW)
        made.unlink()
        self.write("second")
        backup.restore(self.db, made.name)
        self.assertEqual(self.read(), "first")


class CommandLine(BackupTest):
    def run_main(self, *args) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(backup.main(["--db", str(self.db), *args]), 0)
        return out.getvalue()

    def test_backup_list_restore(self):
        folder = self.mirror()
        self.assertIn("Backed up to", self.run_main())
        name = self.names()[0]
        listed = self.run_main("--list")
        self.assertEqual(listed.count(name), 2, "listed once here and once off-machine")
        self.assertIn(str(folder), listed)
        self.write("second")
        self.assertIn("Restored", self.run_main("--restore", name))
        self.assertEqual(self.read(), "first")

    def test_nothing_to_back_up(self):
        self.db.unlink()
        self.assertIn("Nothing to back up", self.run_main())


if __name__ == "__main__":
    unittest.main()
