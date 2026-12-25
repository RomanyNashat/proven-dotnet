"""The tech note: five lines before the build (the approach, what it touches, what could go wrong, what it
won't do, how we'll know it works), kept in the ledger and held against the code in review."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "story-flow" / "scripts"
NOTE = ["--approach", "add Cancel() to Visit and a cancel endpoint beside the others",
        "--touches", "src/Visits/, tests/",
        "--risks", "a visit already started is cancelled",
        "--wont", "no refund here; no change to the reminders",
        "--proof", "cancel through the API, then the visit reads back cancelled"]


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


class TechNote(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="tech note "))
        self.addCleanup(shutil.rmtree, self.repo, True)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        (self.repo / "README.md").write_text("x\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "start")
        git(self.repo, "switch", "-q", "-c", "feature/PROJ-123/cancel")
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit", "--from", "main")
        self.ledger("step", "PROJ-123", "story-check")

    def ledger(self, *args, ok=True):
        done = subprocess.run([sys.executable, str(SCRIPTS / "ledger.py"), "--repo", str(self.repo), *args],
                              capture_output=True, text=True, encoding="utf-8")
        if ok:
            self.assertEqual(0, done.returncode, done.stderr)
        return done

    def next(self):
        done = subprocess.run([sys.executable, str(SCRIPTS / "next_step.py"), "--repo", str(self.repo), "PROJ-123",
                               "--json", "--base", "main"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def touch(self, path):
        f = self.repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("class X { }\n", encoding="utf-8")

    def to_review(self):
        self.ledger("step", "PROJ-123", "qa-engineer")
        self.ledger("stage", "PROJ-123", "build", "--decision", "build it")
        self.ledger("task", "PROJ-123", "add", "T1", "cancel", "--criteria", "AC1")
        self.ledger("task", "PROJ-123", "attempt", "T1", "--result", "pass", "--evidence", "Cancel_Pending_ReadsCancelled")
        self.ledger("task", "PROJ-123", "qa", "T1", "--result", "pass", "--evidence", "AC1 has a test that fails")
        self.ledger("stage", "PROJ-123", "review", "--decision", "review it")

    def test_story_the_note_comes_after_the_api_answer_and_before_the_tests(self):
        # Given a story checked and its API answered
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint")
        # When the session asks for the next step
        write = self.next()
        # Then it writes the note first, and the list shows that step in progress
        self.assertEqual("write", write["action"])
        self.assertIn("ledger.py note PROJ-123", write["command"])
        self.assertIn({"subject": "PROJ-123: Tech note (approach, touches, risks, won't, proof)",
                       "activeForm": "Writing the tech note", "status": "in_progress"}, write["todos"])
        # And once it's written, the failing tests come next
        self.ledger("note", "PROJ-123", *NOTE)
        self.assertEqual(["qa-engineer"], self.next()["agents"])

    def test_a_story_that_changes_the_api_draws_the_contract_before_the_note(self):
        self.ledger("api", "PROJ-123", "changes", "--why", "a cancel endpoint")
        self.assertEqual(["contract"], self.next()["agents"])
        self.ledger("step", "PROJ-123", "contract")
        self.assertEqual("write", self.next()["action"])

    def test_build_it_shows_the_note_for_the_developer_to_correct(self):
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint")
        self.ledger("note", "PROJ-123", *NOTE)
        self.ledger("step", "PROJ-123", "qa-engineer")
        question = self.next()["question"]
        self.assertIn("add Cancel() to Visit", question)
        self.assertIn("Won't: no refund here", question)

    def test_every_line_of_the_note_is_needed(self):
        refused = self.ledger("note", "PROJ-123", *NOTE[:8], "--proof", "  ", ok=False)
        self.assertNotEqual(0, refused.returncode)
        self.assertIn("proof", refused.stderr)

    def test_review_names_the_files_the_code_changed_outside_the_note(self):
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint")
        self.ledger("note", "PROJ-123", *NOTE)
        self.to_review()
        self.touch("src/Visits/Visit.cs")
        self.touch("tests/Visits.Tests/VisitTests.cs")
        self.touch("src/Reminders/ReminderJob.cs")
        review = self.next()
        self.assertEqual(sorted(["code-reviewer", "security-reviewer", "dba-reviewer"]), sorted(review["agents"]))
        self.assertIn("outside the tech note: src/Reminders/ReminderJob.cs", review["why"])
        self.assertNotIn("src/Visits/Visit.cs", review["why"])

    def test_a_change_inside_the_note_says_so(self):
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint")
        self.ledger("note", "PROJ-123", *NOTE)
        self.to_review()
        self.touch("src/Visits/Visit.cs")
        self.assertIn("the change stays inside the tech note", self.next()["why"])

    def test_the_mr_text_carries_the_approach_and_what_it_wont_do(self):
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint")
        self.ledger("note", "PROJ-123", *NOTE)
        notes = self.ledger("mr-notes", "PROJ-123").stdout
        self.assertIn("## The plan", notes)
        self.assertIn("add Cancel() to Visit", notes)
        self.assertIn("Won't: no refund here", notes)


if __name__ == "__main__":
    unittest.main()
