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

    def noted(self):
        self.ledger("note", "PROJ-123", "--approach", "add Cancel() to Visit", "--touches", "src/Visits/",
                    "--risks", "a started visit is cancelled", "--wont", "no refund", "--proof", "cancel, read it back")

    def prepared(self, risk="normal"):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit", "--risk", risk)
        self.ledger("step", "PROJ-123", "story-check")
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint changes")
        self.noted()
        self.ledger("step", "PROJ-123", "qa-engineer")
        if risk == "high":
            self.ledger("step", "PROJ-123", "adversary")
        self.ledger("stage", "PROJ-123", "build", "--decision", "questions answered, build it")

    def planned(self, count=4, risk="normal"):
        self.prepared(risk)
        for n in range(1, count + 1):
            self.ledger("task", "PROJ-123", "add", f"T{n}", f"task {n}", "--criteria", f"AC{n}")

    def passed(self, task):
        self.ledger("task", "PROJ-123", "attempt", task, "--result", "pass", "--evidence", f"{task} tests green")
        self.ledger("task", "PROJ-123", "qa", task, "--result", "pass", "--evidence", f"{task}: each criterion has a test")

    def todos(self, key="PROJ-123"):
        return self.next(key)["todos"]

    def mr_notes(self, key="PROJ-123"):
        return self.ledger("mr-notes", key).stdout

    def test_story_a_call_the_story_didnt_settle_reaches_review_and_the_mr(self):
        # Given a story in build, where the session had to decide something the story doesn't say
        self.planned(1)
        self.ledger("ruling", "PROJ-123", "A cancelled visit frees the slot at once, not at midnight",
                    "--why", "the story says the slot is offered again and names no time",
                    "--cost", "if the clinic wanted a cool-off, a slot is booked that should have waited")
        # When the work reaches review and the MR text is drawn from the ledger
        shown = self.ledger("show", "PROJ-123").stdout
        notes = self.mr_notes()
        # Then the ruling is listed for the reviewers and in the MR, with why and what it costs if wrong
        self.assertIn("R1 ruling: A cancelled visit frees the slot at once", shown)
        self.assertIn("## Decided while building", notes)
        self.assertIn("A cancelled visit frees the slot at once, not at midnight: the story says the slot is offered "
                      "again and names no time. If wrong: if the clinic wanted a cool-off", notes)

    def test_a_ruling_without_its_reason_or_its_cost_is_refused(self):
        self.planned(1)
        done = self.ledger("ruling", "PROJ-123", "free the slot at once", "--why", "the story", ok=False)
        self.assertNotEqual(0, done.returncode)
        self.assertIn("--cost", done.stderr)

    def test_story_what_review_let_through_is_in_the_mr_not_lost_in_a_compact(self):
        # Given review let two findings through: a should the developer chose to leave, and a nit
        self.planned(1)
        self.ledger("defer", "PROJ-123", "The cancel log line has no visit id", "--severity", "should",
                    "--where", "VisitService.cs:88", "--task", "T1")
        self.ledger("defer", "PROJ-123", "Name the 2-hour window as a constant", "--severity", "nit")
        # When the MR text is drawn from the ledger
        notes = self.mr_notes()
        # Then both are listed under what was left for later, with where and how serious
        self.assertIn("## Left for later", notes)
        self.assertIn("- (should) The cancel log line has no visit id (VisitService.cs:88, T1)", notes)
        self.assertIn("- (nit) Name the 2-hour window as a constant", notes)

    def test_the_same_finding_deferred_twice_is_listed_once(self):
        self.planned(1)
        for _ in range(2):
            self.ledger("defer", "PROJ-123", "Name the window", "--severity", "nit", "--where", "Booking.cs:12")
        self.assertEqual(1, self.mr_notes().count("Name the window"))

    def test_a_story_with_nothing_decided_or_left_says_so(self):
        self.planned(1)
        self.assertIn("Nothing decided outside the story, nothing left for later.", self.mr_notes())

    def test_the_go_to_build_offers_a_fresh_session_from_the_ledger(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        self.ledger("step", "PROJ-123", "story-check")
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint changes")
        self.noted()
        self.ledger("step", "PROJ-123", "qa-engineer")
        question = self.next()["question"]
        self.assertIn("Build it?", question)
        self.assertIn("new session", question)
        self.assertIn("/wake-up", question)

    def test_story_an_api_story_draws_its_contract_before_any_test(self):
        # Given a story checked, which adds an endpoint the mobile and integration teams will call
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        self.ledger("step", "PROJ-123", "story-check")
        # When the session asks what's next, it is asked whether the story touches the API
        asked = self.next()
        self.assertEqual("ask", asked["action"])
        self.assertIn("add or change an endpoint", asked["question"])
        self.ledger("api", "PROJ-123", "changes", "--why", "a new cancel endpoint")
        # Then the contract is drawn before the tests, and the tests are written against it
        self.assertEqual(("run", ["contract"]), (self.next()["action"], self.next()["agents"]))
        self.ledger("step", "PROJ-123", "contract")
        self.noted()
        tests = self.next()
        self.assertEqual(["qa-engineer"], tests["agents"])
        self.assertIn("against the contract", tests["why"])
        todos = {t["subject"]: t["status"] for t in self.todos()}
        self.assertEqual("completed", todos["PROJ-123: Contract drawn and sent"])

    def test_a_story_with_no_endpoint_goes_straight_to_its_tests(self):
        self.ledger("start", "PROJ-123", "--title", "Nightly reminder job")
        self.ledger("step", "PROJ-123", "story-check")
        self.ledger("api", "PROJ-123", "none", "--why", "a job, no endpoint")
        self.noted()
        self.assertEqual(["qa-engineer"], self.next()["agents"])
        self.assertNotIn("PROJ-123: Contract drawn and sent", [t["subject"] for t in self.todos()])

    def test_the_api_answer_needs_its_reason(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        refused = self.ledger("api", "PROJ-123", "none", ok=False)
        self.assertIn("--why", refused.stderr)

    def test_story_a_change_to_whats_there_is_built_minimal_and_tdd_guide_is_told(self):
        # Given a normal-risk story, built as a change to what's there
        self.planned(1)
        # When tdd-guide is sent to build T1
        build = self.next()
        # Then it is told the build style, and how the scope check holds it
        self.assertEqual(["tdd-guide"], build["agents"])
        self.assertEqual("minimal", build["style"])
        self.assertIn("--style minimal", build["why"])
        self.assertIn("style minimal", self.ledger("show", "PROJ-123").stdout)

    def test_a_high_risk_story_is_built_normal_by_default(self):
        self.planned(1, risk="high")
        self.assertEqual("normal", self.next()["style"])

    def test_the_developer_changes_the_style_with_a_reason(self):
        self.planned(1)
        self.ledger("style", "PROJ-123", "normal", "--why", "a new feature area: refunds")
        self.assertEqual("normal", self.next()["style"])
        refused = self.ledger("style", "PROJ-123", "minimal", ok=False)
        self.assertIn("--why", refused.stderr)

    def test_story_the_task_list_is_the_ledgers_view_from_the_first_step(self):
        # Given a story just started, high risk
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit", "--risk", "high")
        # When the session asks for the next step
        todos = self.todos()
        # Then the whole path is already on the list, the story check in progress and nothing else
        subjects = [t["subject"] for t in todos]
        self.assertEqual("PROJ-123: Story check", subjects[0])
        self.assertIn("PROJ-123: Failing tests (qa-engineer and adversary)", subjects)
        self.assertIn("PROJ-123: Split into tasks (planner)", subjects)
        self.assertIn("PROJ-123: Verdict", subjects)
        self.assertEqual(["PROJ-123: Story check"], [t["subject"] for t in todos if t["status"] == "in_progress"])
        self.assertTrue(all(t["status"] == "pending" for t in todos[1:]))

    def test_story_open_questions_and_the_developers_go_are_tasks_until_answered(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        self.ledger("step", "PROJ-123", "story-check")
        self.ledger("question", "PROJ-123", "add", "Do guardians get the notice?")
        todos = {t["subject"]: t["status"] for t in self.todos()}
        self.assertEqual("completed", todos["PROJ-123: Story check"])
        self.assertEqual("in_progress", todos["PROJ-123: Q1: Do guardians get the notice?"])
        self.ledger("question", "PROJ-123", "answer", "Q1", "--answer", "yes, both")
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint changes")
        self.noted()
        self.ledger("step", "PROJ-123", "qa-engineer")
        todos = {t["subject"]: t["status"] for t in self.todos()}
        self.assertEqual("completed", todos["PROJ-123: Q1: Do guardians get the notice?"])
        self.assertEqual("in_progress", todos["PROJ-123: Waiting on you: build it?"])

    def test_story_the_planners_tasks_join_the_list_and_close_only_on_qa(self):
        # Given the story split into three tasks, T1 passed by QA and T2 green but not yet checked
        self.planned(3)
        self.passed("T1")
        self.ledger("task", "PROJ-123", "attempt", "T2", "--result", "pass", "--evidence", "green")
        todos = {t["subject"]: t["status"] for t in self.todos()}
        # Then each task is on the list with its criteria, and only QA's pass completes one
        self.assertEqual("completed", todos["PROJ-123: Split into tasks (planner)"])
        self.assertEqual("completed", todos["PROJ-123: T1: task 1 (AC1)"])
        self.assertEqual("in_progress", todos["PROJ-123: T2: task 2 (AC2), waiting for QA"])
        self.assertEqual("pending", todos["PROJ-123: T3: task 3 (AC3)"])

    def test_story_an_escalated_task_names_the_blocker_on_the_list(self):
        self.planned(1)
        for n in range(3):
            self.ledger("task", "PROJ-123", "attempt", "T1", "--result", "fail", "--evidence", f"try {n}")
        blocked = [t for t in self.todos() if t["status"] == "in_progress"]
        self.assertEqual(["PROJ-123: T1: task 1 (AC1), stopped after 3 tries: needs you"], [t["subject"] for t in blocked])

    def test_exactly_one_item_is_in_progress_at_every_step(self):
        self.planned(2)
        self.passed("T1")
        self.passed("T2")
        self.ledger("stage", "PROJ-123", "review", "--decision", "review it")
        for step in ("code-reviewer", "security-reviewer", "dba-reviewer", "verify-findings", "qa-scan"):
            self.assertEqual(1, sum(t["status"] == "in_progress" for t in self.todos()), step)
            self.ledger("step", "PROJ-123", step)
        self.assertEqual(1, sum(t["status"] == "in_progress" for t in self.todos()))

    def test_every_item_has_the_spinner_text_claude_code_shows(self):
        self.planned(1)
        for t in self.todos():
            self.assertTrue(t["activeForm"])

    def test_the_command_line_prints_the_list_for_the_session_to_set(self):
        self.planned(1)
        done = subprocess.run([sys.executable, str(SCRIPTS / "next_step.py"), "--repo", str(self.repo), "PROJ-123", "--todos"],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn("[in_progress] PROJ-123: T1: task 1 (AC1)", done.stdout)
        self.assertIn("[completed] PROJ-123: Story check", done.stdout)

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
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint changes")
        self.noted()
        self.ledger("step", "PROJ-123", "qa-engineer")
        step = self.next()
        self.assertEqual("ask", step["action"])
        self.assertIn("Build it?", step["question"])

    def test_a_high_risk_story_runs_qa_engineer_and_adversary_together(self):
        self.ledger("start", "PROJ-123", "--title", "Share a record with a guardian", "--risk", "high")
        self.ledger("step", "PROJ-123", "story-check")
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint changes")
        self.noted()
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
        for line in (".claude/story/", ".qa/", "nuget.config"):
            self.assertEqual(1, exclude.split().count(line), line)
        status = subprocess.run(["git", "status", "--porcelain"], cwd=self.repo, capture_output=True, text=True).stdout
        self.assertEqual("", status)

    def test_story_the_story_files_and_a_local_nuget_config_never_reach_the_commit(self):
        # Given a story under way: QA's working files in .qa/, and a nuget.config made on this machine to restore
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        (self.repo / ".qa").mkdir()
        (self.repo / ".qa" / "story.md").write_text("AC1\n", encoding="utf-8")
        (self.repo / ".qa" / "qa.trx").write_text("<TestRun/>\n", encoding="utf-8")
        (self.repo / "nuget.config").write_text("<configuration/>\n", encoding="utf-8")
        (self.repo / "Visit.cs").write_text("class Visit {}\n", encoding="utf-8")
        # When the developer stages everything for the commit
        git(self.repo, "add", "-A")
        staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=self.repo, capture_output=True,
                                text=True).stdout.split()
        # Then only the code goes in
        self.assertEqual(["Visit.cs"], staged)

    def test_a_nuget_config_the_repo_already_tracks_stays_in_git(self):
        (self.repo / "nuget.config").write_text("<configuration/>\n", encoding="utf-8")
        git(self.repo, "add", "nuget.config")
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "nuget")
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        (self.repo / "nuget.config").write_text("<configuration><packageSources/></configuration>\n", encoding="utf-8")
        status = subprocess.run(["git", "status", "--porcelain"], cwd=self.repo, capture_output=True, text=True).stdout
        self.assertEqual(" M nuget.config\n", status)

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
