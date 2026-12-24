"""The files that teach stories agree with each other: the format, how many criteria a story has, and how the review
grades it. What they show as a draft passes story_format.py."""
import importlib.util
import re
import unittest
from itertools import takewhile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLAUDE = ROOT / ".claude"
REVIEW = CLAUDE / "skills/story-review/SKILL.md"
REVIEWER = CLAUDE / "agents/story-reviewer.md"
EVALS = CLAUDE / "skills/story-engine/evals/evals.md"
HANDOFF = CLAUDE / "skills/story-engine/references/handoff-and-export.md"
COMMAND = CLAUDE / "commands/stories.md"
WRITERS = [CLAUDE / "agents" / f"{name}.md" for name in ("business-analyst", "code-analyst")]
ROUTING = ROOT / "tests/routing/requests.tsv"

spec = importlib.util.spec_from_file_location("story_format", CLAUDE / "skills/story-review/scripts/story_format.py")
story_format = importlib.util.module_from_spec(spec)
spec.loader.exec_module(story_format)

CHOSEN = re.compile(r"\b(?:choice|choose|chose|chosen)", re.IGNORECASE)
OLD_FORMS = {"Gherkin": re.compile(r"Gherkin|Given/When/Then|^\s*(?:Scenario:|Given |When .*\n(?:.*\n)*?\s*Then )", re.MULTILINE),
             "an As a sentence": re.compile(r"\bAs an?\b[^.]*?\bI want\b")}

NO_TICKETS = re.compile(r"never push to|not in this version|not implemented|export(?:s)? (?:files )?only|future path", re.IGNORECASE)
STEPS = ("Look for a ticket that's already there", "Look at the developer's newest tickets", "Write the draft in a file",
         "Create or change only after a yes")

CRITERIA = r"(?:\w+\s+)?(?:acceptance[ -]criteria|criteria|criterion|scenarios?|ACs?)\b"
CAP = re.compile(
    rf"\b\d+\s*(?:-|–|to)\s*\d+\s+{CRITERIA}"
    rf"|\b(?:at most|up to|no more than|max(?:imum)?(?: of)?)\s+\w+\s+{CRITERIA}",
    re.IGNORECASE)
NUMBERS = {"five": 5, "six": 6, "seven": 7, "eight": 8}


def story_files():
    """What teaches, writes or reviews a story."""
    files = [COMMAND, CLAUDE / "skills/simplicity/SKILL.md", REVIEW, REVIEWER]
    return files + WRITERS + sorted((CLAUDE / "skills/story-engine").rglob("*.md"))


def story_readers():
    """What reads a story once it is written."""
    return [CLAUDE / "agents/qa-engineer.md", *(CLAUDE / f"skills/{name}/SKILL.md" for name in ("story-check", "story-flow", "test-design"))]


def taught(path):
    """The file without the results of past eval runs: those are history."""
    return re.split(r"^## Results", read(path), maxsplit=1, flags=re.MULTILINE)[0]


def blocks(text):
    """(line, block) for each run of lines with no blank line in it."""
    return [(text.count("\n", 0, m.start()) + 1, m.group(0)) for m in re.finditer(r"(?:^.*\S.*(?:\n|\Z))+", text, re.MULTILINE)]


def read(path):
    return path.read_text(encoding="utf-8")


def caps(text):
    return [(text.count("\n", 0, m.start()) + 1, m.group(0)) for m in CAP.finditer(text)]


def dimensions():
    table = read(REVIEW).split("| Dimension | What it measures |", 1)[1]
    rows = takewhile(lambda row: row.startswith("|"), table.splitlines()[2:])
    return [row.split("|")[1].strip().replace(" / ", "/") for row in rows]


class CriteriaCount(unittest.TestCase):
    def test_no_story_file_caps_the_criteria(self):
        found = [f"{f.relative_to(CLAUDE).as_posix()}:{line} {words}" for f in story_files() + story_readers() for line, words in caps(read(f))]
        self.assertEqual([], found, "a story has as many criteria as it has real cases")

    def test_a_cap_is_seen_however_it_is_written(self):
        for text in ("Write 1–3 Gherkin acceptance criteria per story", "2-5 scenarios", "at most five criteria",
                     "up to 4 acceptance criteria", "a maximum of 3 ACs"):
            self.assertTrue(caps(text), text)
        for text in ("criteria covering the real cases, not capped at a number", "AC1 to AC3 are covered", "1-2 lines"):
            self.assertFalse(caps(text), text)


class Format(unittest.TestCase):
    def test_no_story_file_teaches_the_be_tag(self):
        found = [f"{f.name}:{n}" for f in [*story_files(), ROUTING] for n, line in enumerate(taught(f).splitlines(), 1)
                 if "[BE]" in line and not (f == EVALS and "no tag" in line)]
        self.assertEqual([], found, "titles carry no tag; only a team's format can ask for one")

    def test_gherkin_and_the_as_a_sentence_are_only_shown_as_a_choice(self):
        for name, pattern in OLD_FORMS.items():
            found = [f"{f.name}:{line}" for f in story_files() for line, block in blocks(taught(f))
                     if pattern.search(block) and not CHOSEN.search(block)]
            found += [f"{ROUTING.name}:{n}" for n, line in enumerate(read(ROUTING).splitlines(), 1) if pattern.search(line)]
            self.assertEqual([], found, f"{name}, and nothing near it says the developer chose it")

    def test_every_draft_the_files_show_passes_the_script(self):
        shown = [(f.name, m.group(2)) for f in story_files() if f != EVALS
                 for m in re.finditer(r"^(`{3,})(?:markdown)?\n(.*?)^\1$", read(f), re.DOTALL | re.MULTILINE) if "### Story:" in m.group(2)]
        self.assertGreaterEqual(len(shown), 2)
        for name, draft in shown:
            self.assertEqual([], story_format.check(draft), name)

    def test_the_writers_and_the_reviewer_read_the_teams_format_first(self):
        for f in (CLAUDE / "skills/story-engine/SKILL.md", REVIEW):
            self.assertIn("story-format.md", read(f), f.parent.name)

    def test_the_review_keeps_the_form_of_criteria_the_developer_chose(self):
        for f in (REVIEW, REVIEWER):
            self.assertRegex(re.sub(r"\s+", " ", read(f)), r"[Kk]eep the form of criteria the developer chose", f.name)

    def test_the_evals_cover_gherkin_chosen_and_not_chosen(self):
        cases = re.split(r"^### Case ", taught(EVALS), flags=re.MULTILINE)[1:]
        self.assertTrue([c for c in cases if "Criteria: Gherkin" in c.split("**Must:**")[1]], "a case where it was chosen")
        self.assertTrue([c for c in cases if "Given" in c.split("**Must not:**")[1]], "a case where it wasn't")


    def test_a_teams_tasks_are_the_exception_wherever_sub_tasks_are_the_rule(self):
        found = [f"{f.name}:{line}" for f in story_files() for line, block in blocks(taught(f))
                 if re.search(r"not\s+Tasks\b", block) and "format" not in block]
        self.assertEqual([], found, "a team's format can say its steps are Tasks")

    def test_a_shown_sub_task_is_a_heading(self):
        found = [f"{f.name}:{line}" for f in story_files() for line, block in blocks(taught(f)) if block.startswith("> **Add")]
        self.assertEqual([], found, "a sub-task is '#### Sub-task: ...'")

    def test_the_review_asks_for_a_benefit_and_not_for_the_words_so_that(self):
        self.assertNotIn('"so that"', read(REVIEW))


class Tickets(unittest.TestCase):
    """The steps before a story is written and before a ticket is created."""

    def section(self):
        found = re.search(r"^### 7\.3 .*?(?=^##+ |\Z)", read(HANDOFF), re.DOTALL | re.MULTILINE)
        return re.sub(r"\s+", " ", found.group(0))

    def step(self, n):
        """The text of one step, up to the next one."""
        section = self.section()
        self.assertIn(f"**{STEPS[n]}.**", section)
        text = section.split(f"**{STEPS[n]}.**")[1]
        return text.split(f"**{STEPS[n + 1]}.**")[0] if n + 1 < len(STEPS) else text

    def test_no_file_says_tickets_are_never_created_while_another_offers_it(self):
        found = [f"{f.name}:{taught(f).count(chr(10), 0, m.start()) + 1} {m.group(0)}" for f in story_files() for m in NO_TICKETS.finditer(taught(f))]
        self.assertEqual([], found, "handoff-and-export.md §7.3 says how a ticket is created")

    def test_the_four_steps_are_in_order_and_in_one_place(self):
        section = self.section()
        places = [section.find(f"**{step}.**") for step in STEPS]
        self.assertNotIn(-1, places)
        self.assertEqual(sorted(places), places)
        copies = [f.name for f in story_files() if f != HANDOFF for step in STEPS if step in re.sub(r"\s+", " ", read(f))]
        self.assertEqual([], copies, "the other files point to §7.3")

    def test_the_command_and_the_writers_point_to_the_steps(self):
        for f in (COMMAND, *WRITERS):
            self.assertIn("§7.3", read(f), f.name)

    def test_both_directions_search_before_writing_and_ask_before_creating(self):
        for direction in re.findall(r"^### Direction [AB] .*?(?=^### )", read(COMMAND), re.DOTALL | re.MULTILINE):
            lines = direction.splitlines()
            steps = [n for n, line in enumerate(lines) if "§7.3" in line]
            review = next(n for n, line in enumerate(lines) if "Review (story-reviewer)" in line)
            written = next(n for n, line in enumerate(lines) if "Generate:" in line or "Read: code" in line)
            self.assertEqual(2, len(steps), lines[0])
            self.assertLess(steps[0], written, lines[0])
            self.assertGreater(steps[-1], review, lines[0])

    def test_the_draft_offers_gherkin_in_one_line(self):
        draft = self.step(2)
        self.assertRegex(draft, r"one line.*Gherkin")
        self.assertRegex(draft, r"story-reviewer.*story_format\.py")

    def test_a_create_that_timed_out_is_searched_for_before_it_is_tried_again(self):
        self.assertRegex(self.step(3), r"timed out.*[Ss]earch.*before")

    def test_a_change_to_a_ticket_is_shown_before_it_is_asked_for(self):
        self.assertRegex(self.step(0), r"[Tt]hat answer isn't a yes")
        self.assertRegex(self.step(3), r"what the ticket says now.*what it will say")

    def test_going_on_after_a_failure_needs_its_own_yes(self):
        self.assertRegex(self.step(3), r"failure in the middle.*Going on.*needs a new yes")

    def test_the_writers_never_reach_the_tracker_with_any_tool(self):
        for f in WRITERS:
            self.assertRegex(re.sub(r"\s+", " ", read(f)), r"Never search, create or change a ticket, with any tool, Bash included", f.name)

    def test_the_criteria_are_numbered_in_story_md_and_not_in_the_ticket(self):
        build = re.sub(r"\s+", " ", re.search(r"^## 5\. .*?(?=^## )", read(HANDOFF), re.DOTALL | re.MULTILINE).group(0))
        self.assertRegex(build, r"`story\.md`.*`- AC1: \.\.\.`.*above each Scenario")
        self.assertRegex(build, r"ticket (?:stays|keeps)")

    def test_the_session_talks_to_the_tracker_because_the_writers_cant(self):
        for f in WRITERS:
            self.assertNotRegex(re.search(r"^tools: (.*)$", read(f), re.MULTILINE).group(1), r"(?i)jira|atlassian", f.name)
        self.assertRegex(self.section(), r"main session")


class ReviewDimensions(unittest.TestCase):
    def test_every_count_of_the_dimensions_is_the_rubrics(self):
        rubric = len(dimensions())
        counts = [(f.name, m.group(0), NUMBERS[m.group(1).lower()])
                  for f in (REVIEW, REVIEWER)
                  for m in re.finditer(r"\b(five|six|seven|eight)\s+(?:graded\s+)?dimensions\b", read(f), re.IGNORECASE)]
        self.assertTrue(counts)
        self.assertEqual([], [c for c in counts if c[2] != rubric], f"the rubric has {rubric}")

    def test_the_sample_report_follows_the_rubric(self):
        head = re.search(r"pre-fix grade: (\S+)\n(.*?)\n\n", read(REVIEW), re.DOTALL)
        graded = dict(part.strip().rsplit(" ", 1) for part in re.split(r"·", head.group(2)))
        short = {"Flags & Rationale": "Flags"}
        self.assertEqual([short.get(d, d) for d in dimensions()], list(graded))
        self.assertEqual(max(graded.values()), head.group(1), "the overall grade is the lowest dimension's")


if __name__ == "__main__":
    unittest.main()
