#!/usr/bin/env python3
"""The next step of a story, read from its ledger: run an agent, ask the developer, or stop and report.

    next_step.py KEY [--json] [--repo DIR]

It decides nothing the ledger doesn't say, and keeps no state of its own, so a new session or a compact
gets the same answer. The main session does what it says, records the result with ledger.py, and asks
again. Between stages it always asks the developer.

    prepare  story-check, then the open questions to the developer, then qa-engineer (with adversary at
             the same time when the risk is high), then "build?"
    build    planner when there are no tasks, then each task in order: tdd-guide, then QA's verdict;
             three failed attempts stop with the escalation report; then "review?"
    review   the three reviewers at the same time, a fresh agent to verify their findings, qa-scan,
             then the verdict: READY asks about the MR, NEEDS WORK and NOT READY ask to go back
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ledger import load, repo_root, task_state, since_reopened  # noqa: E402

REVIEWERS = ["code-reviewer", "security-reviewer", "dba-reviewer"]


def step(action: str, why: str, agents: list[str] | None = None, task: str | None = None,
         question: str | None = None, parallel: bool = False) -> dict:
    return {"action": action, "agents": agents or [], "parallel": parallel, "task": task, "question": question,
            "why": why}


def prepare(data: dict, done: list[str]) -> dict:
    if "story-check" not in done:
        return step("run", "the story's open cases come first, before any test", ["story-check"])
    for q in data["questions"]:
        if not q["answer"]:
            return step("ask", f"{q['id']} is open; record the answer with `ledger.py question ... answer`",
                        question=q["text"])
    wanted = ["qa-engineer"] + (["adversary"] if data["risk"] == "high" else [])
    missing = [a for a in wanted if a not in done]
    if missing:
        return step("run", "the failing tests before the code" + (", and the abuse cases: the risk is high"
                    if "adversary" in missing else ""), missing, parallel=len(missing) > 1)
    return step("ask", "prepare is done", question="The questions are answered and the tests are red. Build it?")


def build(data: dict, done: list[str]) -> dict:
    if not data["tasks"]:
        return step("run", "no tasks yet: split the story, each task with the criteria it serves", ["planner"])
    for task in data["tasks"]:
        state = task_state(task)
        if state == "done":
            continue
        criteria = ", ".join(task["criteria"]) or "no criteria named"
        if state == "escalated":
            return step("escalate", f"{task['id']} failed three times: `ledger.py escalation {data['key']} "
                        f"{task['id']}`, fill the two open sections, show it to the developer, and wait", task=task["id"])
        if state == "awaiting QA":
            return step("run", f"{task['id']} is green; QA checks each criterion ({criteria}) has a test that can "
                        "fail before it closes", ["qa-engineer"], task=task["id"])
        last = since_reopened(task, "attempts")
        hint = f"; the last attempt: {last[-1]['evidence']}" if last else ""
        return step("run", f"{task['id']}: {task['title']} ({criteria}){hint}", ["tdd-guide"], task=task["id"])
    return step("ask", "every task passed QA", question="Every task is done and passed QA. Review it?")


def review(data: dict, done: list[str]) -> dict:
    missing = [r for r in REVIEWERS if r not in done]
    if missing:
        return step("run", "the reviewers read the change side by side", missing, parallel=len(missing) > 1)
    if "verify-findings" not in done:
        return step("run", "a fresh agent that didn't write the findings checks each one before it's reported",
                    ["verify-findings"])
    if "qa-scan" not in done:
        return step("run", "criteria and edges proven by tests, mutation on the changed lines", ["qa-scan"])
    verdicts = [v for v in data["verdicts"] if v["at"] > max((d["at"] for d in data["decisions"]), default=0)]
    if not verdicts:
        return step("run", "draw the verdict from qa_verdict.py's result and the confirmed findings: "
                    f"`review_verdict.py --qa qa.json --findings findings.json --record {data['key']}`", ["review-verdict"])
    verdict = verdicts[-1]
    if verdict["verdict"] == "READY":
        return step("ask", verdict["evidence"], question="READY: every criterion has a test that can fail and no "
                    "finding blocks it. Open the MR? (the developer commits and opens it)")
    if verdict["verdict"] == "NEEDS WORK":
        return step("ask", verdict["evidence"], question=f"NEEDS WORK on {', '.join(verdict['tasks']) or 'the code'}: "
                    f"{verdict['evidence']}. Back to build for those tasks?")
    return step("ask", verdict["evidence"], question=f"NOT READY: {verdict['evidence']}. The story or the design "
                "needs an answer before more code. Back to prepare, with this question for the BA or the architect?")


def next_step(repo: Path, key: str) -> dict:
    data = load(repo, key)
    done = data["steps"].get(data["stage"], [])
    if data["stage"] == "done":
        return step("none", "the story is done")
    return {"prepare": prepare, "build": build, "review": review}[data["stage"]](data, done)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("key")
    p.add_argument("--repo", default=".")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    result = next_step(repo_root(Path(a.repo).resolve()), a.key)
    if a.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        what = {"run": f"run {' and '.join(result['agents'])}" + (" at the same time" if result["parallel"] else "")
                + (f" on {result['task']}" if result["task"] else ""),
                "ask": f"ask the developer: {result['question']}",
                "escalate": f"stop: {result['task']} needs the developer",
                "none": "nothing: the story is done"}[result["action"]]
        print(f"Next: {what}\n  why: {result['why']}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
