"""trial_score.py: a tool trial is scored against the bar written before it ran."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[1] / ".claude" / "skills" / "tool-evaluation" / "scripts" / "trial_score.py"

BAR = """# Written before any arm ran
candidate: graph
baseline: roslyn
must-win: shape, data
no-worse: symbol
max-token-ratio: 1.5
"""

HEADER = "arm,question,type,verdict,tokens,seconds\n"


def rows(arm: str, verdicts: dict, tokens: int = 1000, seconds: int = 30) -> str:
    types = {"q1": "symbol", "q2": "symbol", "q3": "shape", "q4": "shape", "q5": "data"}
    return "".join(f"{arm},{q},{types[q]},{v},{tokens},{seconds}\n" for q, v in verdicts.items())


ROSLYN = rows("roslyn", {"q1": "right", "q2": "right", "q3": "partly", "q4": "wrong", "q5": "partly"})
GRAPH_WINS = rows("graph", {"q1": "right", "q2": "right", "q3": "right", "q4": "partly", "q5": "right"}, tokens=1200)


class Trial:
    def __init__(self, bar: str, results: str, git: bool = False):
        self.root = Path(tempfile.mkdtemp())
        self.bar, self.results = self.root / "bar.txt", self.root / "results.csv"
        self.bar_text, self.results_text = bar, results
        if git:
            self.git("init", "-q")
        else:
            self.bar.write_text(bar, encoding="utf-8")
            self.results.write_text(results, encoding="utf-8")

    def git(self, *args: str, when: int | None = None) -> None:
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.test"}
        if when is not None:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"@{when} +0000"
        subprocess.run(["git", *args], cwd=self.root, env=env, check=True, capture_output=True)

    def commit(self, path: Path, text: str, when: int) -> None:
        path.write_text(text, encoding="utf-8")
        self.git("add", path.name)
        self.git("commit", "-q", "-m", path.name, when=when)

    def run(self) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), "--bar", str(self.bar), "--results", str(self.results)],
                              capture_output=True, text=True, encoding="utf-8")

    def close(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


class TrialTestCase(unittest.TestCase):
    def trial(self, bar: str = BAR, results: str = HEADER + ROSLYN + GRAPH_WINS, git: bool = False) -> Trial:
        t = Trial(bar, results, git)
        self.addCleanup(t.close)
        return t


class Stories(TrialTestCase):
    def test_story_a_code_map_tool_wins_on_shape_and_data_and_keeps_symbols_right_adopt(self):
        # Given a bar committed on Monday and a trial's results committed on Wednesday
        t = self.trial(git=True)
        t.commit(t.bar, BAR, when=1_764_547_200)
        t.commit(t.results, HEADER + ROSLYN + GRAPH_WINS, when=1_764_720_000)

        # When the trial is scored
        result = t.run()

        # Then every rule passes and the answer is adopt
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS  must-win shape: graph 1.5 against roslyn 0.5", result.stdout)
        self.assertIn("PASS  no-worse symbol: graph 0 wrong against roslyn 0", result.stdout)
        self.assertTrue(result.stdout.rstrip().endswith("ADOPT"))
        self.assertNotIn("DON'T", result.stdout)

    def test_story_the_tool_gets_one_caller_wrong_that_roslyn_got_right_dont_adopt(self):
        # Given a candidate that wins on shape and data but gets one symbol question wrong
        graph = GRAPH_WINS.replace("graph,q2,symbol,right", "graph,q2,symbol,wrong")
        t = self.trial(results=HEADER + ROSLYN + graph)

        # When the trial is scored
        result = t.run()

        # Then the symbol rule fails and the answer is don't adopt
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("FAIL  no-worse symbol: graph 1 wrong against roslyn 0", result.stdout)
        self.assertTrue(result.stdout.rstrip().endswith("DON'T ADOPT"))

    def test_story_the_bar_is_written_after_the_numbers_nothing_is_decided(self):
        # Given results committed first and a bar committed after them
        t = self.trial(git=True)
        t.commit(t.results, HEADER + ROSLYN + GRAPH_WINS, when=1_764_547_200)
        t.commit(t.bar, BAR, when=1_764_720_000)

        # When the trial is scored
        result = t.run()

        # Then it refuses to decide
        self.assertEqual(result.returncode, 1)
        self.assertIn("the bar was committed after the results", result.stderr)


class Rules(TrialTestCase):
    def test_rules_token_ratio_over_the_bar_fails(self):
        graph = GRAPH_WINS.replace(",1200,", ",2000,")
        result = self.trial(results=HEADER + ROSLYN + graph).run()
        self.assertIn("FAIL  max-token-ratio 1.5: graph 2000 tokens a question against roslyn 1000 (2.00x)", result.stdout)
        self.assertIn("DON'T ADOPT", result.stdout)

    def test_rules_token_ratio_at_the_bar_passes(self):
        graph = GRAPH_WINS.replace(",1200,", ",1500,")
        result = self.trial(results=HEADER + ROSLYN + graph).run()
        self.assertIn("PASS  max-token-ratio 1.5", result.stdout)

    def test_rules_a_tie_on_a_must_win_type_fails(self):
        graph = GRAPH_WINS.replace("graph,q5,data,right", "graph,q5,data,partly")
        result = self.trial(results=HEADER + ROSLYN + graph).run()
        self.assertIn("FAIL  must-win data: graph 0.5 against roslyn 0.5", result.stdout)

    def test_rules_time_ratio(self):
        bar = BAR + "max-time-ratio: 2\n"
        slow = GRAPH_WINS.replace(",1200,30", ",1200,90")
        result = self.trial(bar=bar, results=HEADER + ROSLYN + slow).run()
        self.assertIn("FAIL  max-time-ratio 2: graph 90 seconds a question against roslyn 30 (3.00x)", result.stdout)

    def test_rules_table_shows_each_arm_and_type(self):
        out = self.trial().run().stdout
        self.assertIn("| graph | shape | 1 | 1 | 0 | 1.5/2 | 1200 | 30 |", out)
        self.assertIn("| roslyn | all | 2 | 2 | 1 | 3/5 | 1000 | 30 |", out)

    def test_rules_a_third_arm_is_shown_but_not_judged(self):
        grep = rows("grep", {"q1": "wrong", "q2": "wrong", "q3": "wrong", "q4": "wrong", "q5": "wrong"})
        result = self.trial(results=HEADER + ROSLYN + GRAPH_WINS + grep).run()
        self.assertIn("| grep | all | 0 | 0 | 5 | 0/5 |", result.stdout)
        self.assertTrue(result.stdout.rstrip().endswith("ADOPT"))

    def test_rules_uncommitted_files_outside_git_are_scored(self):
        self.assertEqual(self.trial().run().returncode, 0)


class Refusals(TrialTestCase):
    def expect(self, message: str, bar: str = BAR, results: str = HEADER + ROSLYN + GRAPH_WINS) -> None:
        result = self.trial(bar=bar, results=results).run()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(message, result.stderr)

    def test_refuses_an_arm_that_skipped_a_question(self):
        self.expect("graph didn't answer q5", results=HEADER + ROSLYN + GRAPH_WINS.rsplit("graph,q5", 1)[0])

    def test_refuses_a_question_answered_twice(self):
        self.expect("roslyn answered q1 twice", results=HEADER + ROSLYN + ROSLYN.splitlines(True)[0] + GRAPH_WINS)

    def test_refuses_a_question_with_two_types(self):
        self.expect("q3 is 'shape' in one row and 'data'", results=HEADER + ROSLYN + GRAPH_WINS.replace("q3,shape", "q3,data"))

    def test_refuses_an_unknown_verdict(self):
        self.expect("verdict is right, partly or wrong", results=HEADER + ROSLYN.replace("right", "yes", 1) + GRAPH_WINS)

    def test_refuses_a_missing_arm(self):
        self.expect("no results for the 'graph' arm", results=HEADER + ROSLYN)

    def test_refuses_a_type_no_question_has(self):
        self.expect("the bar names type 'flow'", bar=BAR + "no-worse: flow\n")

    def test_refuses_a_bar_with_nothing_to_decide(self):
        self.expect("can't decide anything", bar="candidate: graph\nbaseline: roslyn\n")

    def test_refuses_the_same_arm_twice(self):
        self.expect("the same arm", bar=BAR.replace("baseline: roslyn", "baseline: graph"))

    def test_refuses_a_bar_with_no_baseline(self):
        self.expect("names no baseline", bar=BAR.replace("baseline: roslyn\n", ""))

    def test_refuses_an_unknown_key(self):
        self.expect("unknown key 'winner'", bar=BAR + "winner: graph\n")

    def test_refuses_a_line_without_a_colon(self):
        self.expect("expected 'key: value'", bar=BAR + "graph wins\n")

    def test_refuses_a_ratio_that_isnt_a_number(self):
        self.expect("max-token-ratio is a number", bar=BAR.replace("1.5", "lots"))

    def test_refuses_a_ratio_of_zero(self):
        self.expect("must be above 0", bar=BAR.replace("1.5", "0"))

    def test_refuses_a_wrong_header(self):
        self.expect("results header must be", results="arm,question,verdict\n")

    def test_refuses_empty_results(self):
        self.expect("no rows", results=HEADER)

    def test_refuses_tokens_that_arent_numbers(self):
        self.expect("tokens and seconds are numbers", results=HEADER + ROSLYN.replace(",1000,", ",many,", 1) + GRAPH_WINS)

    def test_refuses_results_committed_without_the_bar(self):
        t = self.trial(git=True)
        t.bar.write_text(BAR, encoding="utf-8")
        t.commit(t.results, HEADER + ROSLYN + GRAPH_WINS, when=1_764_547_200)
        result = t.run()
        self.assertEqual(result.returncode, 1)
        self.assertIn("commit the bar before any arm runs", result.stderr)


class Production(TrialTestCase):
    """Files as a Windows editor or a spreadsheet saves them: a BOM, CRLF, spaces around values."""

    def test_production_bom_crlf_and_spaces_score_the_same(self):
        results = (HEADER + ROSLYN + GRAPH_WINS).replace(",", " , ").replace("\n", "\r\n")
        t = self.trial(bar="﻿" + BAR.replace("\n", "\r\n"), results="﻿" + results)
        result = t.run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.rstrip().endswith("ADOPT"))


if __name__ == "__main__":
    unittest.main()
