#!/usr/bin/env python3
"""The stories open in this clone, where each one starts, and what that changes. Read by ledger.py, next_step.py and
epic_status.py; it only reads git and the ledgers.

A story starts from the branch it goes into (`--from origin/main`) or from another story's branch (`--on PROJ-122`),
recorded once with `ledger.py base`. From that come:

- the commit its change is read from: only what the story itself did, so a story on top of another isn't judged on
  the one below. It follows a merge or a rebase: of the recorded commit and the points where the branch meets its
  base today, the nearest one still in the branch.
- the warnings: a conflict with the branch it goes into or with another open story, the same files touched by two
  stories that sit side by side, and a story below that changed after this one began.

A story is merged once its commits are in the branch it goes into, squashed or not; a merged one no longer warns.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # no-mutate: sys.path order: the folder is searched either way
from risk_floor import BASES, changed_files, git  # noqa: E402

SHOWN = 5  # files named in a warning before "and N more"


class Clone:
    """What one question needs from git and the ledgers, each thing read once: starting git is slow on some machines."""

    def __init__(self, repo: Path):
        self.repo = repo
        self.said: dict[tuple[str, ...], tuple[int, str]] = {}
        self.here = current_branch(repo)
        self.refs: dict[str, str] = {}
        for line in git(repo, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads", "refs/remotes")[1].splitlines():
            sha, name = line.split()
            self.refs[re.sub(r"^refs/(heads|remotes)/", "", name)] = sha
        self.folders: dict[str, Path] = {}  # branch: the folder it is checked out in
        roots = [repo]
        folder = repo
        for line in git(repo, "worktree", "list", "--porcelain")[1].splitlines():
            if line.startswith("worktree "):
                folder = Path(line[len("worktree "):])
                roots.append(folder)
            elif line.startswith("branch refs/heads/"):
                self.folders[line[len("branch refs/heads/"):]] = folder
        self.stories: dict[str, dict] = {}
        self.homes: dict[str, Path] = {}  # story: the folder its ledger is in
        for root in roots:
            for path in sorted((root / ".claude" / "story").glob("*/ledger.json")):
                try:
                    data = json.loads(path.read_text(encoding="utf-8-sig"))
                    key = data["key"]
                except (OSError, ValueError, KeyError, TypeError):
                    continue
                if key not in self.stories:
                    self.stories[key], self.homes[key] = data, root

    def git(self, *args: str) -> tuple[int, str]:
        if args not in self.said:
            self.said[args] = git(self.repo, *args)
        return self.said[args]

    def sha(self, ref: str | None) -> str | None:
        if not ref or ref in self.refs or ref in BASES:  # no-mutate: git gives the same answer, slower
            return self.refs.get(ref)
        code, out = self.git("rev-parse", "--verify", "-q", f"{ref}^{{commit}}")
        return out.strip() if code == 0 else None

    def meets(self, one: str, other: str) -> str | None:
        code, out = self.git("merge-base", one, other)
        return out.strip() if code == 0 else None

    def holds(self, tip: str, commit: str) -> bool:
        return tip == commit or self.git("merge-base", "--is-ancestor", commit, tip)[0] == 0

    def ahead(self, since: str, tip: str) -> int:
        """The commits in `tip` that `since` doesn't have."""
        return int(self.git("rev-list", "--count", f"{since}..{tip}")[1])

    def trunks(self, data: dict) -> list[str]:
        """The branches a story can go into: the one it says, then the usual names."""
        base = data.get("base") or {}
        names = ([base["ref"]] if base.get("kind") == "trunk" else []) + list(BASES)
        return [n for n in dict.fromkeys(names) if n != data.get("branch") and self.sha(n)]

    def trunk(self, data: dict) -> str | None:
        return next(iter(self.trunks(data)), None)

    def tip(self, data: dict) -> str:
        """The story's last commit: its own branch's, whatever is checked out here."""
        branch = data.get("branch")
        return self.refs[branch] if branch in self.refs and branch not in BASES else self.sha("HEAD")

    def away(self, data: dict) -> bool:
        """Is another branch checked out here than the story's own?"""
        branch = data.get("branch")
        return branch != self.here and branch in self.refs and branch not in BASES

    def folder(self, data: dict) -> Path | None:
        """Where the story's files are checked out, with what isn't committed yet; None when they aren't."""
        return self.folders.get(data["branch"]) if self.away(data) else self.repo

    def start(self, data: dict) -> str | None:
        """The commit the story's own change is read from; None when nobody said where it starts."""
        base = data.get("base")
        if not base:
            return None
        tip = self.tip(data)
        places = {base["commit"], self.sha(base["ref"]), *(self.sha(n) for n in self.trunks(data))}
        near = {self.meets(place, tip) for place in places if place} - {None}
        return min(near, key=lambda c: (self.ahead(c, tip), c), default=None)

    def files(self, data: dict) -> list[str]:
        """The files the story changed, uncommitted ones included where it is checked out."""
        start = self.start(data)
        folder = self.folder(data)
        changed = changed_files(folder, start) if folder else changed_files(self.repo, start, self.tip(data))
        return [f for f in changed if not f.startswith(".claude/")]

    def below(self, key: str) -> list[str]:
        """The stories this one sits on, nearest first."""
        chain: list[str] = []
        while True:
            base = self.stories.get(key, {}).get("base") or {}
            key = base.get("story")
            if not key or key in chain:
                return chain
            chain.append(key)

    def merged(self, data: dict) -> bool:
        base, tip = data.get("base"), self.tip(data)
        if not base or data.get("branch") not in self.refs or tip == base["commit"]:
            return False  # nothing of its own yet
        for trunk in dict.fromkeys(self.sha(n) for n in self.trunks(data)):
            if self.holds(trunk, tip):
                return True
            code, out = self.git("merge-tree", "--write-tree", "--name-only", "--no-messages", trunk, tip)
            if code == 0 and out.strip() == self.git("rev-parse", f"{trunk}^{{tree}}")[1].strip():
                return True  # squashed: merging it would change nothing
        return False

    def conflicts(self, one: str, other: str) -> list[str] | None:
        """The files the two commits conflict in; None when this git can't say (before 2.38)."""
        code, out = self.git("merge-tree", "--write-tree", "--name-only", "--no-messages", one, other)
        if code not in (0, 1):
            return None
        return sorted({f for f in out.splitlines()[1:] if f}) if code == 1 else []

    def looks_cut_from(self, key: str) -> str | None:
        """A guess for the question: the nearest of the usual branches and the other open stories."""
        data = self.stories[key]
        tip = self.tip(data)
        trunk = self.trunk(data)
        near = [(trunk, self.sha(trunk))] if trunk else []
        for other, theirs in self.stories.items():
            branch = theirs.get("branch")
            if other == key or branch not in self.refs or branch in BASES or key in self.below(other):
                continue
            near.append((f"{branch} ({other})", self.refs[branch]))
        found = [(self.ahead(meet, tip), name) for name, sha in near if (meet := self.meets(sha, tip))]
        return min(found, key=lambda f: f[0])[1] if found else None  # the first of equals: the trunk

    def warnings(self, key: str) -> list[dict]:
        data = self.stories[key]
        base = data.get("base")
        if not base or data.get("branch") not in self.refs or self.merged(data):
            return []
        tip, mine, on = self.tip(data), self.files(data), self.below(key)
        found, unchecked = [], False
        under = self.stories.get(base.get("story"))
        waiting = base["kind"] == "story" and self.sha(base["ref"]) and not (under and self.merged(under))
        if waiting:
            moved = self.ahead(tip, self.sha(base["ref"]))
            if moved:
                files = self.conflicts(tip, self.sha(base["ref"])) or []
                found.append(warning("moved", base["story"], files, f"{base['story']} has {moved} commit{'s' * (moved > 1)} "
                                     "this story doesn't have: it changed after this one began. Take them in and run the tests "
                                     "again before this story passes" + (f"; it conflicts in {named(files)}" if files else "")))
        else:
            trunk = self.trunk(data)
            if trunk:
                files = self.conflicts(tip, self.sha(trunk))
                unchecked = files is None
                if files:
                    found.append(warning("conflict", None, files, f"this branch and {trunk} conflict in {named(files)}: "
                                         "resolve it here before the merge"))
        for other in sorted(self.stories, key=natural):
            theirs = self.stories[other]
            if other == key or other in on or key in self.below(other) or not theirs.get("base") \
                    or theirs.get("branch") not in self.refs or self.merged(theirs):
                continue
            files = self.conflicts(tip, self.tip(theirs))
            unchecked |= files is None
            changed = self.files(theirs)
            for its, side in ((mine, data), (changed, theirs)):
                if side["base"]["kind"] == "story":  # a file only the story below changed is that story's to say
                    files = [f for f in files or [] if f in its]
            if files:
                found.append(warning("conflict", other, files, f"this branch and {other} ({theirs['branch']}) conflict in "
                                     f"{named(files)}: the second to merge has to resolve it"))
                continue
            shared = [f for f in changed if f in mine]
            if shared:
                found.append(warning("same files", other, shared, f"this story and {other} sit side by side and both change "
                                     f"{named(shared)}: they aren't independent. Put one on top of the other, or agree which "
                                     "merges first"))
        if unchecked:
            found.append(warning("not checked", None, [], "conflicts weren't checked: this git is older than 2.38"))
        return found


def warning(kind: str, story: str | None, files: list[str], text: str) -> dict:
    return {"kind": kind, "story": story, "files": files, "text": text}


def named(files: list[str]) -> str:
    return ", ".join(files[:SHOWN]) + (f" and {len(files) - SHOWN} more" if len(files) > SHOWN else "")


def natural(key: str) -> tuple:
    """PROJ-9 before PROJ-10."""
    number = re.search(r"\d+$", key)
    return (key[:number.start()], int(number[0])) if number else (key,)


def current_branch(repo: Path) -> str | None:
    """The branch checked out, "" when none is, None when the folder has no commits to start from."""
    if git(repo, "rev-parse", "--verify", "-q", "HEAD")[0] != 0:
        return None
    return git(repo, "branch", "--show-current")[1].strip()


def starting_point(repo: Path, key: str, ref: str | None, on: str | None, branch: str | None) -> dict:
    """The `base` a ledger keeps, or ValueError with what to do instead."""
    if bool(ref) == bool(on):
        raise ValueError("say one of --from <the branch it goes into> or --on <the story it sits on>")
    clone = Clone(repo)
    head = clone.sha("HEAD")
    if not head:
        raise ValueError("there is no commit here yet to start from")
    if ref:
        if not clone.sha(ref):
            raise ValueError(f"no branch or commit {ref} here")
        meet = clone.meets(clone.sha(ref), head)
        if not meet:
            raise ValueError(f"this branch shares no commit with {ref}")
        return {"kind": "trunk", "ref": ref, "story": None, "commit": meet}
    if on == key:
        raise ValueError(f"{key} can't start from itself")
    other = clone.stories.get(on)
    if not other and not branch:
        raise ValueError(f"no story {on} here: add --branch <its branch>")
    if key in clone.below(on):
        raise ValueError(f"{on} already starts from {key}: only one of them can be below")
    branch = branch or other.get("branch")
    if not branch or branch in BASES or not clone.sha(branch):
        raise ValueError(f"no branch for {on} here ({branch or 'none recorded'}): add --branch <its branch>")
    tip = clone.sha(branch)
    meet = clone.meets(tip, head)
    trunks = clone.trunks(other or {})
    if not meet or (meet != tip and any(clone.holds(clone.sha(t), meet) for t in trunks)):
        raise ValueError(f"this branch has none of {on}'s commits ({branch}): cut it from there, or say --from")
    return {"kind": "story", "ref": branch, "story": on, "commit": meet}


def says(base: dict | None) -> str:
    if not base:
        return "nobody said where it starts"
    return f"starts from {base['ref']}" + (f" ({base['story']})" if base["story"] else "")
