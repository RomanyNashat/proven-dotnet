#!/usr/bin/env python3
"""The stories of an epic that have a ledger in this clone, each under the one it sits on, with its stage, its next
step and what to look at.

    epic_status.py [--epic PROJ-100] [--repo DIR] [--json]

Gathered on every run from the ledgers and git (worktrees included) and written nowhere, so it can't go stale. A story
says its epic with `ledger.py start ... --epic PROJ-100` or `ledger.py epic PROJ-123 PROJ-100`. A story with no ledger
isn't here: its state is the tracker's to say.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # no-mutate: sys.path order: the folder is searched either way
from ledger import repo_root, task_state  # noqa: E402
from next_step import next_step  # noqa: E402
from stories import Clone, natural  # noqa: E402


def in_order(clone: Clone, keys: list[str]) -> list[tuple[str, int]]:
    """Each story and how deep it sits, a story right after the one it is on."""
    def under(parent: str | None, depth: int) -> list[tuple[str, int]]:
        found = []
        for key in keys:
            base = (clone.stories[key].get("base") or {}).get("story")
            if (base if base in keys else None) == parent:
                found += [(key, depth)] + under(key, depth + 1)
        return found
    keys = sorted(keys, key=natural)
    placed = under(None, 0)
    left = [k for k in keys if k not in {key for key, _ in placed}]  # two that name each other: shown all the same
    return placed + [(k, 0) for k in left]


def what_next(now: dict) -> str:
    if now["action"] == "run":
        return " and ".join(now["agents"]) + (f" on {now['task']}" if now["task"] else "")
    item = next((t["subject"].split(": ", 1)[1] for t in now["todos"] if t["status"] == "in_progress"), "")
    return item or now["why"]


def epic(repo: Path, wanted: str | None = None) -> dict:
    clone = Clone(repo)
    keys = [k for k, d in clone.stories.items() if not wanted or (d.get("epic") or "").upper() == wanted.upper()]
    stories = []
    for key, depth in in_order(clone, keys):
        data = clone.stories[key]
        base = data.get("base") or {}
        states = [task_state(t) for t in data["tasks"]]
        merged = clone.merged(data)
        stories.append({"key": key, "title": data["title"], "epic": data.get("epic"), "depth": depth,
                        "starts_from": base.get("ref"), "on": base.get("story"), "branch": data.get("branch"),
                        "stage": data["stage"], "risk": data["risk"], "merged": merged,
                        "tasks": f"{states.count('done')} of {len(states)}" if states else None,
                        "next": "merged" if merged else what_next(next_step(clone.homes[key], key, warn=False)),  # no-mutate: the warnings below are the same ones, read once
                        "warnings": clone.warnings(key)})
    return {"epic": wanted, "stories": stories}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])  # no-mutate: help text
    p.add_argument("--epic")
    p.add_argument("--repo", default=".")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    view = epic(repo_root(Path(a.repo).resolve()), a.epic)
    if a.json:
        print(json.dumps(view, ensure_ascii=False))  # no-mutate: the same JSON once parsed
        return 0
    if not view["stories"]:
        print(f"no story of {a.epic} here: `ledger.py epic <KEY> {a.epic}` names one" if a.epic else "no story here")
    for s in view["stories"]:
        indent = "  " * s["depth"]
        tasks = f", {s['tasks']} tasks" if s["tasks"] else ""
        start = f"on {s['on']}" if s["on"] else f"from {s['starts_from']}" if s["starts_from"] else "nobody said where it starts"
        print(f"{indent}{'└ ' if s['depth'] else ''}{s['key']}  {s['title']} · {s['stage']}{tasks} · {start}")
        print(f"{indent}    next: {s['next']}")
        for w in s["warnings"]:
            print(f"{indent}    warning: {w['text']}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
