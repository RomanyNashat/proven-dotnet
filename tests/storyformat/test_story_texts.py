"""The files that teach stories agree with each other: how many criteria a story has, and how the review grades it."""
import re
import unittest
from itertools import takewhile
from pathlib import Path

CLAUDE = Path(__file__).resolve().parents[2] / ".claude"
REVIEW = CLAUDE / "skills/story-review/SKILL.md"
REVIEWER = CLAUDE / "agents/story-reviewer.md"

CRITERIA = r"(?:\w+\s+)?(?:acceptance[ -]criteria|criteria|criterion|scenarios?|ACs?)\b"
CAP = re.compile(
    rf"\b\d+\s*(?:-|–|to)\s*\d+\s+{CRITERIA}"
    rf"|\b(?:at most|up to|no more than|max(?:imum)?(?: of)?)\s+\w+\s+{CRITERIA}",
    re.IGNORECASE)
NUMBERS = {"five": 5, "six": 6, "seven": 7, "eight": 8}


def story_files():
    files = [CLAUDE / "commands/stories.md", REVIEW, REVIEWER]
    files += [CLAUDE / "agents" / f"{name}.md" for name in ("business-analyst", "code-analyst")]
    return files + sorted((CLAUDE / "skills/story-engine").rglob("*.md"))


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
        found = [f"{f.relative_to(CLAUDE).as_posix()}:{line} {words}" for f in story_files() for line, words in caps(read(f))]
        self.assertEqual([], found, "a story has as many criteria as it has real cases")

    def test_a_cap_is_seen_however_it_is_written(self):
        for text in ("Write 1–3 Gherkin acceptance criteria per story", "2-5 scenarios", "at most five criteria",
                     "up to 4 acceptance criteria", "a maximum of 3 ACs"):
            self.assertTrue(caps(text), text)
        for text in ("criteria covering the real cases, not capped at a number", "AC1 to AC3 are covered", "1-2 lines"):
            self.assertFalse(caps(text), text)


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
