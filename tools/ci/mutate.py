#!/usr/bin/env python3
"""Mutation testing for the harness's own gates: change one thing in a gate script (a comparison flipped,
`and` for `or`, a `not` dropped, a number off by one, True for False), run that script's tests, and see if
any test fails. A change no test notices is a survivor: a line the tests don't really hold.

    python tools/ci/mutate.py --changed origin/main      # mutants on the lines this branch changed; fails on a survivor
    python tools/ci/mutate.py --all --jobs 4             # every gate, a report (the weekly run)
    python tools/ci/mutate.py --all --only ledger.py     # one script
    python tools/ci/mutate.py --changed REF --shard 2/3  # a third of them, so CI runs them side by side

We ask services to prove their tests can fail (mutation-testing, Stryker.NET); this holds our own gates to
the same bar. Each mutant runs in its own copy of the repo, because the tests run the scripts as
processes. A line ending in `# no-mutate: <why>` is skipped: an equivalent mutant, or a guard no test can
reach. A run that takes over --timeout seconds counts as killed (the mutant hung).
"""
from __future__ import annotations

import argparse
import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STORY = ".claude/skills/story-flow/scripts"
# Each gate and its tests, as `unittest discover` folders and file patterns (the test files import their
# neighbours, so they run the way CI runs them).
TARGETS = {
    # The tests of the newest lines first: the first to fail ends the run.
    f"{STORY}/ledger.py": [("tests/storyflow", "test_small_story.py"), ("tests/storyflow", "test_starting_point.py"), ("tests/storyflow", "test_*.py")],
    f"{STORY}/next_step.py": [("tests/storyflow", "test_small_story.py"), ("tests/storyflow", "test_starting_point.py"), ("tests/storyflow", "test_*.py")],
    f"{STORY}/risk_floor.py": [("tests/storyflow", "test_risk_floor.py"), ("tests/storyflow", "test_starting_point.py")],
    f"{STORY}/stories.py": [("tests/storyflow", "test_starting_point.py")],
    f"{STORY}/small_story.py": [("tests/storyflow", "test_small_story.py")],
    f"{STORY}/epic_status.py": [("tests/storyflow", "test_starting_point.py")],
    f"{STORY}/commit_guard.py": [("tests/storyflow", "test_commit_guard.py"), ("tests/storyflow", "test_agents_at_work.py")],
    f"{STORY}/review_verdict.py": [("tests/storyflow", "test_review_verdict.py")],
    ".claude/hooks/tdd-gate.py": [("tests/hooks", "test_tdd_gate.py"), ("tests/storyflow", "test_agents_at_work.py")],
    ".claude/hooks/compact-checkpoint.py": [("tests/hooks", "test_compact_checkpoint.py")],
    ".claude/skills/test-design/scripts/scope_check.py": [("tests/testdesign", "test_scope_check.py"),
                                                           ("tests/plancheck", "test_plan_check.py")],
    ".claude/skills/test-design/scripts/story_criteria.py": [("tests/testdesign", "test_story_criteria.py")],
    ".claude/skills/api-contract-evolution/scripts/contract_check.py": [("tests/contract", "test_contract_check.py")],
    ".claude/skills/story-check/scripts/plan_check.py": [("tests/plancheck", "test_plan_check.py"),
                                                         ("tests/testdesign", "test_story_criteria.py")],
    ".claude/skills/story-check/scripts/story_check.py": [("tests/storycheck", "test_story_check.py")],
    ".claude/skills/story-review/scripts/story_format.py": [("tests/storyformat", "test_story_format.py")],
}
COMPARE = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE,
           ast.LtE: ast.Gt, ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is}
SKIP_COPY = shutil.ignore_patterns(".git", "bin", "obj", "node_modules", "__pycache__", "evals", "artifacts",
                                   "SkillSamples*", "Infra", "mutation", "ProvenRoslynMcp*", "TestResults")


@dataclass(frozen=True)
class Mutant:
    path: str
    index: int  # which mutable spot, in walk order
    line: int
    what: str


def spots(tree: ast.AST) -> list[tuple[ast.AST, str]]:
    """Every place one change can be made, in a stable order."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            for op in node.ops:
                if type(op) in COMPARE:
                    found.append((node, f"{type(op).__name__} -> {COMPARE[type(op)].__name__}"))
        elif isinstance(node, ast.BoolOp):
            found.append((node, f"{type(node.op).__name__} -> {'Or' if isinstance(node.op, ast.And) else 'And'}"))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            found.append((node, "not dropped"))
        elif isinstance(node, ast.Constant) and type(node.value) is bool:
            found.append((node, f"{node.value} -> {not node.value}"))
        elif isinstance(node, ast.Constant) and type(node.value) is int:
            found.append((node, f"{node.value} -> {node.value + 1}"))
    return found


def mutate(source: str, index: int) -> str:
    """The source with spot `index` changed (the file is re-printed by ast.unparse, comments gone)."""
    tree = ast.parse(source)
    seen: dict[int, int] = {}
    count = 0
    for node, what in spots(tree):
        if count == index:
            if isinstance(node, ast.Compare):
                k = seen.get(id(node), 0)
                op_positions = [i for i, op in enumerate(node.ops) if type(op) in COMPARE]
                i = op_positions[k]
                node.ops[i] = COMPARE[type(node.ops[i])]()
            elif isinstance(node, ast.BoolOp):
                node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
            elif isinstance(node, ast.UnaryOp):
                return _replace(tree, node, node.operand)
            elif type(node.value) is bool:
                node.value = not node.value
            else:
                node.value = node.value + 1
            return ast.unparse(tree)
        if isinstance(node, ast.Compare):
            seen[id(node)] = seen.get(id(node), 0) + 1
        count += 1
    raise IndexError(index)


def _replace(tree: ast.AST, old: ast.AST, new: ast.AST) -> str:
    for parent in ast.walk(tree):
        for field, value in ast.iter_fields(parent):
            if value is old:
                setattr(parent, field, new)
                return ast.unparse(tree)
            if isinstance(value, list):
                for i, item in enumerate(value):
                    if item is old:
                        value[i] = new
                        return ast.unparse(tree)
    raise ValueError("node not found")


def mutants_of(path: str, lines: set[int] | None) -> list[Mutant]:
    source = (ROOT / path).read_text(encoding="utf-8")
    skipped = {i for i, text in enumerate(source.splitlines(), 1) if "# no-mutate" in text}
    out = []
    for i, (node, what) in enumerate(spots(ast.parse(source))):
        line = node.lineno
        if line in skipped or (lines is not None and line not in lines):
            continue
        out.append(Mutant(path, i, line, what))
    return out


def changed_lines(base: str, path: str) -> set[int]:
    done = subprocess.run(["git", "diff", "-U0", base, "--", path], cwd=ROOT, capture_output=True, text=True)
    lines: set[int] = set()
    for m in re.finditer(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", done.stdout, flags=re.M):
        start, count = int(m.group(1)), int(m.group(2) or 1)
        lines.update(range(start, start + count))
    return lines


MEMORY_LIMIT = 2 * 1024 ** 3  # a mutant that loops while growing a list would take the whole runner down


def limit_memory() -> None:
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT, MEMORY_LIMIT))
    except (ImportError, ValueError, OSError):
        pass  # Windows has no such limit; the timeout still stops the run


def run_tests(copy: Path, suites: list[tuple[str, str]], timeout: int) -> bool:
    """True when the tests pass (the mutant survived)."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    for folder, pattern in suites:
        try:
            done = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", folder, "-p", pattern, "-f", "-q"],
                                  cwd=copy, env=env, capture_output=True, text=True, timeout=timeout,
                                  preexec_fn=limit_memory if os.name == "posix" else None)
        except subprocess.TimeoutExpired:
            return False
        if done.returncode != 0:
            return False
    return True


def shard_of(plan: list[Mutant], shard: str) -> list[Mutant]:
    """Every n-th mutant, so each shard gets its part of the slow scripts."""
    part, count = (int(n) for n in shard.split("/"))
    if not 1 <= part <= count:
        sys.exit(f"mutation: --shard {shard}: write it as 1/3, 2/3 or 3/3")
    return plan[part - 1::count]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--changed", metavar="BASE", help="only the lines changed since BASE; a survivor fails")
    which.add_argument("--all", action="store_true", help="every line of every gate; a report")
    ap.add_argument("--only", help="one script, by file name")
    ap.add_argument("--shard", default="1/1", help="part/parts, such as 2/3")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--timeout", type=int, default=180)
    a = ap.parse_args(argv)

    plan: list[Mutant] = []
    for path in TARGETS:
        if a.only and Path(path).name != a.only:
            continue
        lines = changed_lines(a.changed, path) if a.changed else None
        if lines is not None and not lines:
            continue
        plan += mutants_of(path, lines)
    plan = shard_of(plan, a.shard)
    if not plan:
        print("mutation: no gate script lines to mutate")
        return 0

    workdir = Path(tempfile.mkdtemp(prefix="mutate "))
    copies = []
    for n in range(min(a.jobs, len(plan))):
        copy = workdir / f"copy{n}"
        shutil.copytree(ROOT, copy, ignore=SKIP_COPY)
        copies.append(copy)
    for path in {m.path for m in plan}:
        if not run_tests(copies[0], TARGETS[path], a.timeout * 3):
            print(f"::error title=mutation::{path}'s tests fail before any mutation; fix them first")
            return 1

    def one(slot_and_mutant):
        slot, m = slot_and_mutant
        copy = copies[slot]
        original = (ROOT / m.path).read_text(encoding="utf-8")
        (copy / m.path).write_text(mutate(original, m.index), encoding="utf-8")
        try:
            return m, run_tests(copy, TARGETS[m.path], a.timeout)
        finally:
            (copy / m.path).write_text(original, encoding="utf-8")

    survivors, by_script = [], {}
    batches = [plan[i:i + len(copies)] for i in range(0, len(plan), len(copies))]
    with ThreadPoolExecutor(max_workers=len(copies)) as pool:
        for batch in batches:
            for m, survived in pool.map(one, list(enumerate(batch))):
                killed, total = by_script.get(m.path, (0, 0))
                by_script[m.path] = (killed + (not survived), total + 1)
                if survived:
                    survivors.append(m)
    shutil.rmtree(workdir, ignore_errors=True)

    for path, (killed, total) in sorted(by_script.items()):
        print(f"{path}: {killed}/{total} mutants killed ({100 * killed // total}%)")
    for m in sorted(survivors, key=lambda m: (m.path, m.line)):
        level = "error" if a.changed else "warning"
        print(f"::{level} file={m.path},line={m.line},title=mutant survived::{m.what}: no test fails when this "
              "changes. Add a test that does, or end the line with `# no-mutate: <why>`")
    return 1 if a.changed and survivors else 0


if __name__ == "__main__":
    sys.exit(main())
