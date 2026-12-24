"""Refuse tracked private data, including files force-added past .gitignore.

Run with no arguments to check the index, or with --push as a pre-push hook
(to check every outgoing commit, even if a later commit removed the file).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import PurePosixPath


PRIVATE_DIRS = {"data", "csv", "activities", "fit", "backups", "research", ".codex-context", ".codex", ".claude"}
PRIVATE_NAMES = {"agents.md", "handover.md", "todo.md", "connect-personal-api-key"}
PRIVATE_SUFFIXES = {".csv", ".fit", ".gpx", ".tcx", ".db", ".sqlite", ".sqlite3", ".key"}


def private_path(path: str) -> bool:
    parts = PurePosixPath(path.lower()).parts
    name = parts[-1]
    return (bool(PRIVATE_DIRS.intersection(parts[:-1])) or name in PRIVATE_NAMES
            or PurePosixPath(name).suffix in PRIVATE_SUFFIXES
            or any(marker in name for marker in (".db-", ".sqlite-", ".sqlite3-", "bearer-token"))
            or (name.startswith(".env") and name != ".env.example")
            or (name.startswith("export") and name.endswith((".zip", ".xml"))))


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True)


def bad_paths(paths: str) -> set[str]:
    return {p for p in paths.split("\0") if p and private_path(p)}


def main() -> int:
    bad = bad_paths(git("ls-files", "-z"))
    if len(sys.argv) > 1 and sys.argv[1] == "--push":
        remote = sys.argv[2]
        checked = set()
        for line in sys.stdin:
            _, local, _, previous = line.split()
            if set(local) == {"0"}:  # deleting a remote branch sends no data
                continue
            commits = git("rev-list", local, *([f"^{previous}"] if set(previous) != {"0"}
                                               else ["--not", f"--remotes={remote}"])).splitlines()
            for commit in {local, *commits} - checked:
                bad.update(bad_paths(git("ls-tree", "-r", "--name-only", "-z", commit)))
                checked.add(commit)
    if bad:
        print("These private paths must never be committed or pushed:", file=sys.stderr)
        for path in sorted(bad):
            print(f"  {path}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
