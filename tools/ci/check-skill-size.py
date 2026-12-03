#!/usr/bin/env python3
"""Every SKILL.md stays under the size Claude Code keeps of a skill after a compact.

    python tools/ci/check-skill-size.py [--claude-dir .claude] [--max 20000]

After a compaction, Claude Code attaches each skill the session used again, cut at about 20,000
characters: whatever comes after the cut is gone for the rest of the session. A long skill keeps its
rules and steps in SKILL.md and moves reference material to references/*.md, read at the step that needs it.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

MAX_CHARS = 20_000


def too_big(skills_dir: Path, limit: int) -> list[tuple[str, int]]:
    sizes = ((f.parent.name, len(f.read_text(encoding="utf-8"))) for f in sorted(skills_dir.glob("*/SKILL.md")))
    return [(name, size) for name, size in sizes if size >= limit]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--claude-dir", type=Path, default=Path(__file__).resolve().parents[2] / ".claude")
    p.add_argument("--max", type=int, default=MAX_CHARS)
    a = p.parse_args(argv)
    found = too_big(a.claude_dir / "skills", a.max)
    for name, size in found:
        print(f"✗ {name}: SKILL.md is {size:,} characters; after a compact only the first {a.max:,} come back. "
              "Move reference material to references/*.md and say in SKILL.md when to read it.")
    if not found:
        print(f"ok    every SKILL.md under {a.max:,} characters")
    return 1 if found else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
