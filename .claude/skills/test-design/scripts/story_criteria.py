#!/usr/bin/env python3
"""Counts the acceptance criteria a story has that carry no number.

A ticket's criteria are bullets or Gherkin scenarios, with no numbers. The build traces each one by its number,
from `story.md`: `- AC1: ...` for a bullet, an `AC1: ...` line above each scenario. plan_check.py and
trace_matrix.py ask this module, so that a story with unnumbered criteria is told so, and one left without a
number isn't skipped in silence.
"""
from __future__ import annotations

import re

HEADING = re.compile(r"[#*\s]*(?:Acceptance criteria|معايير القبول)[:*\s]*", re.I)
NEXT_SECTION = re.compile(r"#+\s|\*\*[^*]+\*\*:?$")
BULLET = re.compile(r"[-*+]\s+\S|\d+[.)]\s+\S")
LEAD = r"(?:[-*+]\s+|\d+[.)]\s+)?\**\s*"
NUMBERED = re.compile(LEAD + r"(AC|EC|AB)\d+\b")
SCENARIO = re.compile(LEAD + r"Scenario(?: Outline)?:")
GIVEN = re.compile(LEAD + r"Given\s")


def sections(story: str) -> list[list[str]]:
    """The lines of each criteria section. A story with no such heading is one section, if it has scenarios."""
    found: list[list[str]] = []
    inside = False
    lines = story.splitlines()
    for line in lines:
        text = line.strip()
        if HEADING.fullmatch(text):
            inside = True
            found.append([])
        elif NEXT_SECTION.match(text) and not NUMBERED.match(text) and not SCENARIO.match(text):
            inside = False
        elif inside:
            found[-1].append(line)
    return found or ([lines] if any(SCENARIO.match(line.strip()) for line in lines) else [])


def count(lines: list[str]) -> tuple[int, int]:
    """(criteria without a number, all of them) in one section."""
    texts = [line.strip() for line in lines]
    case = next((kind for kind in (SCENARIO, GIVEN) if any(kind.match(text) for text in texts)), None)
    if case:
        without = total = 0
        named = False
        for text in texts:
            number = NUMBERED.match(text)
            if number:
                named = named or number[1] == "AC"
            elif case.match(text):
                total += 1
                without += not named
                named = False
        return without, total
    numbers = [text for text in texts if NUMBERED.match(text)]
    if any(not BULLET.match(text) for text in numbers):
        return 0, len(numbers)  # `AC1: ...` on a line of its own: the bullets under it are its detail
    bullets = [line for line, text in zip(lines, texts) if BULLET.match(text)]
    margin = min((len(line) - len(line.lstrip()) for line in bullets), default=0)  # no-mutate: with no bullets there is nothing to compare it to
    top = [line.strip() for line in bullets if len(line) - len(line.lstrip()) == margin]
    without = [text for text in top if not NUMBERED.match(text)]
    return len(without), len(without) + sum(NUMBERED.match(text)[1] == "AC" for text in numbers)


def unnumbered(story: str) -> str | None:
    """What to say about a story whose criteria need numbers, or None when they all have one."""
    counts = [count(lines) for lines in sections(story)]
    without, total = (sum(column) for column in zip(*counts, (0, 0)))  # no-mutate: with none missing, the total is never shown
    if not without:
        return None
    return (f"{without} of the story's {total} criteria {'has' if without == 1 else 'have'} no number. In story.md, not in the "
            "ticket, write each bullet as `- AC1: ...`, or an `AC1: ...` line above each Scenario")
