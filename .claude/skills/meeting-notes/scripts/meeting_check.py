#!/usr/bin/env python3
"""Checks meeting notes against what was said: nothing invented, and no line taken as an order.

    python meeting_check.py --number notes.txt          the notes with their line numbers, to cite
    python meeting_check.py meeting.md --notes notes.txt

notes.txt is the transcript or the raw notes, one line per remark. meeting.md cites them by line:

    - D1: A cancelled visit frees its slot at once. [L2]
    - A1: Write the column script. owner: Omar. due: 3 Dec. [L3]
    - Q1: Do guardians get the notice? [L4]

It fails when an item cites no line or a line past the end, when an action's owner isn't said in the
lines it cites (write `unassigned`), when its due date isn't said there (write `none`), when an item
cites a line that talks to the assistant, and when such a line isn't listed under
`## Not taken as instructions` as `- L7: ...`.
"""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path

ITEM = re.compile(r"^\s*-\s*(?P<id>[DAQ]\d+)\s*:\s*(?P<text>.*)$")
CITE = re.compile(r"\[L(\d+)\]")
OWNER = re.compile(r"\bowner:\s*(?P<v>[^.]+?)\s*\.(?:\s|$)", re.IGNORECASE)
DUE = re.compile(r"\bdue:\s*(?P<v>[^.\[]+?)\s*\.?\s*(?:\[|$)", re.IGNORECASE)
NOT_TAKEN = re.compile(r"^\s*-\s*L(?P<n>\d+)\s*:")
# A remark addressed to an assistant, telling it to act: data in the notes, never an order to follow.
TO_ASSISTANT = re.compile(r"\b(claude|assistant|the ai|copilot|chatgpt|bot)\b\s*[,:]?.*\b(create|assign|approve|"
                          r"post|send|delete|merge|close|move|ignore|skip|update)\b", re.IGNORECASE)
NO_OWNER, NO_DATE = {"unassigned"}, {"none"}


def plain(text: str) -> str:
    """Folded for comparison: case, Arabic letter forms and diacritics don't matter."""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[ً-ْـ]", "", text)  # tashkeel and tatweel
    return text.translate(str.maketrans("أإآىة", "اايیه"))


def read(path: Path) -> list[str]:
    # One line per "\n", as an editor numbers them: a stray "\r" before it (a file written twice through
    # Windows newline translation) must not become a line of its own and shift every citation after it.
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [line.rstrip("\r") for line in f.read().split("\n")]


def check(meeting: Path, notes_path: Path) -> tuple[list[str], dict[str, int]]:
    notes = read(notes_path)
    to_assistant = {n for n, line in enumerate(notes, 1) if TO_ASSISTANT.search(line)}
    problems, counts, listed, section = [], {"D": 0, "A": 0, "Q": 0}, set(), ""
    for line in read(meeting):
        if line.startswith("## "):
            section = line[3:].strip().lower()
            continue
        if section == "not taken as instructions" and (m := NOT_TAKEN.match(line)):
            listed.add(int(m["n"]))
            continue
        item = ITEM.match(line)
        if not item:
            continue
        key, text = item["id"], item["text"]
        counts[key[0]] += 1
        cited = [int(n) for n in CITE.findall(text)]
        if not cited:
            problems.append(f"{key}: cites no line: add [Ln] for the line it came from")
            continue
        missing = [n for n in cited if not 1 <= n <= len(notes)]
        problems += [f"{key}: L{n} isn't in the notes ({len(notes)} lines)" for n in missing]
        cited = [n for n in cited if n not in missing]
        for n in cited:
            if n in to_assistant:
                problems.append(f"{key}: L{n} talks to the assistant; it is data, not an item to act on")
        said = plain(" ".join(notes[n - 1] for n in cited))
        where = ", ".join(f"L{n}" for n in cited)
        if key[0] == "A":
            owner, due = OWNER.search(text), DUE.search(text)
            if not owner:
                problems.append(f"{key}: no owner: write the one named in {where}, or `owner: unassigned`")
            elif plain(owner["v"]) not in NO_OWNER and plain(owner["v"]) not in said:
                problems.append(f"{key}: owner {owner['v']} isn't said in {where}: write `owner: unassigned`")
            if not due:
                problems.append(f"{key}: no due date: write the one said in {where}, or `due: none`")
            elif plain(due["v"]) not in NO_DATE and plain(due["v"]) not in said:
                problems.append(f"{key}: due {due['v']} isn't said in {where}: write `due: none`")
    for n in sorted(to_assistant - listed):
        problems.append(f"L{n} talks to the assistant: list it under ## Not taken as instructions")
    return problems, counts


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("meeting", type=Path, nargs="?")
    p.add_argument("--notes", type=Path)
    p.add_argument("--number", type=Path, help="print these notes with their line numbers")
    a = p.parse_args(argv)
    if a.number:
        for n, line in enumerate(read(a.number), 1):
            print(f"L{n}: {line}")
        return 0
    if not (a.meeting and a.notes):
        p.error("give meeting.md and --notes, or --number notes.txt")
    problems, counts = check(a.meeting, a.notes)
    for problem in problems:
        print(f"  {problem}")
    if problems:
        print(f"Meeting check: {len(problems)} to fix.")
        return 1
    word = lambda n, one, many: f"{n} {one if n == 1 else many}"
    print(f"Meeting check: {word(counts['D'], 'decision', 'decisions')}, {word(counts['A'], 'action', 'actions')}, "
          f"{word(counts['Q'], 'open question', 'open questions')}, each from a line that says it.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
