#!/usr/bin/env python3
"""What a session spent its time on, from its transcript: repeated work, stumbles, gates that sent a turn
back, compacts and size. Each finding cites `transcript:line`, so a reader can open the place and check it.

    python session_report.py ~/.claude/projects/<folder>/<session>.jsonl [more.jsonl ...] [--json]
    python session_report.py --session <id>          # finds it under ~/.claude/projects
    python session_report.py --story PROJ-123        # what one story took, over every session that worked on it

**Cost and time per story.** A row belongs to the story whose key is in its branch's name, or, before that branch
exists, to the last story the ledger was asked about, until that story is done. The cost is each answer's tokens at
the list prices in `prices.json` (its date is printed), the session's subagents included: on a subscription it is usage,
not a bill. A transcript doesn't hold every request (a compact's, for one), so the real cost is somewhat higher; Claude
Code's own total for the session is printed when the transcript has it. Working time is the time between rows; waiting is the time before a prompt or an answer to a question, and
any silence over 30 minutes. A permission prompt left open looks like work. These numbers say what a story took. They
never say what was saved: that needs the same work measured without the harness.

It reads only and prints counts, tool names, file names and line numbers: never a prompt, a command's
text, a tool's output or a full path. What it can't judge (a plan ignored, a question that should have
been asked) is for the reader, starting from the lines it cites.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

REPEAT = 3          # the same call this many times is repeated work
READ_AGAIN = 4      # the same file read this many times
STUMBLE = 3         # this many failed calls of one tool in a row
SILENCE = timedelta(minutes=30)  # nothing written for longer than this is nobody working
PRICES = json.loads((Path(__file__).resolve().parent / "prices.json").read_text(encoding="utf-8"))
MODEL = re.compile(r"claude-[a-z]+-\d+(?:-\d{1,2})?(?!\d)")
STORY = re.compile(r"(?:^|/)([A-Za-z][A-Za-z0-9]*-\d+)(?![A-Za-z0-9])")
LEDGER = re.compile(r"\b(?:ledger|story_start)\.py[\"']?\s+(?:([a-z-]+)\s+)?([A-Za-z][A-Za-z0-9]*-\d+)\b(?:\s+(done)\b)?")
GATES = [("done gate", re.compile(r"\bDone gate:")), ("review gate", re.compile(r"\bReview gate\b")),
         ("story gate", re.compile(r"\bStory gate\b")), ("task list", re.compile(r"\bTask list\b")),
         ("flaky", re.compile(r"\bFlaky\b")), ("probe lines", re.compile(r"\bProbe lines\b")),
         ("other stop hook", re.compile(r"Stop hook feedback"))]


def rows(path: Path):
    """(line number, row) for every JSON row; a line that isn't JSON is skipped."""
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        for n, line in enumerate(f, start=1):
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                yield n, row


def content(row: dict) -> list:
    c = (row.get("message") or {}).get("content")
    if isinstance(c, str):
        return [{"type": "text", "text": c}]
    return [b for b in c or [] if isinstance(b, dict)]


def text_of(block: dict) -> str:
    c = block.get("content") if block.get("type") == "tool_result" else block.get("text")
    if isinstance(c, list):
        return " ".join(str(x.get("text", "")) for x in c if isinstance(x, dict))
    return str(c or "")


def fingerprint(name: str, tool_input) -> str:
    return name + ":" + hashlib.sha256(json.dumps(tool_input, sort_keys=True).encode()).hexdigest()[:10]


def price(model: str | None, usage: dict) -> float | None:
    """One answer's cost in dollars at the list prices, or None for a model the table doesn't have."""
    name = MODEL.search(model or "")
    rates = PRICES["models"].get(name[0]) if name else None
    if rates is None:
        return None
    count = lambda source, key: int(source.get(key) or 0)  # noqa: E731
    fresh, read, written, out = (count(usage, k) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"))
    hour = min(count(usage.get("cache_creation") or {}, "ephemeral_1h_input_tokens"), written)
    if "over_100k" in rates and fresh + read + written > 100_000:
        rates = rates["over_100k"]
    dollars = (fresh * rates["input"] + read * rates["cache_read"] + out * rates["output"]
               + (written - hour) * rates["input"] * 1.25 + hour * rates["input"] * 2) / 1_000_000
    dollars *= (2 if usage.get("speed") == "fast" else 1) * (1.1 if usage.get("inference_geo") == "us" else 1)
    return dollars + count(usage.get("server_tool_use") or {}, "web_search_requests") * 0.01


def when(row: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(str(row.get("timestamp")).replace("Z", "+00:00"))
    except ValueError:
        return None


def is_prompt(row: dict) -> bool:
    """The developer's own words: not a tool's result, and not a hook sending the turn back."""
    blocks = content(row)
    if row.get("type") != "user" or any(b.get("type") == "tool_result" for b in blocks):
        return False
    said = " ".join(text_of(b) for b in blocks)
    return bool(blocks) and not any(rx.search(said) for _, rx in GATES)


class Spent:
    """What each story took, over one session or several. An answer or a row copied into a resumed session counts once."""

    def __init__(self) -> None:
        self.answers: set = set()
        self.seen: set = set()

    def session(self, path: Path) -> list[dict]:
        stories: dict[str | None, dict] = {}
        timeline: list[tuple[datetime, str | None]] = []
        ledger, before, asked = None, None, set()

        def story(key: str | None) -> dict:
            return stories.setdefault(key, {"story": key, "cost": 0.0, "unpriced": set(), "working": timedelta(), "waiting": timedelta(),
                                            "output_tokens": 0, "requests": 0})

        for n, row in rows(path):
            if row.get("type") not in ("user", "assistant") or row.get("isSidechain"):
                continue
            blocks = content(row)
            started = [m for b in blocks if b.get("type") == "tool_use" and isinstance(b.get("input"), dict)
                       for m in LEDGER.finditer(str(b["input"].get("command") or ""))]
            if started:
                ledger = started[-1][2].upper()
            key = on_branch(row) or ledger
            if started and started[-1][1] == "stage" and started[-1][3]:
                ledger = None  # this story is done: what follows on main isn't its
            self.answer(row, (path.name, n), key, story)
            now, new = when(row), (row.get("uuid") or (path.name, n)) not in self.seen
            self.seen.add(row.get("uuid") or (path.name, n))
            if now:
                timeline.append((now, key))
                if before and new and now > before[0]:
                    gap = now - before[0]
                    answered = any(str(b.get("tool_use_id")) in asked for b in blocks if b.get("type") == "tool_result")
                    if not (is_prompt(row) or answered or gap > SILENCE):
                        story(key)["working"] += gap
                    elif before[1] == key:  # the time between two stories is neither's
                        story(key)["waiting"] += gap
                before = (now, key)
            asked |= {str(b.get("id")) for b in blocks if b.get("name") == "AskUserQuestion"}
        for side in sorted((path.parent / path.stem / "subagents").glob("**/*.jsonl")):
            for n, row in rows(side):
                now = when(row)
                key = on_branch(row) or next((k for t, k in reversed(timeline) if now and t <= now), None)
                self.answer(row, (side.name, n), key, story)
        timed = bool(timeline)
        return [{"story": s["story"], "cost": s["cost"], "unpriced": sorted(s["unpriced"]),
                 "working_minutes": round(s["working"].total_seconds() / 60) if timed else None,
                 "waiting_minutes": round(s["waiting"].total_seconds() / 60) if timed else None,
                 "output_tokens": s["output_tokens"], "requests": s["requests"]}
                for s in sorted(stories.values(), key=lambda s: s["story"] is None) if s["requests"] or s["working"] or s["waiting"]]

    def answer(self, row: dict, place: tuple, key: str | None, story) -> None:
        message = row.get("message") or {}
        usage, model = message.get("usage") or {}, message.get("model")
        # An answer is written as a row for each of its blocks, each with the whole answer's usage.
        if row.get("type") != "assistant" or not usage or model == "<synthetic>" or (message.get("id") or place) in self.answers:
            return
        self.answers.add(message.get("id") or place)
        s, cost = story(key), price(model, usage)
        s["requests"] += 1
        s["output_tokens"] += int(usage.get("output_tokens") or 0)
        if cost is None:
            s["unpriced"].add(str(model or "a model the transcript doesn't name"))
        else:
            s["cost"] += cost


def on_branch(row: dict) -> str | None:
    found = STORY.search(str(row.get("gitBranch") or ""))
    return found[1].upper() if found else None


def analyse(path: Path) -> dict:
    calls: dict[str, list[int]] = defaultdict(list)
    names: dict[str, str] = {}
    reads: dict[str, list[int]] = defaultdict(list)
    errors: list[tuple[int, str]] = []
    gates: dict[str, list[int]] = defaultdict(list)
    compacts: list[tuple[int, int]] = []
    biggest: list[tuple[int, int, str]] = []
    by_id: dict[str, str] = {}
    prompts, output_tokens, peak, own_total, answers = 0, 0, (0, 0), None, set()
    for n, row in rows(path):
        kind = row.get("type")
        if kind == "system" and row.get("subtype") == "compact_boundary":
            meta = row.get("compactMetadata") or {}
            compacts.append((n, int(meta.get("preTokens") or 0) if isinstance(meta, dict) else 0))
        if kind == "cost-state" and isinstance(row.get("totalCostUSD"), (int, float)):
            own_total = row["totalCostUSD"]
        if kind == "assistant":
            usage = (row.get("message") or {}).get("usage") or {}
            answer = (row.get("message") or {}).get("id") or n
            output_tokens += 0 if answer in answers else int(usage.get("output_tokens") or 0)
            answers.add(answer)
            context = sum(int(usage.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            if context > peak[1]:
                peak = (n, context)
            for b in content(row):
                if b.get("type") == "tool_use":
                    name = str(b.get("name") or "?")
                    key = fingerprint(name, b.get("input"))
                    calls[key].append(n)
                    names[key] = name
                    by_id[str(b.get("id"))] = name
                    path_in = (b.get("input") or {}).get("file_path") if isinstance(b.get("input"), dict) else None
                    if name == "Read" and path_in:
                        reads[Path(str(path_in).replace("\\", "/")).name].append(n)
        if kind == "user":
            blocks = content(row)
            if any(b.get("type") == "text" for b in blocks) and not any(b.get("type") == "tool_result" for b in blocks):
                said = " ".join(text_of(b) for b in blocks)
                gate = next((g for g, rx in GATES if rx.search(said)), None)
                if gate:
                    gates[gate].append(n)
                else:
                    prompts += 1
            for b in blocks:
                if b.get("type") != "tool_result":
                    continue
                name = by_id.get(str(b.get("tool_use_id")), "?")
                size = len(text_of(b))
                biggest.append((size, n, name))
                if b.get("is_error"):
                    errors.append((n, name))
    repeated = sorted(((names[k], lines) for k, lines in calls.items() if len(lines) >= REPEAT), key=lambda x: -len(x[1]))
    return {
        "transcript": path.name,
        "prompts": prompts,
        "tool_calls": sum(len(v) for v in calls.values()),
        "output_tokens": output_tokens,
        "own_total": own_total,
        "stories": Spent().session(path),
        "peak_context": {"line": peak[0], "tokens": peak[1]},
        "compacts": [{"line": n, "before_tokens": t} for n, t in compacts],
        "repeated_calls": [{"tool": t, "times": len(lines), "lines": lines} for t, lines in repeated],
        "files_read_again": [{"file": f, "times": len(lines), "lines": lines}
                             for f, lines in sorted(reads.items(), key=lambda x: -len(x[1])) if len(lines) >= READ_AGAIN],
        "errors": len(errors),
        "stumbles": stumbles(errors),
        "sent_back": {g: lines for g, lines in gates.items()},
        "biggest_results": [{"line": n, "tool": name, "chars": size} for size, n, name in sorted(biggest, reverse=True)[:5] if size],
    }


def stumbles(errors: list[tuple[int, str]]) -> list[dict]:
    """Failed calls of one tool in a row, at least STUMBLE of them."""
    out, run = [], []
    for n, name in errors + [(0, "")]:
        if run and name == run[-1][1]:
            run.append((n, name))
            continue
        if len(run) >= STUMBLE:
            out.append({"tool": run[0][1], "times": len(run), "lines": [x[0] for x in run]})
        run = [(n, name)]
    return out


def cite(name: str, lines: list[int], most: int = 6) -> str:
    shown = ", ".join(f"{name}:{n}" for n in lines[:most])
    return shown + (f" and {len(lines) - most} more" if len(lines) > most else "")


def minutes(n: int | None) -> str:
    return "?" if n is None else f"{n} min" if n < 60 else f"{n // 60} h {n % 60:02d} min"


def money(s: dict) -> str:
    return f"${s['cost']:,.2f}" + (" + ?" if s["unpriced"] else "") if s["cost"] or not s["unpriced"] else "?"


def spent_row(name: str, s: dict) -> str:
    return f"| {name} | {money(s)} | {minutes(s['working_minutes'])} | {minutes(s['waiting_minutes'])} | {s['output_tokens']:,} | {s['requests']} |"


def spent_table(first: str, lines: list[str], found: list[dict]) -> list[str]:
    unpriced = sorted({m for s in found for m in s["unpriced"]})
    return ["## Cost and time", "", f"| {first} | Cost | Working | Waiting | Output tokens | Answers |", "|---|---|---|---|---|---|", *lines, "",
            f"The cost is an estimate at the list prices of {PRICES['as_of']}, subagents included. On a subscription it is usage, not a bill. "
            "A transcript doesn't hold every request, so the real cost is somewhat higher."
            + (f" There is no price for {', '.join(unpriced)}, so its answers are not in the cost." if unpriced else "")]


def story_report(key: str, home: Path) -> str | None:
    """What one story took, a line for each session that worked on it; None when none did."""
    key, spent, found = key.upper(), Spent(), []
    sessions = [p for p in (home / ".claude" / "projects").glob("*/*.jsonl") if key in p.read_text(encoding="utf-8", errors="replace").upper()]
    # Oldest first, so what a resumed session copied is counted in the session that did it.
    for path in sorted(sessions, key=lambda p: (max((str(r.get("timestamp") or "") for _, r in rows(p)), default=""), p.name)):
        found += [(path.name, s) for s in spent.session(path) if s["story"] == key]
    if not found:
        return None
    each = [s for _, s in found]
    add = lambda k: None if all(s[k] is None for s in each) else sum(s[k] or 0 for s in each)  # noqa: E731
    total = {"cost": add("cost"), "unpriced": sorted({m for s in each for m in s["unpriced"]}), "working_minutes": add("working_minutes"),
             "waiting_minutes": add("waiting_minutes"), "output_tokens": add("output_tokens"), "requests": add("requests")}
    return "\n".join([f"# {key}", "", *spent_table("Session", [spent_row(n, s) for n, s in found] + [spent_row("**Total**", total)], each)])


def render(r: dict) -> str:
    t = r["transcript"]
    out = [f"# {t}", "",
           f"{r['prompts']} prompts, {r['tool_calls']} tool calls, {r['errors']} failed, {r['output_tokens']:,} output tokens; "
           f"the largest context {r['peak_context']['tokens']:,} tokens ({t}:{r['peak_context']['line']}); "
           f"{len(r['compacts'])} compacts."]
    findings = []
    for c in r["repeated_calls"]:
        findings.append(f"- **Repeated work:** the same {c['tool']} call {c['times']} times ({cite(t, c['lines'])}).")
    for f in r["files_read_again"]:
        findings.append(f"- **Read again:** {f['file']} {f['times']} times ({cite(t, f['lines'])}).")
    for s in r["stumbles"]:
        findings.append(f"- **Stumble:** {s['times']} failed {s['tool']} calls in a row ({cite(t, s['lines'])}).")
    for gate, lines in sorted(r["sent_back"].items(), key=lambda x: -len(x[1])):
        times = "once" if len(lines) == 1 else f"{len(lines)} times"
        findings.append(f"- **Sent back by the {gate}:** {times} ({cite(t, lines)}).")
    for c in r["compacts"]:
        findings.append(f"- **Compact** at {t}:{c['line']}, from {c['before_tokens']:,} tokens.")
    out += ["", "## Signals"] + (findings or ["- None: no repeated call, no stumble, nothing sent back."])
    if r["stories"]:
        out += ["", *spent_table("Story", [spent_row(s["story"] or "no story", s) for s in r["stories"]], r["stories"])]
        if r["own_total"] is not None:
            out += [f"Claude Code's own total for the whole session: ${r['own_total']:,.2f}."]
    if r["biggest_results"]:
        out += ["", "Largest tool results: " + "; ".join(f"{b['tool']}, {b['chars']:,} characters ({t}:{b['line']})"
                                                        for b in r["biggest_results"][:3]) + "."]
    return "\n".join(out)


def find_session(session: str, home: Path) -> Path:
    found = sorted((home / ".claude" / "projects").glob(f"*/{session}.jsonl"))
    if not found:
        raise SystemExit(f"no transcript for session {session} under {home / '.claude' / 'projects'}")
    return found[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("transcripts", nargs="*", type=Path)
    parser.add_argument("--session")
    parser.add_argument("--story")
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    paths = list(args.transcripts) + ([find_session(args.session, args.home)] if args.session else [])
    if not paths and not args.story:
        parser.error("give a transcript, --session or --story")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.story:
        text = story_report(args.story, args.home)
        print(text or f"no session worked on {args.story} under {args.home / '.claude' / 'projects'}", file=None if text else sys.stderr)
        return 0 if text else 1
    reports = []
    for p in paths:
        try:
            reports.append(analyse(p))
        except OSError as problem:
            print(f"{p}: can't read it ({problem.strerror})", file=sys.stderr)
            return 1
    print(json.dumps(reports, indent=2) if args.json else "\n\n".join(render(r) for r in reports))
    return 0


if __name__ == "__main__":
    sys.exit(main())
