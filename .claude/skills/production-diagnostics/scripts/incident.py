#!/usr/bin/env python3
"""An incident while it runs: its severity, a live timeline, a time box per hypothesis, and the update due.

    python incident.py start  --dir DIR --severity 1-4 --summary TEXT [--tz +03:00] [--every MINUTES]
    python incident.py note   --dir DIR TEXT [--source TEXT] [--at TIME]   # --at: something earlier
    python incident.py try    --dir DIR TEXT --predicts TEXT     # a hypothesis and what it predicts, boxed to 15 minutes
    python incident.py result --dir DIR H1 confirmed|ruled-out --evidence TEXT
    python incident.py status --dir DIR
    python incident.py update --dir DIR [--impact TEXT]          # a draft for the people waiting; never sent
    python incident.py close  --dir DIR --fix TEXT

The folder holds `incident.json` (the state) and `events.csv` (time,what,source), the timeline a
postmortem reads beside the log exports. Each command takes --now (ISO time) so a replay or a test sets
the clock. Times are written in UTC; --tz, a fixed offset, is how they are shown, so no tzdata is needed.
Long digit runs and emails are masked in everything written: the timeline gets shared.

An update is due every --every minutes (by severity: 1 → 30, 2 → 60, 3 → 120, 4 → none unless set).
`status` says when a hypothesis has run past its box and when an update is late. Exit 1 on a bad command.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BOX = timedelta(minutes=15)
CADENCE = {1: 30, 2: 60, 3: 120, 4: 0}
STATE = "incident.json"
EVENTS = "events.csv"
DIGITS = re.compile(r"\b\d{9,}\b")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")


class IncidentError(Exception):
    pass


def mask(text: str) -> str:
    return EMAIL.sub("[email]", DIGITS.sub(lambda m: "*" * (len(m.group()) - 4) + m.group()[-4:], text))


def offset(text: str) -> timezone:
    m = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", text.strip())
    if not m:
        raise IncidentError(f"--tz takes a fixed offset such as +03:00, not {text!r}")
    delta = timedelta(hours=int(m.group(2)), minutes=int(m.group(3)))
    return timezone(-delta if m.group(1) == "-" else delta)


def parse_now(text: str | None) -> datetime:
    if not text:
        return datetime.now(timezone.utc)
    when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if when.tzinfo is None:
        raise IncidentError("--now needs an offset or Z: a time without one could be read in two zones")
    return when.astimezone(timezone.utc)


def iso(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def shown(when: datetime, state: dict) -> str:
    return when.astimezone(offset(state["tz"])).strftime("%H:%M") + f" ({state['tz']})"


def load(folder: Path) -> dict:
    path = folder / STATE
    if not path.exists():
        raise IncidentError(f"no incident in {folder}: run 'start' first")
    return json.loads(path.read_text(encoding="utf-8"))


def save(folder: Path, state: dict) -> None:
    (folder / STATE).write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def event(folder: Path, when: datetime, what: str, source: str) -> None:
    """Adds a row and keeps the file in time order: a note can be about something earlier (--at)."""
    path = folder / EVENTS
    rows = []
    if path.exists():
        with open(path, encoding="utf-8", newline="") as f:
            rows = list(csv.reader(f))[1:]
    rows.append([iso(when), mask(what), mask(source)])
    rows.sort(key=lambda r: r[0])  # ISO UTC times sort as text; equal times keep the order they came in
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["time", "what", "source"])
    writer.writerows(rows)
    path.write_text(buffer.getvalue(), encoding="utf-8", newline="")


def open_state(state: dict) -> None:
    if state.get("closed"):
        raise IncidentError("the incident is closed")


def start(folder: Path, severity: int, summary: str, tz: str, every: int | None, now: datetime) -> str:
    if (folder / STATE).exists():
        raise IncidentError(f"{folder} already holds an incident")
    if severity not in CADENCE:
        raise IncidentError("severity is 1 (worst) to 4")
    offset(tz)
    folder.mkdir(parents=True, exist_ok=True)
    cadence = CADENCE[severity] if every is None else every
    state = {"severity": severity, "summary": mask(summary), "tz": tz, "every": cadence, "started": iso(now),
             "last_update": None, "hypotheses": [], "closed": None}
    save(folder, state)
    event(folder, now, f"Incident opened, severity {severity}: {summary}", "incident")
    due = f"first update due {shown(now + timedelta(minutes=cadence), state)}" if cadence else "no update cadence"
    return f"opened, severity {severity}; {due}"


def note(folder: Path, text: str, source: str, at: datetime | None, now: datetime) -> str:
    state = load(folder)
    open_state(state)
    when = at or now
    if when > now:
        raise IncidentError("--at is when it happened: it can't be later than now")
    event(folder, when, text, source or "note")
    return f"noted at {shown(when, state)}"


def try_hypothesis(folder: Path, text: str, predicts: str, now: datetime) -> str:
    state = load(folder)
    open_state(state)
    if not predicts.strip():
        raise IncidentError("a hypothesis says what it predicts: 'if this is the cause, <what you'll see>'. "
                            "One you can't test that way is a hunch; sharpen it or drop it")
    running = [h for h in state["hypotheses"] if h["result"] is None]
    if running:
        raise IncidentError(f"{running[0]['id']} is still open: rule it in or out first ('result')")
    hid = f"H{len(state['hypotheses']) + 1}"
    state["hypotheses"].append({"id": hid, "text": mask(text), "predicts": mask(predicts), "started": iso(now),
                                "result": None, "evidence": None, "ended": None})
    save(folder, state)
    event(folder, now, f"{hid} tried: {text}; predicts: {predicts}", "hypothesis")
    return f"{hid} until {shown(now + BOX, state)}"


def result(folder: Path, hid: str, verdict: str, evidence: str, now: datetime) -> str:
    state = load(folder)
    open_state(state)
    if not evidence.strip():
        raise IncidentError("a result names its evidence: a log line and its time, a chart, a commit")
    found = next((h for h in state["hypotheses"] if h["id"] == hid), None)
    if found is None:
        raise IncidentError(f"no hypothesis {hid}")
    if found["result"] is not None:
        raise IncidentError(f"{hid} is already {found['result']}")
    found.update(result=verdict, evidence=mask(evidence), ended=iso(now))
    save(folder, state)
    event(folder, now, f"{hid} {verdict}: {found['text']}; evidence: {evidence}", "hypothesis")
    return f"{hid} {verdict}"


def due(state: dict) -> datetime | None:
    if not state["every"]:
        return None
    last = state["last_update"] or state["started"]
    return parse_now(last) + timedelta(minutes=state["every"])


def status(folder: Path, now: datetime) -> str:
    state = load(folder)
    started = parse_now(state["started"])
    lines = [f"Severity {state['severity']}: {state['summary']}",
             f"Open {int((now - started).total_seconds() // 60)} min, since {shown(started, state)}"]
    if state["closed"]:
        lines.append(f"Closed {shown(parse_now(state['closed']['at']), state)}: {state['closed']['fix']}")
        return "\n".join(lines)
    for h in state["hypotheses"]:
        if h["result"]:
            lines.append(f"{h['id']} {h['result']}: {h['text']} ({h['evidence']})")
            continue
        left = parse_now(h["started"]) + BOX - now
        if left.total_seconds() < 0:
            lines.append(f"{h['id']} OVER ITS BOX by {int(-left.total_seconds() // 60)} min: {h['text']}. "
                         "Rule it in or out with what you have, or write down why it gets more time.")
        else:
            lines.append(f"{h['id']} open, {int(left.total_seconds() // 60)} min left: {h['text']} "
                         f"(predicts: {h.get('predicts') or 'nothing written'})")
    if not state["hypotheses"]:
        lines.append("No hypothesis yet: name one and box it ('try').")
    next_due = due(state)
    if next_due is None:
        lines.append("No update cadence.")
    elif now >= next_due:
        lines.append(f"UPDATE LATE since {shown(next_due, state)}: draft one ('update').")
    else:
        lines.append(f"Next update due {shown(next_due, state)}.")
    return "\n".join(lines)


def update(folder: Path, impact: str, now: datetime) -> str:
    state = load(folder)
    open_state(state)
    ruled = [h for h in state["hypotheses"] if h["result"] == "ruled-out"]
    confirmed = [h for h in state["hypotheses"] if h["result"] == "confirmed"]
    running = [h for h in state["hypotheses"] if h["result"] is None]
    state["last_update"] = iso(now)
    save(folder, state)
    event(folder, now, "Update drafted for the people waiting", "incident")
    next_due = due(state)
    body = [f"Incident update, {shown(now, state)}. Severity {state['severity']}: {state['summary']}"]
    if impact:
        body.append(f"Impact: {mask(impact)}")
    if confirmed:
        body.append("Cause found: " + "; ".join(f"{h['text']} ({h['evidence']})" for h in confirmed))
    if running:
        body.append("Checking now: " + "; ".join(h["text"] for h in running))
    if ruled:
        body.append("Ruled out: " + "; ".join(h["text"] for h in ruled))
    if next_due:
        body.append(f"Next update by {shown(next_due, state)}.")
    body.append("(Draft: read it, then send it yourself.)")
    return "\n".join(body)


def close(folder: Path, fix: str, now: datetime) -> str:
    state = load(folder)
    open_state(state)
    if not fix.strip():
        raise IncidentError("close says what fixed it")
    open_ones = [h["id"] for h in state["hypotheses"] if h["result"] is None]
    if open_ones:
        raise IncidentError(f"{', '.join(open_ones)} still open: give each a result first")
    state["closed"] = {"at": iso(now), "fix": mask(fix)}
    save(folder, state)
    event(folder, now, f"Closed: {fix}", "incident")
    return f"closed; the timeline for the postmortem is {folder / EVENTS}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    commands = {name: sub.add_parser(name) for name in ("start", "note", "try", "result", "status", "update", "close")}
    for p in commands.values():
        p.add_argument("--dir", type=Path, required=True)
        p.add_argument("--now")
    commands["start"].add_argument("--severity", type=int, required=True)
    commands["start"].add_argument("--summary", required=True)
    commands["start"].add_argument("--tz", default="+00:00")
    commands["start"].add_argument("--every", type=int)
    commands["note"].add_argument("text")
    commands["note"].add_argument("--source", default="")
    commands["note"].add_argument("--at", help="when it happened, if earlier than now (ISO time with offset)")
    commands["try"].add_argument("text")
    commands["try"].add_argument("--predicts", required=True, help="what you'll see if it is the cause")
    commands["result"].add_argument("id")
    commands["result"].add_argument("verdict", choices=["confirmed", "ruled-out"])
    commands["result"].add_argument("--evidence", required=True)
    commands["update"].add_argument("--impact", default="")
    commands["close"].add_argument("--fix", required=True)
    args = parser.parse_args(argv)
    try:
        now = parse_now(args.now)
        out = {
            "start": lambda: start(args.dir, args.severity, args.summary, args.tz, args.every, now),
            "note": lambda: note(args.dir, args.text, args.source, parse_now(args.at) if args.at else None, now),
            "try": lambda: try_hypothesis(args.dir, args.text, args.predicts, now),
            "result": lambda: result(args.dir, args.id, args.verdict, args.evidence, now),
            "status": lambda: status(args.dir, now),
            "update": lambda: update(args.dir, args.impact, now),
            "close": lambda: close(args.dir, args.fix, now),
        }[args.command]()
    except (IncidentError, ValueError, OSError) as problem:
        print(f"incident: {problem}", file=sys.stderr)
        return 1
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
