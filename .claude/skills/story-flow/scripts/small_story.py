#!/usr/bin/env python3
"""Is a story small enough for the short path? By its risk, not by its number of lines.

    small_story.py --since origin/main [--tip REF] [--title "..."] [--repo DIR] [--json]

Run by hand it only says what it would have said (a trial on a change already made): no ledger, nothing written. In a
story, ledger.py asks it about the request (`start --touches`), and next_step.py about the change, every time.

- **full**, and nobody can lower it: a high-risk story, more than 3 production files, a `.sql` file, a migration, or a
  path on a `high-risk-paths.txt` (the base branch's copy counts, so a branch can't take a path off it).
- **ask**, the developer's call each time, short or full, with the reason in front of them:
  - a word such as payment, consent or guardian in a path, in the title or in the request's own text (`--request`);
  - an API contract or endpoint, configuration, messaging, by the file's name or by a line the change adds or removes;
  - a package the change adds (a new version of one it had isn't);
  - more than 50 production lines, blank ones aside, and again each time that doubles;
  - code that more than 3 production files outside the change call.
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
from risk_floor import TEST_PATH, changed_files, git, own_list, reason, risky_word  # noqa: E402

MAX_FILES = 3
MAX_CALLERS = 3
MAX_LINES = 50
DOCS = re.compile(r"(?:^|/)docs?/|\.(?:md|txt)$", re.I)

CONTRACT, ENDPOINT, CONFIG, MESSAGING = "an API contract", "an API endpoint", "configuration", "messaging"
# The first that fits names the file: a contract is often YAML, and a consumer can sit in a Controllers folder.
BY_NAME = (
    (CONTRACT, re.compile(r"(?:^|/)contracts?/|(?:^|[/.])(?:openapi|swagger)\.(?:json|ya?ml)$|\.proto$", re.I)),
    (MESSAGING, re.compile(r"(?:^|/)(?:kafka|rabbitmq|messaging|outbox|inbox)/|(?:Consumer|Producer|Publisher|Subscriber|Outbox|Inbox)s?\.cs$", re.I)),
    (ENDPOINT, re.compile(r"(?:^|/)(?:endpoints|controllers)/|(?:Controller|Endpoints?)\.cs$", re.I)),
    (CONFIG, re.compile(r"(?:^|/)(?:appsettings[^/]*\.json|launchSettings\.json|global\.json|\.env[^/]*|Dockerfile[^/]*|"
                        r"Directory\.Build\.(?:props|targets)|[^/]*\.(?:config|ya?ml))$", re.I)),
)
BY_LINE = (
    (ENDPOINT, re.compile(r"\.Map(?:Get|Post|Put|Patch|Delete|Group|Methods)\s*\(|^\s*\[(?:Http(?:Get|Post|Put|Patch|Delete)|Route)\b")),
    (CONFIG, re.compile(r"\bGetEnvironmentVariable\s*\(|\.GetSection\s*\(|\bIsEnabledAsync\s*\(|\bFeatureGate\b")),
    (MESSAGING, re.compile(r"\.(?:Produce|Publish)Async\s*\(|\bI(?:Consumer|Producer)<")),
)
PACKAGE = re.compile(r"<(?:PackageReference|PackageVersion|GlobalPackageReference)\s[^>]*?Include=\"([^\"]+)\"")


def lines_of(repo: Path, since: str | None, tip: str | None = None) -> dict[str, dict[str, list[str]]]:
    """Each changed file's lines, added and removed; a file git doesn't track yet is all added."""
    if not since:
        return {}
    code, meet = git(repo, "merge-base", since, tip or "HEAD")
    start = meet.strip() if code == 0 else since
    out: dict[str, dict[str, list[str]]] = {}
    old = path = None
    in_hunk = False  # no-mutate: a diff starts with its own header, which sets it
    for line in git(repo, "diff", "-U0", "--no-color", "--no-ext-diff", start, *([tip] if tip else []))[1].splitlines():
        if line.startswith("diff --git "):
            in_hunk = False
        elif line.startswith("@@ "):
            in_hunk = True
        elif not in_hunk and line.startswith("--- "):
            old = line[len("--- a/"):]
        elif not in_hunk and line.startswith("+++ "):
            path = old if line == "+++ /dev/null" else line[len("+++ b/"):]
            out[path] = {"added": [], "removed": []}
        elif in_hunk and line[:1] in "+-":
            out[path]["added" if line[0] == "+" else "removed"].append(line[1:])
    for new in [] if tip else git(repo, "ls-files", "--others", "--exclude-standard")[1].splitlines():
        try:
            out[new] = {"added": (repo / new).read_text(encoding="utf-8-sig").splitlines(), "removed": []}
        except (OSError, UnicodeDecodeError):
            continue  # not text: it has a name and no lines
    return out


def kinds(path: str, lines: dict[str, list[str]]) -> dict[str, str]:
    """What this file is or changes that isn't harmless: {kind: why}."""
    name = next((kind for kind, pattern in BY_NAME if pattern.search(path)), None)
    if name:
        return {name: f"{path} is {name}"}
    text = lines.get("added", []) + lines.get("removed", [])
    return {kind: f"{path} changes {kind}" for kind, pattern in BY_LINE if any(pattern.search(line) for line in text)}


def packages(diff: dict[str, dict[str, list[str]]]) -> list[str]:
    """The packages the change adds, a new version of one it had left out."""
    named = {side: {p for lines in diff.values() for line in lines[side] for p in PACKAGE.findall(line)} for side in ("added", "removed")}
    return sorted(named["added"] - named["removed"])


def size_of(diff: dict[str, dict[str, list[str]]], own: list[str]) -> int:
    """Production lines changed, blank ones aside; a line rewritten counts once."""
    full = lambda lines: sum(bool(line.strip()) for line in lines)
    return sum(max(full(diff[f]["added"]), full(diff[f]["removed"])) for f in own if f in diff)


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
          request: list[str] | None = None, diff: dict | None = None) -> dict:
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
        asked.update({f"{kind} {f}": said for kind, said in kinds(f, (diff or {}).get(f, {})).items()})
    diff = {f: lines for f, lines in (diff or {}).items() if f in own}
    for package in packages(diff):
        asked[f"package {package}"] = f"it adds the package {package}"
    count, limit = size_of(diff, own), MAX_LINES
    if count > limit:
        while count > limit * 2:
            limit *= 2
        asked[f"lines {limit}"] = f"it changes {count} production lines"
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
                  size.get("request"), lines_of(repo, since, tip) if building else None)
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
    found = check(changed_files(repo, a.since, a.tip), own_list(repo, a.since), a.title, diff=lines_of(repo, a.since, a.tip))
    if a.json:
        print(json.dumps(found, ensure_ascii=False))  # no-mutate: the same JSON once parsed
    else:
        print(f"{found['verdict']}: {'; '.join(found['forced'] or found['asked'].values()) or counted(found['files'])}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
