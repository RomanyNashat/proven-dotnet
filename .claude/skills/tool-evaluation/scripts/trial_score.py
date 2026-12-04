#!/usr/bin/env python3
"""Score a tool trial against the bar written before it ran, and say adopt or don't.

The bar (`bar.txt`), committed before any arm runs:

    candidate: newtool          # the arm with the tool on trial
    baseline: current           # the arm it must beat: today's way
    must-win: shape, data       # question types where the candidate must score higher
    no-worse: symbol            # types where it may not have more wrong answers
    max-token-ratio: 1.5        # optional: its tokens per question at most this times the baseline's
    max-time-ratio: 2           # optional: the same for seconds

The results (`results.csv`), one row per arm and question, scored against the answer key:

    arm,question,type,verdict,tokens,seconds
    newtool,q1,symbol,right,5200,41

A verdict is right (1), partly (0.5) or wrong (0). Every arm answers the same questions, and a question
keeps one type. In a git repo the bar must have been committed before the results were: a bar written
after the numbers decides nothing.

    python trial_score.py --bar bar.txt --results results.csv

Prints a table per arm and type, each rule with PASS or FAIL, and ADOPT or DON'T ADOPT. Exit 1 when the
inputs can't be scored.
"""
from __future__ import annotations

import argparse
import csv
import io
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

POINTS = {"right": 1.0, "partly": 0.5, "wrong": 0.0}
KEYS = {"candidate", "baseline", "must-win", "no-worse", "max-token-ratio", "max-time-ratio"}
COLUMNS = ["arm", "question", "type", "verdict", "tokens", "seconds"]


class TrialError(Exception):
    pass


def parse_bar(text: str) -> dict:
    bar: dict = {"must-win": [], "no-worse": []}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if ":" not in line:
            raise TrialError(f"bar line {number}: expected 'key: value', got {raw.strip()!r}")
        key, value = (part.strip() for part in line.split(":", 1))
        key = key.lower()
        if key not in KEYS:
            raise TrialError(f"bar line {number}: unknown key {key!r} (known: {', '.join(sorted(KEYS))})")
        if key in ("must-win", "no-worse"):
            bar[key] = [t.strip() for t in value.split(",") if t.strip()]
        elif key.startswith("max-"):
            try:
                bar[key] = float(value)
            except ValueError:
                raise TrialError(f"bar line {number}: {key} is a number, got {value!r}") from None
            if bar[key] <= 0:
                raise TrialError(f"bar line {number}: {key} must be above 0")
        else:
            bar[key] = value
    for key in ("candidate", "baseline"):
        if not bar.get(key):
            raise TrialError(f"the bar names no {key}")
    if bar["candidate"] == bar["baseline"]:
        raise TrialError("the candidate and the baseline are the same arm")
    if not bar["must-win"] and not bar["no-worse"]:
        raise TrialError("the bar has no must-win or no-worse types: it can't decide anything")
    return bar


def parse_results(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if reader.fieldnames is None or [f.strip() for f in reader.fieldnames] != COLUMNS:
        raise TrialError(f"results header must be {','.join(COLUMNS)}")
    rows = []
    for number, row in enumerate(reader, start=2):
        row = {k.strip(): (v or "").strip() for k, v in row.items()}
        verdict = row["verdict"].lower()
        if verdict not in POINTS:
            raise TrialError(f"results line {number}: verdict is right, partly or wrong, got {row['verdict']!r}")
        try:
            tokens, seconds = float(row["tokens"]), float(row["seconds"])
        except ValueError:
            raise TrialError(f"results line {number}: tokens and seconds are numbers") from None
        rows.append({"arm": row["arm"], "question": row["question"], "type": row["type"], "verdict": verdict,
                     "tokens": tokens, "seconds": seconds})
    if not rows:
        raise TrialError("the results have no rows")
    return rows


def validate(rows: list[dict], bar: dict) -> None:
    by_arm: dict[str, set] = defaultdict(set)
    types: dict[str, str] = {}
    for row in rows:
        if row["question"] in by_arm[row["arm"]]:
            raise TrialError(f"{row['arm']} answered {row['question']} twice")
        by_arm[row["arm"]].add(row["question"])
        known = types.setdefault(row["question"], row["type"])
        if known != row["type"]:
            raise TrialError(f"{row['question']} is {known!r} in one row and {row['type']!r} in another")
    for arm in (bar["candidate"], bar["baseline"]):
        if arm not in by_arm:
            raise TrialError(f"no results for the {arm!r} arm")
    every = set().union(*by_arm.values())
    for arm, answered in sorted(by_arm.items()):
        missing = sorted(every - answered)
        if missing:
            raise TrialError(f"{arm} didn't answer {', '.join(missing)}: every arm answers the same questions")
    present = set(types.values())
    for t in bar["must-win"] + bar["no-worse"]:
        if t not in present:
            raise TrialError(f"the bar names type {t!r}, which no question has")


def summarise(rows: list[dict]) -> dict:
    table: dict = defaultdict(lambda: {"right": 0, "partly": 0, "wrong": 0, "score": 0.0, "n": 0,
                                       "tokens": 0.0, "seconds": 0.0})
    for row in rows:
        for key in ((row["arm"], row["type"]), (row["arm"], "all")):
            cell = table[key]
            cell[row["verdict"]] += 1
            cell["score"] += POINTS[row["verdict"]]
            cell["n"] += 1
            cell["tokens"] += row["tokens"]
            cell["seconds"] += row["seconds"]
    return table


def decide(table: dict, bar: dict) -> list[tuple[str, bool]]:
    cand, base = bar["candidate"], bar["baseline"]
    rules = []
    for t in bar["must-win"]:
        c, b = table[(cand, t)]["score"], table[(base, t)]["score"]
        rules.append((f"must-win {t}: {cand} {c:g} against {base} {b:g}", c > b))
    for t in bar["no-worse"]:
        c, b = table[(cand, t)]["wrong"], table[(base, t)]["wrong"]
        rules.append((f"no-worse {t}: {cand} {c} wrong against {base} {b}", c <= b))
    for key, field, unit in (("max-token-ratio", "tokens", "tokens"), ("max-time-ratio", "seconds", "seconds")):
        if key in bar:
            c = table[(cand, "all")][field] / table[(cand, "all")]["n"]
            b = table[(base, "all")][field] / table[(base, "all")]["n"]
            ratio = c / b if b else float("inf")
            rules.append((f"{key} {bar[key]:g}: {cand} {c:.0f} {unit} a question against {base} {b:.0f} ({ratio:.2f}x)",
                          ratio <= bar[key]))
    return rules


def first_commit(path: Path) -> int | None:
    """The time the file was first committed, or None outside git or when it isn't committed."""
    try:
        out = subprocess.run(["git", "log", "--diff-filter=A", "--format=%ct", "--", path.name],
                             cwd=path.parent, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    stamps = [int(s) for s in out.stdout.split() if s.isdigit()]
    return min(stamps) if out.returncode == 0 and stamps else None


def bar_came_first(bar_path: Path, results_path: Path) -> str | None:
    """A problem when git shows the bar written after the results, or the results committed and the bar not."""
    bar_at, results_at = first_commit(bar_path), first_commit(results_path)
    if results_at is not None and bar_at is None:
        return "the results are committed and the bar isn't: commit the bar before any arm runs"
    if bar_at is not None and results_at is not None and bar_at > results_at:
        return "the bar was committed after the results: a bar written after the numbers decides nothing"
    return None


def render(table: dict, rules: list[tuple[str, bool]]) -> str:
    arms = sorted({arm for arm, _ in table})
    types = sorted({t for _, t in table if t != "all"}) + ["all"]
    lines = ["| arm | type | right | partly | wrong | score | tokens/q | s/q |", "|---|---|---|---|---|---|---|---|"]
    for arm in arms:
        for t in types:
            cell = table.get((arm, t))
            if not cell:
                continue
            lines.append(f"| {arm} | {t} | {cell['right']} | {cell['partly']} | {cell['wrong']} | {cell['score']:g}/{cell['n']} "
                         f"| {cell['tokens'] / cell['n']:.0f} | {cell['seconds'] / cell['n']:.0f} |")
    lines.append("")
    lines += [f"{'PASS' if ok else 'FAIL'}  {text}" for text, ok in rules]
    lines.append("")
    lines.append("ADOPT" if all(ok for _, ok in rules) else "DON'T ADOPT")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--bar", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        bar = parse_bar(args.bar.read_text(encoding="utf-8-sig"))
        rows = parse_results(args.results.read_text(encoding="utf-8-sig"))
        validate(rows, bar)
        order = bar_came_first(args.bar.resolve(), args.results.resolve())
        if order:
            raise TrialError(order)
    except (OSError, TrialError) as problem:
        print(f"can't score the trial: {problem}", file=sys.stderr)
        return 1
    table = summarise(rows)
    print(render(table, decide(table, bar)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
