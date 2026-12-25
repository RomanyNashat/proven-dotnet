#!/usr/bin/env python3
"""Is a story small enough for the short path? By its risk, not by its number of lines.

    small_story.py --since origin/main [--tip REF] [--title "..."] [--repo DIR] [--json]

Run by hand it only says what it would have said (a trial on a change already made): no ledger, nothing written. In a
story, ledger.py asks it about the request (`start --touches`), and next_step.py about the change, every time.

- **full**, and nobody can lower it: a high-risk story, more than 3 production files, a `.sql` file, a migration, or a
  path on a `high-risk-paths.txt` (the base branch's copy counts, so a branch can't take a path off it).
- **ask**, the developer's call with the reason in front of them: a word such as payment, consent or guardian in a path,
  in the title or in the request's own text (`start --request story.md`), or code that more than 3 production files outside the change call.
- **small**: none of these. The developer still says yes before anything is skipped.

Tests, documents and `.claude/` aren't production files. The check only gets stricter: a story that went to the full
flow never comes back to the short path.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # no-mutate: sys.path order: the folder is searched either way
from risk_floor import TEST_PATH, changed_files, own_list, reason, risky_word  # noqa: E402

MAX_FILES = 3
MAX_CALLERS = 3
DOCS = re.compile(r"(?:^|/)docs?/|\.(?:md|txt)$", re.I)


def production(files: list[str]) -> list[str]:
    return [f for f in files if not f.startswith(".claude/") and not TEST_PATH.search(f) and not DOCS.search(f)]


def counted(files: list[str]) -> str:
    return f"{len(files)} production file{'' if len(files) == 1 else 's'}" + (f" ({', '.join(files)})" if files else "")


def calling(callers: dict | None, files: list[str]) -> list[str]:
    """The production files outside the change that call what it changed."""
    found = {path for paths in (callers or {}).get("members", {}).values() for path in paths}
    return sorted(set(production(sorted(found))) - set(files))


def risky_words(text: str) -> list[str]:
    return sorted({word for w in re.findall(r"[A-Za-z]+", text) if (word := risky_word(w))})


def quoted(words: list[str]) -> str:
    return f"the word{'' if len(words) == 1 else 's'} {', '.join(repr(w) for w in words)}"


def check(files: list[str], listed: list[str], title: str = "", risk: str = "normal", callers: dict | None = None,
          request: list[str] | None = None) -> dict:
    """{"verdict", "files": the production files, "forced": why the full flow, "asked": {what: why} for the developer}."""
    own = production(files)
    forced = ["the story is high risk"] if risk == "high" else []
    if len(own) > MAX_FILES:
        forced.append(f"it changes {len(own)} production files, and the limit is {MAX_FILES}")
    asked = {}
    if risky_words(title):
        asked["title"] = f"the title has {quoted(risky_words(title))}"
    if request:
        asked["request"] = f"the request has {quoted(request)}"
    for f in own:
        why = reason(f, listed)
        if why and why[0] == "word":
            asked[f] = f"{f} has the word '{why[1]}'"
        elif why:
            forced.append(f"{f} is {why[1]}")
    outside = calling(callers, own)
    if len(outside) > MAX_CALLERS:
        members = [m for m, paths in callers["members"].items() if set(paths) & set(outside)]
        asked["callers " + " ".join(outside)] = (f"{', '.join(members)} {'is' if len(members) == 1 else 'are'} called from "
                                                 f"{len(outside)} other production files ({', '.join(outside)})")
    return {"verdict": "full" if forced else "ask" if asked else "small", "files": own, "forced": forced, "asked": asked}


def of_story(repo: Path, data: dict, since: str | None, tip: str | None = None) -> dict:
    """The request until the developer answers, the change itself after that."""
    size = data["size"]
    building = size["size"] == "small"
    files = changed_files(repo, since, tip) if building else size["touches"]
    found = check(files, own_list(repo, since), data["title"], data["risk"], data.get("callers") if building else None,
                  size.get("request"))
    found["open"] = [why for what, why in found["asked"].items() if what not in size.get("accepted", [])]
    return found


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])  # no-mutate: help text
    p.add_argument("--since", required=True, help="where the change starts")
    p.add_argument("--tip", help="where it ends (default: the files here)")
    p.add_argument("--title", default="")
    p.add_argument("--repo", default=".")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    repo = Path(a.repo).resolve()
    found = check(changed_files(repo, a.since, a.tip), own_list(repo, a.since), a.title)
    if a.json:
        print(json.dumps(found, ensure_ascii=False))  # no-mutate: the same JSON once parsed
    else:
        print(f"{found['verdict']}: {'; '.join(found['forced'] or found['asked'].values()) or counted(found['files'])}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
