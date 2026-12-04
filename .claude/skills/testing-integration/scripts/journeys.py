#!/usr/bin/env python3
"""A service's end-to-end journeys, named in one file, and the ones quarantined while their cause is found.

The file (`tests/journeys.txt` by default) has one journey per line:

    cancel-visit-refund | CrossServiceTests.Story_APatientCancels... | POST /visits/{id}/cancel -> GET /visits/{id}/refunds (refunds)

the journey's name, its test, and what it writes and where the result is read back. The read side is a GET
on the endpoint that shows it, or `db: <why no endpoint shows it>` (rules/testing.md). A journey that keeps
failing for a reason outside the change is quarantined, never deleted or skipped in silence:

    ... | ... | ...  # quarantined: <cause>, <issue>, since 2026-12-05

A quarantined journey still runs, in its own step that doesn't fail the build, and its quarantine ends:
after --max-days (14) `check` fails until it is fixed or taken out.

    python journeys.py check  [--file tests/journeys.txt] [--tests tests] [--today YYYY-MM-DD] [--max-days 14]
    python journeys.py filter [--file ...] [--quarantined]
    python journeys.py list   [--file ...]

`check` exits 1 and names each problem. `filter` prints the `dotnet test --filter` that leaves the
quarantined journeys out (or, with --quarantined, takes only them); it prints nothing when there are none.
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

DEFAULT_FILE = Path("tests") / "journeys.txt"
NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
QUARANTINE = re.compile(r"#\s*quarantined:\s*(?P<rest>.*)$", re.I)
SINCE = re.compile(r"\bsince\s+(?P<day>\d{4}-\d{2}-\d{2})\s*$", re.I)
ISSUE = re.compile(r"(?:#\d+|\b[A-Z][A-Z0-9]+-\d+\b|https?://\S+)")
READ_BACK = re.compile(r"^(?:GET\s+/\S*|db:\s*\S.*)", re.I)
TEST_PART = re.compile(r"^[A-Za-z_][\w.]*$")


@dataclass
class Journey:
    line: int
    name: str
    test: str
    flow: str
    quarantine: str | None = None  # the text after "quarantined:", or None


def parse(text: str) -> tuple[list[Journey], list[str]]:
    journeys: list[Journey] = []
    problems: list[str] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        quarantine = None
        found = QUARANTINE.search(line)
        if found:
            quarantine = found.group("rest").strip()
            line = line[:found.start()].rstrip()
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 3 or not all(parts):
            problems.append(f"line {number}: expected 'name | test | write -> read back', got {raw.strip()!r}")
            continue
        journeys.append(Journey(number, parts[0], parts[1], parts[2], quarantine))
    return journeys, problems


def check(journeys: list[Journey], test_sources: str, today: date, max_days: int) -> list[str]:
    problems: list[str] = []
    seen_names: dict[str, int] = {}
    seen_tests: dict[str, int] = {}
    for j in journeys:
        where = f"line {j.line} ({j.name})"
        if not NAME.match(j.name):
            problems.append(f"{where}: a name is lowercase words joined by '-'")
        if j.name in seen_names:
            problems.append(f"{where}: the name is already on line {seen_names[j.name]}")
        seen_names.setdefault(j.name, j.line)
        if j.test in seen_tests:
            problems.append(f"{where}: the test is already on line {seen_tests[j.test]}")
        seen_tests.setdefault(j.test, j.line)
        if not TEST_PART.match(j.test):
            problems.append(f"{where}: the test is a name like Class.Method, got {j.test!r}")
        elif not defined(method_of(j.test), test_sources):
            problems.append(f"{where}: no test method {method_of(j.test)!r} under the tests folder (renamed or removed?)")
        if "->" not in j.flow:
            problems.append(f"{where}: say what it writes and where it reads the result back: 'POST /x -> GET /x/{{id}}'")
        else:
            write, read = (s.strip() for s in j.flow.split("->", 1))
            if not write:
                problems.append(f"{where}: nothing before '->': what does the journey write?")
            if not READ_BACK.match(read):
                problems.append(f"{where}: the result is read back with a GET on the endpoint that shows it, "
                                f"or 'db: <why no endpoint shows it>'; got {read!r}")
        if j.quarantine is not None:
            problems += quarantine_problems(j, where, today, max_days)
    return problems


def quarantine_problems(j: Journey, where: str, today: date, max_days: int) -> list[str]:
    text = j.quarantine or ""
    since = SINCE.search(text)
    cause = text[:since.start()] if since else text
    cause = ISSUE.sub("", cause).strip(" ,;")
    problems = []
    if not cause:
        problems.append(f"{where}: a quarantine says the cause it suspects")
    if not ISSUE.search(text):
        problems.append(f"{where}: a quarantine names its issue (#123, KEY-123 or a link)")
    if not since:
        problems.append(f"{where}: a quarantine ends with 'since YYYY-MM-DD'")
        return problems
    try:
        start = date.fromisoformat(since.group("day"))
    except ValueError:
        return problems + [f"{where}: {since.group('day')!r} isn't a date"]
    days = (today - start).days
    if days > max_days:
        problems.append(f"{where}: quarantined {days} days (more than {max_days}): fix its cause or take the journey out")
    return problems


def method_of(test: str) -> str:
    return test.rsplit(".", 1)[-1]


def defined(method: str, sources: str) -> bool:
    return re.search(rf"\b(?:Task|void|ValueTask)\s+{re.escape(method)}\s*\(", sources) is not None


def read_sources(folder: Path) -> str:
    texts = []
    for path in sorted(folder.rglob("*.cs")):
        if any(part in ("bin", "obj") for part in path.parts):
            continue
        try:
            texts.append(path.read_text(encoding="utf-8-sig", errors="replace"))
        except OSError:
            continue
    return "\n".join(texts)


def dotnet_filter(journeys: list[Journey], quarantined: bool) -> str:
    held = [j.test for j in journeys if j.quarantine is not None]
    if quarantined:
        return "|".join(f"FullyQualifiedName~{t}" for t in held)
    return "&".join(f"FullyQualifiedName!~{t}" for t in held)


def read_file(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig") if path.exists() else ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "filter", "list"):
        p = sub.add_parser(name)
        p.add_argument("--file", type=Path, default=DEFAULT_FILE)
        if name == "check":
            p.add_argument("--tests", type=Path, default=Path("tests"))
            p.add_argument("--today", type=date.fromisoformat, default=None)
            p.add_argument("--max-days", type=int, default=14)
        if name == "filter":
            p.add_argument("--quarantined", action="store_true")
    args = parser.parse_args(argv)

    if not args.file.exists():
        print(f"no journeys file at {args.file}", file=sys.stderr)
        return 1 if args.command == "check" else 0
    journeys, problems = parse(read_file(args.file))

    if args.command == "filter":
        print(dotnet_filter(journeys, args.quarantined))
        return 0
    if args.command == "list":
        for j in journeys:
            state = f"QUARANTINED ({j.quarantine})" if j.quarantine is not None else "runs"
            print(f"{j.name}: {j.flow} [{j.test}] {state}")
        return 0

    problems += check(journeys, read_sources(args.tests), args.today or date.today(), args.max_days)
    if not journeys and not problems:
        problems.append(f"{args.file} names no journey: every change with behaviour has one (rules/testing.md)")
    for problem in problems:
        print(f"{args.file}: {problem}")
    if not problems:
        held = sum(j.quarantine is not None for j in journeys)
        print(f"{len(journeys)} journeys, {held} quarantined")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
