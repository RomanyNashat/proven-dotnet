#!/usr/bin/env python3
"""Check every test project can be measured before coverage is run.

    python coverage_ready.py <solution folder>

`dotnet test --collect:"XPlat Code Coverage"` needs the `coverlet.collector` package in each test project.
Without it the run passes, writes no coverage for that project, and a gate downstream reads its code as
uncovered. This lists the test projects that lack it (directly or through a Directory.Build.props or
.targets above them), and the ones that only have `coverlet.msbuild` (measured with /p:CollectCoverage).

Exit 0 when every test project has the collector, 1 when one doesn't. It reads; it never edits a project.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

TEST_MARKERS = re.compile(r"Microsoft\.NET\.Test\.Sdk|<IsTestProject>\s*true|xunit|NUnit|MSTest", re.I)
SKIP = {"bin", "obj", "node_modules", ".git", "artifacts"}


def references(text: str, package: str) -> bool:
    return re.search(rf'<PackageReference\s+(?:Include|Update)\s*=\s*"{re.escape(package)}"', text, re.I) is not None


def inherited(project: Path, root: Path) -> str:
    """The text of every Directory.Build.props/.targets from the project's folder up to the root."""
    texts, folder = [], project.parent
    while True:
        for name in ("Directory.Build.props", "Directory.Build.targets"):
            candidate = folder / name
            if candidate.is_file():
                texts.append(candidate.read_text(encoding="utf-8-sig", errors="replace"))
        if folder == root or folder.parent == folder:
            break
        folder = folder.parent
    return "\n".join(texts)


def test_projects(root: Path):
    for project in sorted(root.rglob("*.csproj")):
        if SKIP & set(p.name for p in project.relative_to(root).parents):
            continue
        text = project.read_text(encoding="utf-8-sig", errors="replace")
        if TEST_MARKERS.search(text) or TEST_MARKERS.search(inherited(project, root)) and project.stem.endswith("Tests"):
            yield project, text


def check(root: Path) -> list[tuple[Path, str]]:
    """(test project, what it lacks) for each project that can't be measured with the collector."""
    problems = []
    for project, text in test_projects(root):
        everything = text + "\n" + inherited(project, root)
        if references(everything, "coverlet.collector"):
            continue
        how = "has only coverlet.msbuild: measure with /p:CollectCoverage=true, or add coverlet.collector" \
            if references(everything, "coverlet.msbuild") else "has no coverlet.collector: --collect measures nothing"
        problems.append((project.relative_to(root), how))
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folder", type=Path, nargs="?", default=Path.cwd())
    root = parser.parse_args(argv).folder.resolve()
    projects = list(test_projects(root))
    problems = check(root)
    for project, how in problems:
        print(f"{project}: {how}")
    print(f"{len(projects) - len(problems)} of {len(projects)} test projects can be measured.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
