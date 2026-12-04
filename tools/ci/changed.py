#!/usr/bin/env python3
"""Whether a workflow's jobs run, from the files changed since the base: prints `run=true` or `run=false`
for $GITHUB_OUTPUT.

    python tools/ci/changed.py --event "$EVENT" --base "$BASE" -- '.claude/skills/**' 'tests/Directory.Packages.props'

Used instead of a workflow's `paths:` filter. A filter skips the whole workflow, and a check the main
branch requires then waits forever; this way the workflow always starts, its jobs skip, and a last job
that always runs reports the result. `*` matches within one folder, `**` across folders. A manual or
scheduled run, a push with no base (a new branch), or a base git can't find always runs: when in doubt,
run.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys


def to_regex(pattern: str) -> re.Pattern:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z")


def changed_files(base: str) -> list[str] | None:
    done = subprocess.run(["git", "diff", "--name-only", base, "HEAD"], capture_output=True, text=True)
    return done.stdout.splitlines() if done.returncode == 0 else None


def should_run(event: str, base: str, patterns: list[str]) -> bool:
    if event not in ("pull_request", "push") or not base.strip("0"):
        return True
    files = changed_files(base)
    if files is None:
        return True
    regexes = [to_regex(p) for p in patterns]
    return any(r.match(f) for f in files for r in regexes)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--event", required=True)
    ap.add_argument("--base", default="")
    ap.add_argument("patterns", nargs="+")
    a = ap.parse_args(argv)
    print(f"run={'true' if should_run(a.event, a.base, a.patterns) else 'false'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
