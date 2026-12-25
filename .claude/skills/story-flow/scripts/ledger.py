#!/usr/bin/env python3
"""A story's progress in one file, so work resumes where it stopped after a compact or a new session.

The ledger is `.claude/story/<KEY>/ledger.json` in the service's repo, kept out of git through
`.git/info/exclude`, with QA's `.qa/` and an untracked `nuget.config`. Only this script writes it; the model asks it to.

    ledger.py start KEY --title "..." [--risk normal|high] [--from REF | --on KEY] [--epic KEY]
    ledger.py base KEY --from origin/main | --on PROJ-122 [--branch ITS-BRANCH]
                                                     where the story starts: the branch it goes into, or the story it
                                                     sits on. Its change is read from there (stories.py)
    ledger.py epic KEY PROJ-100                      the epic it belongs to (epic_status.py)
    ledger.py step KEY <agent or check>              one done in this stage (story-check, qa-engineer, ...)
    ledger.py question KEY add "..." | answer Q1 --answer "..."
    ledger.py api KEY changes|none --why "..."       does the story add or change an endpoint?
    ledger.py style KEY minimal|normal --why "..."   the build style (minimal by default, normal for high risk)
    ledger.py note KEY --approach "..." --touches "src/Visits/, ..." --risks "..." --wont "..." --proof "..."
                                                     the five-line tech note before the build
    ledger.py risk KEY high --why "..."              raise the risk (the files the branch touches)
    ledger.py risk KEY normal --why "..." --decision "the developer's words"
                                                     only the developer lowers it, and never for a .sql file, a
                                                     migration or a path on high-risk-paths.txt
    ledger.py start KEY --title "..." --touches "a.cs, b.cs" [--request story.md]
                                                     a change that looks small: the files it will change, for the
                                                     short path (small_story.py); with --full-risk high, a story
                                                     that ends on the full flow is high risk
    ledger.py size KEY small --decision "the developer's words" [--criteria AC1,AC2]
    ledger.py size KEY full --decision "..." | --why "..."
    ledger.py callers KEY "Visit.Cancel=src/A.cs,src/B.cs" ... | --not-checked "why"
                                                     who calls each member a small story changed (find_callers)
    ledger.py stage KEY prepare|build|review|done --decision "the developer's answer"
    ledger.py task KEY add T1 "title" --criteria AC1,AC2
    ledger.py task KEY attempt T1 --result pass|fail --evidence "..."
    ledger.py task KEY qa T1 --result pass|fail --evidence "..."
    ledger.py verdict KEY READY|"NEEDS WORK"|"NOT READY" [--tasks T2,T3] --evidence "..."
    ledger.py show KEY [--json]
    ledger.py escalation KEY T1                       the report after three failed attempts
    ledger.py ruling KEY "what was decided" --why "..." --cost "what it costs if wrong"
                                                     a call the story or the plan didn't settle
    ledger.py defer KEY "finding" --severity should|nit|non-blocking [--where file:line] [--task T2]
                                                     a finding review let through, for later
    ledger.py mr-notes KEY                            the rulings and what's left, for the MR description
    ledger.py agent KEY done NAME                     it ended, and a commit still waits for it (commit_guard.py; the
                                                     hooks mark agents and clear them on their own)
    ledger.py agent KEY start NAME [--task T1]        the same mark by hand, where the hooks don't run

A task closes only on QA's pass. After three failed attempts it is escalated and a fourth is refused.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # no-mutate: run as a script, its folder is already on the path, so the slot doesn't matter
import commit_guard  # noqa: E402
import small_story  # noqa: E402
import stories  # noqa: E402
from risk_floor import find_base, floor, own_list, reason  # noqa: E402

STAGES = ("prepare", "build", "review", "done")
VERDICTS = ("READY", "NEEDS WORK", "NOT READY")
MAX_ATTEMPTS = 3
NOTE_FIELDS = ("approach", "touches", "risks", "wont", "proof")
KEY = re.compile(r"^[A-Za-z][A-Za-z0-9]*-\d+$|^[A-Za-z][\w-]{0,40}$")


def repo_root(start: Path) -> Path:
    done = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=start, capture_output=True, text=True)
    return Path(done.stdout.strip()) if done.returncode == 0 else start


def ledger_path(repo: Path, key: str) -> Path:
    if not KEY.match(key) or ".." in key:
        sys.exit(f"ledger: '{key}' isn't a story key (PROJ-123)")
    return repo / ".claude" / "story" / key / "ledger.json"


def load(repo: Path, key: str) -> dict:
    path = ledger_path(repo, key)
    if not path.exists():
        sys.exit(f"ledger: no story {key} here; `ledger.py start {key} --title ...` first")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(repo: Path, key: str, data: dict) -> None:
    path = ledger_path(repo, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name("ledger.json.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")  # no-mutate: the same JSON once parsed
    os.replace(temp, path)


# Kept out of the commit: the ledger, QA's working files, and a nuget.config made on this machine to restore.
# A nuget.config the repo already tracks stays tracked: an exclude line only hides untracked files.
LOCAL_ONLY = (".claude/story/", ".qa/", "nuget.config")


def exclude_from_git(repo: Path) -> None:
    info = repo / ".git" / "info"
    if not info.is_dir():
        return  # not a git repo, or a worktree whose info lives elsewhere: nothing to keep out
    exclude = info / "exclude"
    text = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    missing = [line for line in LOCAL_ONLY if line not in text.split()]
    if missing:
        exclude.write_text(text + ("" if text.endswith("\n") or not text else "\n") + "".join(f"{line}\n" for line in missing),
                           encoding="utf-8")


def since_reopened(task: dict, field: str) -> list[dict]:
    """A task review sent back (NEEDS WORK) starts over: only what came after counts."""
    return [x for x in task[field] if x["at"] > task.get("reopened", 0)]


def task_state(task: dict) -> str:
    attempts, qa = since_reopened(task, "attempts"), since_reopened(task, "qa")
    last = attempts[-1] if attempts else None
    if last and last["result"] == "pass" and qa and qa[-1]["result"] == "pass" and qa[-1]["at"] > last["at"]:
        return "done"
    if sum(a["result"] == "fail" for a in attempts) >= MAX_ATTEMPTS and not (last and last["result"] == "pass"):
        return "escalated"
    if last and last["result"] == "pass":
        return "awaiting QA"
    return "in progress" if attempts else "to do"


def find_task(data: dict, task_id: str) -> dict:
    for task in data["tasks"]:
        if task["id"] == task_id.upper():
            return task
    sys.exit(f"ledger: no task {task_id}")


def starts(repo: Path, args: argparse.Namespace) -> dict:
    try:
        return stories.starting_point(repo, args.key, args.from_ref, args.on, args.branch)
    except ValueError as wrong:
        sys.exit(f"ledger: {wrong}")


def read_from(repo: Path, data: dict) -> tuple[str | None, str | None]:
    """Where the story's change starts, and its last commit when its branch isn't the one checked out."""
    if "branch" not in data:
        return find_base(repo), None
    clone = stories.Clone(repo)
    return clone.start(data) or find_base(repo), clone.tip(data) if clone.away(data) else None


def resize(repo: Path, data: dict, args: argparse.Namespace) -> None:
    """The developer's answer about the short path, or the change's own: it never comes back from the full flow."""
    size = data.get("size")
    if not size:
        sys.exit(f"ledger: {data['key']} didn't say what it touches: only a story started with --touches can be small")
    if args.size == "full":
        if not (args.decision or args.why):
            sys.exit("ledger: say why with --why, or the developer's words with --decision")
        if size["size"] != "full":
            data["size"] = {**size, "size": "full", "why": args.why or args.decision, "before": data["tasks"]}
            if data["stage"] != "prepare":
                data["decisions"].append({"from": data["stage"], "to": "prepare", "decision": f"the full flow: {args.why or args.decision}",
                                          "at": tick(data)})
                data.update(stage="prepare", tasks=[])
                data["steps"]["prepare"] = []
            if size.get("full_risk") == "high" and data["risk"] != "high":
                raise_risk(data, f"high by default on the full flow; {args.why or args.decision}")
        return
    if size["size"] == "full":
        sys.exit(f"ledger: {data['key']} is on the full flow ({size['why']}) and never goes back to the short path")
    if not args.decision:
        sys.exit('ledger: the short path is the developer\'s call: add --decision "what they said"')
    found = small_story.of_story(repo, data, *read_from(repo, data))
    if found["forced"]:
        sys.exit(f"ledger: it can't be small: {'; '.join(found['forced'])}")
    data["size"] = {**size, "size": "small", "decision": args.decision,
                    "accepted": sorted({*size.get("accepted", []), *found["asked"]})}
    if data["stage"] == "prepare":
        data["decisions"].append({"from": "prepare", "to": "build", "decision": args.decision, "at": tick(data)})
        data["stage"] = "build"
        data["steps"]["build"] = []
        data["tasks"] = [{"id": "T1", "title": data["title"], "criteria": listed(args.criteria), "attempts": [], "qa": []}]


def listed(text: str | None) -> list[str]:
    return [part.strip() for part in (text or "").split(",") if part.strip()]


def called_by(entries: list[str]) -> dict[str, list[str]]:
    members = {}
    for entry in entries:
        member, found, paths = entry.partition("=")
        if not found:
            sys.exit(f'ledger: "{entry}": write each member as "Visit.Cancel=src/A.cs,src/B.cs", with nothing after = when nobody calls it')
        members[member.strip()] = [p.replace("\\", "/") for p in listed(paths)]
    return members


def raise_risk(data: dict, why: str) -> None:
    data["risk"] = "high"
    data["risk_raised"] = {"why": why, "stage": data["stage"], "at": tick(data)}
    if (data.get("style") or {}).get("why", "").startswith("the default"):
        data["style"] = {"style": "normal", "why": "the default for a high-risk story (raised)"}


def lower(repo: Path, data: dict, args: argparse.Namespace) -> None:
    if not args.decision:
        sys.exit('ledger: only the developer lowers a risk: add --decision "what they said"')
    since, tip = read_from(repo, data)
    files, paths = floor(repo, since, tip)["files"], own_list(repo, since)
    forced = [f"{f} is {why[1]}" for f in files if (why := reason(f, paths))[0] == "forced"]
    if forced:
        sys.exit(f"ledger: this risk can't be lowered: {'; '.join(forced)}")
    data["risk"] = "normal"
    data.pop("risk_raised", None)
    data["risk_lowered"] = {"why": args.why, "decision": args.decision, "stage": data["stage"], "files": files, "at": tick(data)}
    if (data.get("style") or {}).get("why", "").startswith("the default"):
        data["style"] = {"style": "minimal", "why": "the default for a normal-risk story (lowered)"}


def own_branch(repo: Path, data: dict) -> None:
    """A story started before its branch was cut takes the branch it is on once there is one."""
    others = (*stories.BASES, "", (data.get("base") or {}).get("ref"))
    if data.get("branch") in others and "branch" in data:
        data["branch"] = stories.current_branch(repo) or data["branch"]


def tick(data: dict) -> int:
    data["clock"] = data.get("clock", 0) + 1  # no-mutate: the clock only orders events: any start and step keep the order
    return data["clock"]


def run(args: argparse.Namespace) -> int:
    repo = repo_root(Path(args.repo).resolve())
    key = args.key
    if args.command == "start":
        path = ledger_path(repo, key)
        if path.exists():
            sys.exit(f"ledger: {key} is already started; `ledger.py show {key}`")
        branch = stories.current_branch(repo)
        place = {} if branch is None else {"branch": branch}  # a folder with no commits has nowhere to start from
        if args.from_ref or args.on or args.branch:
            place["base"] = starts(repo, args)
        if args.epic:
            place["epic"] = args.epic
        if args.touches:
            place["size"] = {"size": "offered", "touches": [p.replace("\\", "/") for p in listed(args.touches)]}
            if args.request:
                place["size"]["request"] = small_story.risky_words(Path(args.request).read_text(encoding="utf-8-sig"))
            since = (place.get("base") or {}).get("commit") or find_base(repo)
            forced = small_story.of_story(repo, {**place, "title": args.title, "risk": args.risk}, since)["forced"]
            if args.full_risk:
                place["size"]["full_risk"] = args.full_risk
            if forced:
                place["size"].update(size="full", why="; ".join(forced))
                args.risk = args.full_risk or args.risk
        style = {"style": "normal", "why": "the default for a high-risk story"} if args.risk == "high" else \
            {"style": "minimal", "why": "the default: a change to what's there"}
        save(repo, key, {"key": key, "title": args.title, **place, "risk": args.risk, "style": style, "stage": "prepare", "steps": {},
                         "questions": [], "tasks": [], "decisions": [], "verdicts": [], "clock": 0})  # no-mutate: the clock only orders events: any start keeps the order
        exclude_from_git(repo)
        print(f"{key} started in prepare: {path}")
        told = commit_guard.install_hook(repo)
        if told:
            print(told)
        return 0
    data = load(repo, key)
    own_branch(repo, data)
    if args.command == "agent":
        if args.action == "start":
            commit_guard.mark(repo, key, args.name, args.task)
        else:
            commit_guard.unmark(repo, key, args.name)
        return 0
    if args.command == "base":
        data["base"] = starts(repo, args)
        tick(data)
        print(f"{key} {stories.says(data['base'])}, at {data['base']['commit'][:10]}")
    elif args.command == "epic":
        data["epic"] = args.epic
    elif args.command == "step":
        data["steps"].setdefault(data["stage"], [])
        if args.name not in data["steps"][data["stage"]]:
            data["steps"][data["stage"]].append(args.name)
        tick(data)
    elif args.command == "question":
        if args.action == "add":
            qid = f"Q{len(data['questions']) + 1}"
            data["questions"].append({"id": qid, "text": args.text, "answer": None, "at": tick(data)})
            print(qid)
        else:
            q = next((q for q in data["questions"] if q["id"] == args.text.upper()), None)
            if not q or not args.answer:
                sys.exit("ledger: `question KEY answer Q1 --answer \"...\"`")
            q["answer"] = args.answer
    elif args.command == "style":
        data["style"] = {"style": args.style, "why": args.why}
        tick(data)
    elif args.command == "note":
        note = {f: (getattr(args, f) or "").strip() for f in NOTE_FIELDS}
        empty = [f for f, v in note.items() if not v]
        if empty:
            sys.exit(f"ledger: the tech note needs every line; empty: {', '.join(empty)}")
        note["touches"] = [t.strip() for t in note["touches"].split(",") if t.strip()]
        data["note"] = {**note, "at": tick(data)}
    elif args.command == "risk":
        if args.risk == data["risk"]:
            return 0
        if args.risk == "normal":
            lower(repo, data, args)
        else:
            raise_risk(data, args.why)
    elif args.command == "size":
        resize(repo, data, args)
    elif args.command == "callers":
        if bool(args.members) == bool(args.not_checked):
            sys.exit('ledger: name each member and who calls it, or --not-checked "why"')
        data["callers"] = {"members": called_by(args.members), "not_checked": args.not_checked, "at": tick(data)}
    elif args.command == "api":
        data["api"] = {"changes": args.answer == "changes", "why": args.why}
        tick(data)
    elif args.command == "stage":
        if not args.decision:
            sys.exit("ledger: a stage moves on the developer's answer: add --decision \"what they said\"")
        if args.to == "build" and data["stage"] == "review":
            last = data["verdicts"][-1] if data["verdicts"] else {}
            for t in data["tasks"]:
                if t["id"] in last.get("tasks", []):
                    t["reopened"] = tick(data)
        data["decisions"].append({"from": data["stage"], "to": args.to, "decision": args.decision, "at": tick(data)})
        data["stage"] = args.to
        data["steps"][args.to] = []
    elif args.command == "task":
        if args.action == "add":
            if any(t["id"] == args.id.upper() for t in data["tasks"]):
                sys.exit(f"ledger: {args.id} is already there")
            data["tasks"].append({"id": args.id.upper(), "title": args.text or "", "criteria":
                                  listed(args.criteria),
                                  "attempts": [], "qa": []})
        else:
            task = find_task(data, args.id)
            if args.result not in ("pass", "fail") or not args.evidence:
                sys.exit("ledger: --result pass|fail and --evidence are required")
            if args.action == "attempt":
                if task_state(task) == "escalated":
                    sys.exit(f"ledger: {task['id']} failed {MAX_ATTEMPTS} times: `ledger.py escalation {key} {task['id']}`"
                             " and ask the developer, don't try again")
                task["attempts"].append({"result": args.result, "evidence": args.evidence, "at": tick(data)})
            else:
                task["qa"].append({"result": args.result, "evidence": args.evidence, "at": tick(data)})
                if args.result == "fail":
                    task["attempts"].append({"result": "fail", "evidence": f"QA: {args.evidence}", "at": tick(data),
                                             "from_qa": True})  # no-mutate: a marker for people reading the ledger; no code reads it
    elif args.command == "verdict":
        if args.verdict not in VERDICTS:
            sys.exit(f"ledger: the verdict is one of {', '.join(VERDICTS)}")
        tasks = [t.strip().upper() for t in (args.tasks or "").split(",") if t.strip()]
        data["verdicts"].append({"verdict": args.verdict, "tasks": tasks, "evidence": args.evidence, "at": tick(data)})
    elif args.command == "show":
        view = {**data, "tasks": [{**t, "state": task_state(t)} for t in data["tasks"]]}
        if args.json:
            print(json.dumps(view, ensure_ascii=False, indent=1))  # no-mutate: the same JSON once parsed
        else:
            style = (data.get("style") or {}).get("style", "normal")
            print(f"{key}: {data['title']} | stage {data['stage']} | risk {data['risk']} | style {style}")
            if data.get("base"):
                print(f"  {stories.says(data['base'])}, at {data['base']['commit'][:10]}")
            if data.get("note"):
                n = data["note"]
                print(f"  note: {n['approach']} | touches {', '.join(n['touches'])} | risks: {n['risks']} | "
                      f"won't: {n['wont']} | proof: {n['proof']}")
            if data.get("risk_raised"):
                print(f"  risk raised in {data['risk_raised']['stage']}: {data['risk_raised']['why']}")
            if data.get("risk_lowered"):
                low = data["risk_lowered"]
                print(f"  risk lowered in {low['stage']}: {low['why']} ({low['decision']})")
            if data.get("size"):
                size = data["size"]
                print(f"  size {size['size']}: {size.get('why') or size.get('decision') or 'waiting for the developer'}")
            for t in view["tasks"]:
                print(f"  {t['id']} {t['state']}: {t['title']} ({', '.join(t['criteria'])}), {len(t['attempts'])} attempts")
            for q in data["questions"]:
                print(f"  {q['id']} {'answered' if q['answer'] else 'open'}: {q['text']}")
            for r in data.get("rulings", []):
                print(f"  {r['id']} ruling: {r['text']} (why: {r['why']}; if wrong: {r['cost']})")
            if data.get("deferred"):
                print(f"  {len(data['deferred'])} finding(s) left for later: `ledger.py mr-notes {key}`")
        return 0
    elif args.command == "escalation":
        task = find_task(data, args.id)
        print(escalation(data, task))
        return 0
    elif args.command == "ruling":
        rulings = data.setdefault("rulings", [])
        rid = f"R{len(rulings) + 1}"
        rulings.append({"id": rid, "text": args.text, "why": args.why, "cost": args.cost, "stage": data["stage"],
                        "at": tick(data)})
        print(rid)
    elif args.command == "defer":
        deferred = data.setdefault("deferred", [])
        entry = {"text": args.text, "severity": args.severity, "where": args.where, "task": (args.task or "").upper() or None}
        if not any((d["text"], d["where"]) == (entry["text"], entry["where"]) for d in deferred):
            deferred.append({**entry, "at": tick(data)})
    elif args.command == "mr-notes":
        print(mr_notes(data))
        return 0
    save(repo, key, data)
    return 0


def mr_notes(data: dict) -> str:
    """What the MR description carries from the ledger: the calls made outside the story, and what was left."""
    rulings, deferred, note = data.get("rulings", []), data.get("deferred", []), data.get("note")
    out = []
    if note:
        out += ["## The plan", "", f"- {note['approach']}", f"- Won't: {note['wont']}", f"- Proof: {note['proof']}", ""]
    if not rulings and not deferred:
        return "\n".join(out + ["Nothing decided outside the story, nothing left for later."])
    if rulings:
        out += ["## Decided while building", ""]
        out += [f"- {r['text']}: {r['why']}. If wrong: {r['cost']}" for r in rulings]
    if deferred:
        out += ([""] if out else []) + ["## Left for later", ""]
        for d in deferred:
            where = ", ".join(x for x in (d.get("where"), d.get("task")) if x)
            out.append(f"- ({d['severity']}) {d['text']}" + (f" ({where})" if where else ""))
    return "\n".join(out)


def escalation(data: dict, task: dict) -> str:
    tried = "\n".join(f"{n}. {a['evidence']}" for n, a in enumerate(since_reopened(task, "attempts"), 1))
    return (f"# {data['key']} {task['id']}: stopped after {MAX_ATTEMPTS} failed attempts\n\n"
            f"Task: {task['title']} ({', '.join(task['criteria']) or 'no criteria named'})\n\n"
            f"## Tried\n{tried}\n\n"
            "## What I think blocks it\n<one paragraph: the hypothesis the three attempts point to, with the evidence>\n\n"
            "## What I need from you\n<the decision or the fact that unblocks it: a question for the BA, a design call, access>\n")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])  # no-mutate: help text
    p.add_argument("--repo", default=".")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("start"); s.add_argument("key"); s.add_argument("--title", required=True)
    s.add_argument("--risk", choices=("normal", "high"), default="normal")
    s.add_argument("--epic"); s.add_argument("--touches")
    s.add_argument("--request", help="the file with the story's text, for its high-risk words")
    s.add_argument("--full-risk", choices=("normal", "high"))
    b = sub.add_parser("base"); b.add_argument("key")
    for place in (s, b):
        place.add_argument("--from", dest="from_ref", metavar="REF"); place.add_argument("--on", metavar="KEY")
        place.add_argument("--branch", help="the branch of the story it sits on, when its ledger isn't here")
    s = sub.add_parser("epic"); s.add_argument("key"); s.add_argument("epic")
    s = sub.add_parser("step"); s.add_argument("key"); s.add_argument("name")
    s = sub.add_parser("question"); s.add_argument("key"); s.add_argument("action", choices=("add", "answer"))
    s.add_argument("text"); s.add_argument("--answer")
    s = sub.add_parser("style"); s.add_argument("key"); s.add_argument("style", choices=("minimal", "normal"))
    s.add_argument("--why", required=True)
    s = sub.add_parser("note"); s.add_argument("key")
    for field in NOTE_FIELDS:
        s.add_argument(f"--{field}", required=True)
    s = sub.add_parser("risk"); s.add_argument("key"); s.add_argument("risk", choices=("normal", "high"))
    s.add_argument("--why", required=True); s.add_argument("--decision")
    s = sub.add_parser("size"); s.add_argument("key"); s.add_argument("size", choices=("small", "full"))
    s.add_argument("--decision"); s.add_argument("--why"); s.add_argument("--criteria")
    s = sub.add_parser("callers"); s.add_argument("key"); s.add_argument("members", nargs="*"); s.add_argument("--not-checked")
    s = sub.add_parser("api"); s.add_argument("key"); s.add_argument("answer", choices=("changes", "none"))
    s.add_argument("--why", required=True)
    s = sub.add_parser("stage"); s.add_argument("key"); s.add_argument("to", choices=STAGES); s.add_argument("--decision")
    s = sub.add_parser("task"); s.add_argument("key"); s.add_argument("action", choices=("add", "attempt", "qa"))
    s.add_argument("id"); s.add_argument("text", nargs="?"); s.add_argument("--criteria")
    s.add_argument("--result"); s.add_argument("--evidence")
    s = sub.add_parser("verdict"); s.add_argument("key"); s.add_argument("verdict"); s.add_argument("--tasks")
    s.add_argument("--evidence", required=True)
    s = sub.add_parser("show"); s.add_argument("key"); s.add_argument("--json", action="store_true")
    s = sub.add_parser("escalation"); s.add_argument("key"); s.add_argument("id")
    s = sub.add_parser("ruling"); s.add_argument("key"); s.add_argument("text")
    s.add_argument("--why", required=True); s.add_argument("--cost", required=True, help="what it costs if the call is wrong")
    s = sub.add_parser("defer"); s.add_argument("key"); s.add_argument("text")
    s.add_argument("--severity", required=True, choices=("should", "nit", "non-blocking")); s.add_argument("--where")
    s.add_argument("--task")
    s = sub.add_parser("mr-notes"); s.add_argument("key")
    s = sub.add_parser("agent"); s.add_argument("key"); s.add_argument("action", choices=("start", "done"))
    s.add_argument("name"); s.add_argument("--task")
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
