#!/usr/bin/env python3
"""Marks a story's agents as they start and clears them as they end, so a commit waits for them whether or not
anyone told the ledger (commit_guard.py, story-flow, has the marks and the check).

    SubagentStart   registered in settings.json, in the foreground: the mark is there before the agent works
    SubagentStop    from subagent-log.py, in the same launch: where to look to see that it really ended
    Stop            from tdd-gate.py done, in the same launch and in the foreground, so the next turn's agents
                    aren't marked yet: an agent the developer interrupted may send no stop of its own, so
                    what this session marked and Claude Code no longer runs is cleared

Any error is swallowed: this hook must never disturb a session.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills" / "story-flow" / "scripts"))


def record(event):
    import commit_guard  # noqa: PLC0415  (the skill ships with the hooks; without it there is no story to guard)
    repo = commit_guard.story_repo(event.get("cwd") or "")
    if repo is None:
        return
    name, agent = event.get("hook_event_name"), event.get("agent_id")
    if name == "SubagentStart" and agent:
        commit_guard.started(repo, agent, event.get("agent_type") or "agent", event.get("session_id"))
    elif name == "SubagentStop" and agent:
        commit_guard.stopped(repo, agent, event.get("agent_transcript_path"))
    elif name == "Stop" and not agent and isinstance(event.get("background_tasks"), list):
        running = {task.get("id") for task in event["background_tasks"] if task.get("status") == "running"}
        commit_guard.keep_only(repo, event.get("session_id"), running)


def main():
    try:
        record(json.load(sys.stdin.buffer))
    except Exception:  # noqa: BLE001 - never disturb the session
        pass


if __name__ == "__main__":
    main()
