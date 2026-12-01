"""ledger.py and next_step.py: a story's progress kept in one file, and the next step read from it, so
the work resumes where it stopped after a compact or a new session, a task closes only on QA's verdict,
and three failed attempts stop with an escalation report instead of a fourth guess."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / ".claude/skills/story-flow/scripts"


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


class Story(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="story ledger "))
        self.addCleanup(shutil.rmtree, self.repo, True)
        git(self.repo, "init", "-q", "-b", "main")

    def ledger(self, *args, ok=True):
        done = subprocess.run([sys.executable, str(SCRIPTS / "ledger.py"), "--repo", str(self.repo), *args],
                              capture_output=True, text=True, encoding="utf-8")
        if ok:
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return done

    def next(self, key="PROJ-123"):
        done = subprocess.run([sys.executable, str(SCRIPTS / "next_step.py"), "--repo", str(self.repo), key, "--json"],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def prepared(self, risk="normal"):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit", "--risk", risk)
        self.ledger("step", "PROJ-123", "story-check")
        self.ledger("step", "PROJ-123", "qa-engineer")
        if risk == "high":
            self.ledger("step", "PROJ-123", "adversary")
        self.ledger("stage", "PROJ-123", "build", "--decision", "questions answered, build it")

    def planned(self, count=4):
        self.prepared()
        for n in range(1, count + 1):
            self.ledger("task", "PROJ-123", "add", f"T{n}", f"task {n}", "--criteria", f"AC{n}")

    def passed(self, task):
        self.ledger("task", "PROJ-123", "attempt", task, "--result", "pass", "--evidence", f"{task} tests green")
        self.ledger("task", "PROJ-123", "qa", task, "--result", "pass", "--evidence", f"{task}: each criterion has a test")

    def test_story_the_session_was_compacted_after_task_two_and_the_new_one_carries_on_at_task_three(self):
        # Given four tasks, the first two built and passed by QA
        self.planned(4)
        self.passed("T1")
        self.passed("T2")
        # When a new session (or a compact) reads only the ledger
        step = self.next()
        # Then the next step is tdd-guide on T3, with what it needs
        self.assertEqual(("run", ["tdd-guide"], "T3"), (step["action"], step["agents"], step["task"]))
        self.assertIn("AC3", step["why"])

    def test_a_task_built_green_waits_for_qa_before_it_closes(self):
        self.planned(1)
        self.ledger("task", "PROJ-123", "attempt", "T1", "--result", "pass", "--evidence", "green")
        step = self.next()
        self.assertEqual(("run", ["qa-engineer"], "T1"), (step["action"], step["agents"], step["task"]))
        shown = json.loads(self.ledger("show", "PROJ-123", "--json").stdout)
        self.assertEqual("awaiting QA", shown["tasks"][0]["state"])

    def test_qa_failing_a_task_sends_it_back_to_tdd_guide(self):
        self.planned(1)
        self.ledger("task", "PROJ-123", "attempt", "T1", "--result", "pass", "--evidence", "green")
        self.ledger("task", "PROJ-123", "qa", "T1", "--result", "fail", "--evidence", "AC1 has no test that can fail")
        step = self.next()
        self.assertEqual(("run", ["tdd-guide"], "T1"), (step["action"], step["agents"], step["task"]))
        self.assertIn("AC1 has no test that can fail", step["why"])

    def test_story_three_failed_attempts_stop_with_a_report_instead_of_a_fourth_guess(self):
        # Given a task that failed three times, each with what it produced
        self.planned(1)
        for n in range(1, 4):
            self.ledger("task", "PROJ-123", "attempt", "T1", "--result", "fail", "--evidence", f"attempt {n}: slot still taken")
        # Then the next step is to stop and report, not to try again
        step = self.next()
        self.assertEqual("escalate", step["action"])
        report = self.ledger("escalation", "PROJ-123", "T1").stdout
        for part in ("## Tried", "attempt 1: slot still taken", "attempt 3: slot still taken", "## What I think blocks it", "## What I need from you"):
            self.assertIn(part, report)
        # And a fourth attempt is refused
        self.assertNotEqual(0, self.ledger("task", "PROJ-123", "attempt", "T1", "--result", "fail", "--evidence", "x", ok=False).returncode)

    def test_a_stage_moves_only_with_the_developers_decision(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        refused = self.ledger("stage", "PROJ-123", "build", ok=False)
        self.assertNotEqual(0, refused.returncode)
        self.assertIn("--decision", refused.stderr)

    def test_prepare_asks_the_developer_before_building(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        self.ledger("step", "PROJ-123", "story-check")
        self.ledger("question", "PROJ-123", "add", "Do guardians get the notice?")
        self.assertEqual(("ask", "Do guardians get the notice?"), (self.next()["action"], self.next()["question"]))
        self.ledger("question", "PROJ-123", "answer", "Q1", "--answer", "yes, both")
        self.ledger("step", "PROJ-123", "qa-engineer")
        step = self.next()
        self.assertEqual("ask", step["action"])
        self.assertIn("Build it?", step["question"])

    def test_a_high_risk_story_runs_qa_engineer_and_adversary_together(self):
        self.ledger("start", "PROJ-123", "--title", "Share a record with a guardian", "--risk", "high")
        self.ledger("step", "PROJ-123", "story-check")
        step = self.next()
        self.assertEqual(("run", ["qa-engineer", "adversary"], True), (step["action"], step["agents"], step["parallel"]))

    def test_story_review_says_not_ready_and_the_story_goes_back_to_prepare(self):
        # Given a built story whose review found the problem is in the story, not the code
        self.planned(1)
        self.passed("T1")
        self.ledger("stage", "PROJ-123", "review", "--decision", "all green, review it")
        for agent in ("code-reviewer", "security-reviewer", "dba-reviewer", "verify-findings", "qa-scan"):
            self.ledger("step", "PROJ-123", agent)
        self.ledger("verdict", "PROJ-123", "NOT READY", "--evidence", "the story never says who may cancel")
        # Then the next step asks about the story, and building waits
        step = self.next()
        self.assertEqual("ask", step["action"])
        self.assertIn("who may cancel", step["question"])

    def test_needs_work_reopens_only_the_named_tasks(self):
        self.planned(2)
        self.passed("T1")
        self.passed("T2")
        self.ledger("stage", "PROJ-123", "review", "--decision", "review it")
        for agent in ("code-reviewer", "security-reviewer", "dba-reviewer", "verify-findings", "qa-scan"):
            self.ledger("step", "PROJ-123", agent)
        self.ledger("verdict", "PROJ-123", "NEEDS WORK", "--tasks", "T2", "--evidence", "T2 reads UtcNow")
        self.ledger("stage", "PROJ-123", "build", "--decision", "fix T2")
        step = self.next()
        self.assertEqual(("run", ["tdd-guide"], "T2"), (step["action"], step["agents"], step["task"]))

    def test_review_runs_the_three_reviewers_together_then_verifies_their_findings(self):
        self.planned(1)
        self.passed("T1")
        self.ledger("stage", "PROJ-123", "review", "--decision", "review it")
        step = self.next()
        self.assertEqual((["code-reviewer", "security-reviewer", "dba-reviewer"], True), (step["agents"], step["parallel"]))
        for agent in ("code-reviewer", "security-reviewer", "dba-reviewer"):
            self.ledger("step", "PROJ-123", agent)
        self.assertEqual(["verify-findings"], self.next()["agents"])

    def test_the_ledger_never_reaches_git(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        self.ledger("start", "PROJ-124", "--title", "Another")
        exclude = (self.repo / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        self.assertEqual(1, exclude.count(".claude/story/"))
        status = subprocess.run(["git", "status", "--porcelain"], cwd=self.repo, capture_output=True, text=True).stdout
        self.assertEqual("", status)

    def test_a_key_that_could_leave_the_folder_is_refused(self):
        done = self.ledger("start", "../../etc", "--title", "x", ok=False)
        self.assertNotEqual(0, done.returncode)
        self.assertFalse((self.repo.parent / "etc").exists())

    def test_production_a_ledger_saved_by_notepad_is_read(self):
        self.planned(1)
        path = self.repo / ".claude" / "story" / "PROJ-123" / "ledger.json"
        path.write_text(path.read_text(encoding="utf-8").replace("\n", "\r\n"), encoding="utf-8-sig")
        self.assertEqual("T1", self.next()["task"])


if __name__ == "__main__":
    unittest.main()
