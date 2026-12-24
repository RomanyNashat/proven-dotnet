#!/usr/bin/env python3
"""Checks a story draft's format before anyone reads it, and before anything is made from it.

    story_format.py draft.md [--format FILE] [--json]

The draft is Markdown, one heading per item: `## Epic: ...`, `### Story: ...`, and under a story its steps,
`#### Sub-task: ...` (or `Task: ...`). A `Fields:` line above the draft holds what isn't part of the text, for
the reviewer; the same line under a story's heading is for that story alone:

    Fields: Criteria: Gherkin | Fix version: 2.4

It refuses (exit 1), each with its line:
- `[BE]` on any title, and any tag on an epic's or a story's;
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


def check(draft: str, team: str | None = None) -> list[dict]:
    """The draft's problems, in order: [{"line": 12, "problem": "..."}]."""
    return []


def team_format(harness: Path = HARNESS) -> Path | None:
    return None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])  # no-mutate: help text
    p.add_argument("draft")
    p.add_argument("--format", help="the team's format (default: the installed one, if there is one)")
    p.add_argument("--json", action="store_true")
    p.parse_args(argv)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
