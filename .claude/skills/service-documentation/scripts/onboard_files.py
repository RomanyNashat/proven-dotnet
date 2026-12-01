#!/usr/bin/env python3
"""Which of a service's files an onboarding page was written from, and which it wasn't.

    python onboard_files.py <repo> --read read.txt [--json]

read.txt lists the files that were opened while writing the page, one a line (relative, absolute, or a
Windows path). The output groups the service's files by project (the first two folders), says how many
were read, and lists the unread ones, the biggest first, so the page can say where it is thin instead of
sounding complete. Build output, .git and node_modules are left out.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path, PureWindowsPath

KINDS = {".cs", ".csproj", ".json", ".sql", ".yml", ".yaml", ".md", ".proto", ".props", ".targets", ".sln", ".slnx"}
SKIP = {"bin", "obj", ".git", "node_modules", ".vs", ".idea", "TestResults"}


def files(repo: Path) -> dict[str, int]:
    found = {}
    for path in sorted(repo.rglob("*")):
        rel = path.relative_to(repo)
        if not path.is_file() or SKIP & set(rel.parts) or path.suffix.lower() not in KINDS or rel.name == "read.txt":
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            found[rel.as_posix()] = sum(1 for _ in f)
    return found


def normalise(line: str, repo: Path) -> str:
    line = line.strip().strip('"')
    if not line:
        return ""
    path = PureWindowsPath(line).as_posix() if "\\" in line else line
    root = repo.resolve().as_posix()
    for prefix in (root + "/", str(repo).replace("\\", "/") + "/"):
        if path.startswith(prefix):
            path = path[len(prefix):]
    return path.removeprefix("./")


def group_of(path: str) -> str:
    parts = path.split("/")
    return "/".join(parts[:2]) if len(parts) > 2 else (parts[0] if len(parts) > 1 else ".")


def build(repo: Path, read_list: Path) -> dict:
    all_files = files(repo)
    read = {normalise(line, repo) for line in read_list.read_text(encoding="utf-8-sig").splitlines()} - {""}
    groups: dict[str, dict] = {}
    for path, lines in all_files.items():
        g = groups.setdefault(group_of(path), {"group": group_of(path), "files": 0, "read": 0, "unread": []})
        g["files"] += 1
        if path in read:
            g["read"] += 1
        else:
            g["unread"].append({"path": path, "lines": lines})
    for g in groups.values():
        g["unread"].sort(key=lambda f: -f["lines"])
    unread = sorted((f for g in groups.values() for f in g["unread"]), key=lambda f: -f["lines"])
    read_lines = sum(n for p, n in all_files.items() if p in read)
    return {"files": len(all_files), "read_files": sum(1 for p in all_files if p in read),
            "lines": sum(all_files.values()), "read_lines": read_lines,
            "groups": sorted(groups.values(), key=lambda g: g["group"]), "unread_biggest": unread[:10]}


def text(data: dict) -> str:
    share = round(100 * data["read_lines"] / data["lines"]) if data["lines"] else 0
    out = ["## Read and not read", "",
           f"Written from {data['read_files']} of {data['files']} files ({share}% of the lines). Where the page "
           "is about a part not read, it says so.", "",
           "| Project | Files | Read |", "|---|---|---|"]
    out += [f"| {g['group']} | {g['files']} | {g['read']} |" for g in data["groups"]]
    if data["unread_biggest"]:
        out += ["", "Not read, the biggest first:", ""]
        out += [f"- {f['path']} ({f['lines']} lines)" for f in data["unread_biggest"]]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("repo", type=Path)
    p.add_argument("--read", type=Path, required=True)
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    data = build(a.repo, a.read)
    print(json.dumps(data, indent=1) if a.json else text(data), end="" if not a.json else "\n")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
