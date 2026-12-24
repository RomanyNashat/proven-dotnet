#!/usr/bin/env python3
"""No commit while one of a story's agents is still working.

A commit made while tdd-guide is mid-task takes its half-done work and a test run nobody checked. So the
agents-at-work.py hook marks each agent as it starts (`.claude/story/KEY/running/<agent id>`) and notes when it
stops, and `ledger.py start` writes a pre-commit hook that runs this script:

    commit_guard.py --repo . check        exit 1, and say who is working, while a mark is fresh

A gate can send an agent back after it stopped, so a stop isn't the end: the agent has ended when the last thing
in its transcript is its own answer. `ledger.py agent KEY done NAME` clears a mark by hand, and `... start NAME`
makes one where the hooks don't run.

The hook lives in the clone's own `.git/hooks`, never in a shared folder: a repo with its own pre-commit
hook, or a `core.hooksPath`, is left alone and told so. When the Python it names is gone it looks for another, and
when it can't check at all it says so if a mark is there. A mark older than three hours (a session that died
and never said done) no longer stops a commit. `git commit --no-verify` always gets past it.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

STALE_AFTER = 3 * 3600
SIGNATURE = "proven story-flow: no commit while a story's agent is working"
READS_ONLY = {"Explore", "Plan", "claude-code-guide", "statusline-setup"}  # Claude Code's own that change no code
AGENT = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
HOOK = """#!/bin/sh
# {signature}. Written by ledger.py start; local to this clone, never shared.
PY="{python}"
GUARD="{guard}"
if [ -f "$GUARD" ]; then
  [ -f "$PY" ] && exec "$PY" "$GUARD" --repo . check
  for other in python3 python py; do  # an upgrade moved it; on Windows a name can be there and run nothing
    "$other" -c "" >/dev/null 2>&1 && exec "$other" "$GUARD" --repo . check
  done
fi
for mark in .claude/story/*/running/*; do
  [ -f "$mark" ] || continue
  echo "proven: couldn't check whether an agent is still working (Python or the harness moved), and $mark says one may be." >&2
  break
done
exit 0
"""


def _running(repo: Path, key: str) -> Path:
    return repo / ".claude" / "story" / key / "running"


def _agent(name: str) -> str:
    if not AGENT.match(name):
        sys.exit(f"ledger: '{name}' isn't an agent name (tdd-guide, qa-engineer, ...)")
    return name


def mark(repo: Path, key: str, agent: str, task: str | None) -> None:
    folder = _running(repo, key)
    folder.mkdir(parents=True, exist_ok=True)  # no-mutate: the story folder is there
    entry = {"agent": _agent(agent), "story": key, "task": (task or "").upper() or None, "since": time.strftime("%H:%M")}
    (folder / agent).write_text(json.dumps(entry) + "\n", encoding="utf-8")


def unmark(repo: Path, key: str, agent: str) -> None:
    for path, entry in _marks(repo):
        if entry["story"] == key and entry["agent"] == agent:
            path.unlink()


def story_repo(cwd: str) -> Path | None:
    """The folder at or above cwd that has stories. A walk up, not git: this runs as each agent starts."""
    if not cwd:
        return None
    here = Path(cwd)
    return next((folder for folder in (here, *here.parents) if (folder / ".claude" / "story").is_dir()), None)


def _open_story(repo: Path) -> str | None:
    """The story being worked on: the one whose ledger changed last, of those not done."""
    ledgers = sorted((repo / ".claude" / "story").glob("*/ledger.json"), key=lambda path: path.stat().st_mtime, reverse=True)
    return next((path.parent.name for path in ledgers
                 if json.loads(path.read_text(encoding="utf-8-sig")).get("stage") != "done"), None)


def started(repo: Path, agent_id: str, agent: str, session: str | None) -> None:
    key = None if agent in READS_ONLY else _open_story(repo)
    if key is None:
        return
    task = None
    for path, entry in _marks(repo):  # the ledger was told about it too: one agent, one mark
        if entry["story"] == key and entry["agent"] == agent and "id" not in entry:
            task = entry["task"]
            path.unlink()
    folder = _running(repo, key)
    folder.mkdir(parents=True, exist_ok=True)  # no-mutate: the story folder is there
    entry = {"agent": agent, "story": key, "task": task, "since": time.strftime("%H:%M"), "id": agent_id, "session": session}
    (folder / agent_id).write_text(json.dumps(entry) + "\n", encoding="utf-8")


def stopped(repo: Path, agent_id: str, transcript: str | None) -> None:
    for path, entry in _marks(repo):
        if entry.get("id") == agent_id:
            path.write_text(json.dumps({**entry, "transcript": transcript}) + "\n", encoding="utf-8")


def keep_only(repo: Path, session: str | None, running: set) -> None:
    """At the end of a turn: what this session marked and Claude Code no longer runs is over."""
    for path, entry in _marks(repo):
        if "id" in entry and entry["session"] == session and entry["id"] not in running:
            path.unlink()


def _ended(transcript: str | None) -> bool:
    """Whether the last thing in a stopped agent's transcript is its own answer. A gate that sends it back adds a
    user row, and then its calls follow. One that can't be read says nothing against the stop."""
    try:
        lines = Path(transcript or "").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return True
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("type") in ("user", "assistant"):
            message = row.get("message") or {}
            calls = [block for block in message.get("content") or [] if isinstance(block, dict) and block.get("type") == "tool_use"]
            return row["type"] == "assistant" and not calls and message.get("stop_reason") != "tool_use"
    return True


def _marks(repo: Path) -> list[tuple[Path, dict]]:
    found = []
    for path in sorted((repo / ".claude" / "story").glob("*/running/*")):
        try:
            found.append((path, json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            found.append((path, {"agent": path.name, "story": path.parent.parent.name, "task": None, "since": "?"}))
    return found


def at_work(repo: Path, now: float | None = None) -> list[dict]:
    """The fresh marks in every story of the repo."""
    now = time.time() if now is None else now
    found = []
    for path, entry in _marks(repo):
        if now - path.stat().st_mtime < STALE_AFTER and not ("transcript" in entry and _ended(entry["transcript"])):
            found.append(entry)
    return found


def refusal(marks: list[dict]) -> str:
    who = "; ".join(f"{m['agent']} on {m['story']}{' ' + m['task'] if m.get('task') else ''} (since {m['since']})"
                    for m in marks)
    first = marks[0]
    return (f"proven: not committing, still working: {who}.\n"
            "  A commit now takes its half-done work and a test run nobody checked. Wait for it to finish, then commit.\n"
            f"  If it has finished: \"{Path(sys.executable).as_posix()}\" \"{Path(__file__).resolve().with_name('ledger.py').as_posix()}\" agent "
            f"{first['story']} done {first['agent']}\n"
            "  To commit anyway: git commit --no-verify")


def _git(repo: Path, *args: str) -> str | None:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None  # no-mutate: a git that fails prints nothing here


def install_hook(repo: Path) -> str:
    """Writes the pre-commit hook when the clone has none of its own; returns the line to tell the developer."""
    shared = _git(repo, "config", "core.hooksPath")
    if shared:
        return (f"core.hooksPath is {shared}: no pre-commit hook written there (it may be shared), so a commit isn't "
                "stopped while an agent works; don't commit until it's done")
    hooks = _git(repo, "rev-parse", "--git-path", "hooks")
    if not hooks:
        return ""
    hook = (repo / hooks) if not Path(hooks).is_absolute() else Path(hooks)
    hook = hook / "pre-commit"
    body = HOOK.format(signature=SIGNATURE, python=Path(sys.executable).as_posix(), guard=Path(__file__).resolve().as_posix())
    if hook.exists():
        text = hook.read_text(encoding="utf-8", errors="replace")
        if SIGNATURE not in text:
            return ("this repo has its own pre-commit hook, left as it is: a commit isn't stopped while an agent works, "
                    "so don't commit until it's done")
        if text == body:
            return "pre-commit hook in place: a commit waits while one of the story's agents is working"
    hook.parent.mkdir(parents=True, exist_ok=True)  # no-mutate: .git is there
    with open(hook, "w", encoding="utf-8", newline="\n") as out:
        out.write(body)
    hook.chmod(0o755)  # no-mutate: executable either way
    return ("wrote .git/hooks/pre-commit (this clone only, never shared): a commit waits while one of the story's "
            "agents is working; git commit --no-verify gets past it")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])  # no-mutate: help text
    p.add_argument("--repo", default=".")
    p.add_argument("command", choices=("check",))
    args = p.parse_args(argv)
    marks = at_work(Path(args.repo).resolve())
    if marks:
        print(refusal(marks), file=sys.stderr)
        return 1  # no-mutate: any code but 0 refuses
    return 0


if __name__ == "__main__":
    sys.exit(main())
