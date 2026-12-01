"""research_check.py: a research write-up behind a decision traces every figure to a source, says how much
each source weighs, and says what wasn't found and what the search covered."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / ".claude/skills/problem-analysis/scripts/research_check.py"

GOOD = """# Orchestrator or not

Several agents used about 15 times the tokens of one chat [1]. In our measure a 1M window listed 264 probe
skills at 0.02 [2]. Version 0.3.66 shipped on 2026-12-01 for TM12 and AC1.

```
dotnet test --filter Category=Slow   # 30 seconds
```

## Sources
[1] (official) How we built our multi-agent research system — https://www.anthropic.com/engineering/multi-agent-research-system
[2] (measured) tests/evals/listing-budget/probe.sh 0.02 on Claude Code 2.1.333

## Not found
No study of agent teams on .NET code.

## What the search covered
Anthropic's engineering posts and docs, the Claude Code changelog, two papers on multi-agent failures.
"""


class ResearchCheck(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="research "))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def check(self, text, encoding="utf-8"):
        path = self.dir / "research.md"
        path.write_text(text, encoding=encoding, newline="")
        return subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True, encoding="utf-8")

    def test_story_a_figure_with_no_source_is_named_before_it_reaches_the_decision(self):
        # Given a write-up that quotes a cost multiple without saying where it came from
        text = GOOD.replace("one chat [1].", "one chat.")
        # When it is checked
        done = self.check(text)
        # Then the check fails on that line, and on the source no line cites any more
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn("line 3: a figure with no source", done.stdout)
        self.assertIn("[1] is cited nowhere", done.stdout)

    def test_a_traced_write_up_passes(self):
        done = self.check(GOOD)
        self.assertEqual(0, done.returncode, done.stdout)
        self.assertIn("2 sources", done.stdout)

    def test_a_source_must_say_its_weight(self):
        done = self.check(GOOD.replace("[1] (official) How", "[1] How"))
        self.assertEqual(1, done.returncode)
        self.assertIn("[1] doesn't say its weight", done.stdout)

    def test_a_citation_with_no_source_is_refused(self):
        done = self.check(GOOD.replace("at 0.02 [2]", "at 0.02 [3]"))
        self.assertEqual(1, done.returncode)
        self.assertIn("[3] has no source", done.stdout)

    def test_what_wasnt_found_and_what_was_searched_are_required(self):
        done = self.check(GOOD.split("## Not found")[0])
        self.assertEqual(1, done.returncode)
        self.assertIn("no \"Not found\" section", done.stdout)
        self.assertIn("no \"What the search covered\" section", done.stdout)

    def test_dates_versions_ids_and_code_are_not_figures(self):
        done = self.check(GOOD)
        self.assertNotIn("line 4", done.stdout)
        self.assertNotIn("line 7", done.stdout)

    def test_production_a_write_up_saved_on_windows(self):
        done = self.check(GOOD.replace("\n", "\r\n"), encoding="utf-8-sig")
        self.assertEqual(0, done.returncode, done.stdout)


if __name__ == "__main__":
    unittest.main()
