#!/usr/bin/env python3
"""What a session spent its time on, from its transcript: repeated work, stumbles, gates that sent a turn
back, compacts and size. Each finding cites `transcript:line`, so a reader can open the place and check it.

    python session_report.py ~/.claude/projects/<folder>/<session>.jsonl [more.jsonl ...] [--json]
    python session_report.py --session <id>          # finds it under ~/.claude/projects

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
from pathlib import Path

REPEAT = 3          # the same call this many times is repeated work
READ_AGAIN = 4      # the same file read this many times
STUMBLE = 3         # this many failed calls of one tool in a row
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


def analyse(path: Path) -> dict:
    calls: dict[str, list[int]] = defaultdict(list)
    names: dict[str, str] = {}
    reads: dict[str, list[int]] = defaultdict(list)
    errors: list[tuple[int, str]] = []
    gates: dict[str, list[int]] = defaultdict(list)
    compacts: list[tuple[int, int]] = []
    biggest: list[tuple[int, int, str]] = []
    by_id: dict[str, str] = {}
    prompts, output_tokens, peak = 0, 0, (0, 0)
    for n, row in rows(path):
        kind = row.get("type")
        if kind == "system" and row.get("subtype") == "compact_boundary":
            meta = row.get("compactMetadata") or {}
            compacts.append((n, int(meta.get("preTokens") or 0) if isinstance(meta, dict) else 0))
        if kind == "assistant":
            usage = (row.get("message") or {}).get("usage") or {}
            output_tokens += int(usage.get("output_tokens") or 0)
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
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    paths = list(args.transcripts) + ([find_session(args.session, args.home)] if args.session else [])
    if not paths:
        parser.error("give a transcript or --session")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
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
