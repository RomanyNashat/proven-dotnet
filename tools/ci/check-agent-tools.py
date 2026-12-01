#!/usr/bin/env python3
"""Every agent has a kind, and its tools fit the kind.

An agent with no `tools:` line gets every tool. A reviewer that can write can change the code it judges.
So each agent is classed in a kinds file, and a new agent nobody classed fails until someone does:

  reviewer     reads and reports: no Write, Edit or Agent; Bash only behind read-only-guard.py
  test-writer  writes tests: Write, Edit and Bash only behind `read-only-guard.py qa`; no Agent
  writer       writes documents: no Bash, no Agent
  builder      changes code: anything but Agent
  lead         plans and may launch other agents

Usage: check-agent-tools.py [--agents DIR] [--kinds FILE]   (defaults: this repo's .claude/agents and
tools/ci/agent-kinds.json). A team layer runs it on its own agents with its own kinds file.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WRITES = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
RULES = {
    "reviewer": WRITES | {"Agent"},
    "test-writer": {"Agent"},
    "writer": {"Bash", "Agent"},
    "builder": {"Agent"},
    "lead": set(),
}


def frontmatter(text: str) -> str:
    return text[4:text.index("\n---", 3)] if text.startswith("---\n") and "\n---" in text[3:] else ""


def problems_for(path: Path, kind: str) -> list[str]:
    head = frontmatter(path.read_text(encoding="utf-8"))
    m = re.search(r"^tools:\s*(.+)$", head, re.M)
    if not m:
        return [f"{path.name} has no tools: line, so it gets every tool"]
    tools = {t.strip() for t in m.group(1).split(",") if t.strip()}
    found = [f"{path.name} is a {kind} but has {bad}" for bad in sorted(tools & RULES[kind])]
    guard = re.search(r"read-only-guard\.py(?:\s+([\w-]+))?", head)
    if kind == "reviewer" and "Bash" in tools and not guard:
        found.append(f"{path.name} has Bash without read-only-guard.py")
    if kind == "test-writer" and tools & (WRITES | {"Bash"}) and not (guard and guard.group(1) == "qa"):
        found.append(f"{path.name} has Bash or Write without read-only-guard.py qa")
    return found


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--agents", default=str(ROOT / ".claude" / "agents"))
    ap.add_argument("--kinds", default=str(ROOT / "tools" / "ci" / "agent-kinds.json"))
    args = ap.parse_args(argv)
    kinds = json.loads(Path(args.kinds).read_text(encoding="utf-8"))
    agents = {p.stem: p for p in sorted(Path(args.agents).glob("*.md"))}
    problems = []
    for name, path in agents.items():
        kind = kinds.get(name)
        if kind is None:
            problems.append(f"{path.name} has no kind: add it to {Path(args.kinds).name} ({', '.join(RULES)})")
        elif kind not in RULES:
            problems.append(f"{path.name} has kind '{kind}', which isn't one of {', '.join(RULES)}")
        else:
            problems.extend(problems_for(path, kind))
    problems.extend(f"'{name}' has a kind but no agent" for name in sorted(set(kinds) - set(agents)))
    for p in problems:
        print(f"FAIL  {p}")
    if not problems:
        print(f"ok    {len(agents)} agents, each with a kind its tools fit")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
