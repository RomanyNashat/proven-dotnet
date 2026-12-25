#!/usr/bin/env python3
"""The next step of a story, read from its ledger: run an agent, ask the developer, or stop and report.

    next_step.py KEY [--json] [--repo DIR]

It decides nothing the ledger doesn't say, and keeps no state of its own, so a new session or a compact
gets the same answer. The main session does what it says, records the result with ledger.py, and asks
again. Between stages it always asks the developer.

    prepare  story-check, then the open questions to the developer, the API answer and the contract, the
             five-line tech note, then qa-engineer (with adversary at the same time when the risk is high),
             then "build?" with the note for the developer to correct
    build    planner when there are no tasks, then each task in order: tdd-guide, then QA's verdict;
             three failed attempts stop with the escalation report; then "review?"
    review   the three reviewers at the same time, a fresh agent to verify their findings, qa-scan,
             then the verdict: READY asks about the MR, NEEDS WORK and NOT READY ask to go back

    In build and review, the files the branch touches set a floor under the risk (risk_floor.py): a normal
    story whose code reaches a payment, consent or auth path is told to record the raise first, and then
    adversary writes the abuse cases before the next task. Only the developer lowers it, in their words.

    small    a story started with `--touches` that small_story.py finds small, after the developer's yes: the test and
             the code (tdd-guide), who calls what changed, one read of the change, then "commit it?". The change is
             checked at every step: more files, a migration or a listed path send it to the full flow

    The first question is where the story starts: the branch it goes into, or another story it sits on. The
    change is read from there (`since`), so a story isn't judged on the one below it. Before the story check
    and at each question between stages, `warnings` says what the other open stories mean for this one:
    conflicts, the same files, a story below that moved (stories.py).

    next_step.py KEY --todos

The task list the session shows the developer (Claude Code's task list), read from the same ledger: the
whole path from the first step, the planner's tasks once they exist, and exactly one item in progress,
the step this script names. The ledger is the record and the list is its view, so after every ledger
write the session sets its list to this one; a compact or a new session rebuilds it the same way.
"""
from __future__ import annotations

import argparse
import json
import sys
from fnmatch import fnmatch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # no-mutate: sys.path order: the folder is searched either way
from ledger import load, repo_root, task_state, since_reopened  # noqa: E402
from risk_floor import TEST_PATH, changed_files, find_base, floor  # noqa: E402
from small_story import calling, counted, of_story  # noqa: E402
from stories import Clone, current_branch  # noqa: E402,F401  (tdd-gate reads current_branch from here)

REVIEWERS = ["code-reviewer", "security-reviewer", "dba-reviewer"]
STAGES = ("prepare", "build", "review", "done")
NOTE_COMMAND = ('ledger.py note {key} --approach "the way it will be built, in a line" --touches "the folders or files '
                'it changes, comma-separated" --risks "what could go wrong" --wont "what it leaves alone" --proof "the '
                'journey that shows it works"')
API_QUESTION = ("Does this story add or change an endpoint another team calls (web, mobile, the integration team)? "
                "Record it: `ledger.py api {key} changes --why \"...\"` or `ledger.py api {key} none --why \"...\"`.")


STYLE = {
    "minimal": "the least structure that passes, in the repo's shape; the refactor step only removes duplication; "
               "no interface with one implementation, new layer, pattern or general helper unless scope.md gives "
               "the reason (`scope_check.py check ... --style minimal`)",
    "normal": "the refactor step shapes the code to the repo's patterns (`scope_check.py check ... --style normal`)",
}


def style_of(data: dict) -> str:
    """A ledger from before build styles: high risk builds normal, anything else minimal."""
    return (data.get("style") or {}).get("style") or ("normal" if data["risk"] == "high" else "minimal")


def step(action: str, why: str, agents: list[str] | None = None, task: str | None = None,
         question: str | None = None, parallel: bool = False, command: str | None = None) -> dict:
    return {"action": action, "agents": agents or [], "parallel": parallel, "task": task, "question": question,
            "why": why, "command": command}


def adversary_ran(data: dict) -> bool:
    return any("adversary" in names for names in data["steps"].values())


def risk_first(repo: Path, data: dict, base: str | None, tip: str | None = None) -> dict | None:
    """In build or review: record a raise the touched files call for, then the abuse cases it calls for."""
    if data["risk"] != "high":
        accepted = (data.get("risk_lowered") or {}).get("files", [])
        risky = [f for f in floor(repo, base, tip)["files"] if f not in accepted]
        if risky:
            files = ", ".join(risky)
            return step("record", f"the change touches a high-risk path ({files}): the risk is raised, and only the developer lowers it",
                        command=f'ledger.py risk {data["key"]} high --why "touches {files}"')
        return None
    if not adversary_ran(data):
        return step("run", "the risk is high and no abuse cases are written yet: adversary writes them as failing "
                    "tests before the next task", ["adversary"])
    return None


def where_it_starts(data: dict, clone: Clone) -> dict | None:
    """Asked once, first: everything that reads the change reads it from there."""
    if "branch" not in data or data.get("base"):
        return None  # a ledger from before this, or a folder with no commits: compared with the main branch
    looks = clone.looks_cut_from(data["key"])
    return step("ask", f"the change is read from there: record it with `ledger.py base {data['key']} --from <branch>` or "
                f"`ledger.py base {data['key']} --on <STORY>`",
                question=f"Where does {data['key']} start from: the branch it goes into (side by side with the other "
                "stories, it can ship without them), or another story's branch (on top of it, it ships after it)?"
                + (f" It looks cut from {looks}." if looks else ""))


def prepare(data: dict, done: list[str]) -> dict:
    if "story-check" not in done:
        full = f"; the full flow, because {data['size']['why']}" if data.get("size") else ""
        return step("run", f"the story's open cases come first, before any test{full}", ["story-check"])
    for q in data["questions"]:
        if not q["answer"]:
            return step("ask", f"{q['id']} is open; record the answer with `ledger.py question ... answer`",
                        question=q["text"])
    if data.get("api") is None:
        return step("ask", "the contract comes first when the API changes",
                    question=API_QUESTION.format(key=data["key"]))
    api = data["api"]["changes"]
    if api and "contract" not in done:
        return step("run", "the final contract before any test or code: every endpoint as code with no logic, the "
                    "OpenAPI file exported and sent to the teams that call it (`api-contract-evolution`, Contract first)",
                    ["contract"])
    if not data.get("note"):
        return step("write", "five lines before any test or code, for the developer to correct at 'build it?' and for "
                    "review to hold the code to", command=NOTE_COMMAND.format(key=data["key"]))
    wanted = ["qa-engineer"] + (["adversary"] if data["risk"] == "high" else [])
    missing = [a for a in wanted if a not in done]
    if missing:
        return step("run", "the failing tests before the code" + (", written against the contract" if api else "")
                    + (", and the abuse cases: the risk is high" if "adversary" in missing else ""),
                    missing, parallel=len(missing) > 1)
    note = data["note"]
    return step("ask", "prepare is done", question=f"The tech note: {note['approach']}. Touches: {', '.join(note['touches'])}. "
                f"Risks: {note['risks']}. Won't: {note['wont']}. Proof: {note['proof']}. "
                "The questions are answered and the tests are red. Build it? "
                "(The build can start in a new session with an empty context: the ledger carries the story, and "
                "`/wake-up` picks it up.)")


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
        style = style_of(data)
        return {**step("run", f"{task['id']}: {task['title']} ({criteria}){hint}; build style {style}: "
                       f"{STYLE[style]}", ["tdd-guide"], task=task["id"]), "style": style}
    return step("ask", "every task passed QA", question="Every task is done and passed QA. Start the review? Three "
                "reviewer agents read the change side by side, a fresh agent checks their findings, then qa-scan and the "
                "verdict: nothing for you to read yet.")


def outside_note(repo: Path, data: dict, base: str | None, tip: str | None = None) -> str:
    """Where the code left the tech note: changed files no line of its `touches` covers (tests aside)."""
    if not data.get("note"):
        return ""
    pieces = [t.lower() for t in data["note"]["touches"]]
    changed = [f for f in changed_files(repo, base or find_base(repo), tip)
               if not f.startswith(".claude/") and not TEST_PATH.search(f)]
    outside = [f for f in changed if not any(piece in f.lower() or fnmatch(f.lower(), piece) for piece in pieces)]
    return (f"; outside the tech note: {', '.join(outside)} (each needs a ruling or is a finding)" if outside
            else "; the change stays inside the tech note")


def review(data: dict, done: list[str], repo: Path | None = None, base: str | None = None,
           tip: str | None = None) -> dict:
    read = f"; read the change from its start: `change_diff.py --base {base}`" if base else ""
    missing = [r for r in REVIEWERS if r not in done]
    if missing:
        drift = outside_note(repo, data, base, tip) if repo else ""
        return step("run", "the reviewers read the change side by side, with the rulings and the tech note in "
                    f"`ledger.py show`{drift}{read}", missing, parallel=len(missing) > 1)
    if "verify-findings" not in done:
        return step("run", "a fresh agent that didn't write the findings runs each finding's case before it's reported: a throwaway test or "
                    "a command in a scratch copy of the repo, never in this tree, or a read of the line when nothing can be run; it writes "
                    "`case` and `ran` for each in .qa/findings.json (review_verdict.py says the shape), and without them a finding doesn't block",
                    ["verify-findings"])
    if "qa-scan" not in done:
        return step("run", "criteria and edges proven by tests, mutation on the changed lines"
                    + (f"; `<base>` is {base}" if base else ""), ["qa-scan"])
    verdicts = [v for v in data["verdicts"] if v["at"] > max((d["at"] for d in data["decisions"]), default=0)]  # no-mutate: a story reaches review through a decision, so the default never applies
    if not verdicts:
        return step("run", "draw the verdict from qa_verdict.py's result and the confirmed findings: "
                    f"`review_verdict.py --qa qa.json --findings findings.json --record {data['key']}`", ["review-verdict"])
    verdict = verdicts[-1]
    if verdict["verdict"] == "READY":
        left = [part for part in verdict["evidence"].split("; ") if part.startswith("not counted: ")]
        return step("ask", verdict["evidence"], question="READY: every criterion has a test that can fail and no "
                    "finding blocks it" + "".join(f"; {part}" for part in left) + ". Open the MR? (the developer commits and opens it; its description takes "
                    f"`ledger.py mr-notes {data['key']}`)")
    if verdict["verdict"] == "NEEDS WORK":
        return step("ask", verdict["evidence"], question=f"NEEDS WORK on {', '.join(verdict['tasks']) or 'the code'}: "
                    f"{verdict['evidence']}. Back to build for those tasks?")
    return step("ask", verdict["evidence"], question=f"NOT READY: {verdict['evidence']}. The story or the design "
                "needs an answer before more code. Back to prepare, with this question for the BA or the architect?")


SKIPPED = ("the story check, the API answer, the tech note, the separate QA agent, the three reviewer agents, the check of "
           "their findings and qa-scan")


def small(data: dict, found: dict) -> dict:
    """The short path: offered, then its three steps. `found` is small_story.py's look at the request or the change."""
    key, size = data["key"], data["size"]
    answers = f'`ledger.py size {key} small --decision "..."` or `ledger.py size {key} full --decision "..."`'
    if size["size"] == "offered":
        look = "; ".join(found["asked"].values())
        return step("ask", f"nothing is skipped before the developer says so: {answers}",
                    question=f"{key} looks small: {counted(found['files'])}" + (f". But {look}" if look else ", nothing on a high-risk path")
                    + f". Take the short path? It writes the test first, then the code, checks who calls it and reads the change once. It skips {SKIPPED}.")
    if found["forced"]:
        why = "; ".join(found["forced"])
        return step("record", f"it isn't small any more: {why}. The full flow starts from its first step; the code stays",
                    command=f'ledger.py size {key} full --why "{why}"')
    task = data["tasks"][0]
    state, callers = task_state(task), data.get("callers") or {}
    tried = max((a["at"] for a in task["attempts"]), default=0)  # no-mutate: read only once there is an attempt
    if found["open"]:
        return step("ask", f"the change reached something the first yes didn't cover: {answers}",
                    question=f"{key} is on the short path, and {'; '.join(found['open'])}. Stay on it, or go to the full flow?")
    if state == "awaiting QA" and callers.get("at", 0) < tried:  # no-mutate: an attempt is never the first event, so 0 and 1 are both before it
        return step("run", "who calls what changed: `changed_members.py --since <since>` (test-design) lists the members, `find_callers` "
                    f'(proven-roslyn) says who calls each; record them with `ledger.py callers {key} "Type.Member=path,path"`, or '
                    "`--not-checked \"why\"` when Roslyn isn't there", ["callers"], task=task["id"])
    if state == "awaiting QA":
        return step("run", "read the whole change once yourself against the rules: each criterion has a test that can fail, nothing "
                    f"outside the story; then `ledger.py task {key} qa {task['id']} --result pass|fail --evidence \"...\"`",
                    ["small-review"], task=task["id"])
    if state != "done":
        return build(data, [])
    outside = len(calling(callers, found["files"]))
    reach = f"callers not checked: {callers['not_checked']}" if callers.get("not_checked") else f"called from {outside} other"
    return {**step("ask", task["qa"][-1]["evidence"], question=f"{key} is done and still small: {counted(found['files'])}, {reach}. It skipped "
                   f"{SKIPPED}. Commit it and open the MR? (the developer does both; then `ledger.py stage {key} done`)"), "ready": True}


def small_todos(data: dict, now: dict) -> list[tuple]:
    task = data["tasks"][0] if data["tasks"] else None
    state, yes = task_state(task) if task else "to do", data["size"]["size"] == "small"
    last = max((a["at"] for a in task["attempts"]), default=0) if task else 0  # no-mutate: nobody records callers before an attempt
    checked = bool(task) and (data.get("callers") or {}).get("at", 0) > last
    done = state == "done"
    return [("size", "Waiting on you: the short path?", "Waiting for the short path's answer", yes and now["action"] != "record"),
            ("T1", f"T1: {data['title']}, the test first", "Building it", state in ("awaiting QA", "done")),
            ("callers", "Who calls what changed", "Finding the callers", done or checked),
            ("small-review", "One read of the change", "Reading the change", done),
            ("go-mr", "Waiting on you: commit it and open the MR?", "Waiting for the developer", data["stage"] == "done")]


def small_item(now: dict) -> str:
    if now["action"] == "ask":
        return "go-mr" if now.get("ready") else "size"
    if now["action"] == "record":
        return "size"
    if now["action"] == "none":
        return ""
    return next((a for a in now["agents"] if a in ("callers", "small-review")), "T1")


def current_item(data: dict, now: dict) -> str | None:
    """Which list item the next step is."""
    if on_short_path(data) and not asks_start(data, now):
        return small_item(now)
    if now["task"]:
        return now["task"]  # tdd-guide on it, QA's check of it, or its escalation
    if now["action"] == "run":
        agents = set(now["agents"])
        if data["stage"] != "prepare" and "adversary" in agents:
            return "abuse"
        for item, names in (("story-check", {"story-check"}), ("contract", {"contract"}),
                            ("tests", {"qa-engineer", "adversary"}),
                            ("planner", {"planner"}), ("reviewers", set(REVIEWERS)),
                            ("verify-findings", {"verify-findings"}), ("qa-scan", {"qa-scan"}),
                            ("verdict", {"review-verdict"})):
            if agents & names:
                return item
    if now["action"] == "ask":
        if asks_start(data, now):
            return "start"
        if data["stage"] == "prepare" and data.get("api") is None and "endpoint another team calls" in (now["question"] or ""):
            return "api"
        asked = next((q["id"] for q in data["questions"] if not q["answer"] and q["text"] == now["question"]), None)
        return asked or {"prepare": "go-build", "build": "go-review", "review": "go-mr"}.get(data["stage"])
    if now["action"] == "record":
        return "risk"
    if now["action"] == "write":
        return "note"
    return None


def asks_start(data: dict, now: dict) -> bool:
    return (now["question"] or "").startswith(f"Where does {data['key']} start from")


def on_short_path(data: dict) -> bool:
    """Offered or taken; a story that went to the full flow isn't."""
    return (data.get("size") or {}).get("size") in ("offered", "small")


def todos(data: dict, now: dict) -> list[dict]:
    """The story's task list: every step of the path, completed, pending, or the one in progress."""
    at = STAGES.index(data["stage"])
    steps = {stage: data["steps"].get(stage, []) for stage in STAGES}
    past = lambda stage: at > STAGES.index(stage)
    wanted = ["qa-engineer"] + (["adversary"] if data["risk"] == "high" else [])
    since = max((d["at"] for d in data["decisions"]), default=0)  # no-mutate: before any decision no verdict exists, so 0 or 1 compare the same
    verdict = any(v["at"] > since for v in data["verdicts"])
    items = [("start", "Where does it start from?", "Waiting for where it starts", bool(data.get("base")) or past("prepare"))] \
        if "branch" in data else []
    if on_short_path(data):
        return shown(data, now, items + small_todos(data, now))
    items += [("story-check", "Story check", "Checking the story", past("prepare") or "story-check" in steps["prepare"])]
    items += [(q["id"], f"{q['id']}: {q['text']}", f"Waiting for the answer to {q['id']}", bool(q["answer"]))
              for q in data["questions"]]
    api = data.get("api")
    items.append(("api", "Does it change the API?", "Waiting for the API answer", past("prepare") or api is not None))
    if api and api["changes"]:
        items.append(("contract", "Contract drawn and sent", "Drawing the contract",
                      past("prepare") or "contract" in steps["prepare"]))
    items.append(("note", "Tech note (approach, touches, risks, won't, proof)", "Writing the tech note",
                  past("prepare") or bool(data.get("note"))))
    items += [("tests", f"Failing tests ({' and '.join(wanted)})", "Writing the failing tests",
               past("prepare") or all(a in steps["prepare"] for a in wanted)),
              ("go-build", "Waiting on you: build it?", "Waiting for the go to build", past("prepare")),
              ("planner", "Split into tasks (planner)", "Splitting the story into tasks", bool(data["tasks"]))]
    if now["action"] == "record":
        items.append(("risk", "Raise the risk to high: the change touches a high-risk path", "Raising the risk", False))  # no-mutate: listed only while it is the step in progress, so the flag is never read
    if data.get("risk_raised") or (data["risk"] == "high" and data["stage"] != "prepare" and not adversary_ran(data)):
        items.append(("abuse", "Abuse cases (adversary): the risk was raised", "Writing the abuse cases",
                      adversary_ran(data)))
    for task in data["tasks"]:
        state = task_state(task)
        label = f"{task['id']}: {task['title']}" + (f" ({', '.join(task['criteria'])})" if task["criteria"] else "")
        label += {"awaiting QA": ", waiting for QA", "escalated": ", stopped after 3 tries: needs you"}.get(state, "")
        items.append((task["id"], label, f"Building {task['id']}", state == "done"))
    # A review that sent tasks back keeps its steps in the ledger until review starts again: only the current
    # review's steps tick these.
    reviewing = steps["review"] if data["stage"] == "review" else []
    items += [("go-review", "Waiting on you: start the review?", "Waiting for the go to review", past("build")),
              ("reviewers", "Review (code, security, dba)", "Reviewing the change",
               past("review") or all(r in reviewing for r in REVIEWERS)),
              ("verify-findings", "Verify the findings", "Verifying the findings",
               past("review") or "verify-findings" in reviewing),
              ("qa-scan", "QA scan", "Scanning the tests", past("review") or "qa-scan" in reviewing),
              ("verdict", "Verdict", "Drawing the verdict", past("review") or (data["stage"] == "review" and verdict)),
              ("go-mr", "Waiting on you: the verdict's next step", "Waiting for the developer", past("review"))]
    return shown(data, now, items)


def shown(data: dict, now: dict, items: list[tuple]) -> list[dict]:
    current = current_item(data, now)
    return [{"subject": f"{data['key']}: {subject}", "activeForm": active,
             "status": "in_progress" if item == current else "completed" if finished else "pending"}
            for item, subject, active, finished in items]


def next_step(repo: Path, key: str, base: str | None = None, warn: bool = True) -> dict:
    data = load(repo, key)
    done = data["steps"].get(data["stage"], [])
    clone = Clone(repo) if "branch" in data else None
    # Another branch is checked out here: the story's own is read, not the files in this folder.
    tip = clone.tip(data) if clone and clone.away(data) else None
    since = base or (clone.start(data) if clone else None)
    if data["stage"] == "done":
        now = step("none", "the story is done")
    elif on_short_path(data):
        now = (clone and where_it_starts(data, clone)) or small(data, of_story(repo, data, since or find_base(repo), tip))
    elif data["stage"] == "prepare":
        now = (clone and where_it_starts(data, clone)) or prepare(data, done)
    else:
        now = risk_first(repo, data, since, tip) or \
            (review(data, done, repo, since, tip) if data["stage"] == "review" else build(data, done))
    listed = todos(data, now)
    warnings = []
    between = now["action"] == "ask" and current_item(data, now) in ("size", "go-build", "go-review", "go-mr")
    if warn and clone and (between or now["agents"] == ["story-check"]):
        warnings = clone.warnings(key)
    if between and warnings:
        now["question"] += " Before you answer: " + "; ".join(w["text"] for w in warnings) + "."
    return {**now, "since": since, "warnings": warnings, "todos": listed}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])  # no-mutate: help text
    p.add_argument("key")
    p.add_argument("--repo", default=".")
    p.add_argument("--json", action="store_true")
    p.add_argument("--todos", action="store_true", help="the task list to show, read from the ledger")
    p.add_argument("--base", help="the branch the change goes into, for the risk floor (default: found)")
    a = p.parse_args(argv)
    result = next_step(repo_root(Path(a.repo).resolve()), a.key, a.base)
    if a.todos:
        print("\n".join(f"[{t['status']}] {t['subject']}" for t in result["todos"]))
    elif a.json:
        print(json.dumps(result, ensure_ascii=False))  # no-mutate: the same JSON once parsed
    else:
        what = {"run": f"run {' and '.join(result['agents'])}" + (" at the same time" if result["parallel"] else "")
                + (f" on {result['task']}" if result["task"] else ""),
                "ask": f"ask the developer: {result['question']}",
                "escalate": f"stop: {result['task']} needs the developer",
                "record": f"record it: {result['command']}",
                "write": f"write it: {result['command']}",
                "none": "nothing: the story is done"}[result["action"]]
        print(f"Next: {what}\n  why: {result['why']}")
        for w in result["warnings"]:
            print(f"  warning: {w['text']}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
