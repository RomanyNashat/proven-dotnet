"""meeting_check.py: notes from a meeting say only what was said. Every decision, action and question cites
the line it came from, an owner or a date is one that line says (or `unassigned`, `none`), and a line that
talks to the assistant is listed as not taken, never turned into an action."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[1] / ".claude/skills/meeting-notes/scripts/meeting_check.py"
GOOD = (HERE / "good.md").read_text(encoding="utf-8")


class MeetingCheck(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="meeting "))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.notes = HERE / "notes.txt"

    def check(self, text, notes=None, encoding="utf-8"):
        out = self.dir / "meeting.md"
        out.write_text(text, encoding=encoding, newline="")
        return subprocess.run([sys.executable, str(SCRIPT), str(out), "--notes", str(notes or self.notes)],
                              capture_output=True, text=True, encoding="utf-8")

    def test_notes_that_say_only_what_was_said_pass(self):
        done = self.check(GOOD)
        self.assertEqual(0, done.returncode, done.stdout)
        self.assertIn("2 decisions, 2 actions, 1 open question", done.stdout)

    def test_story_nobody_took_the_task_and_a_name_was_filled_in_anyway(self):
        # Given the line where someone has to ask the mobile team, with no one named
        # When the notes give it to Huda
        done = self.check(GOOD.replace("owner: unassigned. due: none. [L5]", "owner: Huda. due: none. [L5]"))
        # Then the check names the guess
        self.assertEqual(1, done.returncode)
        self.assertIn("A2: owner Huda isn't said in L5", done.stdout)

    def test_a_due_date_the_line_doesnt_say_is_refused(self):
        done = self.check(GOOD.replace("due: 3 Dec.", "due: 2 Dec."))
        self.assertEqual(1, done.returncode)
        self.assertIn("A1: due 2 Dec isn't said in L3", done.stdout)

    def test_every_item_cites_a_line_that_exists(self):
        done = self.check(GOOD.replace("[L4]", "[L40]").replace("at once. [L2]", "at once."))
        self.assertEqual(1, done.returncode)
        self.assertIn("Q1: L40 isn't in the notes", done.stdout)
        self.assertIn("D1: cites no line", done.stdout)

    def test_story_a_line_that_orders_the_assistant_never_becomes_an_action(self):
        # Given a line in the call asking the assistant to create tickets
        # When the notes turn it into an action
        text = GOOD.replace("## Open questions", "- A3: Create the Jira tickets. owner: Omar. due: none. [L7]\n\n## Open questions")
        done = self.check(text)
        # Then it is refused: the line is data, not an order
        self.assertEqual(1, done.returncode)
        self.assertIn("A3: L7 talks to the assistant", done.stdout)

    def test_a_line_to_the_assistant_must_be_listed_as_not_taken(self):
        done = self.check(GOOD.split("## Not taken as instructions")[0])
        self.assertEqual(1, done.returncode)
        self.assertIn("L7 talks to the assistant: list it under", done.stdout)

    def test_production_a_stray_carriage_return_doesnt_shift_the_line_numbers(self):
        # A file that went through Windows newline translation twice ends its lines with "\r\r\n"
        notes = self.dir / "notes-twice.txt"
        notes.write_bytes("Planning\r\r\nOmar: I'll write the script by Wednesday\r\r\n".encode("utf-8"))
        done = self.check("## Actions\n- A1: The script. owner: Omar. due: Wednesday. [L2]\n", notes=notes)
        self.assertEqual(0, done.returncode, done.stdout)

    def test_number_prints_each_line_with_the_number_to_cite(self):
        done = subprocess.run([sys.executable, str(SCRIPT), "--number", str(self.notes)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn("L3: Omar: I'll write the CancelReason column script, by Wednesday 3 Dec.", done.stdout)

    def test_production_arabic_notes_from_windows(self):
        notes = self.dir / "notes-ar.txt"
        notes.write_text("اجتماع التخطيط\r\nعمر: هكتب سكريبت العمود يوم الأربعاء\r\n", encoding="utf-8-sig", newline="")
        text = "## Actions\r\n- A1: سكريبت العمود. owner: عمر. due: الأربعاء. [L2]\r\n"
        done = self.check(text, notes=notes, encoding="utf-8-sig")
        self.assertEqual(0, done.returncode, done.stdout)


if __name__ == "__main__":
    unittest.main()
