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


def proven(text="reads DateTime.UtcNow, not the clock", **more):
    """A finding whose case the fresh agent ran and saw happen."""
    return {"severity": "blocker", "where": "code", "text": text, "case": "Given a visit at 09:00, when it is cancelled at 09:01, it is cancelled",
            "ran": {"how": "test", "holds": True, "shows": "Cancel_Started: expected Refused, got Cancelled"}, **more}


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
        found = [proven(task="T2")]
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
        found = [proven("the story never says who may cancel a visit", where="story"),
                 proven("a magic number", severity="should", task="T1")]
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
        self.verdict(QA_YES, [proven("UtcNow", task="T2")],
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


class EachFindingHasItsCase(ReviewVerdict):
    """A finding blocks on what somebody saw happen, not on what a reviewer thought might."""

    def without(self, **change):
        finding = proven(task="T2")
        for field, value in change.items():
            finding.pop(field) if value is None else finding.update({field: value})
        return finding

    def test_story_a_blocker_nobody_saw_happen_doesnt_block_and_isnt_hidden(self):
        # Given QA proved every criterion, and a blocker with no case
        r = self.verdict(findings=[self.without(case=None, ran=None)])
        # Then it doesn't send T2 back, and the verdict says what it left out and why
        self.assertEqual(("READY", []), (r["verdict"], r["tasks"]))
        self.assertEqual([{"text": "reads DateTime.UtcNow, not the clock", "severity": "blocker", "why": "no case"}], r["not_counted"])
        self.assertIn("not counted: blocker, reads DateTime.UtcNow, not the clock (no case)", r["notes"])

    def test_each_way_a_case_isnt_proven(self):
        ran = proven()["ran"]
        cases = {"no case": {"case": "  "}, "its case wasn't run": {"ran": None}, "nothing shows it": {"ran": {**ran, "shows": " "}},
                 "it doesn't say how it was run": {"ran": {**ran, "how": "thought about it"}},
                 "it doesn't say if the case holds": {"ran": {"how": "test", "shows": "x"}}}
        for why, change in cases.items():
            for where in ("code", "story"):
                with self.subTest(why=why, where=where):
                    r = self.verdict(findings=[self.without(where=where, **change)])
                    self.assertEqual(("READY", why), (r["verdict"], r["not_counted"][0]["why"]))

    def test_a_case_can_be_a_test_a_command_or_a_read_of_the_line(self):
        for how in ("test", "command", "read"):
            with self.subTest(how=how):
                self.assertEqual("NEEDS WORK", self.verdict(findings=[self.without(ran={"how": how, "holds": True, "shows": "Visit.cs:12"})])["verdict"])

    def test_story_a_case_that_was_run_and_didnt_happen_drops_the_finding(self):
        r = self.verdict(findings=[self.without(ran={"how": "test", "holds": False, "shows": "Refused, as AC2 asks"}), proven("a magic number", severity="should")])
        self.assertEqual((["code: a magic number (should)"], []), (r["reasons"], r["not_counted"]))
        self.assertIn("dropped: reads DateTime.UtcNow, not the clock (its case doesn't happen: Refused, as AC2 asks)", r["notes"])

    def test_a_nit_needs_no_case(self):
        r = self.verdict(findings=[{"severity": "nit", "where": "code", "text": "a long name"}])
        self.assertEqual([], r["not_counted"])

    def test_story_what_wasnt_counted_reaches_the_developer_and_the_mr(self):
        # Given a story in review, and a READY verdict that left a blocker out
        repo = self.dir / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        run = lambda script, *a: subprocess.run([sys.executable, str(SCRIPTS / script), "--repo", str(repo), *a], check=True,
                                                capture_output=True, text=True, encoding="utf-8").stdout
        run("ledger.py", "start", "PROJ-123", "--title", "Cancel a visit")
        run("ledger.py", "stage", "PROJ-123", "review", "--decision", "review it")
        for step in ("code-reviewer", "security-reviewer", "dba-reviewer"):
            run("ledger.py", "step", "PROJ-123", step)
        # And the fresh agent was told what to do with each finding
        verify = json.loads(run("next_step.py", "PROJ-123", "--json"))
        self.assertEqual(["verify-findings"], verify["agents"])
        for said in ("runs each finding's case", "scratch copy", ".qa/findings.json"):
            self.assertIn(said, verify["why"])
        for step in ("verify-findings", "qa-scan"):
            run("ledger.py", "step", "PROJ-123", step)
        self.verdict(QA_YES, [self.without(case=None, ran=None, at="Visit.cs:12")], "--record", "PROJ-123", "--repo", str(repo))
        # When the developer is asked about the MR
        question = json.loads(run("next_step.py", "PROJ-123", "--json"))["question"]
        # Then what wasn't counted is in the question, and in the MR text
        self.assertIn("Open the MR?", question)
        self.assertIn("not counted: blocker, reads DateTime.UtcNow, not the clock (no case)", question)
        self.assertIn("- (non-blocking) blocker not proven, no case: reads DateTime.UtcNow, not the clock (Visit.cs:12, T2)", run("ledger.py", "mr-notes", "PROJ-123"))

    def test_a_ready_verdict_with_nothing_left_out_says_nothing_more(self):
        self.assertEqual(([], []), (self.verdict()["notes"], self.verdict()["not_counted"]))

    def test_a_big_change_whose_findings_were_all_dropped_isnt_a_clean_sweep(self):
        r = self.verdict(QA_YES, [self.without(ran={"how": "read", "holds": False, "shows": "guarded at Visit.cs:9"})], "--changed-lines", "500")
        self.assertNotIn("look again", " ".join(r["notes"]))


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
        r = self.verdict(findings=[proven("a magic number", severity="should")])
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
