"""ledger.py at its edges: each test here fails if one comparison, default or required argument changes."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / ".claude/skills/story-flow/scripts"


class Edges(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="ledger edges "))
        self.addCleanup(shutil.rmtree, self.repo, True)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.repo, check=True, capture_output=True)

    def ledger(self, *args, ok=True, repo=None):
        done = subprocess.run([sys.executable, str(SCRIPTS / "ledger.py"), "--repo", str(repo or self.repo), *args],
                              capture_output=True, text=True, encoding="utf-8")
        if ok:
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return done

    def show(self):
        return json.loads(self.ledger("show", "PROJ-1", "--json").stdout)

    def state(self, task="T1"):
        return next(t["state"] for t in self.show()["tasks"] if t["id"] == task)

    def started(self):
        self.ledger("start", "PROJ-1", "--title", "Cancel a visit")

    def test_run_from_a_subfolder_the_ledger_lands_at_the_repo_root(self):
        (self.repo / "src" / "Visits").mkdir(parents=True)
        self.ledger("start", "PROJ-1", "--title", "x", repo=self.repo / "src" / "Visits")
        self.assertTrue((self.repo / ".claude" / "story" / "PROJ-1" / "ledger.json").exists())
        self.assertFalse((self.repo / "src" / "Visits" / ".claude").exists())

    def test_a_key_with_a_slash_is_refused(self):
        done = self.ledger("start", "PROJ/1", "--title", "x", ok=False)
        self.assertIn("isn't a story key", done.stderr)
        self.assertFalse((self.repo / ".claude" / "story" / "PROJ").exists())

    def test_the_exclude_line_goes_on_its_own_line(self):
        exclude = self.repo / ".git" / "info" / "exclude"
        lines = ".claude/story/\n.qa/\nnuget.config\n"
        for before, after in (("*.log", "*.log\n" + lines), ("*.log\n", "*.log\n" + lines), ("", lines),
                              (".qa/\n", ".qa/\n.claude/story/\nnuget.config\n")):
            with self.subTest(before=before):
                exclude.write_text(before, encoding="utf-8")
                shutil.rmtree(self.repo / ".claude", ignore_errors=True)
                self.started()
                self.assertEqual(after, exclude.read_text(encoding="utf-8"))

    def test_the_first_attempt_right_after_start_counts(self):
        # The clock's first tick is 1: an attempt that is the first event must still count.
        self.started()
        self.ledger("task", "PROJ-1", "add", "T1", "first")
        self.ledger("task", "PROJ-1", "attempt", "T1", "--result", "pass", "--evidence", "green")
        self.assertEqual("awaiting QA", self.state())

    def test_answering_an_unknown_question_says_how(self):
        self.started()
        done = self.ledger("question", "PROJ-1", "answer", "Q9", "--answer", "yes", ok=False)
        self.assertEqual(1, done.returncode)
        self.assertIn("question KEY answer Q1", done.stderr)

    def test_an_answer_needs_its_text(self):
        self.started()
        self.ledger("question", "PROJ-1", "add", "Refund or credit?")
        done = self.ledger("question", "PROJ-1", "answer", "Q1", ok=False)
        self.assertIn("question KEY answer Q1", done.stderr)
        self.assertIsNone(self.show()["questions"][0]["answer"])

    def test_raising_a_high_story_to_high_is_quietly_fine(self):
        self.ledger("start", "PROJ-1", "--title", "x", "--risk", "high")
        self.assertEqual(0, self.ledger("risk", "PROJ-1", "high", "--why", "payment path").returncode)
        self.assertNotIn("risk_raised", self.show())

    def test_moving_from_review_to_done_reopens_nothing(self):
        self.started()
        self.ledger("task", "PROJ-1", "add", "T1", "first")
        self.ledger("task", "PROJ-1", "attempt", "T1", "--result", "pass", "--evidence", "green")
        self.ledger("task", "PROJ-1", "qa", "T1", "--result", "pass", "--evidence", "criteria tested")
        self.ledger("stage", "PROJ-1", "review", "--decision", "review it")
        self.ledger("verdict", "PROJ-1", "READY", "--tasks", "T1", "--evidence", "three reviewers clean")
        self.ledger("stage", "PROJ-1", "done", "--decision", "merge it")
        self.assertEqual("done", self.state())

    def test_an_attempt_needs_its_evidence(self):
        self.started()
        self.ledger("task", "PROJ-1", "add", "T1", "first")
        done = self.ledger("task", "PROJ-1", "attempt", "T1", "--result", "pass", ok=False)
        self.assertIn("--evidence are required", done.stderr)
        self.assertEqual("to do", self.state())

    def test_the_escalation_numbers_from_one_and_names_missing_criteria(self):
        self.started()
        self.ledger("task", "PROJ-1", "add", "T1", "first")
        for n in range(1, 4):
            self.ledger("task", "PROJ-1", "attempt", "T1", "--result", "fail", "--evidence", f"try {n}")
        report = self.ledger("escalation", "PROJ-1", "T1").stdout
        self.assertIn("## Tried\n1. try 1\n2. try 2\n3. try 3\n", report)
        self.assertIn("(no criteria named)", report)

    def test_each_required_argument_is_required(self):
        self.started()
        cases = {
            "no command": [],
            "start without --title": ["start", "PROJ-2"],
            "note without --proof": ["note", "PROJ-1", "--approach", "a", "--touches", "b", "--risks", "c", "--wont", "d"],
            "style without --why": ["style", "PROJ-1", "normal"],
            "risk without --why": ["risk", "PROJ-1", "high"],
            "api without --why": ["api", "PROJ-1", "none"],
            "verdict without --evidence": ["verdict", "PROJ-1", "READY"],
            "ruling without --why": ["ruling", "PROJ-1", "keep the slot", "--cost", "a double booking"],
            "ruling without --cost": ["ruling", "PROJ-1", "keep the slot", "--why", "the story is silent"],
            "defer without --severity": ["defer", "PROJ-1", "rename x"],
        }
        for name, args in cases.items():
            with self.subTest(name):
                done = self.ledger(*args, ok=False)
                self.assertEqual(2, done.returncode, done.stdout + done.stderr)
                self.assertIn("required", done.stderr)


if __name__ == "__main__":
    unittest.main()
