"""Temporary debug lines carry a probe tag, and none may be left when the work is handed over.

A line added while chasing a bug (a log, a print, a counter) carries a tag: `[probe:` then a short id and
`]`, as in a warning logged with the tag first and the slot and its holder after it. One search finds every
one of them afterwards. The done gate (tdd-gate.py) calls `leftover` and names any still in the change.

Not a hook of its own: the done gate imports it, so it adds no process launch.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

TAG = re.compile(r"\[probe:[A-Za-z0-9]{2,12}\]")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)")
MAX_UNTRACKED_BYTES = 512 * 1024


def leftover(root: Path) -> list[str]:
    """`path:line` of every tagged line the working tree adds since HEAD, untracked files included."""
    found = []
    diff = git(root, "diff", "-U0", "--no-color", "--no-ext-diff", "HEAD")
    if diff is not None:
        found += in_diff(diff)
    untracked = git(root, "ls-files", "--others", "--exclude-standard") or ""
    for rel in untracked.splitlines():
        path = root / rel
        try:
            if path.stat().st_size > MAX_UNTRACKED_BYTES:
                continue
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        found += [f"{rel}:{n}" for n, line in enumerate(lines, start=1) if TAG.search(line)]
    return found


def in_diff(diff: str) -> list[str]:
    found, path, line = [], None, 0
    for row in diff.splitlines():
        if row.startswith("+++ "):
            path = row[6:] if row.startswith("+++ b/") else None
        elif (m := HUNK.match(row)):
            line = int(m.group("start"))
        elif row.startswith("+") and path:
            if TAG.search(row):
                found.append(f"{path}:{line}")
            line += 1
    return found


def git(root: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def message(places: list[str]) -> str:
    shown = ", ".join(places[:5]) + (f" and {len(places) - 5} more" if len(places) > 5 else "")
    return (f"Probe lines still in the change ({shown}): the `[probe:...]` lines added to chase the bug come out "
            "before it is handed over. Search for `[probe:` and remove them, or say in your answer why one stays.")
