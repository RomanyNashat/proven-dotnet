#!/usr/bin/env python3
"""The hook budget: what launches on every turn, whether a blocking hook can block, and what each one costs
to start.

    python tools/ci/check-hook-budget.py [--settings .claude/settings.json] [--hooks .claude/hooks]
                                         [--budget tests/hooks/budget.json] [--timing] [--max-extra-ms 300]

- **Every turn:** each hook command on an event that fires every turn or every tool call (UserPromptSubmit,
  PreToolUse, PostToolUse, PostToolUseFailure, Stop, SubagentStart, SubagentStop) must be listed in the budget file. A new
  one is a decision, not a side effect: on the work laptop each process start costs 0.8-3.5 s to the
  endpoint scanner, so the first answer is to fold the work into a hook that already runs (`stop.py`).
- **Blocking:** a hook whose script can exit 2 must not be registered `async`: Claude Code doesn't wait for
  an async hook, so its block never lands.
- **Start cost (--timing):** each per-turn script, given `{}`, may take at most --max-extra-ms more than a
  bare `python -c pass` (median of five). That's the part the harness controls: its imports and work.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PER_TURN = ("UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure", "Stop", "SubagentStart", "SubagentStop")
CAN_BLOCK = re.compile(r"sys\.exit\(\s*2\s*\)|\breturn\s+2\b|\bexit\s+2\b")
SCRIPT = re.compile(r"\{HOOKS\}/(\S+\.py)")


def commands(settings: dict):
    for event, groups in settings.get("hooks", {}).items():
        for group in groups:
            for hook in group.get("hooks", []):
                if hook.get("type", "command") == "command":
                    yield event, hook


def script_of(command: str, hooks: Path) -> Path | None:
    m = SCRIPT.search(command)
    return hooks / m.group(1) if m else None


def can_block(script: Path) -> bool:
    """The script itself exits 2 somewhere (a module it only loads, as post-edit-format.py loads tdd-gate.py
    to record an edit, doesn't count: its exit code isn't the hook's)."""
    try:
        return bool(CAN_BLOCK.search(script.read_text(encoding="utf-8")))
    except OSError:
        return False


def start_ms(argv: list[str], runs: int = 5) -> float:
    times = []
    with tempfile.TemporaryDirectory(prefix="hook budget ") as home:
        env = {**os.environ, "HOME": home, "USERPROFILE": home}
        for _ in range(runs):
            began = time.perf_counter()
            subprocess.run(argv, input="{}", capture_output=True, text=True, cwd=home, env=env)
            times.append((time.perf_counter() - began) * 1000)
    return statistics.median(times)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--settings", type=Path, default=ROOT / ".claude" / "settings.json")
    ap.add_argument("--hooks", type=Path, default=ROOT / ".claude" / "hooks")
    ap.add_argument("--budget", type=Path, default=ROOT / "tests" / "hooks" / "budget.json")
    ap.add_argument("--timing", action="store_true")
    ap.add_argument("--max-extra-ms", type=float, default=300)
    a = ap.parse_args(argv)
    settings = json.loads(a.settings.read_text(encoding="utf-8"))
    budget = json.loads(a.budget.read_text(encoding="utf-8"))
    problems = []
    for event, hook in commands(settings):
        command, script = hook["command"], script_of(hook["command"], a.hooks)
        if event in PER_TURN and command not in budget.get(event, []):
            problems.append(f"{event}: {command} launches on every turn and isn't in {a.budget.name}: fold it into a "
                            "hook that already runs, or add it there with the reason")
        if hook.get("async") and script and can_block(script):
            problems.append(f"{event}: {script.name} can exit 2 but runs async, so its block never lands")
    if a.timing:
        bare = start_ms([sys.executable, "-c", "pass"])
        seen = set()
        for event, hook in commands(settings):
            script = script_of(hook["command"], a.hooks)
            if event not in PER_TURN or not script or (script, hook["command"]) in seen:
                continue
            seen.add((script, hook["command"]))
            args = hook["command"].split(script.name, 1)[1].split()
            extra = start_ms([sys.executable, str(script), *args]) - bare
            print(f"{event}: {script.name} {' '.join(args)} starts {extra:.0f} ms over bare Python")
            if extra > a.max_extra_ms:
                problems.append(f"{event}: {script.name} takes {extra:.0f} ms over bare Python to start "
                                f"(limit {a.max_extra_ms:.0f})")
    for p in problems:
        print(f"::error title=hook budget::{p}")
    if not problems:
        print(f"hook budget: {sum(1 for e, _ in commands(settings) if e in PER_TURN)} per-turn hooks, all budgeted; "
              "every blocking hook runs in the foreground")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
