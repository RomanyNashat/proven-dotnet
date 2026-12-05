#!/usr/bin/env python3
"""Before the work is handed over: every member the branch changed has a reason, and the rest is a follow-up.

    python scope_check.py list [--since REF] [--repo DIR]
    python scope_check.py check scope.md [--story story.md] [--also abuse.md] [--since REF] [--repo DIR]

`list` prints a line to fill for each member changed since REF (default origin/main), tests left out, the
same members `changed_members.py` finds. scope.md keeps one line per member:

    - src/Clinic/Desk.cs Request: AC1, EC1
    - src/Clinic/Desk.cs Move: follow-up: name the argument

`check` fails when a changed member has no line or a line with no reason, when a line names a criterion,
edge or abuse case the story doesn't have, or when a member marked `follow-up` is still changed: a
follow-up is taken out of this change and reported, not carried along in the MR. On success it prints the
follow-ups to report in the hand-over. A reason that names no story id is fine without --story (a bug fix
with no story): `needed by Request` or the bug's own words.

`--style minimal` (the story's build style, from its ledger): the least structure that does the job. An
interface the branch adds with one implementation needs its reason for being an interface, written
`- src/Clinic/SlotStore.cs ISlotStore: interface: <why a second implementation or a seam is needed>`.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # no-mutate: sys.path order: the folder is searched either way
from changed_members import TYPE, changed, is_test_file, members  # noqa: E402

LINE = re.compile(r"^\s*[-*]\s+(?P<file>\S+)\s+(?P<member>~?\w+)\s*:\s*(?P<reason>.*?)\s*$")
STORY_ID = re.compile(r"^\s*(?:[-*]\s*)?(?:\*\*)?(?P<id>(?:AC|EC|AB)\d+)\b")
NAMED_ID = re.compile(r"\b(?:AC|EC|AB)\d+\b")
FOLLOW_UP = re.compile(r"^follow-up\s*:\s*(?P<what>.*)$", re.IGNORECASE)
INTERFACE_REASON = re.compile(r"^interface\s*:\s*\S", re.IGNORECASE)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")


def changed_members(repo: Path, since: str) -> list[tuple[str, str]]:
    top, lines = changed(repo, since)
    found = []
    for path, nums in sorted(lines.items()):
        if is_test_file(path) or not (top / path).is_file():
            continue
        found += [(path, m["member"]) for m in members((top / path).read_text(encoding="utf-8-sig", errors="replace"), nums)]
    return found


def scope_lines(path: Path) -> dict[tuple[str, str], str]:
    rows = {}
    for line in read(path).split("\n"):
        m = LINE.match(line)
        if m:
            rows[(m["file"].replace("\\", "/").removeprefix("./"), m["member"])] = m["reason"]
    return rows


def story_ids(paths: list[Path]) -> set[str]:
    return {m["id"] for p in paths for line in read(p).split("\n") if (m := STORY_ID.match(line))}


def new_interfaces(repo: Path, since: str) -> list[tuple[str, str, list[str]]]:
    """Interfaces declared on lines the branch added, with the types in the repo that implement them."""
    top, lines = changed(repo, since)
    found = []
    for file, numbers in lines.items():
        if not file.endswith(".cs") or is_test_file(file) or not (top / file).exists():
            continue
        text = read(top / file).split("\n")
        for n in sorted(numbers):
            if n <= len(text) and (m := TYPE.match(text[n - 1])) and re.search(r"\binterface\b", text[n - 1]):
                found.append((file, m["name"]))
    if not found:
        return []
    sources = [read(f) for f in top.rglob("*.cs") if not is_test_file(f.relative_to(top).as_posix())
               and not {"bin", "obj"} & set(f.relative_to(top).parts)]
    result = []
    for file, name in found:
        implements = re.compile(rf"\b(?:class|record|struct)\s+(?P<impl>\w+)[^{{;]*:[^{{;]*\b{name}\b")
        result.append((file, name, sorted({m["impl"] for src in sources for m in implements.finditer(src)})))
    return result


def check(scope: Path, story: list[Path], repo: Path, since: str, style: str = "normal") -> int:
    changes = changed_members(repo, since)
    rows = scope_lines(scope)
    known = story_ids(story) if story else None
    problems, follow_ups = [], []
    for (file, member), reason in rows.items():
        if m := FOLLOW_UP.match(reason):
            follow_ups.append(f"{file} {member}: {m['what']}")
            if (file, member) in changes:
                problems.append(f"{file} {member} is a follow-up but still changed: take it out of this change")
        elif known is not None:
            for unknown in sorted(set(NAMED_ID.findall(reason)) - known):
                problems.append(f"{file} {member} names {unknown}, which the story doesn't have")
    for file, member in changes:
        reason = rows.get((file, member))
        if not reason:
            problems.append(f"{file} {member} changed with no reason: name the criterion it serves, or take it "
                            f"out and list it as a follow-up")
        elif known is not None and not FOLLOW_UP.match(reason) and not NAMED_ID.search(reason):
            problems.append(f"{file} {member}: the reason names no criterion of the story ({reason})")
    if style == "minimal":
        for file, name, impls in new_interfaces(repo, since):
            if len(impls) <= 1 and not INTERFACE_REASON.match(rows.get((file, name), "")):
                one = f"one implementation ({impls[0]})" if impls else "no implementation"
                problems.append(f"{file} {name}: a minimal build added {name}, and {name} has {one}. Use the class, "
                                f"or say why it's an interface: `- {file} {name}: interface: <why>`")
    for p in problems:
        print(f"  {p}")
    if problems:
        print(f"Scope check: {len(problems)} to settle before the hand-over.")
        return 1
    print(f"Scope check: {len(changes)} changed members, each with a reason.")
    if follow_ups:
        print("Follow-ups to report: " + "; ".join(follow_ups))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])  # no-mutate: help text
    sub = p.add_subparsers(dest="action", required=True)
    for name in ("list", "check"):
        s = sub.add_parser(name)
        s.add_argument("--since", default="origin/main")
        s.add_argument("--repo", type=Path, default=Path("."))
    c = sub.choices["check"]
    c.add_argument("scope", type=Path)
    c.add_argument("--story", type=Path)
    c.add_argument("--also", type=Path, action="append", default=[])
    c.add_argument("--style", choices=("normal", "minimal"), default="normal", help="the story's build style (its ledger)")
    a = p.parse_args(argv)
    if a.action == "list":
        for file, member in changed_members(a.repo, a.since):
            print(f"- {file} {member}: ")
        return 0
    return check(a.scope, [x for x in [a.story, *a.also] if x], a.repo, a.since, a.style)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
