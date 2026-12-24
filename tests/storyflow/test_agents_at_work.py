"""The harness knows an agent is working without being told: the model can forget `ledger.py agent ... start`.

Each test sends the events a real session sent (probed 2026-12-24 on 2.1.358: SubagentStart and SubagentStop carry
agent_id, agent_type and cwd; an agent in the background sends its SubagentStop when it ends; one that a Stop hook
holds back gets a user row in its transcript and goes on; the main session's Stop lists what still runs in
background_tasks) to whatever settings.json registers for that event, then tries a real commit."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / ".claude/skills/story-flow/scripts"
SETTINGS = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
SAID = {"type": "assistant", "message": {"stop_reason": "end_turn", "content": [{"type": "text", "text": "done"}]}}
CALLS = {"type": "assistant", "message": {"stop_reason": "tool_use", "content": [{"type": "tool_use", "name": "Bash", "input": {}}]}}
HELD = {"type": "user", "isMeta": True, "message": {"content": "Stop hook feedback:\nthe last test run is red"}}


class Repo(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="agents at work "))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.repo = self.home / "clinic"
        self.repo.mkdir()
        self.env = {**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home), "TMPDIR": str(self.home),
                    "TEMP": str(self.home), "TMP": str(self.home)}
        self.git("init", "-q", "-b", "main")
        self.ledger("start", "DEMO-1", "--title", "Move an appointment")

    def git(self, *args, env=None):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=self.repo,
                              capture_output=True, text=True, encoding="utf-8", env=env or self.env)

    def ledger(self, *args):
        done = subprocess.run([sys.executable, str(SCRIPTS / "ledger.py"), "--repo", str(self.repo), *args],
                              capture_output=True, text=True, encoding="utf-8", env=self.env)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def commit(self, env=None):
        (self.repo / "Visit.cs").write_text(f"// {time.time_ns()}\n", encoding="utf-8")
        self.git("add", "Visit.cs")
        return self.git("commit", "-q", "-m", "work", env=env)

    def fire(self, event, **fields):
        """The event, to every hook the settings register for it."""
        payload = {"session_id": "s1", "cwd": str(self.repo), "hook_event_name": event, **fields}
        for group in SETTINGS["hooks"].get(event, []):
            for hook in group["hooks"]:
                script, *args = re.search(r"\{HOOKS\}/(.+)", hook["command"]).group(1).split()
                done = subprocess.run([sys.executable, str(ROOT / ".claude/hooks" / script), *args], input=json.dumps(payload),
                                      cwd=self.home, capture_output=True, text=True, encoding="utf-8", env=self.env)
                self.assertNotIn("Traceback", done.stderr)

    def agent_starts(self, agent="tdd-guide", id="a1", **fields):
        self.fire("SubagentStart", agent_id=id, agent_type=agent, **fields)

    def agent_stops(self, *rows, agent="tdd-guide", id="a1"):
        path = self.write(id, *rows)
        self.fire("SubagentStop", agent_id=id, agent_type=agent, stop_hook_active=False, agent_transcript_path=str(path))

    def write(self, id, *rows):
        path = self.home / f"agent-{id}.jsonl"
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return path

    def refused(self, *words):
        done = self.commit()
        self.assertNotEqual(0, done.returncode, "the commit went through")
        for word in words:
            self.assertIn(word, done.stderr)
        return done

    def goes_through(self):
        done = self.commit()
        self.assertEqual(0, done.returncode, done.stderr)


class AtWork(Repo):
    def test_story_nobody_told_the_ledger_and_the_commit_still_waits(self):
        # Given tdd-guide launched in the background, and no `ledger.py agent` call
        self.agent_starts()
        # When the developer commits everything, then the commit is refused and says who is working
        self.refused("tdd-guide on DEMO-1", "--no-verify")
        # And once the agent ends, the commit goes through
        self.agent_stops(CALLS, SAID)
        self.goes_through()

    def test_story_an_agent_sent_back_by_its_own_gate_is_still_working(self):
        # Given tdd-guide said it was done, and its gate sent it back over a red test
        self.agent_starts()
        self.agent_stops(CALLS, SAID)
        self.write("a1", CALLS, SAID, HELD)
        self.refused("tdd-guide")
        self.write("a1", CALLS, SAID, HELD, CALLS)
        self.refused("tdd-guide")
        # When it really ends
        self.write("a1", CALLS, SAID, HELD, CALLS, SAID)
        self.goes_through()

    def test_an_agent_in_the_middle_of_a_call_is_working_whatever_its_stop_reason(self):
        # On 2.1.358 every row of a call says tool_use, its thinking included; the call itself is the surer sign
        self.agent_starts()
        self.agent_stops(CALLS, SAID)
        call = {"type": "assistant", "message": {"stop_reason": None, "content": CALLS["message"]["content"]}}
        thinks = {"type": "assistant", "message": {"stop_reason": "tool_use", "content": [{"type": "thinking", "thinking": "..."}]}}
        for last in (call, thinks):
            self.write("a1", CALLS, SAID, HELD, last)
            self.refused("tdd-guide")
        self.write("a1", CALLS, SAID, HELD, call, SAID)
        self.goes_through()

    def test_the_command_in_the_refusal_names_a_python_that_is_there(self):
        # `python` can be missing on Linux and be the Store's alias on Windows
        self.agent_starts()
        self.assertIn(f'"{Path(sys.executable).as_posix()}"', self.refused().stderr)

    def test_story_an_agent_the_developer_interrupted_stops_no_commit_after_the_turn(self):
        self.agent_starts(id="a1")
        self.agent_starts("qa-engineer", id="a2")
        # The turn ends with only a2 still running in the background
        self.fire("Stop", stop_hook_active=False, background_tasks=[{"id": "a2", "type": "subagent", "status": "running"}])
        done = self.refused("qa-engineer")
        self.assertNotIn("tdd-guide", done.stderr)
        self.fire("Stop", stop_hook_active=False, background_tasks=[{"id": "a2", "type": "subagent", "status": "completed"}])
        self.goes_through()

    def test_a_turn_that_says_nothing_about_background_tasks_clears_nothing(self):
        self.agent_starts()
        self.fire("Stop", stop_hook_active=False)
        self.refused("tdd-guide")

    def test_another_sessions_agent_isnt_cleared(self):
        self.agent_starts()
        self.fire("Stop", session_id="s2", stop_hook_active=False, background_tasks=[])
        self.refused("tdd-guide")

    def test_two_of_the_same_kind_are_told_apart(self):
        self.agent_starts(id="a1")
        self.agent_starts(id="a2")
        self.agent_stops(SAID, id="a1")
        self.refused("tdd-guide")
        self.agent_stops(SAID, id="a2")
        self.goes_through()

    def test_an_agent_that_only_reads_stops_nothing(self):
        for agent in ("Explore", "Plan"):
            self.agent_starts(agent)
        self.goes_through()

    def test_an_agent_started_from_a_subfolder_counts(self):
        (self.repo / "src" / "Visits").mkdir(parents=True)
        self.agent_starts(cwd=str(self.repo / "src" / "Visits"))
        self.refused("tdd-guide")

    def test_the_story_being_worked_on_is_the_one_named(self):
        self.ledger("start", "DEMO-2", "--title", "Cancel window")
        old = time.time() - 600
        os.utime(self.repo / ".claude/story/DEMO-1/ledger.json", (old, old))
        self.agent_starts()
        self.refused("on DEMO-2")

    def test_with_no_story_open_nothing_is_marked(self):
        self.ledger("stage", "DEMO-1", "done", "--decision", "merged")
        self.agent_starts()
        self.assertEqual([], list((self.repo / ".claude/story").glob("*/running/*")))
        self.goes_through()
        other = self.home / "other"
        other.mkdir()
        self.agent_starts(cwd=str(other))
        self.assertEqual([], list(other.iterdir()))

    def test_an_agent_the_ledger_was_told_about_too_is_one_agent(self):
        self.ledger("agent", "DEMO-1", "start", "tdd-guide", "--task", "T1")
        self.agent_starts()
        done = self.refused("tdd-guide on DEMO-1 T1")
        self.assertEqual(1, done.stderr.count("tdd-guide on"))
        self.agent_stops(SAID)
        self.goes_through()

    def test_the_mark_of_another_agent_isnt_taken_over(self):
        self.ledger("agent", "DEMO-1", "start", "qa-engineer", "--task", "T1")
        self.agent_starts()
        self.agent_stops(SAID)
        self.refused("qa-engineer on DEMO-1 T1")

    def test_a_stop_whose_transcript_says_nothing_is_the_end(self):
        for id, transcript in (("a1", str(self.home / "missing.jsonl")), ("a2", str(self.write("a2", {"type": "attachment"}))), ("a3", None)):
            self.agent_starts(id=id)
            self.fire("SubagentStop", agent_id=id, agent_type="tdd-guide", stop_hook_active=False, agent_transcript_path=transcript)
            self.goes_through()

    def test_the_command_in_the_refusal_clears_the_mark(self):
        self.agent_starts()
        self.refused("agent DEMO-1 done tdd-guide")
        self.ledger("agent", "DEMO-1", "done", "tdd-guide")
        self.goes_through()

    def test_the_start_is_recorded_before_the_agent_works(self):
        hooks = [hook for group in SETTINGS["hooks"].get("SubagentStart", []) for hook in group["hooks"]]
        self.assertTrue(hooks, "nothing runs when an agent starts")
        self.assertEqual([], [hook for hook in hooks if hook.get("async")], "a quick agent could end before its start is written")


class PythonMoved(Repo):
    """The pre-commit hook names the Python it was written with; that one can be gone after an upgrade."""

    def moved(self, guard_too=False):
        hook = self.repo / ".git/hooks/pre-commit"
        text = hook.read_text(encoding="utf-8")
        self.assertIn(Path(sys.executable).as_posix(), text)
        text = text.replace(Path(sys.executable).as_posix(), "/gone/python3.12")
        if guard_too:
            text = text.replace("commit_guard.py", "gone.py")
        hook.write_text(text, encoding="utf-8", newline="\n")

    def on_path(self):
        """A PATH with a Python on it under the name the machine would use."""
        folder = self.home / "bin"
        folder.mkdir()
        python = folder / "python3"
        python.write_text(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n', encoding="utf-8", newline="\n")
        python.chmod(0o755)
        return {**self.env, "PATH": str(folder) + os.pathsep + self.env["PATH"]}

    def test_another_python_on_the_path_does_the_check(self):
        self.agent_starts()
        self.moved()
        done = self.commit(self.on_path())
        self.assertNotEqual(0, done.returncode, "the commit went through")
        self.assertIn("tdd-guide", done.stderr)

    def test_a_check_that_cant_run_says_so_when_an_agent_may_be_working(self):
        self.agent_starts()
        self.moved(guard_too=True)
        done = self.commit()
        self.assertEqual(0, done.returncode)
        self.assertIn("couldn't check", done.stderr)

    def test_and_stays_quiet_when_none_is(self):
        self.moved(guard_too=True)
        done = self.commit()
        self.assertEqual((0, ""), (done.returncode, done.stderr))


if __name__ == "__main__":
    unittest.main()
