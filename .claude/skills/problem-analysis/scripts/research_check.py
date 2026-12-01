#!/usr/bin/env python3
"""Checks a research write-up behind a decision: every figure has a source, every source says its weight,
and the write-up says what wasn't found and what the search covered.

    python research_check.py research.md

A figure is a number in the text: `15 times`, `264 skills`, `0.02`. Dates (2026-12-01), versions (0.3.66),
ids (TM12, AC1, #134), citations and code blocks are not. A line with a figure cites `[n]`. The sources sit
under `## Sources`, one a line, each with its weight in brackets:

    [1] (official) How we built our multi-agent research system — https://...
    [2] (measured) tests/evals/listing-budget/probe.sh 0.02 on Claude Code 2.1.333

Weights: official, primary, study, measured, secondary, vendor, forum. A figure is traced to where it was
first published or measured, not to a page that repeats it. `## Not found` and `## What the search covered`
are required and not empty, so a reader knows where the gaps are.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

WEIGHTS = ("official", "primary", "study", "measured", "secondary", "vendor", "forum")
SOURCE = re.compile(r"^\s*\[(?P<n>\d+)\]\s*(?:\((?P<weight>[a-z]+)\))?")
CITE = re.compile(r"\[(\d+)\]")
NOT_FIGURES = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:T[\d:.]+Z?)?"   # dates
    r"|\bv?\d+\.\d+\.\d+(?:\.\d+)?\b"     # versions
    r"|\b[A-Z]{1,6}-?\d+\b"               # ids: TM12, AC1, PROJ-123
    r"|#\d+"                              # PRs and issues
    r"|\[\d+\]"                           # citations
    r"|`[^`]*`")                          # inline code
FIGURE = re.compile(r"\d")
REQUIRED = ("Not found", "What the search covered")


def sections(lines: list[str]) -> dict[str, list[tuple[int, str]]]:
    found: dict[str, list[tuple[int, str]]] = {"": []}
    current, in_code = "", False
    for number, line in enumerate(lines, 1):
        if line.lstrip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if line.startswith("## "):
            current = line[3:].strip()
            found[current] = []
        elif not line.startswith("# "):
            found[current].append((number, line))
    return found


def check(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").split("\n")
    parts = sections(lines)
    problems, cited = [], set()
    sources: dict[str, str | None] = {}
    for _, line in parts.get("Sources", []):
        if m := SOURCE.match(line):
            sources[m["n"]] = m["weight"]
    for name, body in parts.items():
        if name == "Sources":
            continue
        for number, line in body:
            refs = set(CITE.findall(line))
            cited |= refs
            if name in REQUIRED:
                continue
            if FIGURE.search(NOT_FIGURES.sub("", line)) and not refs:
                problems.append(f"line {number}: a figure with no source: {line.strip()[:100]}")
    for n in sorted(cited - set(sources), key=int):
        problems.append(f"[{n}] has no source under ## Sources")
    for n, weight in sorted(sources.items(), key=lambda s: int(s[0])):
        if weight not in WEIGHTS:
            problems.append(f"[{n}] doesn't say its weight: ({' | '.join(WEIGHTS)}) after the number")
        if n not in cited:
            problems.append(f"[{n}] is cited nowhere: cite it, or drop it")
    if not sources:
        problems.append("no ## Sources section with numbered sources")
    for name in REQUIRED:
        if not any(line.strip() for _, line in parts.get(name, [])):
            problems.append(f"no \"{name}\" section, or it is empty")
    return problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__)
        return 2
    problems = check(Path(args[0]))
    for p in problems:
        print(f"  {p}")
    if problems:
        print(f"Research check: {len(problems)} to fix.")
        return 1
    count = len({m["n"] for line in Path(args[0]).read_text(encoding="utf-8-sig").splitlines() if (m := SOURCE.match(line))})
    print(f"Research check: every figure traced, {count} sources, each with its weight.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
