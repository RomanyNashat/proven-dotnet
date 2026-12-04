"""review_verdict.py: the review stage ends in READY, NEEDS WORK or NOT READY, from qa_verdict.py's result,
the findings the fresh agent confirmed, and the story's open questions. NOT READY sends it back to the
story or the design, not to the code; a clean sweep on a big change is a reason to look again."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / ".claude/skills/story-flow/scripts"
QA_YES = {"verdict": "YES", "reasons": [], "notes": [], "proven": 3, "criteria": 3, "inferred": 0, "abuse": 0, "mutation_score": 92}


class ReviewVerdict(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="verdict "))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def verdict(self, qa=QA_YES, findings=(), *extra, ok=True):
        (self.dir / "qa.json").write_text(json.dumps(qa), encoding="utf-8")
        (self.dir / "findings.json").write_text(json.dumps(list(findings)), encoding="utf-8")
        done = subprocess.run([sys.executable, str(SCRIPTS / "review_verdict.py"), "--qa", str(self.dir / "qa.json"),
                               "--findings", str(self.dir / "findings.json"), "--json", *extra],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def test_proven_criteria_and_no_blocking_finding_is_ready(self):
        r = self.verdict(findings=[{"severity": "nit", "where": "code", "text": "a long name"}])
        self.assertEqual("READY", r["verdict"])

    def test_story_a_blocker_in_the_code_sends_only_its_task_back(self):
        # Given QA proved every criterion, and the reviewers confirmed one blocker in T2's code
        found = [{"severity": "blocker", "where": "code", "task": "T2", "text": "reads DateTime.UtcNow, not the clock"}]
        # When the verdict is drawn
        r = self.verdict(findings=found)
        # Then it is NEEDS WORK on T2 alone, with the reason
        self.assertEqual(("NEEDS WORK", ["T2"]), (r["verdict"], r["tasks"]))
        self.assertIn("reads DateTime.UtcNow", " ".join(r["reasons"]))

    def test_a_mutant_no_test_noticed_is_needs_work(self):
        qa = {**QA_YES, "verdict": "NO", "reasons": ["Cancel.cs:19: `<` became `<=` and no test noticed"]}
        self.assertEqual("NEEDS WORK", self.verdict(qa=qa)["verdict"])

    def test_unmeasured_tests_are_never_ready(self):
        qa = {**QA_YES, "verdict": "CAN'T SAY", "notes": ["the tests' strength wasn't measured"], "mutation_score": None}
        r = self.verdict(qa=qa)
        self.assertEqual("NEEDS WORK", r["verdict"])
        self.assertIn("wasn't measured", " ".join(r["reasons"]))

    def test_story_the_problem_is_in_the_story_not_the_code(self):
        # Given a confirmed finding that the story never says who may cancel
        found = [{"severity": "blocker", "where": "story", "text": "the story never says who may cancel a visit"},
                 {"severity": "should", "where": "code", "task": "T1", "text": "a magic number"}]
        # Then it is NOT READY: back to the story first, the code fix waits
        r = self.verdict(findings=found)
        self.assertEqual("NOT READY", r["verdict"])
        self.assertIn("who may cancel", " ".join(r["reasons"]))

    def test_criteria_only_inferred_are_not_ready_until_someone_confirms_them(self):
        r = self.verdict(qa={**QA_YES, "inferred": 2})
        self.assertEqual("NOT READY", r["verdict"])
        self.assertIn("2 criteria are inferred", " ".join(r["reasons"]))

    def test_a_clean_sweep_on_a_big_change_asks_for_another_look(self):
        r = self.verdict(QA_YES, (), "--changed-lines", "420")
        self.assertEqual("READY", r["verdict"])
        self.assertIn("look again", " ".join(r["notes"]))

    def test_record_writes_the_verdict_to_the_ledger(self):
        repo = self.dir / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        run = lambda *a: subprocess.run([sys.executable, str(SCRIPTS / "ledger.py"), "--repo", str(repo), *a], check=True, capture_output=True)
        run("start", "PROJ-123", "--title", "Cancel a visit")
        self.verdict(QA_YES, [{"severity": "blocker", "where": "code", "task": "T2", "text": "UtcNow"}],
                     "--record", "PROJ-123", "--repo", str(repo))
        ledger = json.loads((repo / ".claude/story/PROJ-123/ledger.json").read_text(encoding="utf-8"))
        self.assertEqual(("NEEDS WORK", ["T2"]), (ledger["verdicts"][-1]["verdict"], ledger["verdicts"][-1]["tasks"]))

    def test_story_nits_review_let_through_are_kept_for_the_mr(self):
        # Given a READY review with two nits the fresh agent confirmed
        repo = self.dir / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        run = lambda *a: subprocess.run([sys.executable, str(SCRIPTS / "ledger.py"), "--repo", str(repo), *a],
                                        check=True, capture_output=True, text=True, encoding="utf-8")
        run("start", "PROJ-123", "--title", "Cancel a visit")
        nits = [{"severity": "nit", "where": "code", "task": "T1", "text": "Name the window", "at": "Booking.cs:12"},
                {"severity": "nit", "where": "code", "text": "A comment says what, not why"}]
        # When the verdict is recorded
        self.assertEqual("READY", self.verdict(QA_YES, nits, "--record", "PROJ-123", "--repo", str(repo))["verdict"])
        # Then both nits are in the MR text, so a compact after review can't lose them
        notes = run("mr-notes", "PROJ-123").stdout
        self.assertIn("- (nit) Name the window (Booking.cs:12, T1)", notes)
        self.assertIn("- (nit) A comment says what, not why", notes)


class Edges(ReviewVerdict):
    """The edges of the verdict the reviewers' findings and QA's result draw."""

    def repo_with_story(self):
        repo = self.dir / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run([sys.executable, str(SCRIPTS / "ledger.py"), "--repo", str(repo), "start", "PROJ-123", "--title", "x"],
                       check=True, capture_output=True)
        return repo

    def test_a_big_change_starts_at_two_hundred_lines(self):
        self.assertIn("look again", " ".join(self.verdict(QA_YES, (), "--changed-lines", "200")["notes"]))
        self.assertEqual([], self.verdict(QA_YES, (), "--changed-lines", "199")["notes"])

    def test_a_finding_on_a_big_change_is_not_a_clean_sweep(self):
        nit = [{"severity": "nit", "where": "code", "text": "a name"}]
        self.assertEqual([], self.verdict(QA_YES, nit, "--changed-lines", "500")["notes"])

    def test_a_code_finding_with_no_task_says_code(self):
        r = self.verdict(findings=[{"severity": "should", "where": "code", "text": "a magic number"}])
        self.assertEqual(("NEEDS WORK", ["code: a magic number (should)"]), (r["verdict"], r["reasons"]))

    def test_a_ready_verdict_records_what_was_proven(self):
        repo = self.repo_with_story()
        self.verdict(QA_YES, (), "--record", "PROJ-123", "--repo", str(repo))
        ledger = json.loads((repo / ".claude/story/PROJ-123/ledger.json").read_text(encoding="utf-8"))
        self.assertEqual("criteria proven 3/3, no blocking finding", ledger["verdicts"][-1]["evidence"])

    def test_recording_for_a_story_with_no_ledger_fails_with_the_ledgers_reason(self):
        (self.dir / "qa.json").write_text(json.dumps(QA_YES), encoding="utf-8")
        (self.dir / "findings.json").write_text("[]", encoding="utf-8")
        repo = self.dir / "empty"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        done = subprocess.run([sys.executable, str(SCRIPTS / "review_verdict.py"), "--qa", str(self.dir / "qa.json"),
                               "--findings", str(self.dir / "findings.json"), "--record", "PROJ-404", "--repo", str(repo)],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertNotEqual(0, done.returncode)
        self.assertTrue(done.stderr.startswith("ledger: no story PROJ-404 here"), done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_both_inputs_are_required(self):
        done = subprocess.run([sys.executable, str(SCRIPTS / "review_verdict.py"), "--findings", "f.json"],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(2, done.returncode)
        self.assertIn("--qa", done.stderr)
        done = subprocess.run([sys.executable, str(SCRIPTS / "review_verdict.py"), "--qa", "q.json"],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(2, done.returncode)
        self.assertIn("--findings", done.stderr)


if __name__ == "__main__":
    unittest.main()
