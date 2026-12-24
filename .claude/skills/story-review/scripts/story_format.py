#!/usr/bin/env python3
"""Checks a story draft's format before anyone reads it, and before anything is made from it.

    story_format.py draft.md [--format FILE] [--json]

The draft is Markdown, one heading per item: `## Epic: ...`, `### Story: ...`, and under a story its steps,
`#### Sub-task: ...` (or `Task: ...`). A `Fields:` line above the draft holds what isn't part of the text, for
the reviewer; the same line under a story's heading is for that story alone:

    Fields: Criteria: Gherkin | Fix version: 2.4

It refuses (exit 1), each with its line:
- `[BE]` on any title or step, and any tag on an epic's or a story's title;
- a story with no acceptance criteria;
- criteria that aren't bullets, unless the fields choose `Criteria: Gherkin`; and bullets when they do;
- an "As a ..., I want ..." sentence, unless the fields choose `Sentence: As a`;
- what the team's own format adds.

A team's format is `story-format.md`, beside the installed harness's skills (`~/.claude`) or in a layer's own
folder one level down (`~/.claude/<layer id>/`); --format names another. It says how the team writes in its own
words, and holds the rules this script reads in one block (every key can be left out):

    ```story-format
    steps: Task                       # what a story's steps are: Sub-task (the default) or Task
    step tag: [API]                   # every step's title starts with it (default: none)
    story fields: Component, Release  # the fields a story can't go without
    choices: Criteria                 # what a developer may choose in the fields (default: Criteria, Sentence)
    ```

Exit 0: the draft follows the format. Exit 2: the draft or the team's format can't be read.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HARNESS = Path(__file__).resolve().parents[3]
FORMAT_NAME = "story-format.md"
CHOICES = {"Criteria": "Gherkin", "Sentence": "As a"}
DEFAULTS = {"steps": "Sub-task", "step tag": "", "story fields": "", "choices": ", ".join(CHOICES)}

ITEM = re.compile(r"#+\s*(Epic|Story|Task|Sub-task):\s*(.*)", re.I)
FIELDS = re.compile(r"\**Fields:\**\s*(.*)", re.I)
SECTION = re.compile(r"#+\s|\*\*[^*]+\*\*:?$")
CRITERIA = re.compile(r"[#*\s]*(?:Acceptance criteria|معايير القبول)[:*\s]*$", re.I)
SUB_TASKS = re.compile(r"[#*\s]*Sub-tasks[:*\s]*$", re.I)
OLD_TAG = re.compile(r"[#*\s-]*(?:(?:Epic|Story|Task|Sub-task):\s*)?\[BE\]", re.I)
BULLET = re.compile(r"[-*]\s+\S")
GHERKIN = re.compile(r"(?:Scenario(?: Outline)?:|(?:Given|When|Then)\s)")
AS_A = re.compile(r"\bAs an?\b[^.]*?\bI want\b")


def team_rules(team: str | None) -> dict:
    """The rules in the team format's block, over the defaults. A rule this script can't follow is an error."""
    if team is None:
        return DEFAULTS
    block = re.search(r"^```story-format\n(.*?)^```", team, re.S | re.M)
    if not block:
        raise ValueError("it has no ```story-format block")
    rules = dict(DEFAULTS)
    for line in block.group(1).splitlines():
        key, _, value = (part.strip() for part in re.sub(r"(?:^|\s)#.*", "", line).partition(":"))
        if key and key not in DEFAULTS:
            raise ValueError(f"unknown rule: {key} (the rules are {', '.join(DEFAULTS)})")
        rules.update({key: value} if key else {})
    if rules["steps"] not in ("Task", "Sub-task"):
        raise ValueError(f"steps is Task or Sub-task, not {rules['steps']}")
    for choice in names(rules["choices"]):
        if choice not in CHOICES:
            raise ValueError(f"unknown choice: {choice} (the choices are {', '.join(CHOICES)})")
    return rules


def names(value: str) -> list[str]:
    return [name.strip() for name in value.split(",") if name.strip()]


def read_items(draft: str) -> tuple[list[dict], list[tuple]]:
    """The draft's items, each with its own lines, and the fields above the first one."""
    items: list[dict] = []
    above: list[tuple] = []
    fenced = False
    for number, raw in enumerate(draft.splitlines(), 1):
        line = raw.strip()
        if line.startswith("```"):
            fenced = not fenced
            continue
        heading = None if fenced else ITEM.fullmatch(line)
        fields = None if fenced else FIELDS.fullmatch(line)
        if heading:
            items.append({"kind": heading[1].capitalize(), "title": heading[2], "line": number, "lines": [], "fields": []})
        elif fields:
            pairs = (pair.partition(":") for pair in fields[1].split("|"))
            (items[-1]["fields"] if items else above).extend((k.strip(), v.strip(), number) for k, _, v in pairs)
        elif items and line:
            items[-1]["lines"].append((number, line, fenced))
    return items, above


def criteria_problems(item: dict, gherkin: bool) -> list[tuple]:
    start = next((i for i, (_, line, _) in enumerate(item["lines"]) if CRITERIA.fullmatch(line)), None)
    if start is None:
        return [(item["line"], "no acceptance criteria: the story has no such section")]
    written = []
    for number, line, fenced in item["lines"][start + 1:]:
        if SECTION.match(line) and not fenced:
            break
        written.append((number, line))
    if not written:
        return [(item["lines"][start][0], "no acceptance criteria under the heading")]
    if gherkin:
        bullets = [n for n, line in written if BULLET.match(line)]
        steps = [n for n, line in written if GHERKIN.match(line)]
        wrong = bullets or ([] if steps else [written[0][0]])
        return [(wrong[0], "the fields choose Gherkin, and these criteria aren't: write scenarios, or take the choice out")] if wrong else []
    first, line = written[0]
    if any(GHERKIN.match(line) for _, line in written):
        return [(first, "criteria are bullets: Gherkin only when the fields say `Criteria: Gherkin`")]
    return [] if BULLET.match(line) else [(first, "criteria are bullets, one per case")]


def check(draft: str, team: str | None = None) -> list[dict]:
    """The draft's problems, in order: [{"line": 12, "problem": "..."}]. ValueError: a team format it can't follow."""
    rules = team_rules(team)
    items, above = read_items(draft)
    offered = names(rules["choices"])
    found: list[tuple] = []

    for key, value, number in above + [field for item in items for field in item["fields"]]:
        if key in CHOICES and key not in offered:
            found.append((number, f"{key} isn't a choice in the team's format"))
        elif key in CHOICES and value != CHOICES[key]:
            found.append((number, f"{key} can only be {CHOICES[key]}; leave it out for the default"))

    for number, raw in enumerate(draft.splitlines(), 1):
        if SUB_TASKS.fullmatch(raw) and rules["steps"] == "Task":
            found.append((number, "a story's steps are Tasks in the team's format, not Sub-tasks"))

    for item in items:
        fields = {key: value for key, value, _ in above + item["fields"]}
        found += [(n, "[BE] is the old tag: take it out") for n, line, fenced in item["lines"] if OLD_TAG.match(line) and not fenced]
        if item["kind"] in ("Epic", "Story"):
            if re.match(r"\[[^\]]+\]", item["title"]):
                found.append((item["line"], f"no tag on the title of {'an epic' if item['kind'] == 'Epic' else 'a story'}"))
        elif item["kind"] != rules["steps"]:
            found.append((item["line"], f"a story's steps are {rules['steps']}s here, not {item['kind']}s"))
        elif rules["step tag"] and not item["title"].startswith(rules["step tag"] + " "):
            found.append((item["line"], f"a {rules['steps']}'s title starts with {rules['step tag']}"))
        elif not rules["step tag"] and OLD_TAG.match(item["title"]):
            found.append((item["line"], "[BE] is the old tag: take it out"))
        if item["kind"] == "Story":
            missing = [name for name in names(rules["story fields"]) if not fields.get(name)]
            if missing:
                found.append((item["line"], f"the story's fields need {', '.join(missing)}"))
            found += criteria_problems(item, fields.get("Criteria") == CHOICES["Criteria"])
        text = "\n".join(line.replace("*", "") for _, line, _ in item["lines"])
        sentence = AS_A.search(text)
        if sentence and not fields.get("Sentence"):
            found.append((item["lines"][text[:sentence.start()].count("\n")][0],
                          "no \"As a ..., I want ...\" sentence: only when the fields say `Sentence: As a`"))

    if not any(item["kind"] == "Story" for item in items):
        found.append((1, "no story: a story starts with a heading, `### Story: ...`"))
    return [{"line": line, "problem": problem} for line, problem in sorted(found)]


def team_format(harness: Path = HARNESS) -> Path | None:
    """The installed team format: the developer's own, or else a layer's."""
    places = (harness / FORMAT_NAME, *sorted(harness.glob(f"*/{FORMAT_NAME}")))
    return next((place for place in places if place.is_file()), None)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])  # no-mutate: help text
    p.add_argument("draft")
    p.add_argument("--format", help="the team's format (default: the installed one, if there is one)")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    team = Path(a.format) if a.format else team_format()
    try:
        draft = read(Path(a.draft))
        problems = check(draft, read(team) if team else None)
    except (OSError, UnicodeDecodeError) as unread:
        print(f"can't read it: {unread}", file=sys.stderr)
        return 2
    except ValueError as wrong:
        print(f"{team}: {wrong}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps({"draft": a.draft, "format": str(team) if team else None, "problems": problems}, ensure_ascii=False))  # no-mutate: the same JSON once parsed
    else:
        lines = draft.splitlines() or [""]
        for found in problems:
            print(f"{a.draft}:{found['line']}: {found['problem']}\n    {lines[found['line'] - 1].strip()}")
        print(f"{len(problems)} problem(s)" if problems else f"the draft follows {team or 'the default format'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
