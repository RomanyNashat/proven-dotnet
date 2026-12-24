"""What an eval run loaded, from its own session, and whether that proves it was isolated.

    python3 tools/loaded.py expect <run folder> <harness tree> <arm> <ref> <model> <effort>   # before the run
    python3 tools/loaded.py record <run folder>                                               # after it, to loaded.json
    python3 tools/loaded.py check <loaded.json> <arm>                                         # exit 1 if it isn't proven

An arm is compared with another only if each run loaded its own part of the harness and nothing else. The
run says so itself: Claude Code's first event names the session's skills, agents, plugins, servers and memory folder,
and a hook on InstructionsLoaded (`observer.json`, the same in every arm) writes down each instruction file it reads.
`expect` refuses, before a run is paid for, a run folder with instructions or skills above it (a CLAUDE.md, a .claude
folder with rules), or a machine with managed settings. `suite.py` refuses to score a run whose record is missing or doesn't prove it.

Paths in the record are relative to the run folder, so it names no machine or user.
"""
import json
import os
import pathlib
import sys

ARMS = ("with-proven", "rules-only", "no-rules")
ABOVE = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".claude/CLAUDE.md", ".claude/rules", ".claude/skills", ".claude/agents",
         ".claude/commands")
MANAGED = ("/etc/claude-code", "/Library/Application Support/ClaudeCode", "C:/Program Files/ClaudeCode")


def above(run):
    """Instructions a session in this folder would also read: Claude Code looks in every folder up to the root."""
    parents = pathlib.Path(run).resolve()
    return [str(p / name) for p in (parents, *parents.parents) for name in ABOVE if (p / name).exists()]


def always_loaded(claude_dir):
    """The rule files a session reads at the start: those without a `paths:` line, which load with a matching file."""
    found = []
    for path in sorted(pathlib.Path(claude_dir).glob("rules/**/*.md")):
        text = path.read_text(encoding="utf-8")
        front = text.split("---", 2)[1] if text.startswith("---") else ""
        if "\npaths:" not in front:
            found.append(path)
    return found


def relative(text, run):
    for form in {str(pathlib.Path(run)), str(pathlib.Path(run).resolve())}:
        text = text.replace(json.dumps(form)[1:-1], ".")
    return text


def expect(run, tree, arm, ref, model, effort):
    run, harness = pathlib.Path(run), pathlib.Path(tree) / ".claude"
    leaks = above(run) + [m for m in MANAGED if os.path.exists(m)]
    if leaks:
        return [f"{leak} would be loaded into every arm: use a run folder with nothing above it" for leak in leaks]
    settings = run / "home" / ".claude" / "settings.json"
    expected = {
        "arm": arm, "ref": ref, "model": model, "effort": effort,
        "settings": json.loads(settings.read_text(encoding="utf-8")) if settings.exists() else {},
        "harness": {"instructions": [str(p) for p in always_loaded(run / "home" / ".claude")],
                    "skills": sorted(p.parent.name for p in harness.glob("skills/*/SKILL.md")),
                    "agents": sorted(p.stem for p in harness.glob("agents/*.md"))}}
    (run / "expected.json").write_text(json.dumps(expected), encoding="utf-8")
    observer = f'"{sys.executable}" "{pathlib.Path(__file__).resolve()}" saw "{run.resolve() / "instructions.jsonl"}"'
    (run / "observer.json").write_text(json.dumps(
        {"hooks": {"InstructionsLoaded": [{"hooks": [{"type": "command", "command": observer}]}]}}), encoding="utf-8")
    return []


def saw(path):
    line = json.dumps(json.loads(sys.stdin.buffer.read())) + "\n"
    with open(path, "ab") as f:  # one write per line: the hooks for several files run side by side
        f.write(line.encode("utf-8"))


def rows(path):
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            yield json.loads(line)
        except ValueError:
            continue


def session(path):
    first = next((e for e in rows(path) if e.get("type") == "system" and e.get("subtype") == "init"), None)
    if first is None:
        return None
    return {"transcript": path.name, "version": first.get("claude_code_version"), "model": first.get("model"),
            "memory": (first.get("memory_paths") or {}).get("auto"),
            "mcp_servers": [s["name"] for s in first["mcp_servers"]],
            "plugins": sorted(p["source"] for p in first["plugins"] if p.get("path") != "builtin"),
            "skills": sorted(first["skills"]), "agents": sorted(first["agents"])}


def record(run):
    run = pathlib.Path(run)
    kept = json.loads((run / "expected.json").read_text(encoding="utf-8"))
    kept["managed"] = [m for m in MANAGED if os.path.exists(m)] + above(run)
    kept["sessions"] = [s for s in map(session, sorted(run.glob("transcript*.jsonl"))) if s]
    seen = run / "instructions.jsonl"
    # No file: with no rules to read there is nothing to write, so only then is it a proof.
    kept["instructions"] = None if not seen.exists() and kept["harness"]["instructions"] else sorted(
        ({"file": f, "type": t} for f, t in {(e["file_path"], e.get("memory_type")) for e in rows(seen)}), key=lambda i: i["file"]
    ) if seen.exists() else []
    (run / "loaded.json").write_text(relative(json.dumps(kept, indent=1, ensure_ascii=False), run), encoding="utf-8")


def problems(kept, arm):
    """Why this record doesn't prove the run was isolated as this arm; empty when it does."""
    if not kept:
        return ["no record of what it loaded"]
    try:
        return _problems(kept, arm)
    except (KeyError, TypeError, AttributeError) as error:
        return [f"the record of what it loaded can't be read ({type(error).__name__}: {error})"]


def _problems(kept, arm):
    found = []
    if kept["arm"] != arm:
        found.append(f"it ran as {kept['arm']}, not {arm}")
    found += [f"{path} was loaded into it" for path in kept["managed"]]
    harness = kept["harness"]
    if not kept["sessions"]:
        found.append("no session started")
    for s in kept["sessions"]:
        where = f" ({s['transcript']})"
        if s["memory"]:
            found.append("auto memory was on" + where)
        found += [f"the server {name} was connected" + where for name in s["mcp_servers"]]
        found += [f"the plugin {name} was loaded" + where for name in s["plugins"]]
        for key in ("skills", "agents"):
            theirs, ours = set(s[key]), set(harness[key])
            if arm == "with-proven":
                found += [f"the harness's {key[:-1]} {name} wasn't loaded" + where for name in sorted(ours - theirs)]
            else:
                found += [f"the harness's {key[:-1]} {name} was loaded" + where for name in sorted(ours & theirs)]
    if kept["instructions"] is None:
        return found + ["nothing says what instructions it read"]
    seen, own = {i["file"] for i in kept["instructions"]}, set() if arm == "no-rules" else set(harness["instructions"])
    found += [f"the harness's {path} wasn't read" for path in sorted(own - seen)]
    # The service's own CLAUDE.md is part of the task. A rule with a `paths:` line loads later, with the harness only.
    inside = ("./work/",) if arm == "no-rules" else ("./work/", "./home/.claude/rules/")
    found += [f"it read {path}, which isn't part of the run" for path in sorted(seen - own) if not path.startswith(inside)]
    return found


def summary(kept):
    """The part of the record a suite's result keeps."""
    if not kept or not kept.get("sessions"):
        return None
    first = kept["sessions"][0]
    return {"version": first.get("version"), "model": first.get("model"), "effort": kept.get("effort"), "memory": bool(first.get("memory")),
            "instructions": len(kept.get("instructions") or []), "skills": len(first.get("skills") or []), "agents": len(first.get("agents") or [])}


def read(path):
    path = pathlib.Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    except ValueError:
        return None


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["expect"] and len(argv) == 7:
        leaks = expect(*argv[1:])
        for leak in leaks:
            print(leak, file=sys.stderr)
        return 1 if leaks else 0
    if argv[:1] == ["saw"] and len(argv) == 2:
        saw(argv[1])
        return 0
    if argv[:1] == ["record"] and len(argv) == 2:
        record(argv[1])
        return 0
    if argv[:1] == ["check"] and len(argv) == 3 and argv[2] in ARMS:
        found = problems(read(argv[1]), argv[2])
        for problem in found:
            print(f"not isolated: {problem}")
        return 1 if found else 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
