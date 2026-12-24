"""story_format.py: a draft with one fault is refused at that fault's line, and a clean one passes.

Every draft, name and team rule here is made up."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / ".claude/skills/story-review/scripts/story_format.py"
spec = importlib.util.spec_from_file_location("story_format", SCRIPT)
story_format = importlib.util.module_from_spec(spec)
spec.loader.exec_module(story_format)

CLEAN = """\
# Clinic booking

## Epic: Move an appointment
Patients can move a visit without calling the clinic.

### Story: Move an appointment to another slot
Endpoint to give the patient the ability to move a booked visit.

**Acceptance criteria**
- The visit moves to the new slot and the old one is free again.
- When the new slot is taken, nothing changes and the answer is 409.

#### Sub-task: Add the move endpoint and its rules
Takes the new slot's id and checks it is free before it saves.
"""

GHERKIN = """\
Scenario: The slot is free
  Given a booked visit and a free slot
  When the patient moves the visit
  Then the visit is in the new slot
"""

BULLETS = """\
- The visit moves to the new slot and the old one is free again.
- When the new slot is taken, nothing changes and the answer is 409.
"""

TEAM = """\
# How our team writes a story

The words are for people; this block is for the script.

```story-format
steps: Task
step tag: [API]          # every task
story fields: Component, Release
choices: Criteria
```
"""

TEAM_CLEAN = "Fields: Component: Booking | Release: 2.4\n\n" + CLEAN.replace("#### Sub-task: ", "### Task: [API] ")


def problems(draft, team=None):
    return [(p["line"], p["problem"]) for p in story_format.check(draft, team)]


class Refusals(unittest.TestCase):
    def refused(self, draft, line_text, words, team=None):
        """Exactly one problem, on the line that holds line_text, saying words."""
        found = problems(draft, team)
        self.assertEqual(1, len(found), found)
        line, problem = found[0]
        self.assertEqual(line_text, draft.splitlines()[line - 1])
        self.assertIn(words, problem)

    def test_a_be_tag_on_a_story_or_a_step_is_refused(self):
        self.refused(CLEAN.replace("Story: Move", "Story: [BE] Move"),
                     "### Story: [BE] Move an appointment to another slot", "no tag")
        self.refused(CLEAN.replace("Sub-task: Add", "Sub-task: [BE] Add"),
                     "#### Sub-task: [BE] Add the move endpoint and its rules", "[BE]")

    def test_the_old_way_of_writing_a_step_is_refused_too(self):
        for old in ("**[BE] Add the move endpoint and its rules**", "- [BE] Add the move endpoint"):
            self.refused(CLEAN.replace("#### Sub-task: Add the move endpoint and its rules", "**Sub-tasks**\n" + old), old, "[BE]")

    def test_any_tag_on_an_epic_or_a_story_is_refused(self):
        self.refused(CLEAN.replace("Epic: Move", "Epic: [Booking] Move"), "## Epic: [Booking] Move an appointment", "title of an epic")
        self.refused(CLEAN.replace("Story: Move", "Story: [Booking] Move"),
                     "### Story: [Booking] Move an appointment to another slot", "title of a story")

    def test_a_story_without_criteria_is_refused_whether_the_section_is_empty_or_missing(self):
        self.refused(CLEAN.replace(BULLETS, ""), "**Acceptance criteria**", "no acceptance criteria")
        self.refused(CLEAN.replace("**Acceptance criteria**\n" + BULLETS, ""),
                     "### Story: Move an appointment to another slot", "no acceptance criteria")

    def test_bullets_of_the_next_section_are_not_criteria(self):
        self.refused(CLEAN.replace(BULLETS, "\n**Notes**\n" + BULLETS), "**Acceptance criteria**", "no acceptance criteria")

    def test_criteria_that_are_neither_bullets_nor_gherkin_are_refused(self):
        self.refused(CLEAN.replace(BULLETS, "The visit moves.\n"), "The visit moves.", "bullet")

    def test_gherkin_nobody_chose_is_refused(self):
        self.refused(CLEAN.replace(BULLETS, GHERKIN), "Scenario: The slot is free", "Criteria: Gherkin")

    def test_bullets_when_gherkin_was_chosen_are_refused(self):
        self.refused("Fields: Criteria: Gherkin\n\n" + CLEAN, BULLETS.splitlines()[0], "Gherkin")
        self.refused("Fields: Criteria: Gherkin\n\n" + CLEAN.replace(BULLETS, GHERKIN + "- and it is free again\n"),
                     "- and it is free again", "Gherkin")

    def test_plain_text_when_gherkin_was_chosen_is_refused(self):
        self.refused("Fields: Criteria: Gherkin\n\n" + CLEAN.replace(BULLETS, "The visit moves.\nThe old slot is free.\n"),
                     "The visit moves.", "Gherkin")

    def test_an_as_a_sentence_nobody_chose_is_refused(self):
        sentence = "As a patient, I want to move my visit, so that I don't have to call."
        self.refused(CLEAN.replace("Endpoint to give the patient the ability to move a booked visit.", sentence),
                     sentence, "Sentence: As a")

    def test_an_as_a_sentence_is_seen_in_bold_and_across_lines(self):
        self.refused(CLEAN.replace("Endpoint to give the patient the ability to move a booked visit.",
                                   "**As an** admin,\n**I want** to move a visit."), "**As an** admin,", "Sentence: As a")

    def test_a_choice_that_means_nothing_is_refused(self):
        self.refused("Fields: Criteria: Tables\n\n" + CLEAN, "Fields: Criteria: Tables", "Gherkin")

    def test_a_draft_with_no_story_is_refused(self):
        self.assertEqual([(1, "no story: a story starts with a heading, `### Story: ...`")], problems("# Clinic booking\n"))
        self.assertEqual([1], [line for line, _ in problems("## Epic: Move an appointment\nPatients can move a visit.\n")])

    def test_every_fault_is_listed_in_order(self):
        draft = CLEAN.replace("Epic: Move", "Epic: [BE] Move").replace("Story: Move", "Story: [BE] Move").replace(BULLETS, "")
        self.assertEqual([3, 6, 9], [line for line, _ in problems(draft)])


class Clean(unittest.TestCase):
    def test_bullets_pass(self):
        self.assertEqual([], problems(CLEAN))

    def test_the_criteria_heading_may_be_in_arabic(self):
        for heading in ("**معايير القبول**", "**معايير القبول:**", "#### معايير القبول"):
            self.assertEqual([], problems(CLEAN.replace("**Acceptance criteria**", heading)), heading)

    def test_gherkin_passes_when_it_was_chosen_with_or_without_a_fence_and_a_number(self):
        chosen = "Fields: Criteria: Gherkin\n\n" + CLEAN
        self.assertEqual([], problems(chosen.replace(BULLETS, GHERKIN)))
        self.assertEqual([], problems(chosen.replace(BULLETS, "```gherkin\n" + GHERKIN + "```\n")))
        self.assertEqual([], problems(chosen.replace(BULLETS, "AC1: the slot is free\n" + GHERKIN)))

    def test_the_fields_under_a_story_are_for_that_story_alone(self):
        second = CLEAN[CLEAN.index("### Story"):].replace("Move an appointment", "Cancel an appointment")
        first = CLEAN.replace("another slot\n", "another slot\nFields: Criteria: Gherkin\n", 1).replace(BULLETS, GHERKIN)
        self.assertEqual([], problems(first + "\n" + second))
        found = problems(first + "\n" + second.replace(BULLETS, GHERKIN))
        self.assertEqual(1, len(found), found)
        self.assertGreater(found[0][0], first.count("\n"))

    def test_an_as_a_sentence_passes_when_it_was_chosen(self):
        draft = CLEAN.replace("Endpoint to give the patient the ability to move a booked visit.",
                              "As a patient, I want to move my visit, so that I don't have to call.")
        self.assertEqual([], problems("**Fields:** Sentence: As a\n\n" + draft))

    def test_a_bullet_may_start_with_a_gherkin_word(self):
        self.assertEqual([], problems(CLEAN.replace("- The visit moves", "- Given a free slot, the visit moves")))

    def test_brackets_later_in_a_title_are_not_a_tag(self):
        self.assertEqual([], problems(CLEAN.replace("to another slot\n", "to another slot [same clinic]\n", 1)))

    def test_a_heading_inside_a_code_fence_is_not_an_item(self):
        self.assertEqual([], problems(CLEAN + "\n```\n### Story: [BE] an example\n```\n"))


class TeamFormat(unittest.TestCase):
    refused = Refusals.refused

    def test_a_draft_in_the_teams_format_passes(self):
        self.assertEqual([], problems(TEAM_CLEAN, TEAM))

    def test_a_sub_task_where_the_team_uses_tasks_is_refused(self):
        self.refused(TEAM_CLEAN.replace("### Task: [API]", "#### Sub-task: [API]"),
                     "#### Sub-task: [API] Add the move endpoint and its rules", "Task", TEAM)

    def test_a_sub_tasks_section_where_the_team_uses_tasks_is_refused(self):
        self.refused(TEAM_CLEAN.replace("### Task: [API] Add the move endpoint and its rules", "**Sub-tasks**\n- Add the endpoint"),
                     "**Sub-tasks**", "Task", TEAM)

    def test_a_task_without_the_teams_tag_is_refused(self):
        self.refused(TEAM_CLEAN.replace("Task: [API] Add", "Task: Add"),
                     "### Task: Add the move endpoint and its rules", "[API]", TEAM)

    def test_a_story_without_a_field_the_team_needs_is_refused(self):
        for fields in ("Fields: Component: Booking", "Fields: Component: Booking | Release:"):
            self.refused(TEAM_CLEAN.replace("Fields: Component: Booking | Release: 2.4", fields),
                         "### Story: Move an appointment to another slot", "Release", TEAM)

    def test_a_choice_the_team_doesnt_offer_is_refused_and_the_one_it_offers_passes(self):
        self.refused(TEAM_CLEAN.replace("Release: 2.4", "Release: 2.4 | Sentence: As a"),
                     "Fields: Component: Booking | Release: 2.4 | Sentence: As a", "Sentence", TEAM)
        self.assertEqual([], problems(TEAM_CLEAN.replace("Release: 2.4", "Release: 2.4 | Criteria: Gherkin")
                                      .replace(BULLETS, GHERKIN), TEAM))

    def test_without_a_team_a_task_is_refused_since_the_steps_are_sub_tasks(self):
        self.refused(CLEAN.replace("#### Sub-task:", "### Task:"),
                     "### Task: Add the move endpoint and its rules", "Sub-task")

    def test_a_team_format_the_script_cant_follow_is_an_error_not_a_pass(self):
        for bad, words in ((TEAM.replace("step tag:", "steps tag:"), "steps tag"), ("# Our format\n", "story-format"),
                           (TEAM.replace("steps: Task", "steps: Ticket"), "Ticket"),
                           (TEAM.replace("choices: Criteria", "choices: Colour"), "Colour")):
            with self.assertRaisesRegex(ValueError, words):
                story_format.check(TEAM_CLEAN, bad)


class CommandLine(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def write(self, name, text, encoding="utf-8"):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding=encoding)
        return path

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = story_format.main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def test_a_fault_exits_1_and_names_its_line(self):
        draft = self.write("draft.md", CLEAN.replace("Story: Move", "Story: [BE] Move"))
        code, out, _ = self.run_main(draft)
        self.assertEqual(1, code)
        self.assertIn(f"{draft}:6: ", out)
        code, out, _ = self.run_main(draft, "--json")
        self.assertEqual((1, [6]), (code, [p["line"] for p in json.loads(out)["problems"]]))

    def test_an_empty_draft_is_refused_not_a_crash(self):
        code, out, _ = self.run_main(self.write("draft.md", ""))
        self.assertEqual(1, code)
        self.assertIn("no story", out)

    def test_a_clean_draft_exits_0_and_says_which_format(self):
        draft, team = self.write("draft.md", TEAM_CLEAN), self.write("ours.md", TEAM)
        code, out, _ = self.run_main(draft, "--format", team)
        self.assertEqual(0, code)
        self.assertIn(str(team), out)

    def test_what_cant_be_read_exits_2(self):
        draft = self.write("draft.md", CLEAN)
        code, _, err = self.run_main(self.dir / "missing.md")
        self.assertEqual(2, code)
        self.assertIn("missing.md", err)
        code, _, err = self.run_main(draft, "--format", self.write("bad.md", "# nothing here\n"))
        self.assertEqual(2, code)
        self.assertIn("bad.md", err)

    def test_the_installed_teams_format_is_found_beside_the_skills_or_in_a_layers_folder(self):
        self.assertEqual(SCRIPT.parents[3], story_format.HARNESS)
        self.assertIsNone(story_format.team_format(self.dir))
        layer = self.write("team-layer/story-format.md", TEAM)
        self.assertEqual(layer, story_format.team_format(self.dir))
        own = self.write("story-format.md", TEAM)
        self.assertEqual(own, story_format.team_format(self.dir), "the developer's own comes first")

    def test_story_an_arabic_draft_saved_by_a_windows_editor_is_checked_like_any_other(self):
        # Given a draft in Arabic, saved with a BOM and Windows line endings, with a tag left on its title
        text = CLEAN.replace("Story: Move an appointment to another slot", "Story: [BE] نقل الموعد").replace("\n", "\r\n")
        draft = self.dir / "draft.md"
        draft.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
        # When the script runs as the developer runs it, in a console that isn't UTF-8
        done = subprocess.run([sys.executable, str(SCRIPT), str(draft)], capture_output=True,
                              env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"})
        # Then it is refused at its line, and the title is readable
        out = done.stdout.decode("utf-8")
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn(":6: ", out)
        self.assertIn("نقل الموعد", out)


if __name__ == "__main__":
    unittest.main()
