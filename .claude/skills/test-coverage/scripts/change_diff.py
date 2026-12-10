#!/usr/bin/env python3
"""Write the change a branch makes to one diff file, new files that aren't added to git yet included.

    python change_diff.py                      # against origin/main, into change.diff
    python change_diff.py --base origin/master --out change.diff

`git diff` leaves out files git doesn't track yet, so a review or a coverage check of "my changes" missed
the new test and source files a developer hadn't added. This adds each one as a new file. It only reads
from git (merge-base, diff, ls-files) and writes the one file named by --out, in UTF-8 on every shell.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def git(*args: str, cwd: Path) -> str:
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=True)
    return out.stdout.decode("utf-8", errors="replace")


def new_file_diff(root: Path, path: str) -> str | None:
    """A file git doesn't track, as a diff that adds every line; None for a binary or unreadable file."""
    try:
        data = (root / path).read_bytes()
    except OSError:
        return None
    if b"\0" in data[:8192]:
        return None
    lines = data.decode("utf-8-sig", errors="replace").splitlines()
    head = f"diff --git a/{path} b/{path}\nnew file mode 100644\n--- /dev/null\n+++ b/{path}\n"
    if not lines:
        return head
    return head + f"@@ -0,0 +1,{len(lines)} @@\n" + "".join(f"+{line}\n" for line in lines)


def change_diff(root: Path, base: str) -> tuple[str, int, int]:
    """(the diff text, files changed in git, files not yet in git)."""
    start = git("merge-base", base, "HEAD", cwd=root).strip()
    tracked = git("diff", "-U0", start, cwd=root)
    untracked = [p for p in git("ls-files", "--others", "--exclude-standard", "-z", cwd=root).split("\0") if p]
    parts = [d for d in (new_file_diff(root, p) for p in untracked) if d is not None]
    text = tracked + ("" if not tracked or tracked.endswith("\n") else "\n") + "".join(parts)
    return text, tracked.count("\ndiff --git ") + tracked.startswith("diff --git "), len(parts)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base", default="origin/main", help="the branch the change merges into")
    parser.add_argument("--out", type=Path, default=Path("change.diff"))
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        text, in_git, new = change_diff(args.repo, args.base)
    except subprocess.CalledProcessError as error:
        print(f"git {' '.join(error.cmd[1:])} failed: {error.stderr.decode(errors='replace').strip()}", file=sys.stderr)
        return 2
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"{args.out}: {in_git + new} files ({new} not in git yet) against {args.base}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
