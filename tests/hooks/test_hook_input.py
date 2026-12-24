"""Every hook that reads an event reads it as UTF-8, with or without a BOM, whatever the machine's code page.

Claude Code writes the event as UTF-8. Python on Windows reads stdin in the machine's code page, so an Arabic path
or prompt arrives garbled, or doesn't decode at all, and the hook skips its work without a word. CI sets PYTHONUTF8,
which hides that, so each hook here runs without it. The Arabic text is made up; the letter fa ends in a byte that
Windows-1252 has no character for."""
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[2] / ".claude" / "hooks"
FOLDER = "مواعيد ملفات"
PROMPT = "الموعد ما اتنقلش لما الملف فاضي"
BOM = b"\xef\xbb\xbf"
# None: the machine's own (Windows). Elsewhere stdin is UTF-8, so the Windows pages are asked for by name.
CODE_PAGES = (None, "cp1256") if os.name == "nt" else ("cp1252", "cp1256")
# The hooks that take nothing from the event.
NO_EVENT = {"evaluate-session.py", "session-end.py", "known-failures.py", "probe-tags.py", "compact-checkpoint.py"}


def on_every_page(test):
    """Runs the test in a fresh repo in an Arabic folder, for each code page, with and without the BOM."""
    @functools.wraps(test)
    def run(self):
        for page in CODE_PAGES:
            for bom in (b"", BOM):
                with self.subTest(page=page or "the machine's", bom=bool(bom)):
                    self.fresh_repo(page, bom)
                    test(self)
    return run


class ArabicEvents(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="hook input "))
        self.addCleanup(shutil.rmtree, self.home, True)

    def fresh_repo(self, page, bom):
        shutil.rmtree(self.home, ignore_errors=True)
        self.repo, self.page, self.bom = self.home / FOLDER, page, bom
        (self.repo / ".git").mkdir(parents=True)
        (self.repo / ".claude").mkdir()

    def run_hook(self, name, event, *args, **env):
        clean = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
        clean.update(HOME=str(self.home), USERPROFILE=str(self.home), PROVEN_TDD_GATE_DIR=str(self.home / "gate"),
                     TMP=str(self.home), TEMP=str(self.home), TMPDIR=str(self.home), **env)
        if self.page:
            clean["PYTHONIOENCODING"] = self.page
        done = subprocess.run([sys.executable, str(HOOKS / name), *args], cwd=self.home, env=clean, capture_output=True,
                              input=self.bom + json.dumps(event, ensure_ascii=False).encode("utf-8"))
        done.out, done.err = (b.decode("utf-8", errors="replace") for b in (done.stdout, done.stderr))
        self.assertNotIn("Traceback", done.err)
        return done

    def context(self, done):
        return json.loads(done.out)["hookSpecificOutput"]["additionalContext"]

    def transcript(self, *rows):
        path = self.repo / "transcript.jsonl"
        path.write_text("".join(json.dumps({"type": "assistant", "message": row}, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
        return str(path)

    @on_every_page
    def test_the_journal_keeps_the_prompt_as_it_was_typed(self):
        self.run_hook("journal.py", {"cwd": str(self.repo), "prompt": PROMPT}, "prompt")
        raw = self.repo / ".claude" / ".journal-raw.md"
        self.assertTrue(raw.is_file(), "nothing captured in the repo")
        self.assertIn(PROMPT, raw.read_text(encoding="utf-8"))

    @on_every_page
    def test_the_end_of_a_turn_is_written_in_the_repo_it_happened_in(self):
        done = self.run_hook("stop.py", {"cwd": str(self.repo)})
        self.assertNotIn("failed", done.err)
        raw = self.repo / ".claude" / ".journal-raw.md"
        self.assertTrue(raw.is_file() and "replied" in raw.read_text(encoding="utf-8"), "the reply wasn't captured in the repo")

    @on_every_page
    def test_the_tdd_gate_names_the_file_that_waits(self):
        path = str(self.repo / "src" / "ملف.cs")
        done = self.run_hook("tdd-gate.py", {"session_id": "s", "agent_id": "a", "cwd": str(self.repo), "tool_name": "Write",
                                             "tool_input": {"file_path": path, "content": "class X;"}}, "pre")
        self.assertEqual(2, done.returncode)
        self.assertIn("ملف.cs waits", done.err)

    @on_every_page
    def test_an_edit_is_recorded_for_the_done_gate(self):
        event = {"session_id": "s", "cwd": str(self.repo)}
        self.run_hook("post-edit-format.py", {**event, "tool_name": "Edit", "tool_input": {"file_path": str(self.repo / "ملف.cs")}},
                      PROVEN_HOOK_PROFILE="minimal")
        done = self.run_hook("tdd-gate.py", event, "done")
        self.assertEqual(2, done.returncode, "the edit was never recorded")
        self.assertIn("Done gate", done.err)

    @on_every_page
    def test_the_read_only_guard_reads_an_arabic_path_and_still_refuses_a_write(self):
        read = {"tool_name": "Bash", "cwd": str(self.repo), "tool_input": {"command": f'cat "{FOLDER}/ملف.md"'}}
        done = self.run_hook("read-only-guard.py", read, "repo-reader")
        self.assertEqual(0, done.returncode, done.err)
        done = self.run_hook("read-only-guard.py", {**read, "tool_input": {"command": "echo x > ملف.md"}}, "repo-reader")
        self.assertEqual(2, done.returncode)
        self.assertIn("a redirect writes to ملف.md", done.err)

    @on_every_page
    def test_a_handoff_in_an_arabic_folder_is_found(self):
        whole = {"done": "نقل الموعد", "files": ["a.cs"], "decisions": [], "open": [], "next_needs": "QA", "evidence": ["4 passed"]}
        said = f"تم.\n\n```json\n{json.dumps(whole, ensure_ascii=False)}\n```\n"
        path = self.transcript({"content": [{"type": "text", "text": said}]})
        event = {"session_id": "s", "agent_id": "a", "agent_transcript_path": path}
        self.assertEqual(0, self.run_hook("handoff-check.py", event).returncode, "the handoff in the transcript wasn't read")
        self.assertEqual(2, self.run_hook("handoff-check.py", {**event, "last_assistant_message": "تم"}).returncode)

    @on_every_page
    def test_a_finished_agents_calls_are_counted(self):
        path = self.transcript({"content": [{"type": "tool_use", "name": "Read", "input": {}}]})
        self.run_hook("subagent-log.py", {"agent_type": "planner", "agent_transcript_path": path})
        log = self.home / ".claude" / "proven" / "agent-runs.log"
        self.assertTrue(log.is_file(), "the run wasn't logged")
        line = json.loads(log.read_text(encoding="utf-8"))
        self.assertEqual(("planner", 1), (line["agent"], line["tools"]))

    @on_every_page
    def test_an_agent_in_an_arabic_folder_is_marked_at_work(self):
        ledger = self.repo / ".claude" / "story" / "DEMO-1" / "ledger.json"
        ledger.parent.mkdir(parents=True)
        ledger.write_text('{"stage": "build"}', encoding="utf-8")
        self.run_hook("agents-at-work.py", {"hook_event_name": "SubagentStart", "agent_id": "a1", "agent_type": "tdd-guide",
                                            "session_id": "s", "cwd": str(self.repo)})
        self.assertTrue((ledger.parent / "running" / "a1").is_file(), "the agent wasn't marked")

    @on_every_page
    def test_a_rename_in_an_arabic_worktree_is_denied(self):
        done = self.run_hook("worktree-guard.py", {"cwd": f"{self.repo}/.claude/worktrees/ملف", "tool_input": {"preview": False}})
        self.assertIn('"deny"', done.out)

    @on_every_page
    def test_a_new_session_is_told_about_the_repo_it_opened(self):
        (self.repo / "Visits.sln").write_text("", encoding="utf-8")
        done = self.run_hook("session-start.py", {"source": "startup", "cwd": str(self.repo)})
        self.assertIn("no list yet of tests already red", done.out)

    @on_every_page
    def test_after_a_compact_the_repos_own_journal_comes_back(self):
        (self.repo / ".claude" / "journal.md").write_text(PROMPT, encoding="utf-8")
        done = self.run_hook("post-compact.py", {"source": "compact", "cwd": str(self.repo)})
        self.assertTrue(done.out, "nothing came back")
        self.assertIn(PROMPT, self.context(done))

    @on_every_page
    def test_a_compact_waits_for_the_checkpoint(self):
        path = self.transcript({"usage": {"input_tokens": 100}})
        done = self.run_hook("pre-compact.py", {"trigger": "auto", "session_id": "s", "transcript_path": path},
                             PROVEN_CHECKPOINT_BEFORE_COMPACT="1")
        self.assertEqual(2, done.returncode, done.err)

    @on_every_page
    def test_a_trimmed_build_keeps_its_arabic_error(self):
        lines = [f"  Restored project {n}" for n in range(60)]
        lines[30] = f"error CS0103: {PROMPT}"
        done = self.run_hook("compress-output.py", {"tool_input": {"command": "dotnet build"}, "tool_response": {"stdout": "\n".join(lines)}},
                             PROVEN_COMPRESS_OUTPUT="1")
        self.assertTrue(done.out, "nothing was trimmed")
        self.assertIn(lines[30], self.context(done))


class NoHookIsLeftOut(unittest.TestCase):
    def test_no_hook_reads_the_event_as_the_machines_text(self):
        found = [f"{path.relative_to(HOOKS).as_posix()}:{n}" for path in sorted(HOOKS.rglob("*.py"))
                 for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
                 if re.search(r"sys\.stdin\.read|json\.load\(sys\.stdin\)", line)]
        self.assertEqual([], found, "read the bytes: json.load(sys.stdin.buffer)")

    def test_every_hook_that_reads_an_event_is_run_above(self):
        run = set(re.findall(r'run_hook\("([\w-]+\.py)"', Path(__file__).read_text(encoding="utf-8")))
        self.assertEqual({path.name for path in HOOKS.glob("*.py")} - NO_EVENT, run)


if __name__ == "__main__":
    unittest.main()
