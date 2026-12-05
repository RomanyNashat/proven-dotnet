#!/usr/bin/env python3
"""A security scan's record: what was found, what disproved the rest, and what was looked at.

A scan writes two files in its folder (`.claude/security/<date>/`, kept out of git):

findings.json: {"commit": "<sha>", "findings": [...]}, each finding with
    id, verdict (confirmed | needs-check | rejected), category (A01..A10, config, packages),
    where ("path:line"), who (the caller with less trust), input (what they send or do),
    guard (the check that should stop it), crossed (the line it crosses), harm (what they get or break),
  and by verdict:
    confirmed    severity (critical | high | medium | low) and verified (what the fresh verifier saw)
    needs-check  open_fact (the one fact that would settle it), and no severity until it's settled
    rejected     disproved_by (what showed it can't happen, with its file:line)

coverage.json: {"commit": "<sha>", "units": [...]}, each unit a surface and a category with
    surface ("GET /visits/{id}", "consumer visit-cancelled", "appsettings"), files, category,
    status (checked | not-checked | out-of-scope | recheck), and evidence (checked) or reason (the rest).

    python scan_record.py check  DIR [--repo .]
    python scan_record.py carry  PREVIOUS_DIR NEW_DIR [--repo .]
    python scan_record.py report DIR

`check` exits 1 naming each problem. `carry` starts the next scan from the last one: a unit whose files
changed since its commit becomes `recheck`, an untouched checked unit keeps its evidence, a finding on a
changed file goes back to the verifier, a rejected claim on an untouched file is kept so it isn't raised
again. `report` prints the summary, coverage included: "no findings" is only said of what was checked.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

VERDICTS = ("confirmed", "needs-check", "rejected")
SEVERITIES = ("critical", "high", "medium", "low")
CATEGORY = re.compile(r"^(A(0[1-9]|10)|config|packages)$")
WHERE = re.compile(r"^(?P<path>[^:]+):(?P<line>\d+)$")
STATUSES = ("checked", "not-checked", "out-of-scope", "recheck")
GATE = ("who", "input", "guard", "crossed", "harm")
BY_VERDICT = {"confirmed": ("severity", "verified"), "needs-check": ("open_fact",), "rejected": ("disproved_by",)}


class RecordError(Exception):
    pass


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise RecordError(f"no {path.name} in {path.parent}") from None
    except json.JSONDecodeError as problem:
        raise RecordError(f"{path.name} isn't JSON: {problem}") from None
    if not isinstance(data, dict):
        raise RecordError(f"{path.name} is an object with a commit and a list")
    return data


def text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def norm(path: str) -> str:
    path = path.replace("\\", "/")
    return path[2:] if path.startswith("./") else path


def line_count(repo: Path, rel: str) -> int | None:
    path = repo / norm(rel)
    if not path.is_file():
        return None
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        return sum(1 for _ in f)


def check_findings(data: dict, repo: Path) -> list[str]:
    problems = []
    items = data.get("findings")
    if not isinstance(items, list):
        return ["findings.json has no findings list (an empty list is fine)"]
    if not text(data.get("commit")):
        problems.append("findings.json names no commit")
    seen = set()
    for n, f in enumerate(items, start=1):
        if not isinstance(f, dict):
            problems.append(f"finding {n} isn't an object")
            continue
        fid = text(f.get("id")) or f"#{n}"
        if fid in seen:
            problems.append(f"{fid}: the id is used twice")
        seen.add(fid)
        verdict = f.get("verdict")
        if verdict not in VERDICTS:
            problems.append(f"{fid}: verdict is confirmed, needs-check or rejected, not {verdict!r}")
            continue
        if not CATEGORY.match(text(f.get("category"))):
            problems.append(f"{fid}: category is A01..A10, config or packages, not {f.get('category')!r}")
        missing = [k for k in GATE if not text(f.get(k))]
        if missing:
            problems.append(f"{fid}: a finding names {', '.join(missing)}: without them it's a worry, not a finding")
        problems += where_problems(fid, text(f.get("where")), repo)
        for key in BY_VERDICT[verdict]:
            if not text(f.get(key)):
                problems.append(f"{fid}: a {verdict} finding needs {key}")
        if verdict == "confirmed" and text(f.get("severity")) and f["severity"] not in SEVERITIES:
            problems.append(f"{fid}: severity is critical, high, medium or low, not {f['severity']!r}")
        if verdict != "confirmed" and text(f.get("severity")):
            problems.append(f"{fid}: only a confirmed finding has a severity; settle it first")
    return problems


def where_problems(fid: str, where: str, repo: Path) -> list[str]:
    m = WHERE.match(where)
    if not m:
        return [f"{fid}: where is path:line, not {where!r}"]
    count = line_count(repo, m.group("path"))
    if count is None:
        return [f"{fid}: {m.group('path')} isn't in the repo"]
    if not 1 <= int(m.group("line")) <= count:
        return [f"{fid}: {m.group('path')} has {count} lines, not {m.group('line')}"]
    return []


def check_coverage(data: dict, repo: Path) -> list[str]:
    problems = []
    units = data.get("units")
    if not isinstance(units, list) or not units:
        return ["coverage.json has no units: a scan says what it looked at"]
    if not text(data.get("commit")):
        problems.append("coverage.json names no commit")
    seen = set()
    for n, u in enumerate(units, start=1):
        if not isinstance(u, dict):
            problems.append(f"unit {n} isn't an object")
            continue
        name = f"{text(u.get('surface')) or '#' + str(n)} / {u.get('category')}"
        if not text(u.get("surface")):
            problems.append(f"unit {n}: names no surface")
        if not CATEGORY.match(text(u.get("category"))):
            problems.append(f"{name}: category is A01..A10, config or packages")
        if (text(u.get("surface")), u.get("category")) in seen:
            problems.append(f"{name}: listed twice")
        seen.add((text(u.get("surface")), u.get("category")))
        status = u.get("status")
        if status not in STATUSES:
            problems.append(f"{name}: status is checked, not-checked, out-of-scope or recheck, not {status!r}")
        elif status == "checked" and not text(u.get("evidence")):
            problems.append(f"{name}: checked says what showed it (file:line, a test, a config value)")
        elif status != "checked" and not text(u.get("reason")):
            problems.append(f"{name}: {status} says why")
        files = u.get("files")
        if not isinstance(files, list) or not files:
            problems.append(f"{name}: names no files, so the next scan can't tell whether it changed")
        else:
            problems += [f"{name}: {p} isn't in the repo" for p in files if line_count(repo, p) is None]
    return problems


def changed_since(repo: Path, commit: str) -> set[str] | None:
    """Files changed between the commit and the working tree, or None when git can't say."""
    done = subprocess.run(["git", "diff", "--name-only", commit], cwd=repo, capture_output=True, text=True)
    if done.returncode != 0:
        return None
    untracked = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=repo,
                               capture_output=True, text=True).stdout
    return {norm(p) for p in (done.stdout + untracked).split() if p}


def head(repo: Path) -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()


def carry(previous: Path, new: Path, repo: Path) -> str:
    findings, coverage = load(previous / "findings.json"), load(previous / "coverage.json")
    since = text(coverage.get("commit"))
    changed = changed_since(repo, since) if since else None
    if changed is None:
        raise RecordError(f"git can't compare with {since or 'a missing commit'}: start a fresh scan")
    units, kept, again = [], 0, 0
    for u in coverage.get("units", []):
        touched = any(norm(p) in changed for p in u.get("files", []))
        if u.get("status") == "checked" and not touched:
            units.append({**u, "carried_from": since})
            kept += 1
        elif u.get("status") == "out-of-scope" and not touched:
            units.append(u)
        else:
            reason = "its files changed" if touched else f"was {u.get('status')} last time"
            units.append({k: v for k, v in u.items() if k not in ("evidence", "carried_from")} | {"status": "recheck", "reason": reason})
            again += 1
    carried, reverify = [], []
    for f in findings.get("findings", []):
        m = WHERE.match(text(f.get("where")))
        touched = m is None or norm(m.group("path")) in changed
        if touched or f.get("verdict") == "needs-check":
            reverify.append({**f, "why_again": "its file changed" if touched else "still open"})
        else:
            carried.append({**f, "carried_from": since})
    new.mkdir(parents=True, exist_ok=True)
    now = head(repo)
    (new / "coverage.json").write_text(json.dumps({"commit": now, "units": units}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (new / "findings.json").write_text(json.dumps({"commit": now, "findings": carried}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (new / "to-verify.json").write_text(json.dumps(reverify, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return (f"carried {kept} checked units and {len(carried)} findings; {again} units to recheck and "
            f"{len(reverify)} findings back to the verifier (to-verify.json)")


def report(folder: Path) -> str:
    findings, coverage = load(folder / "findings.json"), load(folder / "coverage.json")
    items, units = findings.get("findings", []), coverage.get("units", [])
    confirmed = sorted((f for f in items if f.get("verdict") == "confirmed"), key=lambda f: SEVERITIES.index(f.get("severity", "low")))
    open_ = [f for f in items if f.get("verdict") == "needs-check"]
    rejected = [f for f in items if f.get("verdict") == "rejected"]
    by_status = {s: [u for u in units if u.get("status") == s] for s in STATUSES}
    lines = [f"# Security scan at {text(coverage.get('commit'))[:12]}", ""]
    lines.append(f"Confirmed {len(confirmed)}, needs checking {len(open_)}, rejected {len(rejected)}. "
                 f"Checked {len(by_status['checked'])} of {len(units)} units.")
    if confirmed:
        lines += ["", "## Confirmed"]
        lines += [f"- **{f['severity']}** {f['category']} `{f['where']}`: {f['who']} sends {f['input']} past {f['guard']}; "
                  f"{f['harm']}. Verified: {f['verified']}" for f in confirmed]
    if open_:
        lines += ["", "## Needs checking (no severity until settled)"]
        lines += [f"- {f['category']} `{f['where']}`: {f['harm']}. Settles it: {f['open_fact']}" for f in open_]
    if rejected:
        lines += ["", "## Rejected"]
        lines += [f"- {f['category']} `{f['where']}`: {f['harm']}. Disproved by {f['disproved_by']}" for f in rejected]
    lines += ["", "## What was looked at"]
    if not confirmed and not open_ and by_status["checked"]:
        lines.append("No finding in the units checked. That says nothing about the units below.")
    for status, title in (("recheck", "To check again"), ("not-checked", "Not checked"), ("out-of-scope", "Out of scope")):
        if by_status[status]:
            lines.append(f"{title}: " + "; ".join(f"{u['surface']} ({u['category']}): {u['reason']}" for u in by_status[status]))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("dir", type=Path)
    c.add_argument("--repo", type=Path, default=Path("."))
    k = sub.add_parser("carry")
    k.add_argument("previous", type=Path)
    k.add_argument("new", type=Path)
    k.add_argument("--repo", type=Path, default=Path("."))
    r = sub.add_parser("report")
    r.add_argument("dir", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            problems = check_findings(load(args.dir / "findings.json"), args.repo)
            problems += check_coverage(load(args.dir / "coverage.json"), args.repo)
            for p in problems:
                print(p)
            if not problems:
                print("record complete")
            return 1 if problems else 0
        print(carry(args.previous, args.new, args.repo) if args.command == "carry" else report(args.dir))
        return 0
    except RecordError as problem:
        print(f"scan record: {problem}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
