"""Criteria without numbers: a ticket's bullets and scenarios have none, and the build traces `AC1: ...` lines.
plan_check.py and trace_matrix.py say how many still need one, rather than that the story has no such criterion."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2] / ".claude" / "skills"
PLAN_CHECK = SKILLS / "story-check/scripts/plan_check.py"
VERDICT = SKILLS / "test-design/scripts/qa_verdict.py"
TRACE = SKILLS / "test-design/scripts/trace_matrix.py"

PLAN = """# Implementation Plan: Move a visit

### Task 1: Move it (1 / 2 / 3 h)
**Serves**: AC1, AC2

## Builds on
- uses: Move.cs:1 `class Move` — it loads the visit
"""
TESTS = """namespace N;
public sealed class T
{
    [Fact, Trait("AC", "AC1")]
    public void A() { }
    [Fact, Trait("AC", "AC2")]
    public void B() { }
}
"""
BULLETS = """### Story: Move a visit

**Acceptance criteria**
- A free slot is taken, and the old one is freed.
- A slot taken meanwhile changes nothing, and the answer is 409.
"""
GHERKIN = """### Story: Move a visit

**Acceptance criteria**
Scenario: The slot is free
  Given a booked visit
  When the patient moves it
  Then it is in the new slot

Scenario: The slot was taken
  Given a slot taken a moment ago
  When the patient moves to it
  Then nothing changes
"""


def numbered(text):
    """The same story with an AC line for each bullet, or above each scenario."""
    lines, n = [], 0
    for line in text.splitlines():
        if line.startswith(("- ", "Scenario:")):
            n += 1
            line = f"- AC{n}: {line[2:]}" if line.startswith("- ") else f"AC{n}: {line[10:]}\n{line}"
        lines.append(line)
    return "\n".join(lines) + "\n"


class Numbers(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="story criteria "))
        (self.tmp / "tests").mkdir()
        (self.tmp / "tests" / "T.cs").write_text(TESTS, encoding="utf-8")
        (self.tmp / "Move.cs").write_text("class Move { }\n", encoding="utf-8")
        (self.tmp / "plan.md").write_text(PLAN, encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_both(self, story):
        """(script, exit code, what it said) for the plan check and the trace of the same story."""
        path = self.tmp / "story.md"
        path.write_text(story, encoding="utf-8")
        calls = (PLAN_CHECK, self.tmp / "plan.md", "--story", path, "--repo", self.tmp), (TRACE, path, self.tmp / "tests", "--require-all")
        for script, *args in calls:
            done = subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True, encoding="utf-8")
            yield script.name, done.returncode, done.stdout + done.stderr

    def refused(self, story, words):
        for name, code, said in self.run_both(story):
            with self.subTest(name):
                self.assertNotIn("Traceback", said)
                self.assertNotEqual(0, code, said)
                self.assertIn(words, said)

    def accepted(self, story):
        for name, code, said in self.run_both(story):
            with self.subTest(name):
                self.assertEqual(0, code, said)
                self.assertNotIn("no number", said)

    def test_story_a_tickets_bullets_reach_the_build_with_no_numbers(self):
        # Given a story copied from its ticket, when the plan is checked and the tests are traced
        self.refused(BULLETS, "2 of the story's 2 criteria have no number")
        # Then neither says the story lacks AC1: it's there, without its number
        for name, _, said in self.run_both(BULLETS):
            self.assertNotIn("which the story doesn't have", said, name)
        # And numbered in story.md, the same story passes
        self.accepted(numbered(BULLETS))

    def test_story_scenarios_reach_the_build_with_no_numbers(self):
        self.refused(GHERKIN, "2 of the story's 2 criteria have no number")
        self.accepted(numbered(GHERKIN))

    def test_the_message_says_what_to_write_and_where(self):
        for name, _, said in self.run_both(BULLETS):
            self.assertRegex(said, r"story\.md.*`- AC1: \.\.\.`.*above each Scenario", name)

    def test_one_left_without_a_number_is_named_beside_the_numbered_ones(self):
        self.refused(numbered(BULLETS) + "- A visit in the past can't be moved.\n", "1 of the story's 3 criteria has no number")
        self.refused(numbered(GHERKIN) + "\nScenario: The visit is over\n  Given a past visit\n", "1 of the story's 3 criteria has no number")

    def test_scenarios_in_a_code_block_or_with_no_scenario_line_are_counted(self):
        self.refused(GHERKIN.replace("Scenario: The slot is free", "```gherkin\nScenario: The slot is free") + "```\n", "2 of the story's 2")
        self.refused(GHERKIN.replace("Scenario: The slot is free\n", "").replace("Scenario: The slot was taken\n", ""), "2 of the story's 2")
        self.refused(GHERKIN.replace("Scenario: The slot is free", "**Scenario: The slot is free**"), "2 of the story's 2")

    def test_scenarios_are_counted_with_no_criteria_heading(self):
        self.refused(GHERKIN.replace("**Acceptance criteria**\n", ""), "2 of the story's 2")

    def test_the_heading_may_be_written_another_way(self):
        for heading in ("## Acceptance criteria", "Acceptance Criteria:", "**معايير القبول**"):
            self.refused(BULLETS.replace("**Acceptance criteria**", heading), "2 of the story's 2")

    def test_a_list_with_plain_numbers_still_needs_them(self):
        self.refused(BULLETS.replace("- A free", "1. A free").replace("- A slot", "2. A slot"), "2 of the story's 2")

    def test_what_isnt_a_criterion_isnt_counted(self):
        self.accepted("- a note above\n" + numbered(BULLETS).replace("is freed.", "is freed.\n  - in the same transaction")
                      + "\n**Out of scope**\n- moving to another clinic\n\n## Notes\n- ask the clinic\n")

    def test_edge_and_abuse_lines_have_their_own_numbers(self):
        for name, _, said in self.run_both(numbered(BULLETS) + "- EC1: AC2, boundary: taken a second before\n- AB1: thief: another's visit\n"):
            self.assertNotIn("no number", said, name)

    def test_bullets_under_a_plain_ac_line_belong_to_it(self):
        self.accepted("## Acceptance criteria\nAC1: a free slot is taken\n- the old one is freed\n\n**AC2: a taken slot changes nothing**\n- the answer is 409\n")

    def test_bold_numbers_are_read_by_both(self):
        self.accepted(numbered(BULLETS).replace("AC1:", "**AC1**:").replace("AC2:", "**AC2:**"))

    def test_two_stories_in_one_file_are_counted_together(self):
        self.refused(BULLETS + "\n" + BULLETS, "4 of the story's 4")

    def test_a_story_with_nothing_to_number_says_what_it_said_before(self):
        for name, code, said in self.run_both("As a patient I move a visit.\n"):
            self.assertNotEqual(0, code, name)
            self.assertNotIn("no number", said, name)
            if name == "plan_check.py":
                self.assertIn("Task 1 names AC1, which the story doesn't have", said)

    def test_the_plan_still_names_a_criterion_no_line_has(self):
        plan = self.tmp / "plan.md"
        plan.write_text(PLAN.replace("AC1, AC2", "AC1, AC2, AC9"), encoding="utf-8")
        _, _, said = next(self.run_both(numbered(BULLETS) + "- A visit in the past can't be moved.\n"))
        self.assertIn("Task 1 names AC9, which the story doesn't have", said)
        self.assertIn("1 of the story's 3 criteria has no number", said)

    def test_the_verdict_isnt_yes_while_a_criterion_has_no_number(self):
        # Given every numbered criterion has its test, and one more bullet has no number
        story, trace = self.tmp / "story.md", self.tmp / "trace.json"
        story.write_text(numbered(BULLETS) + "- A visit in the past can't be moved.\n", encoding="utf-8")
        done = subprocess.run([sys.executable, str(TRACE), str(story), str(self.tmp / "tests"), "--json"], capture_output=True, text=True, encoding="utf-8")
        trace.write_text(done.stdout, encoding="utf-8")
        said = subprocess.run([sys.executable, str(VERDICT), "--trace", str(trace)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(1, said.returncode, said.stdout)
        self.assertIn("- 1 of the story's 3 criteria has no number", said.stdout)


if __name__ == "__main__":
    unittest.main()
