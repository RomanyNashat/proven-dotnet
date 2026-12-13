"""next_step.py at its edges: each test here fails if one comparison, default or flag in it changes."""
import json
import subprocess
import sys
import unittest

import test_ledger
from test_ledger import SCRIPTS, git


class NextStepEdges(unittest.TestCase):
    setUp, ledger, next, noted, prepared, planned, passed = (
        test_ledger.Story.setUp, test_ledger.Story.ledger, test_ledger.Story.next, test_ledger.Story.noted,
        test_ledger.Story.prepared, test_ledger.Story.planned, test_ledger.Story.passed)

    def status(self, subject, key="PROJ-123"):
        return {t["subject"]: t["status"] for t in self.next(key)["todos"]}.get(f"{key}: {subject}")

    def subjects(self):
        return [t["subject"] for t in self.next()["todos"]]

    def edit(self, change):
        path = self.repo / ".claude" / "story" / "PROJ-123" / "ledger.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        change(data)
        path.write_text(json.dumps(data), encoding="utf-8")

    def reviewed(self):
        self.planned(1)
        self.passed("T1")
        self.ledger("stage", "PROJ-123", "review", "--decision", "review it")
        for agent in ("code-reviewer", "security-reviewer", "dba-reviewer", "verify-findings", "qa-scan"):
            self.ledger("step", "PROJ-123", agent)

    # Steps

    def test_a_ledger_from_before_build_styles_builds_by_its_risk(self):
        for risk, style in (("normal", "minimal"), ("high", "normal")):
            with self.subTest(risk=risk):
                self.setUp()
                self.planned(1, risk=risk)
                self.edit(lambda d: d.pop("style"))
                self.assertEqual(style, self.next()["style"])

    def test_a_single_agent_step_isnt_parallel(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        self.assertEqual((["story-check"], False), (self.next()["agents"], self.next()["parallel"]))

    def test_the_abuse_cases_are_named_only_when_adversary_is_missing(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        self.ledger("step", "PROJ-123", "story-check")
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint changes")
        self.noted()
        self.assertNotIn("abuse cases", self.next()["why"])
        self.ledger("risk", "PROJ-123", "high", "--why", "touches consent")
        self.ledger("step", "PROJ-123", "qa-engineer")
        step = self.next()
        self.assertEqual((["adversary"], False), (step["agents"], step["parallel"]))
        self.assertIn("abuse cases", step["why"])

    def test_two_reviewers_left_still_run_side_by_side(self):
        self.planned(1)
        self.passed("T1")
        self.ledger("stage", "PROJ-123", "review", "--decision", "review it")
        self.ledger("step", "PROJ-123", "code-reviewer")
        step = self.next()
        self.assertEqual((["security-reviewer", "dba-reviewer"], True), (step["agents"], step["parallel"]))

    def test_each_verdict_asks_its_own_question(self):
        cases = (("NEEDS WORK", ["--tasks", "T1"], "NEEDS WORK on T1: "), ("NEEDS WORK", [], "NEEDS WORK on the code: "),
                 ("NOT READY", [], "NOT READY: "))
        for verdict, extra, start in cases:
            with self.subTest(verdict=verdict, extra=extra):
                self.setUp()
                self.reviewed()
                self.ledger("verdict", "PROJ-123", verdict, *extra, "--evidence", "the reason")
                self.assertTrue(self.next()["question"].startswith(start), self.next()["question"])

    def test_the_drift_reads_from_the_base_given(self):
        # Given a branch whose first commit left the tech note and whose second stayed in it
        self.reviewed_on_a_branch()
        git(self.repo, "tag", "mid", "HEAD~1")
        # When review reads from the later base, only the second commit counts
        step = self.next_with("--base", "mid")
        self.assertIn("the change stays inside the tech note", step["why"])
        # And from main, the first commit's file is outside, and the test file never is
        why = self.next_with("--base", "main")["why"]
        self.assertIn("outside the tech note: src/Reports/Summary.cs", why)
        self.assertNotIn("SummaryTests", why)

    def reviewed_on_a_branch(self):
        (self.repo / "README.md").write_text("visits\n", encoding="utf-8")
        git(self.repo, "add", "README.md")
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q", "-m", "start")
        git(self.repo, "switch", "-q", "-c", "feature")
        for path in ("src/Reports/Summary.cs", "tests/Reports.Tests/SummaryTests.cs"):
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text("class A { }\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q", "-m", "summary")
        (self.repo / "src" / "Visits").mkdir(parents=True)
        (self.repo / "src" / "Visits" / "Cancel.cs").write_text("class Cancel { }\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q", "-m", "cancel")
        self.planned(1)
        self.passed("T1")
        self.ledger("stage", "PROJ-123", "review", "--decision", "review it")

    def next_with(self, *args):
        done = subprocess.run([sys.executable, str(SCRIPTS / "next_step.py"), "--repo", str(self.repo), "PROJ-123", "--json", *args],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    # The task list

    def test_in_prepare_a_high_risk_storys_tests_are_the_tests_item_not_abuse(self):
        self.ledger("start", "PROJ-123", "--title", "Share a record", "--risk", "high")
        self.ledger("step", "PROJ-123", "story-check")
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint changes")
        self.noted()
        self.assertEqual("in_progress", self.status("Failing tests (qa-engineer and adversary)"))
        self.assertNotIn("PROJ-123: Abuse cases (adversary): the risk was raised", self.subjects())

    def test_the_api_question_is_the_item_in_progress_while_open(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        self.ledger("step", "PROJ-123", "story-check")
        self.assertEqual("in_progress", self.status("Does it change the API?"))

    def test_an_open_question_doesnt_take_the_place_of_the_go_to_review(self):
        self.planned(1)
        self.ledger("question", "PROJ-123", "add", "Do guardians see it?")
        self.passed("T1")
        self.assertEqual("in_progress", self.status("Waiting on you: start the review?"))
        self.assertEqual("pending", self.status("Q1: Do guardians see it?"))

    def test_story_the_go_to_review_says_agents_do_the_reviewing(self):
        # Given every task passed QA
        self.planned(1)
        self.passed("T1")
        # When the flow asks for the go to review
        question = self.next()["question"]
        # Then it says the agents review and the developer has nothing to read yet (in the trial "Review it?"
        # was read as "review the code yourself")
        self.assertIn("Start the review?", question)
        self.assertIn("reviewer agents", question)
        self.assertIn("nothing for you to read", question)
        self.assertEqual("in_progress", self.status("Waiting on you: start the review?"))

    def test_story_review_steps_start_over_when_review_sends_a_task_back(self):
        # Given a review that ran in full and sent T1 back to build
        self.reviewed()
        self.ledger("verdict", "PROJ-123", "NEEDS WORK", "--tasks", "T1", "--evidence", "a move races a cancel")
        self.ledger("stage", "PROJ-123", "build", "--decision", "send them")
        # Then the list shows the review still to come, not ticked from the first round
        for subject in ("Review (code, security, dba)", "Verify the findings", "QA scan", "Verdict"):
            self.assertEqual("pending", self.status(subject), subject)

    def test_prepares_items_close_as_they_are_done_before_the_go(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        self.ledger("step", "PROJ-123", "story-check")
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint changes")
        self.noted()
        self.ledger("step", "PROJ-123", "qa-engineer")
        statuses = [self.status(s) for s in ("Does it change the API?", "Tech note (approach, touches, risks, won't, proof)",
                                             "Failing tests (qa-engineer)", "Waiting on you: build it?")]
        self.assertEqual(["completed", "completed", "completed", "in_progress"], statuses)

    def test_the_abuse_item_shows_only_when_abuse_cases_are_owed(self):
        abuse = "PROJ-123: Abuse cases (adversary): the risk was raised"
        self.planned(1)
        self.assertNotIn(abuse, self.subjects(), "a normal story in build")
        self.setUp()
        self.planned(1, risk="high")
        self.assertNotIn(abuse, self.subjects(), "a high story whose adversary ran in prepare")
        self.setUp()
        self.ledger("start", "PROJ-123", "--title", "Share a record", "--risk", "high")
        self.ledger("stage", "PROJ-123", "build", "--decision", "build it")
        self.assertEqual("in_progress", self.status("Abuse cases (adversary): the risk was raised"))

    def test_reviews_items_close_as_they_are_done_and_the_verdict_after_it_is_drawn(self):
        self.reviewed()
        before = [self.status(s) for s in ("Review (code, security, dba)", "Verify the findings", "QA scan", "Verdict")]
        self.assertEqual(["completed", "completed", "completed", "in_progress"], before)
        self.ledger("verdict", "PROJ-123", "READY", "--evidence", "clean")
        self.assertEqual("completed", self.status("Verdict"))

    def test_the_verdict_is_pending_while_the_reviewers_read(self):
        self.planned(1)
        self.passed("T1")
        self.ledger("stage", "PROJ-123", "review", "--decision", "review it")
        self.assertEqual("pending", self.status("Verdict"))

    def test_a_verdict_from_before_the_last_decision_doesnt_count(self):
        self.reviewed()
        self.ledger("verdict", "PROJ-123", "NEEDS WORK", "--tasks", "T1", "--evidence", "T1 reads UtcNow")
        self.ledger("stage", "PROJ-123", "build", "--decision", "fix T1")
        self.passed("T1")
        self.ledger("stage", "PROJ-123", "review", "--decision", "review it again")
        self.assertEqual("pending", self.status("Verdict"))


if __name__ == "__main__":
    unittest.main()
