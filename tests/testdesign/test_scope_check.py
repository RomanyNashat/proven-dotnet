"""scope_check.py: before tdd-guide hands the work over, every member the branch changed has a reason
in scope.md (a criterion, edge or abuse case of the story), and the rest is taken out and listed as a
follow-up instead of riding along in the MR."""
import shutil
import tempfile
import unittest
from pathlib import Path

from test_qa_scan import DESK, git, run

SCOPE = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "test-design" / "scripts" / "scope_check.py"
STORY = "# Request a refill\n\n- AC1: a prescription number below 1 is refused\n- EC1: AC1, boundary: number 1 is accepted\n"


class ScopeCheck(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="scope check "))
        self.addCleanup(shutil.rmtree, self.repo, True)
        (self.repo / "src" / "Clinic").mkdir(parents=True)
        (self.repo / "tests" / "Clinic.Tests").mkdir(parents=True)
        (self.repo / "src" / "Clinic" / "Desk.cs").write_text(DESK, encoding="utf-8")
        (self.repo / "tests" / "Clinic.Tests" / "DeskTests.cs").write_text("namespace T;\npublic class DeskTests { }\n", encoding="utf-8")
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "start")
        (self.repo / "story.md").write_text(STORY, encoding="utf-8")

    def change(self, old, new):
        f = self.repo / "src" / "Clinic" / "Desk.cs"
        f.write_text(f.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")

    def scope(self, text, encoding="utf-8"):
        (self.repo / "scope.md").write_text(text, encoding=encoding, newline="")

    def check(self):
        return run(SCOPE, "check", self.repo / "scope.md", "--story", self.repo / "story.md", "--since", "main", "--repo", self.repo)

    def test_story_a_drive_by_change_without_a_reason_stops_the_hand_over(self):
        # Given the story's fix in Request, and a tidy-up of Move that no criterion asked for
        self.change("if (prescription <= 0)", "if (prescription < 1)")
        self.change("return store.Move(request, to);", "return store.Move(request, to: to);")
        # When scope.md gives Request its criterion and says nothing of Move
        self.scope("- src/Clinic/Desk.cs Request: AC1, EC1\n")
        done = self.check()
        # Then the check fails and names Move
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("Move", done.stdout)
        self.assertIn("no reason", done.stdout)

    def test_a_follow_up_still_in_the_diff_is_refused(self):
        self.change("if (prescription <= 0)", "if (prescription < 1)")
        self.change("return store.Move(request, to);", "return store.Move(request, to: to);")
        self.scope("- src/Clinic/Desk.cs Request: AC1\n- src/Clinic/Desk.cs Move: follow-up: name the argument\n")
        done = self.check()
        self.assertEqual(1, done.returncode)
        self.assertIn("take it out of this change", done.stdout)

    def test_story_the_follow_up_taken_out_is_listed_for_the_hand_over(self):
        # Given Move put back as it was, and kept in scope.md as a follow-up
        self.change("if (prescription <= 0)", "if (prescription < 1)")
        self.scope("- src/Clinic/Desk.cs Request: AC1\n- src/Clinic/Desk.cs Move: follow-up: name the argument\n")
        # Then the check passes and lists the follow-up to report
        done = self.check()
        self.assertEqual(0, done.returncode, done.stdout)
        self.assertIn("Follow-ups to report: src/Clinic/Desk.cs Move: name the argument", done.stdout)

    def test_a_criterion_the_story_doesnt_have_is_refused(self):
        self.change("if (prescription <= 0)", "if (prescription < 1)")
        self.scope("- src/Clinic/Desk.cs Request: AC9\n")
        done = self.check()
        self.assertEqual(1, done.returncode)
        self.assertIn("AC9", done.stdout)

    def add_store(self):
        (self.repo / "src" / "Clinic" / "SlotStore.cs").write_text(
            "namespace Clinic;\n\npublic interface ISlotStore\n{\n    bool Free(int id);\n}\n\n"
            "public class SlotStore : ISlotStore\n{\n    public bool Free(int id) => id > 0;\n}\n", encoding="utf-8")
        git(self.repo, "add", ".")

    def check_minimal(self):
        return run(SCOPE, "check", self.repo / "scope.md", "--story", self.repo / "story.md", "--since", "main",
                   "--repo", self.repo, "--style", "minimal")

    def test_story_a_minimal_build_adds_an_interface_with_one_implementation_and_is_asked_why(self):
        # Given a minimal build that added ISlotStore, implemented only by SlotStore
        self.add_store()
        self.scope("- src/Clinic/SlotStore.cs Free: AC1\n- src/Clinic/SlotStore.cs SlotStore: AC1\n"
                   "- src/Clinic/SlotStore.cs ISlotStore: AC1\n")
        # When the scope check runs in the minimal style
        done = self.check_minimal()
        # Then the interface is named: one implementation needs its reason for being an interface
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("ISlotStore has one implementation (SlotStore)", done.stdout)

    def test_an_interface_with_its_reason_passes(self):
        self.add_store()
        self.scope("- src/Clinic/SlotStore.cs Free: AC1\n- src/Clinic/SlotStore.cs SlotStore: AC1\n"
                   "- src/Clinic/SlotStore.cs ISlotStore: interface: AC1 needs the clinic's calendar as a second store\n")
        done = self.check_minimal()
        self.assertEqual(0, done.returncode, done.stdout)

    def test_the_normal_style_lets_a_one_implementation_interface_through(self):
        self.add_store()
        self.scope("- src/Clinic/SlotStore.cs Free: AC1\n- src/Clinic/SlotStore.cs SlotStore: AC1\n"
                   "- src/Clinic/SlotStore.cs ISlotStore: AC1\n")
        self.assertEqual(0, self.check().returncode, self.check().stdout)

    def test_list_gives_the_lines_to_fill_and_leaves_the_tests_out(self):
        self.change("if (prescription <= 0)", "if (prescription < 1)")
        (self.repo / "tests" / "Clinic.Tests" / "DeskTests.cs").write_text("namespace T;\npublic class DeskTests { int x; }\n", encoding="utf-8")
        done = run(SCOPE, "list", "--since", "main", "--repo", self.repo)
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual("- src/Clinic/Desk.cs Request: \n", done.stdout)

    def test_production_a_scope_file_from_notepad_with_windows_paths(self):
        self.change("if (prescription <= 0)", "if (prescription < 1)")
        self.scope("- src\\Clinic\\Desk.cs Request: AC1\r\n", encoding="utf-8-sig")
        done = self.check()
        self.assertEqual(0, done.returncode, done.stdout)

    def test_a_reason_that_names_no_criterion_is_refused_when_the_story_is_given(self):
        self.change("if (prescription <= 0)", "if (prescription < 1)")
        self.scope("- src/Clinic/Desk.cs Request: tidy the check\n")
        done = self.check()
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("the reason names no criterion of the story (tidy the check)", done.stdout)

    def test_an_interface_with_two_implementations_needs_no_reason(self):
        self.add_store()
        (self.repo / "src" / "Clinic" / "CalendarStore.cs").write_text(
            "namespace Clinic;\n\npublic class CalendarStore : ISlotStore\n{\n    public bool Free(int id) => true;\n}\n", encoding="utf-8")
        self.scope("- src/Clinic/SlotStore.cs Free: AC1\n- src/Clinic/SlotStore.cs SlotStore: AC1\n"
                   "- src/Clinic/SlotStore.cs ISlotStore: AC1\n- src/Clinic/CalendarStore.cs CalendarStore: AC1\n"
                   "- src/Clinic/CalendarStore.cs Free: AC1\n")
        done = self.check_minimal()
        self.assertEqual(0, done.returncode, done.stdout)

    def test_a_test_fake_isnt_a_second_implementation(self):
        self.add_store()
        (self.repo / "tests" / "Clinic.Tests" / "FakeStore.cs").write_text(
            "namespace T;\npublic class FakeStore : Clinic.ISlotStore { public bool Free(int id) => true; }\n", encoding="utf-8")
        self.scope("- src/Clinic/SlotStore.cs Free: AC1\n- src/Clinic/SlotStore.cs SlotStore: AC1\n"
                   "- src/Clinic/SlotStore.cs ISlotStore: AC1\n")
        done = self.check_minimal()
        self.assertIn("ISlotStore has one implementation (SlotStore)", done.stdout)

    def test_an_interface_added_in_a_test_or_a_doc_isnt_asked_about(self):
        self.change("if (prescription <= 0)", "if (prescription < 1)")
        (self.repo / "tests" / "Clinic.Tests" / "IClock.cs").write_text("namespace T;\npublic interface IClock { }\n", encoding="utf-8")
        (self.repo / "notes.md").write_text("public interface INotes\n", encoding="utf-8")
        git(self.repo, "add", ".")
        self.scope("- src/Clinic/Desk.cs Request: AC1\n")
        done = self.check_minimal()
        self.assertNotIn("IClock", done.stdout)
        self.assertNotIn("INotes", done.stdout)

    def test_no_action_is_a_usage_error(self):
        self.assertEqual(2, run(SCOPE).returncode)

if __name__ == "__main__":
    unittest.main()
