#!/usr/bin/env python3
"""The TDD gate for tdd-guide: production code waits for a failing test, and the work ends green. Wired in
the agent's own frontmatter, so it runs inside that agent and nowhere else. Its `done` mode is the lighter
gate for the main session, wired in settings.json.

    {PYTHON} {HOOKS}/tdd-gate.py pre     PreToolUse  Write|Edit|MultiEdit
    {PYTHON} {HOOKS}/tdd-gate.py post    PostToolUse Bash|Write|Edit|MultiEdit, PostToolUseFailure Bash
    {PYTHON} {HOOKS}/tdd-gate.py stop    Stop (in an agent's frontmatter Claude Code runs it as SubagentStop)
    {PYTHON} {HOOKS}/tdd-gate.py done    Stop, in the main session (settings.json), with post on its edits and runs

- pre: an edit to a production `.cs` file is refused until a `dotnet test` run in this agent has gone red
  (a failing test, or a test that doesn't compile yet). Tests, `story.md`, projects and settings are
  never held back. Tests qa-engineer wrote beforehand count: run them, see them fail, then implement.
- post: records each `dotnet test` result, and each production edit (which makes the last result stale).
  Known failures were red before the change: the names in the repo's `.claude/known-failing-tests.txt`
  (known-failures.py writes it from the main session's first run, before anything was edited or an agent
  that writes tests ran, on a tree with nothing uncommitted), and that run's failures. Not inside an
  agent, whose first red run is often qa-engineer's tests. A red run whose failures are all known counts
  as green; it never unlocks pre, and a build that doesn't compile is never known.
- stop: once production code was edited, the agent can't finish until the last test run after the last
  edit is green. It asks three times, then lets the agent finish so it can report what is still red.
  Flaky tests: the same `dotnet test` run again with nothing edited, where a test that failed now passes.
  That pass isn't green: the agent is held and the done gate says so once, naming the tests, unless the
  repo's `.claude/flaky-tests.txt` already tracks each one with `# cause:` (committed, for the team).
  Story gate: an answer that hands over push commands or an MR while a story's ledger
  (`.claude/story/<KEY>/ledger.json`) isn't at READY is held once, naming the story's next step.
- done: the main session, where the developer is there to judge. When production code changed since the
  last green test run, the turn is sent back once, to run the tests or say why not; then it ends. The next
  edit or test run makes it ask again; the same output read again at a later turn doesn't, and an agent's
  run in another repo doesn't count for this one. Nothing is held back before the code is written.
  It also holds a handover: an answer that gives push commands or an MR's text while production code
  changed (in any agent of the session) since code-reviewer last ran is sent back once, to run
  /full-review or say why not. A change that reaches review unreviewed is what reviewers then have to catch.
  Task list: a turn that wrote a story's ledger and didn't set the task list after it is sent back once,
  to set it from `next_step.py KEY --todos`. The ledger is the record; the list is how the developer
  follows the story (Ctrl+T).

State lives in the temp folder, one file per agent run. pre fails closed on input it can't read; post
and stop let it through, since they guard nothing on their own.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("read_only_guard", HERE / "read-only-guard.py")
_guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_guard)
is_test_path, relative_to = _guard.is_test_path, _guard.relative_to
_spec = importlib.util.spec_from_file_location("known_failures", HERE / "known-failures.py")
known_failures = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(known_failures)
_spec = importlib.util.spec_from_file_location("probe_tags", HERE / "probe-tags.py")
probe_tags = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe_tags)

MAX_STOPS = 3
DOTNET_TEST = re.compile(r"(^|[\s;&|(])dotnet(\.exe)?\s+test\b")
RED = re.compile(r"\bFailed!|\bTest Run Failed\b|\berror CS\d{4}\b|\bBuild FAILED\b|\bFailed:\s+[1-9]|\[FAIL\]")
GREEN = re.compile(r"\bPassed!|\bTest Run Successful\b")
COMPILE_ERROR = known_failures.COMPILE_ERROR
KNOWN_LIST = known_failures.LIST
EDITS = {"Write", "Edit", "MultiEdit"}
LEDGER_WRITE = re.compile(r"\bledger\.py\b[^|;&\n]*?\s(?:start|base|epic|size|callers|step|question|api|note|style|risk|stage|task|verdict)\s+(?P<key>[\w-]+)"
                          r"|\breview_verdict\.py\b[^|;&\n]*--record\s+(?P<recorded>[\w-]+)")
TASK_TOOLS = {"TaskCreate", "TaskUpdate", "TodoWrite"}
REVIEWERS = {"code-reviewer"}
TEST_WRITERS = {"qa-engineer", "adversary", "tdd-guide"}  # once one ran, a red test may be its new one
# What a handover to the developer looks like: commands that publish the branch, or an MR's own text.
HANDOVER = re.compile(r"\bgit push\b|\bglab mr create\b|\bMR (?:description|title)s?\b|\bmerge request description\b"
                      r"|\bopen (?:the|an|two|\d+) (?:new )?MRs?\b", re.I)


def state_path(event: dict) -> Path:
    key = f"{event.get('session_id', '')}|{event.get('agent_id') or event.get('agent_type') or 'main'}"
    folder = Path(os.environ.get("PROVEN_TDD_GATE_DIR") or Path(tempfile.gettempdir()) / "proven-tdd-gate")
    folder.mkdir(parents=True, exist_ok=True)
    return folder / (hashlib.sha256(key.encode()).hexdigest()[:24] + ".json")  # no-mutate: a name's length


def load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {
            "unlocked": False,
            "edited": False,
            "stale": False,  # no-mutate: read only once an edit has set it
            "last": None,
            "stops": 0,
            "reminded": False,  # no-mutate: read only once an edit has set it
        }


def save(path: Path, state: dict) -> None:
    path.write_text(json.dumps(state), encoding="utf-8")


def production_file(event: dict) -> str | None:
    """The file's path inside the working folder when it is production C#, else None."""
    tool_input = event.get("tool_input") or {}
    path = tool_input.get("file_path") or ""
    rel = relative_to(path, event.get("cwd") or "")
    if not rel.lower().endswith(".cs") or is_test_path(rel):
        return None
    return rel


def output_of(event: dict) -> str:
    """A passing command's output is in tool_response; a failing one (dotnet test exits 1 when a test
    fails) reaches PostToolUseFailure instead, its output in `error` after "Exit code 1"."""
    response = event.get("tool_response")
    parts = [str(event.get("error") or "")]
    if isinstance(response, dict):
        parts += [str(response.get(k) or "") for k in ("stdout", "stderr", "output")]
    elif response:
        parts.append(str(response))
    return "\n".join(parts)


def pre(event: dict, state: dict) -> int:
    if event.get("tool_name") not in EDITS:
        return 0
    rel = production_file(event)
    if rel is None or state["unlocked"]:
        return 0
    print(f"TDD gate: no failing test yet in this task, so {rel} waits. Write or change the test for it, run "
          "`dotnet test` and see it fail (a test that doesn't compile yet counts), then make it pass. "
          "Tests written beforehand count too: run them first.", file=sys.stderr)
    return 2


def review_path(event: dict) -> Path:
    """One record per session, whichever agent made the change."""
    return state_path({"session_id": event.get("session_id", ""), "agent_type": "review"})


def note_review(event: dict) -> None:
    tool, tool_input = event.get("tool_name"), event.get("tool_input") or {}
    if tool in EDITS and production_file(event):
        change = {"unreviewed": True, "reminded": False}
    elif tool in ("Agent", "Task") and tool_input.get("subagent_type") in REVIEWERS:
        change = {"unreviewed": False}
    else:
        return
    path = review_path(event)
    save(path, {**load_review(path), **change})


def load_review(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {
            "unreviewed": False,
            "reminded": False,  # no-mutate: read only once an edit has set it
        }


def last_answer(transcript: str) -> str:
    """The text the session wrote since the developer's last message."""
    try:
        lines = Path(transcript).read_text(encoding="utf-8").splitlines()
    except (OSError, TypeError, ValueError):
        return ""
    texts: list[str] = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        content = (row.get("message") or {}).get("content")
        if row.get("type") == "user":
            asked = isinstance(content, str) or any(isinstance(b, dict) and b.get("type") == "text" for b in content or [])
            if asked:
                texts = []
        elif row.get("type") == "assistant" and isinstance(content, list):
            texts += [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]  # no-mutate: other blocks have no text
    return "\n".join(texts)


def post(event: dict, state: dict) -> str | None:
    """Records the event; returns what to tell the session, if anything."""
    note_review(event)
    tool = event.get("tool_name")
    tool_input = event.get("tool_input") or {}
    if tool in EDITS:
        state["touched"], state["changed_since_red"] = True, True
        if production_file(event):
            state["edited"], state["stale"], state["reminded"] = True, True, False
            state["edited_at"] = time.time()
    elif tool in ("Agent", "Task") and tool_input.get("subagent_type") in TEST_WRITERS:
        state["touched"] = True
    elif tool == "Bash" and DOTNET_TEST.search(tool_input.get("command") or ""):
        text, cwd = output_of(event), event.get("cwd") or ""
        baseline = not event.get("agent_id") and not state.get("touched")
        record_run(text, cwd, state, baseline, tool_input.get("command") or "")
        if event.get("agent_id") and (RED.search(text) or GREEN.search(text)):
            note_agent_run(event, state)
        if baseline and (RED.search(text) or GREEN.search(text)):
            return known_failures.record_baseline(cwd, tool_input.get("command") or "", text)
    return None


def record_run(text: str, cwd: str, state: dict, baseline: bool, command: str = "") -> None:
    note_retry(text, state, command)
    if RED.search(text):
        failing = known_failures.failing_tests(text)
        if baseline and not COMPILE_ERROR.search(text):
            state["known"] = sorted(set(state.get("known", [])) | set(failing))  # red before the change
        known = set(state.get("known", [])) | known_failures.listed(cwd)
        new = [name for name in failing if not known_failures.is_known(name, known)]
        state["failing"] = new[:5] + ([f"and {len(new) - 5} more"] if len(new) > 5 else [])
        if failing and not new and not COMPILE_ERROR.search(text):
            state["last"], state["stale"] = "green", False  # only what was red before: the change broke nothing
        else:
            state["last"], state["unlocked"], state["stale"], state["reminded"] = "red", True, False, False
    elif GREEN.search(text):
        state["last"], state["stale"] = "green", False


def note_retry(text: str, state: dict, command: str) -> None:
    """The same `dotnet test` again with nothing edited since it was red: what failed then and passes now is
    flaky, and passing on a retry isn't green."""
    command = " ".join(command.split())
    red = state.get("red_run") or {}
    if command and red.get("command") == command and not state.get("changed_since_red"):
        still = set(known_failures.failing_tests(text)) if RED.search(text) else set()
        if GREEN.search(text) or still:
            passed = [name for name in red.get("failing", []) if name not in still]
            state["flaky"] = sorted(set(state.get("flaky", [])) | set(passed))
    if RED.search(text) and command and not COMPILE_ERROR.search(text):  # no-mutate: a run kept with no names finds no retry
        state["red_run"] = {"command": command, "failing": known_failures.failing_tests(text)}
        state["changed_since_red"] = False
    elif GREEN.search(text):
        state["red_run"] = None


def untracked_flaky(state: dict, cwd: str) -> list[str]:
    """Flaky tests seen this session that the repo's flaky-tests.txt doesn't already track with a cause."""
    tracked = known_failures.flaky_tracked(cwd)
    return [name for name in state.get("flaky", []) if not known_failures.is_known(name, tracked)]


def flaky_message(names: list[str]) -> str:
    shown = ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")
    return (f"Flaky: {shown} failed, then passed when the same run was repeated with nothing changed. A pass on "
            f"a retry isn't green. Find the cause (state shared between tests, the clock, test order, a real "
            f"service) and fix it, or add it to `{known_failures.FLAKY.as_posix()}` as `<test name>  # cause: "
            f"<what you suspect>` and say so in the answer.")


def runs_path(event: dict) -> Path:
    """The session's latest test run made inside an agent, which the main session's own record never sees."""
    return state_path({"session_id": event.get("session_id", ""), "agent_type": "agent-runs"})


def note_agent_run(event: dict, state: dict) -> None:
    save(runs_path(event), {"last": state["last"], "failing": state.get("failing", []), "at": time.time(),
                            "cwd": event.get("cwd") or ""})


def same_tree(a: str, b: str) -> bool:
    """Whether two working folders are the same repo: by their git roots when both have one, else one folder
    inside the other. An agent's run in another repo (a worktree for another story) says nothing about this one."""
    roots = [known_failures.repo_root(p) if os.path.isabs(p) else None for p in (a, b)]
    if all(roots):
        return roots[0] == roots[1]
    x, y = (p.replace("\\", "/").rstrip("/") + "/" for p in (a, b))
    if re.match(r"^[A-Za-z]:/", x) or re.match(r"^[A-Za-z]:/", y):  # no-mutate: both come from one machine, so both or neither
        x, y = x.lower(), y.lower()  # Windows paths compare without case
    return x.startswith(y) or y.startswith(x)


def catch_up(event: dict, state: dict) -> None:
    """Before holding a turn for a run it didn't see: one an agent made after the last edit, then a test
    summary the session read after it (a run in the background, its output read from a file)."""
    try:
        run = json.loads(runs_path(event).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        run = None
    after = run and run.get("at", 0) > state.get("edited_at", 0)  # no-mutate: both are always set by then
    if after and (not run.get("cwd") or same_tree(run["cwd"], event.get("cwd") or "")):
        state["last"], state["stale"], state["failing"] = run["last"], False, run.get("failing", [])
    summary = summary_after_last_edit(event)
    # The same output read again at a later turn's end is the run already answered for, not a new one.
    seen = hashlib.sha256(summary.encode()).hexdigest()[:16] if summary else None  # no-mutate: a name's length
    if summary and seen != state.get("summary_seen"):
        state["summary_seen"] = seen
        record_run(summary, event.get("cwd") or "", state, baseline=False)


def summary_after_last_edit(event: dict) -> str:
    try:
        lines = Path(event.get("transcript_path") or "").read_text(encoding="utf-8").splitlines()
    except (OSError, TypeError, ValueError):
        return ""
    found = ""
    for line in lines:
        try:
            content = (json.loads(line).get("message") or {}).get("content")
        except ValueError:
            continue
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block.get("name") in EDITS and \
                    production_file({"tool_input": block.get("input") or {}, "cwd": event.get("cwd") or ""}):
                found = ""
            elif block.get("type") == "tool_result":
                text = block_text(block.get("content"))
                if RED.search(text) or GREEN.search(text):
                    found = text
    return found


def block_text(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict))


def stop(event: dict, state: dict) -> int:
    flaky = untracked_flaky(state, event.get("cwd") or "") if state["edited"] else []
    if (not state["edited"] or (state["last"] == "green" and not state["stale"])) and not flaky:
        return 0
    if state["stops"] >= MAX_STOPS:
        return 0  # asked enough: let it finish and say what is still red
    state["stops"] += 1
    if flaky and state["last"] == "green" and not state["stale"]:
        print(f"TDD gate: {flaky_message(flaky)}", file=sys.stderr)
        return 2
    why = "production code changed after the last test run" if state["stale"] else "the last test run is red"
    print(f"TDD gate: {why}. Run `dotnet test` and finish green, or say which test is still red and why.",
          file=sys.stderr)
    return 2


def done(event: dict, state: dict) -> int:
    if event.get("stop_hook_active"):
        return 0  # said once: the developer reads the answer and decides
    if state["edited"] and not (state["last"] == "green" and not state["stale"]):
        catch_up(event, state)
    if state["edited"] and not (state["last"] == "green" and not state["stale"]) and not state.get("reminded"):
        state["reminded"] = True
        if state["stale"]:
            print("Done gate: C# changed and no test result came after it. Run the tests that cover the change "
                  "(`dotnet test`) before calling it done, or say in your answer which tests you didn't run and why. "
                  "A run in the background counts once its output is read; one in an agent, once it ends.",
                  file=sys.stderr)
        else:
            names = ", ".join(state.get("failing") or [])
            what = (f"was red ({names}). Fix what the change broke, or say in your answer which of these failed before it."
                    if names else
                    "was red, and the output read has no test names (only the summary, or the output was cut), so "
                    "old failures can't be told from new. Run it again without cutting the output (no `| tail`, no "
                    "`--verbosity quiet`), or say in your answer which failed before the change.")
            print(f"Done gate: the last `dotnet test` {what} A full `dotnet test` run before the first edit, on a tree "
                  f"with nothing uncommitted, lists what was already red in `{KNOWN_LIST.as_posix()}`.", file=sys.stderr)
        return 2
    flaky = untracked_flaky(state, event.get("cwd") or "") if state["edited"] else []
    if flaky and not state.get("flaky_said"):
        state["flaky_said"] = True
        print(f"Done gate: {flaky_message(flaky)}", file=sys.stderr)
        return 2
    cwd = event.get("cwd") or ""
    # A relative cwd would resolve against wherever the hook happens to run: only a real folder is read.
    root = known_failures.repo_root(cwd) if state["edited"] and not state.get("probes_said") and os.path.isabs(cwd) else None
    probes = probe_tags.leftover(root) if root else []
    if probes:
        state["probes_said"] = True
        print(f"Done gate: {probe_tags.message(probes)}", file=sys.stderr)
        return 2
    return story_gate(event, state) or review_gate(event) or task_list_gate(event)


def story_flow():
    """The skill's next_step module; None when the skill isn't there."""
    scripts = Path(__file__).resolve().parent.parent / "skills" / "story-flow" / "scripts"
    if not scripts.is_dir():
        return None
    if str(scripts) not in sys.path:  # no-mutate: a second entry changes nothing
        sys.path.insert(0, str(scripts))  # no-mutate: sys.path order
    try:
        import next_step  # noqa: PLC0415  (the skill ships with the hooks; a missing one just skips this)
    except ImportError:
        return None
    return next_step


def stories_not_ready(cwd: str) -> list[str]:
    """Each story in the repo whose ledger isn't at READY or done, with its next step."""
    root = known_failures.repo_root(cwd) or (Path(cwd) if cwd else None)
    next_step = story_flow()
    if not root or not (root / ".claude" / "story").is_dir() or not next_step:
        return []
    found = []
    for path in sorted((root / ".claude" / "story").glob("*/ledger.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            step = next_step.next_step(root, data["key"], warn=False)  # no-mutate: the warnings are not read here, only slower
        except (OSError, ValueError, KeyError, SystemExit):
            continue
        latest = [v for v in data.get("verdicts", []) if v["at"] > max((d["at"] for d in data.get("decisions", [])), default=0)]  # no-mutate: a verdict comes after a decision
        if data["stage"] == "done" or step.get("ready") or (data["stage"] == "review" and latest and latest[-1]["verdict"] == "READY"):
            continue
        what = {"run": f"run {' and '.join(step['agents'])}" + (f" on {step['task']}" if step["task"] else ""),
                "ask": f"ask: {step['question']}", "escalate": f"escalate {step['task']}"}.get(step["action"], step["action"])
        found.append(f"{data['key']} is in {data['stage']}, next: {what}")
    return found


def story_gate(event: dict, state: dict) -> int:
    if state.get("story_said") or not HANDOVER.search(last_answer(event.get("transcript_path"))):
        return 0
    open_stories = stories_not_ready(event.get("cwd") or "")
    if not open_stories:
        return 0
    state["story_said"] = True
    print("Story gate: this answer hands over push commands or an MR, and the story's ledger isn't at READY: "
          + "; ".join(open_stories) + ". Finish that step, or say in the answer why the MR goes out before it.",
          file=sys.stderr)
    return 2


def this_turns_tools(transcript: str) -> list[dict]:
    """The tool calls the session made since the developer's last message, in order."""
    try:
        lines = Path(transcript).read_text(encoding="utf-8").splitlines()
    except (OSError, TypeError, ValueError):
        return []
    calls: list[dict] = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        content = (row.get("message") or {}).get("content")
        if row.get("type") == "user":
            if isinstance(content, str) or any(isinstance(b, dict) and b.get("type") == "text" for b in content or []):
                calls = []
        elif row.get("type") == "assistant" and isinstance(content, list):
            calls += [b for b in content if isinstance(b, dict) and b.get("type") == "tool_use"]  # no-mutate: other blocks have no name
    return calls


def task_list_gate(event: dict) -> int:
    """A story's ledger written this turn, and the task list not set after it: sent back once."""
    root = known_failures.repo_root(event.get("cwd") or "") or Path(event.get("cwd") or ".")
    if not (root / ".claude" / "story").is_dir():
        return 0
    key, behind = None, False
    for call in this_turns_tools(event.get("transcript_path")):
        if call.get("name") in TASK_TOOLS:
            behind = False
        elif call.get("name") == "Bash" and (m := LEDGER_WRITE.search((call.get("input") or {}).get("command") or "")):
            key, behind = m["key"] or m["recorded"], True
    if not behind:
        return 0
    print(f"Task list: the story's ledger changed this turn and the task list didn't follow. Set it from "
          f"`python ~/.claude/skills/story-flow/scripts/next_step.py {key} --todos` (the ledger is the record, the "
          "list its view), or say in the answer that the task list isn't available here.", file=sys.stderr)
    return 2


def read_on_the_short_path(cwd: str) -> bool:
    """Is this branch a small story that is ready? It was read once by the session (story-flow), with no reviewer agents."""
    root, next_step = known_failures.repo_root(cwd), story_flow()
    if not root or not next_step:
        return False  # no-mutate: a repo with no story-flow skill, which these tests always have
    for path in (root / ".claude" / "story").glob("*/ledger.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if data.get("branch") == next_step.current_branch(root) and next_step.next_step(root, data["key"], warn=False).get("ready"):  # no-mutate: the warnings are not read here, only slower
                return True
        except (OSError, ValueError, KeyError, SystemExit):
            continue
    return False


def review_gate(event: dict) -> int:
    path = review_path(event)
    review = load_review(path)
    if not review["unreviewed"] or review["reminded"] or not HANDOVER.search(last_answer(event.get("transcript_path"))):
        return 0
    if read_on_the_short_path(event.get("cwd") or ""):
        return 0
    save(path, {**review, "reminded": True})
    print("Review gate: this answer hands over push commands or an MR, and production C# changed since "
          "code-reviewer last looked. Run `/full-review --diff <base>` on it first, or say in the answer why "
          "it can't run.", file=sys.stderr)
    return 2


def checkpoint_first(event: dict) -> int:
    """The opt-in checkpoint before the auto-compact (compact-checkpoint.py): this is the Stop hook that runs in
    the foreground, so it is the one that can send the turn back to write it."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        spec = importlib.util.spec_from_file_location("compact_checkpoint", os.path.join(here, "compact-checkpoint.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        message = mod.stop(event)
    except Exception:  # a missing or broken module never blocks the turn
        return 0
    if message:
        print(message, file=sys.stderr)
        return 2
    return 0


def clear_ended_agents(event: dict) -> None:
    """The commit guard's marks at the end of a turn (agents-at-work.py), in this launch: it is in the foreground."""
    try:
        spec = importlib.util.spec_from_file_location("agents_at_work", HERE / "agents-at-work.py")
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        hook.record(event)
    except Exception:  # a missing or broken module never blocks the turn
        pass


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        event = json.load(sys.stdin.buffer)
        if not isinstance(event, dict):
            raise ValueError
    except ValueError:
        if mode == "pre":
            print("TDD gate: the hook input wasn't JSON, so the edit was refused", file=sys.stderr)
            return 2
        return 0
    path = state_path(event)
    state = load(path)
    if mode == "pre":
        return pre(event, state)
    if mode == "post":
        said = post(event, state)
        save(path, state)
        if said:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event.get("hook_event_name") or "PostToolUse",
                                                     "additionalContext": said}}))
        return 0
    if mode == "done":
        clear_ended_agents(event)
    if mode in ("stop", "done"):
        code = stop(event, state) if mode == "stop" else done(event, state)
        save(path, state)
        if mode == "done" and code == 0:
            code = checkpoint_first(event)
        return code
    print(f"TDD gate: unknown mode '{mode}' (pre, post, stop or done)", file=sys.stderr)
    return 2 if mode == "" else 0


if __name__ == "__main__":
    # A refusal names the path, and Claude Code reads UTF-8: a Windows code page would garble an Arabic one.
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
