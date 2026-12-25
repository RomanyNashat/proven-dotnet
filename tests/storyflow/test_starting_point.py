"""Where each story of an epic starts, and what follows from it: comparisons, warnings and the epic's view.

The demo epic: DEMO-1 (move an appointment), DEMO-2 on top of it, and DEMO-3 beside them, cut from main.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "story-flow" / "scripts"
CHANGE_DIFF = SCRIPTS.parents[1] / "test-coverage" / "scripts" / "change_diff.py"
sys.path.insert(0, str(SCRIPTS))
import epic_status  # noqa: E402
import stories  # noqa: E402

MOVE, NOTICE, REPORT = "feature/DEMO-1/move", "feature/DEMO-2/notice", "feature/DEMO-3/report"


class Epic(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="epic demo "))
        self.addCleanup(shutil.rmtree, self.repo, True)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        self.commit("start", **{"src/Visits/Visit.cs": "one\ntwo\nthree\nfour\nfive\nsix\nseven\n", "src/Reports/List.cs": "a\n"})

    def git(self, *args, ok=True):
        done = subprocess.run(["git", *args], cwd=self.repo, capture_output=True, text=True, encoding="utf-8")
        if ok:
            self.assertEqual(0, done.returncode, done.stderr)
        return done.stdout.strip()

    def write(self, **files):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text, encoding="utf-8")

    def commit(self, message, **files):
        self.write(**files)
        self.git("add", ".")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def run_script(self, script, *args, ok=True):
        done = subprocess.run([sys.executable, str(SCRIPTS / script), "--repo", str(self.repo), *args],
                              capture_output=True, text=True, encoding="utf-8")
        if ok:
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return done

    def ledger(self, *args, ok=True):
        return self.run_script("ledger.py", *args, ok=ok)

    def next(self, key):
        return json.loads(self.run_script("next_step.py", key, "--json").stdout)

    def saved(self, key):
        return json.loads((self.repo / ".claude" / "story" / key / "ledger.json").read_text(encoding="utf-8"))

    def story(self, key, branch, *start, cut_from="main", **files):
        """A story's branch, its ledger and its first commit."""
        self.git("switch", "-q", "-c", branch, cut_from)
        self.ledger("start", key, "--title", f"Story {key[-1]}", *start)
        return self.commit(key, **files) if files else None

    def to_build(self, key, touches="src/"):
        self.ledger("step", key, "story-check")
        self.ledger("api", key, "none", "--why", "no endpoint")
        self.ledger("note", key, "--approach", "a", "--touches", touches, "--risks", "r", "--wont", "w", "--proof", "p")
        self.ledger("step", key, "qa-engineer")
        self.ledger("stage", key, "build", "--decision", "build it")
        self.ledger("task", key, "add", "T1", "it", "--criteria", "AC1")

    def to_review(self, key, touches="src/"):
        self.to_build(key, touches)
        self.ledger("task", key, "attempt", "T1", "--result", "pass", "--evidence", "green")
        self.ledger("task", key, "qa", "T1", "--result", "pass", "--evidence", "AC1 fails on a wrong slot")
        self.ledger("stage", key, "review", "--decision", "review it")

    def three(self):
        """DEMO-1 from main, DEMO-2 on top of it, DEMO-3 beside them."""
        self.story("DEMO-1", MOVE, "--from", "main", "--epic", "DEMO-100", **{"src/Payments/Refund.cs": "x\n", "src/Visits/Move.cs": "m\n"})
        self.story("DEMO-2", NOTICE, "--on", "DEMO-1", "--epic", "DEMO-100", cut_from=MOVE, **{"src/Notices/Notice.cs": "n\n"})
        self.story("DEMO-3", REPORT, "--from", "main", "--epic", "DEMO-100", **{"src/Reports/Late.cs": "r\n"})


class WhereItStarts(Epic):
    def test_story_the_developer_says_once_where_a_story_starts(self):
        # Given a story started with nothing said about its branch
        self.story("DEMO-1", MOVE)
        # When the session asks for the next step
        step = self.next("DEMO-1")
        # Then the developer is asked first, with both answers to record
        self.assertEqual("ask", step["action"])
        self.assertIn("Where does DEMO-1 start from", step["question"])
        self.assertIn("ledger.py base DEMO-1 --from", step["why"])
        self.assertIn("ledger.py base DEMO-1 --on", step["why"])
        self.assertIn(("DEMO-1: Where does it start from?", "in_progress"), [(t["subject"], t["status"]) for t in step["todos"]])
        # And once it is answered, never again
        self.ledger("base", "DEMO-1", "--from", "main")
        self.assertEqual(["story-check"], self.next("DEMO-1")["agents"])
        self.assertEqual({"kind": "trunk", "ref": "main", "commit": self.git("rev-parse", "main")},
                         {k: self.saved("DEMO-1")["base"][k] for k in ("kind", "ref", "commit")})
        self.assertIn(("DEMO-1: Where does it start from?", "completed"), [(t["subject"], t["status"]) for t in self.next("DEMO-1")["todos"]])

    def test_the_question_says_what_the_branch_looks_like(self):
        self.story("DEMO-1", MOVE, **{"src/A.cs": "a\n"})
        self.assertIn("It looks cut from main.", self.next("DEMO-1")["question"])
        self.ledger("base", "DEMO-1", "--from", "main")
        self.story("DEMO-2", NOTICE, cut_from=MOVE)
        self.assertIn(f"It looks cut from {MOVE} (DEMO-1).", self.next("DEMO-2")["question"])
        self.story("DEMO-3", REPORT)
        self.assertIn("It looks cut from main.", self.next("DEMO-3")["question"])

    def test_a_story_on_top_keeps_the_other_storys_key_branch_and_commit(self):
        first = self.story("DEMO-1", MOVE, "--from", "main", **{"src/A.cs": "a\n"})
        self.story("DEMO-2", NOTICE, "--on", "DEMO-1", cut_from=MOVE)
        base = self.saved("DEMO-2")["base"]
        self.assertEqual(("story", "DEMO-1", MOVE, first), (base["kind"], base["story"], base["ref"], base["commit"]))
        self.assertIn(f"starts from {MOVE} (DEMO-1)", self.ledger("show", "DEMO-2").stdout)
        self.assertRegex(self.ledger("show", "DEMO-1").stdout, r"starts from main, at [0-9a-f]{10}\n")
        self.assertRegex(self.ledger("base", "DEMO-2", "--on", "DEMO-1").stdout, r"\(DEMO-1\), at [0-9a-f]{10}\n$")

    def test_a_wrong_answer_is_refused_with_the_way_out(self):
        self.story("DEMO-1", MOVE, "--from", "main", **{"src/A.cs": "a\n"})
        self.story("DEMO-3", REPORT, "--from", "main")
        for args, said in ((("--on", "DEMO-1"), "has none of DEMO-1's commits"), (("--on", "DEMO-9"), "no story DEMO-9 here"),
                           (("--on", "DEMO-3"), "can't start from itself"), (("--from", "origin/nowhere"), "no branch or commit origin/nowhere"),
                           ((), "--from"), (("--from", "main", "--on", "DEMO-1"), "one of")):
            with self.subTest(args=args):
                done = self.ledger("base", "DEMO-3", *args, ok=False)
                self.assertNotEqual(0, done.returncode)
                self.assertIn(said, done.stderr)
        self.assertEqual("trunk", self.saved("DEMO-3")["base"]["kind"])

    def test_a_story_below_with_no_branch_of_its_own_is_refused(self):
        self.ledger("start", "DEMO-1", "--title", "Move", "--from", "main")  # its branch isn't cut yet
        self.git("switch", "-q", "-c", NOTICE)
        self.assertIn("no branch for DEMO-1 here (main)", self.ledger("start", "DEMO-2", "--title", "x", "--on", "DEMO-1", ok=False).stderr)
        self.git("switch", "-q", "--detach")
        self.ledger("start", "DEMO-3", "--title", "Report", "--from", "main")
        self.git("switch", "-q", NOTICE)
        self.assertIn("(none recorded)", self.ledger("start", "DEMO-2", "--title", "x", "--on", "DEMO-3", ok=False).stderr)
        self.story("DEMO-4", MOVE, "--from", "main")
        self.git("switch", "-q", NOTICE)
        self.git("branch", "-D", MOVE)
        self.assertIn(f"no branch for DEMO-4 here ({MOVE})", self.ledger("start", "DEMO-2", "--title", "x", "--on", "DEMO-4", ok=False).stderr)

    def test_the_commit_kept_is_where_the_branch_was_cut_not_where_main_is_now(self):
        cut = self.git("rev-parse", "main")
        self.story("DEMO-1", MOVE)
        self.git("switch", "-q", "main")
        self.commit("someone else", **{"src/Other.cs": "o\n"})
        self.git("switch", "-q", MOVE)
        self.ledger("base", "DEMO-1", "--from", "main")
        self.assertEqual(cut, self.saved("DEMO-1")["base"]["commit"])

    def test_a_branch_that_shares_no_commit_is_refused(self):
        self.git("switch", "-q", "--orphan", "feature/DEMO-1/new")
        self.commit("new", **{"new.cs": "n\n"})
        self.assertIn("shares no commit with main", self.ledger("start", "DEMO-1", "--title", "x", "--from", "main", ok=False).stderr)

    def test_a_story_beside_the_other_cant_say_it_is_on_it_when_main_moved_since(self):
        self.story("DEMO-1", MOVE, "--from", "main", **{"src/A.cs": "a\n"})
        self.git("switch", "-q", "main")
        self.git("switch", "-q", "-c", REPORT)
        self.git("switch", "-q", "main")
        self.commit("someone else", **{"src/Other.cs": "o\n"})
        self.git("switch", "-q", REPORT)
        self.assertIn("has none of DEMO-1's commits", self.ledger("start", "DEMO-3", "--title", "x", "--on", "DEMO-1", ok=False).stderr)

    def test_two_stories_cant_each_start_from_the_other(self):
        self.story("DEMO-1", MOVE, "--from", "main")
        self.story("DEMO-2", NOTICE, "--on", "DEMO-1", cut_from=MOVE)
        self.git("switch", "-q", MOVE)
        self.assertIn("starts from DEMO-1", self.ledger("base", "DEMO-1", "--on", "DEMO-2", ok=False).stderr)

    def test_a_story_that_can_no_longer_start_leaves_no_ledger_behind(self):
        self.git("switch", "-q", "-c", MOVE)
        self.assertNotEqual(0, self.ledger("start", "DEMO-1", "--title", "x", "--on", "DEMO-9", ok=False).returncode)
        self.assertFalse((self.repo / ".claude" / "story" / "DEMO-1").exists())

    def test_a_story_started_before_its_branch_was_cut_takes_the_branch(self):
        for cut_from, start in (("main", ("--from", "main")), (MOVE, ("--on", "DEMO-1"))):
            with self.subTest(cut_from=cut_from):
                self.setUp()
                self.story("DEMO-1", MOVE, "--from", "main", **{"src/A.cs": "a\n"})
                self.git("switch", "-q", cut_from)
                self.ledger("start", "DEMO-2", "--title", "Notice", *start)
                self.git("switch", "-q", "-c", NOTICE)
                self.ledger("step", "DEMO-2", "story-check")
                self.assertEqual(NOTICE, self.saved("DEMO-2")["branch"])
                self.git("switch", "-q", MOVE)
                self.ledger("step", "DEMO-2", "contract")
                self.assertEqual(NOTICE, self.saved("DEMO-2")["branch"])

    def test_a_story_with_no_ledger_here_can_be_the_one_below(self):
        self.git("switch", "-q", "-c", "feature/DEMO-7/theirs")
        theirs = self.commit("theirs", **{"src/Theirs.cs": "t\n"})
        self.git("switch", "-q", "-c", NOTICE)
        self.assertIn("add --branch", self.ledger("start", "DEMO-2", "--title", "x", "--on", "DEMO-7", ok=False).stderr)
        self.ledger("start", "DEMO-2", "--title", "x", "--on", "DEMO-7", "--branch", "feature/DEMO-7/theirs")
        self.assertEqual(("DEMO-7", theirs), (self.saved("DEMO-2")["base"]["story"], self.next("DEMO-2")["since"]))

    def test_a_ledger_from_before_this_isnt_asked(self):
        self.story("DEMO-1", MOVE)
        path = self.repo / ".claude" / "story" / "DEMO-1" / "ledger.json"
        data = self.saved("DEMO-1")
        for field in ("base", "branch"):
            data.pop(field, None)
        path.write_text(json.dumps(data), encoding="utf-8")
        step = self.next("DEMO-1")
        self.assertEqual(["story-check"], step["agents"])
        self.assertNotIn("DEMO-1: Where does it start from?", [t["subject"] for t in step["todos"]])
        self.assertEqual([], step["warnings"])


class ComparedFromTheStart(Epic):
    def test_story_a_story_on_top_isnt_judged_on_the_one_below(self):
        # Given DEMO-1 that touches the refunds, and DEMO-2 on top of it that writes a notice
        self.three()
        self.git("switch", "-q", NOTICE)
        self.to_review("DEMO-2", touches="src/Notices/")
        # When DEMO-2 reaches review
        step = self.next("DEMO-2")
        # Then neither the risk nor the tech note counts DEMO-1's files
        self.assertEqual(["code-reviewer", "security-reviewer", "dba-reviewer"], step["agents"])
        self.assertIn("the change stays inside the tech note", step["why"])
        # And the reviewers are told where to read from, by the commit a diff takes
        start = self.git("rev-parse", MOVE)
        self.assertEqual(start, step["since"])
        self.assertIn(f"--base {start}", step["why"])
        done = subprocess.run([sys.executable, str(CHANGE_DIFF), "--base", step["since"], "--out", str(self.repo / "change.diff"), "--repo", str(self.repo)],
                              capture_output=True, text=True)
        self.assertEqual(0, done.returncode, done.stderr)
        diff = (self.repo / "change.diff").read_text(encoding="utf-8")
        self.assertIn("src/Notices/Notice.cs", diff)
        self.assertNotIn("Refund", diff)

    def test_the_story_below_is_still_judged_on_its_own(self):
        self.three()
        self.git("switch", "-q", MOVE)
        self.to_build("DEMO-1")
        step = self.next("DEMO-1")
        self.assertEqual("record", step["action"])
        self.assertIn("src/Payments/Refund.cs", step["why"])

    def test_what_the_story_below_gained_and_this_one_took_in_isnt_its_change(self):
        self.three()
        self.git("switch", "-q", MOVE)
        later = self.commit("review note", **{"src/Payments/Fee.cs": "f\n"})
        self.git("switch", "-q", NOTICE)
        self.git("merge", "-q", "--no-edit", MOVE)
        self.to_build("DEMO-2")
        self.assertEqual((later, ["tdd-guide"]), (self.next("DEMO-2")["since"], self.next("DEMO-2")["agents"]))

    def test_the_start_holds_when_the_story_below_is_rebased_or_its_branch_is_gone(self):
        first = self.story("DEMO-1", MOVE, "--from", "main", **{"src/Payments/Refund.cs": "x\n"})
        self.story("DEMO-2", NOTICE, "--on", "DEMO-1", cut_from=MOVE, **{"src/Notices/Notice.cs": "n\n"})
        self.to_build("DEMO-2")
        self.git("branch", "-f", MOVE, "main")
        self.assertEqual(first, self.next("DEMO-2")["since"])
        self.git("branch", "-D", MOVE)
        self.assertEqual(first, self.next("DEMO-2")["since"])

    def test_once_the_story_below_is_merged_and_taken_from_main_the_start_is_there(self):
        self.three()
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-edit", MOVE)
        merged = self.commit("someone else", **{"src/Payments/Other.cs": "o\n"})
        self.git("switch", "-q", NOTICE)
        self.git("merge", "-q", "--no-edit", "main")
        self.to_build("DEMO-2")
        self.assertEqual((merged, ["tdd-guide"]), (self.next("DEMO-2")["since"], self.next("DEMO-2")["agents"]))

    def test_the_start_holds_when_this_story_is_rebased_on_an_earlier_commit_of_the_one_below(self):
        first = self.story("DEMO-1", MOVE, "--from", "main", **{"src/Payments/Refund.cs": "x\n"})
        self.commit("more", **{"src/Payments/Fee.cs": "f\n"})
        self.story("DEMO-2", NOTICE, "--on", "DEMO-1", cut_from=MOVE, **{"src/Notices/Notice.cs": "n\n"})
        self.git("rebase", "-q", "--onto", first, MOVE, NOTICE)
        self.git("branch", "-D", MOVE)
        self.to_build("DEMO-2")
        self.assertEqual((first, ["tdd-guide"]), (self.next("DEMO-2")["since"], self.next("DEMO-2")["agents"]))

    def test_a_file_not_committed_yet_counts_on_the_storys_own_branch(self):
        self.story("DEMO-3", REPORT, "--from", "main")
        self.to_build("DEMO-3")
        self.write(**{"src/Payments/Fee.cs": "f\n"})
        self.assertEqual("record", self.next("DEMO-3")["action"])

    def test_before_the_branch_is_recorded_the_story_is_what_is_checked_out(self):
        self.ledger("start", "DEMO-3", "--title", "Report", "--from", "main")
        self.git("switch", "-q", "-c", REPORT)
        here = self.commit("work", **{"src/Reports/Late.cs": "r\n"})
        clone = stories.Clone(self.repo)
        self.assertEqual((here, False), (clone.tip(clone.stories["DEMO-3"]), clone.away(clone.stories["DEMO-3"])))

    def test_a_story_whose_branch_isnt_checked_out_is_read_from_its_branch(self):
        # Given DEMO-3 in build, and DEMO-1's branch with its refund files checked out, one more not committed
        self.three()
        self.to_build("DEMO-3", touches="src/Reports/")
        self.git("switch", "-q", MOVE)
        self.write(**{"src/Payments/Draft.cs": "d\n"})
        self.assertEqual(["tdd-guide"], self.next("DEMO-3")["agents"])
        # And its own files still count from there
        (self.repo / "src" / "Payments" / "Draft.cs").unlink()
        self.git("switch", "-q", REPORT)
        self.commit("fee", **{"src/Payments/ReportFee.cs": "f\n"})
        self.git("switch", "-q", "main")
        self.assertIn("(src/Payments/ReportFee.cs)", self.next("DEMO-3")["why"])

    def test_a_base_given_by_hand_wins(self):
        self.three()
        self.git("switch", "-q", NOTICE)
        self.to_build("DEMO-2")
        done = self.run_script("next_step.py", "DEMO-2", "--json", "--base", "main")
        self.assertEqual("record", json.loads(done.stdout)["action"])


class Warnings(Epic):
    def kinds(self, key):
        return [(w["kind"], w["story"]) for w in self.next(key)["warnings"]]

    def test_story_three_independent_stories_say_nothing(self):
        self.three()
        for branch, key in ((MOVE, "DEMO-1"), (NOTICE, "DEMO-2"), (REPORT, "DEMO-3")):
            with self.subTest(key=key):
                self.git("switch", "-q", branch)
                self.assertEqual([], self.kinds(key))

    def test_story_two_stories_side_by_side_that_touch_one_file_arent_independent(self):
        # Given DEMO-1 and DEMO-3 side by side, and DEMO-3 now editing a line far from DEMO-1's in the same file, not committed
        self.story("DEMO-1", MOVE, "--from", "main", **{"src/Visits/Visit.cs": "ONE\ntwo\nthree\nfour\nfive\nsix\nseven\n"})
        self.story("DEMO-3", REPORT, "--from", "main")
        self.write(**{"src/Visits/Visit.cs": "one\ntwo\nthree\nfour\nfive\nsix\nSEVEN\n"})
        # Then the session is warned, with the file and the choice to make
        warning, = self.next("DEMO-3")["warnings"]
        self.assertEqual(("same files", "DEMO-1", ["src/Visits/Visit.cs"]), (warning["kind"], warning["story"], warning["files"]))
        self.assertIn("aren't independent", warning["text"])
        # And a story on top of the other shares files by design
        self.git("stash", "-q")
        self.story("DEMO-2", NOTICE, "--on", "DEMO-1", cut_from=MOVE, **{"src/Visits/Visit.cs": "ONE\nTWO\nthree\nfour\nfive\nsix\nseven\n"})
        self.assertEqual([], self.kinds("DEMO-2"))

    def test_story_a_conflict_with_another_open_story_shows_before_either_is_merged(self):
        self.story("DEMO-1", MOVE, "--from", "main", **{"src/Reports/List.cs": "b\n"})
        self.story("DEMO-3", REPORT, "--from", "main", **{"src/Reports/List.cs": "c\n"})
        warning, = self.next("DEMO-3")["warnings"]
        self.assertEqual(("conflict", "DEMO-1", ["src/Reports/List.cs"]), (warning["kind"], warning["story"], warning["files"]))
        self.assertIn("the second to merge has to resolve it", warning["text"])

    def test_a_conflict_with_the_branch_it_goes_into(self):
        self.story("DEMO-3", REPORT, "--from", "main", **{"src/Reports/List.cs": "c\n"})
        self.git("switch", "-q", "main")
        self.commit("other", **{"src/Reports/List.cs": "z\n"})
        self.git("switch", "-q", REPORT)
        self.assertEqual([("conflict", None)], self.kinds("DEMO-3"))

    def test_story_the_story_below_changed_after_this_one_began(self):
        # Given DEMO-2 on top of DEMO-1, ready to pass, and a review note fixed on DEMO-1
        self.three()
        self.git("switch", "-q", MOVE)
        self.commit("review note", **{"src/Visits/Move.cs": "fixed\n"})
        self.git("switch", "-q", NOTICE)
        self.to_review("DEMO-2")
        for agent in ("code-reviewer", "security-reviewer", "dba-reviewer", "verify-findings", "qa-scan"):
            self.ledger("step", "DEMO-2", agent)
        self.ledger("verdict", "DEMO-2", "READY", "--evidence", "all proven")
        # When the session is about to ask about the MR
        step = self.next("DEMO-2")
        # Then the question itself carries the warning
        self.assertEqual([("moved", "DEMO-1")], [(w["kind"], w["story"]) for w in step["warnings"]])
        self.assertIn("Open the MR?", step["question"])
        self.assertIn("DEMO-1 has 1 commit this story doesn't have", step["question"])
        self.git("switch", "-q", MOVE)
        self.commit("another", **{"src/Visits/Move.cs": "again\n"})
        self.git("switch", "-q", NOTICE)
        self.assertIn("DEMO-1 has 2 commits this story doesn't have", self.next("DEMO-2")["question"])
        # And taking it in clears it
        self.git("merge", "-q", "--no-edit", MOVE)
        self.assertEqual([], self.next("DEMO-2")["warnings"])

    def test_a_moved_story_that_would_conflict_says_where(self):
        self.story("DEMO-1", MOVE, "--from", "main", **{"src/Reports/List.cs": "b\n"})
        self.story("DEMO-2", NOTICE, "--on", "DEMO-1", cut_from=MOVE, **{"src/Reports/List.cs": "c\n"})
        self.git("switch", "-q", MOVE)
        self.commit("note", **{"src/Reports/List.cs": "bb\n"})
        self.git("switch", "-q", NOTICE)
        warning, = self.next("DEMO-2")["warnings"]
        self.assertEqual(("moved", ["src/Reports/List.cs"]), (warning["kind"], warning["files"]))
        self.assertIn("conflicts in src/Reports/List.cs", warning["text"])

    def test_a_merged_story_no_longer_warns(self):
        for how in (["merge", "-q", "--no-ff", "--no-edit", MOVE], ["merge", "-q", "--squash", MOVE]):
            with self.subTest(how=how):
                self.setUp()
                self.story("DEMO-1", MOVE, "--from", "main", **{"src/Reports/List.cs": "b\n"})
                self.story("DEMO-3", REPORT, "--from", "main", **{"src/Visits/New.cs": "c\n"})
                self.git("switch", "-q", "main")
                self.git(*how)
                self.git("commit", "-q", "--allow-empty", "-m", "merged")
                self.git("switch", "-q", REPORT)
                self.write(**{"src/Reports/List.cs": "c\n"})
                self.assertEqual([], self.kinds("DEMO-3"))

    def test_a_conflict_with_the_story_below_is_said_once(self):
        self.story("DEMO-1", MOVE, "--from", "main", **{"src/Reports/List.cs": "b\n"})
        self.story("DEMO-2", NOTICE, "--on", "DEMO-1", cut_from=MOVE, **{"src/Notices/Notice.cs": "n\n"})
        self.story("DEMO-3", REPORT, "--from", "main", **{"src/Reports/List.cs": "c\n"})
        self.assertEqual([("conflict", "DEMO-1")], self.kinds("DEMO-3"))
        # And DEMO-2, which didn't touch that file, isn't told about it: it is DEMO-1's to settle
        self.git("switch", "-q", NOTICE)
        self.assertEqual([], self.kinds("DEMO-2"))

    def test_a_git_that_cant_try_a_merge_says_so(self):
        self.three()
        real = stories.git
        old = lambda repo, *args: (129, "") if args[0] == "merge-tree" else real(repo, *args)
        with mock.patch.object(stories, "git", old):
            found = stories.Clone(self.repo).warnings("DEMO-3")
        self.assertEqual(["not checked"], [w["kind"] for w in found])

    def test_two_ledgers_that_name_each_other_dont_hang(self):
        self.three()
        path = self.repo / ".claude" / "story" / "DEMO-1" / "ledger.json"
        data = self.saved("DEMO-1")
        data["base"] = {**self.saved("DEMO-2")["base"], "story": "DEMO-2", "ref": NOTICE}
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(["DEMO-1", "DEMO-2"], stories.Clone(self.repo).below("DEMO-2"))
        self.assertEqual([("DEMO-3", 0), ("DEMO-1", 0), ("DEMO-2", 0)], [(s["key"], s["depth"]) for s in epic_status.epic(self.repo)["stories"]])

    def test_a_long_list_of_files_is_cut(self):
        self.assertEqual("a, b, c, d, e", stories.named(list("abcde")))
        self.assertEqual("a, b, c, d, e and 2 more", stories.named(list("abcdefg")))

    def test_warnings_come_at_the_start_and_between_stages_only(self):
        self.story("DEMO-1", MOVE, "--from", "main", **{"src/Reports/List.cs": "b\n"})
        self.story("DEMO-3", REPORT, "--from", "main", **{"src/Reports/List.cs": "c\n"})
        self.assertEqual(1, len(self.next("DEMO-3")["warnings"]))
        self.ledger("step", "DEMO-3", "story-check")
        self.assertEqual(("ask", []), (self.next("DEMO-3")["action"], self.next("DEMO-3")["warnings"]))  # the API question
        self.to_build("DEMO-3")
        self.assertEqual([], self.next("DEMO-3")["warnings"])
        self.ledger("task", "DEMO-3", "attempt", "T1", "--result", "pass", "--evidence", "green")
        self.ledger("task", "DEMO-3", "qa", "T1", "--result", "pass", "--evidence", "AC1")
        self.assertIn("Before you answer: this branch and DEMO-1", self.next("DEMO-3")["question"])

    def test_the_text_answer_prints_each_warning(self):
        self.story("DEMO-1", MOVE, "--from", "main", **{"src/Reports/List.cs": "b\n"})
        self.story("DEMO-3", REPORT, "--from", "main", **{"src/Reports/List.cs": "c\n"})
        self.assertIn("\n  warning: this branch and DEMO-1", self.run_script("next_step.py", "DEMO-3").stdout)

    def test_a_story_in_another_worktree_counts(self):
        self.story("DEMO-1", MOVE, "--from", "main", **{"src/Reports/List.cs": "b\n"})
        self.git("switch", "-q", "main")
        other = self.repo.parent / (self.repo.name + " beside")
        self.addCleanup(shutil.rmtree, other, True)
        self.git("worktree", "add", "-q", "-b", REPORT, str(other), "main")
        (other / "src" / "Reports" / "List.cs").write_text("c\n", encoding="utf-8")
        self.repo = other
        self.ledger("start", "DEMO-3", "--title", "Report", "--from", "main")
        self.assertEqual([("same files", "DEMO-1")], self.kinds("DEMO-3"))


class EpicView(Epic):
    def view(self, *args):
        return json.loads(self.run_script("epic_status.py", *args, "--json").stdout)

    def test_story_an_epic_of_three_shows_its_chain_its_steps_and_its_warnings(self):
        # Given the demo epic, DEMO-1 fixed after DEMO-2 began, and a story of another epic
        self.three()
        self.git("switch", "-q", MOVE)
        self.commit("review note", **{"src/Visits/Move.cs": "fixed\n"})
        self.story("DEMO-9", "feature/DEMO-9/other", "--from", "main", "--epic", "DEMO-200")
        self.git("switch", "-q", NOTICE)
        self.to_build("DEMO-2")
        # When the epic is shown
        view = self.view("--epic", "DEMO-100")
        # Then each story has its place, its start, its stage and next step, and what to look at
        self.assertEqual([("DEMO-1", 0, "main"), ("DEMO-2", 1, MOVE), ("DEMO-3", 0, "main")],
                         [(s["key"], s["depth"], s["starts_from"]) for s in view["stories"]])
        two = view["stories"][1]
        self.assertEqual(("build", "tdd-guide on T1", "0 of 1", ["moved"]),
                         (two["stage"], two["next"], two["tasks"], [w["kind"] for w in two["warnings"]]))
        # And nothing was written for it
        self.assertNotIn("depth", json.dumps(self.saved("DEMO-2")))
        text = self.run_script("epic_status.py", "--epic", "DEMO-100").stdout
        self.assertIn("DEMO-1  Story 1 · prepare · from main", text)
        self.assertIn("  └ DEMO-2  Story 2 · build, 0 of 1 tasks · on DEMO-1", text)
        self.assertNotIn("DEMO-9", text)

    def test_without_an_epic_every_story_here_is_listed(self):
        self.three()
        self.assertEqual(["DEMO-1", "DEMO-2", "DEMO-3"], [s["key"] for s in self.view()["stories"]])

    def test_what_waits_on_the_developer_and_a_done_story_say_so(self):
        self.story("DEMO-1", MOVE, "--from", "main")
        self.ledger("step", "DEMO-1", "story-check")
        self.assertEqual("Does it change the API?", self.view()["stories"][0]["next"])
        self.ledger("question", "DEMO-1", "add", "Which: the old slot or the new?")
        self.assertEqual("Q1: Which: the old slot or the new?", self.view()["stories"][0]["next"])
        self.ledger("stage", "DEMO-1", "done", "--decision", "merged")
        self.assertEqual("the story is done", self.view()["stories"][0]["next"])

    def test_a_story_nobody_placed_yet_is_listed_with_that(self):
        self.story("DEMO-3", REPORT, "--epic", "DEMO-100")
        self.assertEqual([], self.view()["stories"][0]["warnings"])
        self.assertIn("nobody said where it starts", self.run_script("epic_status.py").stdout)

    def test_stories_are_in_number_order(self):
        for key in ("DEMO-10", "DEMO-9", "late-report"):
            self.story(key, f"feature/{key}/x", "--from", "main")
        self.assertEqual(["DEMO-9", "DEMO-10", "late-report"], [s["key"] for s in self.view()["stories"]])

    def test_a_merged_story_says_so(self):
        self.three()
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-edit", MOVE)
        self.assertEqual([True, False, False], [s["merged"] for s in self.view()["stories"]])

    def test_an_epic_can_be_named_later_and_none_here_is_said(self):
        self.story("DEMO-1", MOVE, "--from", "main")
        self.assertIn("no story of DEMO-100 here", self.run_script("epic_status.py", "--epic", "DEMO-100").stdout)
        self.ledger("epic", "DEMO-1", "DEMO-100")
        self.assertEqual("DEMO-100", self.view("--epic", "demo-100")["stories"][0]["epic"])


if __name__ == "__main__":
    unittest.main()
