#!/usr/bin/env python3
"""The lowest risk a story can carry, read from the files its branch touches.

    risk_floor.py [--repo DIR] [--base origin/master] [--json]

A story starts with the risk the developer gave it, and the code can reach further than the story said: a
"small change to the visit list" that ends up in the refund code is a payment change. This reads the files
changed since the base branch (committed, staged, or not yet added) and names those on a high-risk path:

- built in: a word in the path such as payment, refund, billing, wallet, consent, guardian, dependent, auth,
  permission, password, token, secret, encrypt or migration, and any `.sql` file;
- the repo's own list, `.claude/high-risk-paths.txt`, and the installed harness's: `high-risk-paths.txt`
  in the folder that holds its skills (`~/.claude`), or in a layer's own folder one level down
  (`~/.claude/<layer id>/`, where a layer's `files/` land), so a team layer ships the words of its domain
  once. One piece of a path per line (`Vitals/`), `#` for comments.

Test files and the harness's own `.claude/` folder don't count: a test named after the refunds is not a
change to them. The floor only raises: next_step.py asks the session to record it with
`ledger.py risk KEY high --why "..."`, and the ledger refuses to lower a risk once it is high.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

RISKY_WORD = re.compile(r"payments?|refunds?|billing|invoices?|wallets?|consents?|guardians?|dependents?|"
                        r"auth|authentication|authorization|authorize|permissions?|passwords?|tokens?|secrets?|"
                        r"encrypt\w*|decrypt\w*|migrations?")
WORDS = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+")
TEST_PATH = re.compile(r"(?:^|/)(?:tests?|[\w.]*\.Tests?)/|Tests?\.cs$", re.I)
BASES = ("origin/main", "origin/master", "main", "master")
OWN_LIST = Path(".claude") / "high-risk-paths.txt"
HARNESS = Path(__file__).resolve().parents[3]
LIST_NAME = "high-risk-paths.txt"


def git(repo: Path, *args: str) -> tuple[int, str]:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8")  # no-mutate: encoding= makes it text either way
    return done.returncode, done.stdout


def find_base(repo: Path) -> str | None:
    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD")[1].strip()
    for base in BASES:
        if base != branch and git(repo, "rev-parse", "--verify", "-q", base)[0] == 0:
            return base
    return None


def changed_files(repo: Path, base: str | None, tip: str | None = None) -> list[str]:
    """What changed since the base: in the files here, or up to `tip` for a branch that isn't checked out."""
    files: set[str] = set()
    if base and tip:
        return sorted(f for f in git(repo, "diff", "--name-only", f"{base}...{tip}")[1].splitlines() if f)
    if base:
        code, merge_base = git(repo, "merge-base", base, "HEAD")
        code2, out = git(repo, "diff", "--name-only", merge_base.strip() if code == 0 else base)
        if code2 == 0:
            files.update(out.splitlines())
    else:
        files.update(git(repo, "diff", "--name-only", "HEAD")[1].splitlines())
    files.update(git(repo, "ls-files", "--others", "--exclude-standard")[1].splitlines())
    return sorted(f for f in files if f)


def own_list(repo: Path) -> list[str]:
    """The repo's list and the installed harness's, one piece of a path per line."""
    pieces: list[str] = []
    for path in dict.fromkeys((repo / OWN_LIST, HARNESS / LIST_NAME, *sorted(HARNESS.glob(f"*/{LIST_NAME}")))):
        if path.exists():
            lines = (line.split("#", 1)[0].strip() for line in path.read_text(encoding="utf-8-sig").splitlines())  # no-mutate: [0] is the same for any maxsplit
            pieces += [line.lower() for line in lines if line]
    return pieces


def is_risky(path: str, extra: list[str]) -> bool:
    if path.startswith(".claude/") or TEST_PATH.search(path):
        return False
    if path.lower().endswith(".sql") or any(piece in path.lower() for piece in extra):
        return True
    return any(RISKY_WORD.fullmatch(w.lower()) for segment in path.split("/") for w in WORDS.findall(segment))


def floor(repo: Path, base: str | None = None, tip: str | None = None) -> dict:
    """{"risk": "high"|"normal", "files": the high-risk files, "base": what they were compared with}."""
    base = base or find_base(repo)
    extra = own_list(repo)
    risky = [f for f in changed_files(repo, base, tip) if is_risky(f, extra)]
    return {"risk": "high" if risky else "normal", "files": risky, "base": base}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])  # no-mutate: help text
    p.add_argument("--repo", default=".")
    p.add_argument("--base", help="the branch the change goes into (default: origin/main, origin/master, main, master)")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    result = floor(Path(a.repo).resolve(), a.base)
    if a.json:
        print(json.dumps(result, ensure_ascii=False))  # no-mutate: the same JSON once parsed
    elif result["files"]:
        print(f"high: {', '.join(result['files'])}")
    else:
        print(f"normal: nothing on a high-risk path since {result['base'] or 'the last commit'}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
