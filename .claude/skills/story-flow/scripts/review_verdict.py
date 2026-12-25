#!/usr/bin/env python3
"""The review stage's verdict: READY, NEEDS WORK or NOT READY.

    review_verdict.py --qa qa.json --findings findings.json [--changed-lines N] [--json]
                      [--record KEY --repo DIR]

qa.json is `qa_verdict.py --json`. findings.json is the reviewers' list after the fresh agent ran each case:

    {"severity": "blocker|should|nit", "where": "code|story|design", "task": "T2", "text": "...", "at": "File.cs:12",
     "case": "Given a visit that started, when it is cancelled, it is cancelled; AC2 says refused",
     "ran": {"how": "test|command|read", "holds": true, "shows": "Cancel_Started: expected Refused, got Cancelled"}}

A blocker or a should counts only with a case that was run and holds. Without one it doesn't block, and it isn't
hidden: it is in the verdict as not counted, with why. A case that was run and doesn't happen drops its finding.
A nit needs no case.
With --record, each nit and each finding not counted also goes to the ledger's findings left for later
(`ledger.py mr-notes`).

NOT READY: the problem is in the story or the design (a confirmed blocker there, or criteria only
           inferred and not yet confirmed): back to prepare with the question, before more code.
NEEDS WORK: the code: a confirmed blocker or should, a criterion not proven, a change no test noticed, or
            the tests' strength not measured. The tasks named in the findings go back to build.
READY: none of those. On a big change with no finding at all, a note says to have a fresh agent look
       again: a clean sweep is a reason to check, not to relax.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

BIG_CHANGE = 200
WAYS = ("test", "command", "read")


def unproven(finding: dict) -> str | None:
    """Why a finding can't block; None when its case was run and somebody saw the answer."""
    ran = finding.get("ran") or {}
    if not (finding.get("case") or "").strip():
        return "no case"
    if not ran:
        return "its case wasn't run"
    if ran.get("how") not in WAYS:
        return "it doesn't say how it was run"
    if type(ran.get("holds")) is not bool:
        return "it doesn't say if the case holds"
    return None if (ran.get("shows") or "").strip() else "nothing shows it"


def decide(qa: dict, findings: list[dict], changed_lines: int | None) -> dict:
    serious = [f for f in findings if f.get("severity") in ("blocker", "should")]
    not_counted = [{"text": f["text"], "severity": f["severity"], "why": why} for f in serious if (why := unproven(f))]
    counted = [f for f in serious if not unproven(f)]
    dropped = [f for f in counted if not f["ran"]["holds"]]
    counted = [f for f in counted if f["ran"]["holds"]]
    story = [f for f in counted if f.get("where") in ("story", "design")]
    code = [f for f in counted if f.get("where", "code") == "code"]
    reasons = []
    notes = [f"not counted: {n['severity']}, {n['text']} ({n['why']})" for n in not_counted]
    notes += [f"dropped: {f['text']} (its case doesn't happen: {f['ran']['shows']})" for f in dropped]
    if story or qa.get("inferred"):
        reasons += [f"{f['where']}: {f['text']}" for f in story]
        if qa.get("inferred"):
            reasons.append(f"{qa['inferred']} criteria are inferred, not confirmed by the story's owner")
        verdict = "NOT READY"
    elif code or qa.get("verdict") != "YES":
        reasons += [f"{f.get('task') or 'code'}: {f['text']} ({f['severity']})" for f in code]
        reasons += qa.get("reasons", [])
        if qa.get("verdict") == "CAN'T SAY":
            reasons += qa.get("notes", [])
        verdict = "NEEDS WORK"
    else:
        verdict = "READY"
        if not findings and (changed_lines or 0) >= BIG_CHANGE:  # no-mutate: 0 or 1 lines are both far below a big change
            notes.append(f"no finding at all on {changed_lines} changed lines: have a fresh agent look again before the MR")
    tasks = sorted({f["task"] for f in code if f.get("task")}) if verdict == "NEEDS WORK" else []
    return {"verdict": verdict, "tasks": tasks, "reasons": reasons, "notes": notes, "not_counted": not_counted}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])  # no-mutate: help text
    p.add_argument("--qa", type=Path, required=True)
    p.add_argument("--findings", type=Path, required=True)
    p.add_argument("--changed-lines", type=int)
    p.add_argument("--json", action="store_true")
    p.add_argument("--record", metavar="KEY", help="write the verdict to this story's ledger")
    p.add_argument("--repo", default=".")
    a = p.parse_args(argv)
    qa = json.loads(a.qa.read_text(encoding="utf-8-sig"))
    findings = json.loads(a.findings.read_text(encoding="utf-8-sig"))
    r = decide(qa, findings, a.changed_lines)
    if a.record:
        evidence = "; ".join(r["reasons"]) or f"criteria proven {qa.get('proven')}/{qa.get('criteria')}, no blocking finding"
        evidence = "; ".join([evidence, *(n for n in r["notes"] if n.startswith("not counted: "))])
        cmd = [sys.executable, str(Path(__file__).with_name("ledger.py")), "--repo", a.repo, "verdict", a.record,
               r["verdict"], "--evidence", evidence] + (["--tasks", ",".join(r["tasks"])] if r["tasks"] else [])
        done = subprocess.run(cmd, capture_output=True, text=True)
        if done.returncode:
            sys.exit(done.stderr.strip() or "review_verdict: couldn't record the verdict")
        # Neither changes the verdict; they go to the ledger so the MR lists them after any compact.
        for f in findings:
            why = unproven(f) if f.get("severity") != "nit" else None
            if f.get("severity") == "nit" or why:
                defer = [sys.executable, str(Path(__file__).with_name("ledger.py")), "--repo", a.repo, "defer", a.record,
                         f"{f['severity']} not proven, {why}: {f['text']}" if why else f["text"],
                         "--severity", "non-blocking" if why else "nit"] + (["--where", f["at"]] if f.get("at") else []) \
                    + (["--task", f["task"]] if f.get("task") else [])
                subprocess.run(defer, capture_output=True, text=True, check=True)  # no-mutate: quiet, and it follows a verdict the same ledger took
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))  # no-mutate: the same JSON once parsed
    else:
        tasks = f" ({', '.join(r['tasks'])})" if r["tasks"] else ""
        print(f"Verdict: {r['verdict']}{tasks}")
        for line in r["reasons"]:
            print(f"- {line}")
        for line in r["notes"]:
            print(f"- note: {line}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
