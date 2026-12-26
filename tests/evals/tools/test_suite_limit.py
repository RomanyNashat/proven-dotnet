"""When the usage limit runs out in the middle of a round, and joining the rounds that make up for it.

Every result here is made up: no test starts Claude Code or a model.
"""
import contextlib
import copy
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import suite  # noqa: E402
from test_loaded import record  # noqa: E402
from test_suite import SUITE, Workspace, usage  # noqa: E402

GOOD, BAD = {"K01": True, "K02": True, "R1": True}, {"K01": True, "K02": False, "R1": True}
UNTOUCHED = {"K01": False, "K02": False, "R1": True}
SHA = "a" * 40
SAID = "You've hit your 5-hour limit · resets 11pm (UTC)"
WORKFLOW = suite.EVALS.parents[1] / ".github" / "workflows" / "eval-suite.yml"


def empty(error=True):
    """What a run that never started leaves in usage.json: one turn, no tokens, and `success` for its subtype."""
    return {"num_turns": 1, "total_cost_usd": 0, "duration_ms": 900, "is_error": error, "subtype": "success", "usage": {}, "modelUsage": {}}


def limited(session="s-limit"):
    """The end of the transcript of a run the limit stopped."""
    return [{"type": "assistant", "error": "rate_limit", "message": {"content": [{"type": "text", "text": SAID}]}},
            {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429, "result": SAID, "session_id": session}]


class Round(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = pathlib.Path(self.tmp.name)
        self.spent = 0.0
        self.workspaces = 0

    def workspace(self):
        self.workspaces += 1
        root = self.folder / f"round-{self.workspaces}"
        root.mkdir()
        return Workspace(root)

    def ran(self, ws, fx, n, outcomes=GOOD, arm="with-proven", use=None, transcript=None, stderr="", ref=SHA, proof=True):
        self.spent += 0.01  # no two real runs cost the same
        d = ws.runs / f"{'suite' if arm == 'with-proven' else arm}-{fx}-{n}"
        d.mkdir(parents=True)
        (d / "usage.json").write_text(json.dumps(use or usage(40, 9 + self.spent, 20000)))
        (d / "stderr.txt").write_text(stderr)
        (d / "ref.txt").write_text(ref + "\n")
        if proof:
            (d / "loaded.json").write_text(json.dumps(record(arm=arm) if proof is True else proof))
        if transcript is not None:
            (d / "transcript.jsonl").write_text("\n".join(json.dumps(e) for e in transcript) + "\n", encoding="utf-8")
        if outcomes is not None:
            ws.graded(fx, f"{arm}-{n}", True, outcomes)
        return d

    def stopped(self, ws, fx, n, arm="with-proven", **kw):
        """A run the limit stopped: the service came back as it went in, so it grades as the original does."""
        return self.ran(ws, fx, n, UNTOUCHED, arm=arm, use=empty(), transcript=limited(f"s-{fx}-{n}-{self.workspaces}"),
                        stderr="claude exited 1\n", **kw)

    def collect(self, ws, arm=None):
        return suite.collect(SUITE, ws.runs, ws.results, evals=ws.evals, arm=arm)

    def tags(self, **kw):
        ws = self.workspace()
        self.ran(ws, "fx-a", 1, **kw)
        return self.collect(ws)["fixtures"]["fx-a"]["runs"]["1"]["tags"]


class KnowingTheLimit(Round):
    def test_story_the_limit_message_is_in_the_result_and_nowhere_else(self):
        # Given a run the 5-hour limit stopped: stderr has the exit code alone, and the subtype says success
        ws = self.workspace()
        self.stopped(ws, "fx-a", 1)
        # Then it is tagged for the limit, with the time it comes back
        run = self.collect(ws)["fixtures"]["fx-a"]["runs"]["1"]
        self.assertIn("limit", run["tags"])
        self.assertEqual("11pm (UTC)", run["resets"])

    def test_each_sign_is_enough_alone(self):
        for sign in ({"result": SAID}, {"api_error_status": 429}, {"error": "rate_limit"}):
            with self.subTest(sign=sign, kept_in="usage.json"):
                self.assertIn("limit", self.tags(use={**empty(), **sign}, stderr="claude exited 1\n"))
            with self.subTest(sign=sign, kept_in="transcript.jsonl"):
                self.assertIn("limit", self.tags(use=empty(), transcript=[{"type": "result", **sign}], stderr="claude exited 1\n"))
        last_word = [{"type": "assistant", "error": "rate_limit"}, {"type": "result", "is_error": True}]
        self.assertIn("limit", self.tags(use=empty(), transcript=last_word))

    def test_the_other_wordings_and_the_old_signs_still_count(self):
        for text in ("You’ve hit your weekly limit", "You've hit your limit · resets 3am", "Claude AI usage limit reached|1766700000",
                     "5-hour limit reached ∙ resets 7pm"):
            with self.subTest(text=text):
                self.assertIn("limit", self.tags(use={**empty(), "result": text}))
        self.assertIn("limit", self.tags(stderr="Claude AI usage limit reached"))
        self.assertIn("limit", self.tags(use={**empty(), "subtype": "error_rate_limit"}))

    def test_another_error_or_a_report_that_talks_about_limits_is_not_the_limit(self):
        self.assertEqual(["error", "missed"], self.tags(use={**empty(), "result": "API Error: 500", "api_error_status": 500}, outcomes=UNTOUCHED))
        report = "Fixed: the login had no rate limit, so I added one. A caller who passes it gets a 429. You've hit your limit is the text."
        self.assertEqual([], self.tags(transcript=[{"type": "result", "result": report}]))

    def test_a_refused_call_the_run_got_past_is_not_the_limit(self):
        events = [{"type": "assistant", "error": "rate_limit"}, {"type": "assistant", "message": {}}, {"type": "result", "result": "Done."}]
        self.assertEqual([], self.tags(transcript=events))

    def test_a_transcript_with_a_broken_line_is_still_read(self):
        ws = self.workspace()
        d = self.stopped(ws, "fx-a", 1)
        text = (d / "transcript.jsonl").read_text(encoding="utf-8")
        (d / "transcript.jsonl").write_text("{half\n[]\n" + text, encoding="utf-8")
        self.assertIn("limit", self.collect(ws)["fixtures"]["fx-a"]["runs"]["1"]["tags"])


class StoppingThere(Round):
    def limit(self, folder):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            return suite.main(["limit", str(folder)]), out.getvalue()

    def test_a_usage_file_cut_in_half_doesnt_stop_the_round(self):
        d = self.ran(self.workspace(), "fx-a", 1)
        (d / "usage.json").write_text('{"num_turns": 4')
        self.assertEqual((0, ""), self.limit(d))

    def test_a_fault_in_the_check_isnt_the_limits_number(self):
        d = self.ran(self.workspace(), "fx-a", 1)
        (d / "usage.json").write_text("[1]")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual((2, ""), self.limit(d))
        self.assertIn("AttributeError", err.getvalue())

    def test_the_run_the_limit_stopped_says_so_and_fails(self):
        code, said = self.limit(self.stopped(self.workspace(), "fx-a", 1))
        self.assertEqual(1, code)
        self.assertEqual("The usage limit ran out. It resets 11pm (UTC).\n", said)

    def test_no_reset_time_is_no_guess(self):
        code, said = self.limit(self.ran(self.workspace(), "fx-a", 1, use={**empty(), "api_error_status": 429}))
        self.assertEqual((1, "The usage limit ran out.\n"), (code, said))

    def test_a_run_that_ended_any_other_way_lets_the_round_go_on(self):
        ws = self.workspace()
        self.assertEqual((0, ""), self.limit(self.ran(ws, "fx-a", 1)))
        self.assertEqual((0, ""), self.limit(self.ran(ws, "fx-a", 2, use=empty())))
        self.assertEqual((0, ""), self.limit(ws.runs / "nothing-kept"))


@unittest.skipIf(os.name == "nt" or shutil.which("bash") is None, "the workflow's steps run in bash on Linux")
class TheWorkflowStops(Round):
    """The two steps that decide, run as the workflow holds them, with no Claude Code anywhere."""

    def setUp(self):
        super().setUp()
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.job = self.text.split("\n  run:\n", 1)[1].split("\n  grade:\n", 1)[0]
        self.steps = self.steps_of(self.job)
        self.grading = self.steps_of(self.text.split("\n  grade:\n", 1)[1])

    @staticmethod
    def steps_of(job):
        return re.split(r"\n      - ", job.split("    steps:\n", 1)[1].replace("      - ", "\n      - ", 1))[1:]

    def step(self, name, steps=None):
        found = [i for i, s in enumerate(steps or self.steps) if f"name: {name}\n" in s]
        self.assertEqual(1, len(found), name)
        return found[0]

    def bash(self, name, steps=None, cwd=suite.EVALS.parents[1], **env):
        script = (steps or self.steps)[self.step(name, steps)].split("run: |\n", 1)[1]
        script = "\n".join(line[10:] for line in script.splitlines())
        env = {"PATH": os.environ["PATH"], "RUNNER_TEMP": str(self.folder), "GITHUB_STEP_SUMMARY": str(self.folder / "summary.md"),
               "GITHUB_OUTPUT": str(self.folder / "output.txt"), "WHICH": "fx-a with-proven run 2", **env}
        return subprocess.run(["bash", "-e", "-o", "pipefail", "-c", script], cwd=cwd, env=env, capture_output=True, text=True)

    def output(self):
        path = self.folder / "output.txt"
        return path.read_text() if path.exists() else ""

    def test_story_the_limit_runs_out_and_the_rest_of_the_round_doesnt_start(self):
        # Given a run the limit stopped
        shutil.copytree(self.stopped(self.workspace(), "fx-a", 1), self.folder / "keep")
        # When the workflow looks at it, then the job fails, says why, and leaves a note for the next ones
        ended = self.bash("Stop the round if the usage limit ran out")
        self.assertEqual(1, ended.returncode, ended.stderr)
        self.assertIn("::error title=eval suite::The usage limit ran out. It resets 11pm (UTC).", ended.stdout)
        self.assertIn("resets 11pm (UTC)", (self.folder / "summary.md").read_text())
        self.assertEqual("hit=true\n", self.output())
        # And the next run, which finds the note, fails before it starts anything
        shutil.copytree(self.folder / "limit", self.folder / "round")
        next_ = self.bash("Has the usage limit run out in this round")
        self.assertEqual(1, next_.returncode)
        self.assertIn("fx-a with-proven run 2 wasn't started. The usage limit ran out. It resets 11pm (UTC).", next_.stdout)

    def test_a_round_with_no_limit_goes_on(self):
        shutil.copytree(self.ran(self.workspace(), "fx-a", 1), self.folder / "keep")
        for name in ("Stop the round if the usage limit ran out", "Has the usage limit run out in this round"):
            self.assertEqual(0, self.bash(name).returncode, name)
        self.assertFalse((self.folder / "limit").exists())
        self.assertEqual("", self.output())

    def says_it_is_a_fault(self, ended):
        self.assertEqual(1, ended.returncode, ended.stderr)
        self.assertIn("::error title=eval suite::The check for the usage limit broke", ended.stdout)
        self.assertIn("not the limit", ended.stdout)
        self.assertNotIn("ran out", ended.stdout)
        # No note and no output: the next runs start
        self.assertFalse((self.folder / "limit").exists())
        self.assertEqual("", self.output())

    def test_story_the_check_itself_breaks_and_the_job_says_so_not_that_the_limit_ran_out(self):
        shutil.copytree(self.ran(self.workspace(), "fx-a", 1), self.folder / "keep")
        (self.folder / "keep" / "usage.json").write_text("[1]")
        ended = self.bash("Stop the round if the usage limit ran out")
        self.says_it_is_a_fault(ended)
        self.assertIn("AttributeError", ended.stderr)

    def test_a_script_that_cant_even_start_is_a_fault_too(self):
        # Python itself exits 1 when the file can't be loaded, the same number as the limit, but it says nothing
        tools = self.folder / "repo" / "tests" / "evals" / "tools"
        tools.mkdir(parents=True)
        (tools / "suite.py").write_text("import nothing_by_this_name\n")
        self.says_it_is_a_fault(self.bash("Stop the round if the usage limit ran out", cwd=self.folder / "repo"))

    def kept(self, n):
        """One stopped run of a real fixture, through the workflow's own step that keeps it."""
        for old in ("run", "keep"):
            shutil.rmtree(self.folder / old, ignore_errors=True)
        service = json.loads((suite.EVALS / "fix-labs" / "fixture.json").read_text())["service"]
        shutil.copytree(self.stopped(self.workspace(), "fx-a", 1), self.folder / "run")
        (self.folder / "run" / "work" / service).mkdir(parents=True)
        (self.folder / "run" / "work" / service / "A.cs").write_text("class A;")
        ended = self.bash("Keep what the hidden tests grade, and the run's record", FIXTURE="fix-labs", KEEP=f"suite-fix-labs-{n}")
        self.assertEqual(0, ended.returncode, ended.stderr)
        return self.folder / "keep"

    def graded(self):
        ended = self.bash("A round that left one run", self.grading)
        self.assertEqual(0, ended.returncode, ended.stderr)
        (self.folder / "results").mkdir(exist_ok=True)
        return suite.report(suite.collect(suite.load(suite.EVALS / "suites" / "ev1.json"), self.folder / "runs", self.folder / "results"))[0]

    def test_story_the_limit_stops_the_first_run_and_the_report_still_shows_it(self):
        # Given a round that left one artifact, which the download action unpacks with no folder of its own
        shutil.copytree(self.kept(1), self.folder / "runs")
        # Then the grading finds the run, its service beside its record, and says why it isn't counted
        self.assertIn("| with-proven | fix-labs | 1 | the usage limit ran out, resets 11pm (UTC) |", self.graded())
        self.assertEqual(["suite-fix-labs-1"], [p.name for p in (self.folder / "runs").iterdir()])
        self.assertEqual(1, len(list((self.folder / "runs" / "suite-fix-labs-1").glob("*/A.cs"))))

    def test_several_artifacts_are_left_where_they_are(self):
        for n in (1, 2):
            shutil.copytree(self.kept(n), self.folder / "runs" / f"suite-fix-labs-{n}")
        before = sorted(self.folder.glob("runs/**/*"))
        text = self.graded()
        self.assertEqual(before, sorted(self.folder.glob("runs/**/*")))
        for n in (1, 2):
            self.assertIn(f"| with-proven | fix-labs | {n} | the usage limit ran out", text)

    def test_a_round_that_left_nothing_at_all_is_still_reported(self):
        self.assertNotIn("Not counted", self.graded())

    def test_a_run_that_kept_nothing_leaves_no_artifact(self):
        self.assertEqual(0, self.bash("Keep what the hidden tests grade, and the run's record", FIXTURE="fix-labs", KEEP="x").returncode)
        self.assertEqual([], list((self.folder / "keep").iterdir()))

    def test_the_lone_run_gets_its_folder_between_the_download_and_the_grading(self):
        moved = self.step("A round that left one run", self.grading)
        self.assertIn("pattern: '*-fix-*'", self.grading[moved - 1])
        self.assertLess(moved, self.step("Grade each fixture's original and runs", self.grading))
        self.assertIn("KEEP: ${{ matrix.keep }}", self.steps[self.step("Keep what the hidden tests grade, and the run's record")])

    def test_the_question_comes_before_anything_paid_and_the_answer_after_the_run_is_kept(self):
        asked, stop = self.step("Has the usage limit run out in this round"), self.step("Stop the round if the usage limit ran out")
        run = next(i for i, s in enumerate(self.steps) if "run-round.sh \"$FIXTURE\"" in s)
        kept = next(i for i, s in enumerate(self.steps) if "path: ${{ runner.temp }}/keep/" in s)
        self.assertLess(asked, run)
        self.assertLess(run, kept)
        self.assertLess(kept, stop)
        # The note goes up after the stop, under this attempt's name: running the failed jobs again starts clean
        self.assertIn("name: limit-${{ github.run_attempt }}", self.steps[stop + 1])
        self.assertIn("steps.limit.outputs.hit == 'true'", self.steps[stop + 1])
        self.assertIn("pattern: limit-${{ github.run_attempt }}", self.steps[asked - 1])
        # One at a time, or the next run would start before the note is there
        self.assertIn("max-parallel: 1", self.job)
        # A step that runs after a failure doesn't run in a job that never started
        for s in self.steps[run + 1:]:
            if "always()" in s:
                self.assertIn("steps.round.outcome == 'success'", s)


class LeftOut(Round):
    """A run that ended in an error, hit the limit or left nothing says nothing about the harness."""

    def dead_round(self):
        ws = self.workspace()
        self.ran(ws, "fx-a", 1)
        self.stopped(ws, "fx-a", 2)
        self.ran(ws, "fx-a", 3, UNTOUCHED, use=empty())
        self.ran(ws, "fx-a", 4, None)
        self.ran(ws, "fx-b", 1)
        return ws

    def test_story_a_round_cut_short_is_averaged_over_the_runs_that_ran(self):
        text, failures = suite.report(self.collect(self.dead_round()))
        # Then the averages and medians are those of the one run that did the job
        self.assertIn("| fx-a | 1 | 1 | 2.0 / 2 | 1.0 / 1 | 40 | 22k | $9.01 | 10 |", text)
        # And the three others stand apart, each with its reason
        table = text.split("**Not counted**", 1)[1]
        self.assertIn("| with-proven | fx-a | 2 | the usage limit ran out, resets 11pm (UTC) |", table)
        self.assertIn("| with-proven | fx-a | 3 | Claude Code ended in an error |", table)
        self.assertIn("| with-proven | fx-a | 4 | no service copy came back |", table)
        self.assertNotIn("| with-proven | fx-a | 1 |", table)
        self.assertEqual([], failures)

    def test_a_short_round_isnt_offered_as_a_baseline(self):
        text = suite.report(self.collect(self.dead_round()))[0]
        self.assertNotIn("commit this result as the suite's baseline", text)
        self.assertIn("fx-a has 1 of 2, fx-b has 1 of 2", text)
        full = self.workspace()
        for fx in SUITE["fixtures"]:
            for n in (1, 2):
                self.ran(full, fx, n)
        text = suite.report(self.collect(full))[0]
        self.assertIn("commit this result as the suite's baseline", text)
        self.assertNotIn("Not counted", text)

    def test_fewer_counted_runs_than_the_baseline_still_fails(self):
        full = self.workspace()
        for n in (1, 2):
            self.ran(full, "fx-a", n)
        self.assertIn("fx-a with-proven: 1 runs, the baseline has 2",
                      suite.report(self.collect(self.dead_round()), self.collect(full))[1])

    def test_a_dead_run_neither_makes_nor_hides_a_difference(self):
        ws = self.dead_round()
        self.ran(ws, "fx-a", 1, BAD, arm="no-rules")
        self.stopped(ws, "fx-a", 2, arm="no-rules")
        self.ran(ws, "fx-b", 1, arm="no-rules")
        text, refusals = suite.versus(self.collect(ws), self.collect(ws, "no-rules"))
        self.assertEqual([], refusals)
        self.assertIn("| fx-a | 1 and 1 | 1: K02 (0.00 → 1.00) | 0 |", text)
        self.assertIn("**All fixtures: 1 better, 0 worse.**", text)
        self.assertIn("| with-proven | fx-a | 3 | Claude Code ended in an error |", text)
        self.assertIn("| no-rules | fx-a | 2 | the usage limit ran out, resets 11pm (UTC) |", text)

    def test_a_dead_run_is_not_noise(self):
        ws = self.workspace()
        for n in (1, 2):
            self.ran(ws, "fx-a", n)
        text, refusals = suite.noise(self.collect(ws), self.collect(self.dead_round()))
        self.assertEqual([], refusals)
        self.assertIn("| fx-a | 2 and 1 | 0.00 | none |", text)
        self.assertIn("| with-proven | fx-a | 2 | the usage limit ran out, resets 11pm (UTC) |", text)

    def test_a_dead_run_that_proves_nothing_doesnt_refuse_the_others(self):
        ws = self.workspace()
        self.ran(ws, "fx-a", 1)
        self.stopped(ws, "fx-a", 2, proof=None)
        result = self.collect(ws)
        self.assertEqual([], suite.noise(result, result)[1])
        self.assertEqual([], suite.report(result)[1])

    def test_a_comparison_that_misses_a_fixture_says_so_beside_its_total(self):
        ws = self.workspace()
        for arm in ("with-proven", "no-rules"):
            self.ran(ws, "fx-a", 1, arm=arm)
        self.stopped(ws, "fx-b", 1)
        self.ran(ws, "fx-b", 1, arm="no-rules")
        text = suite.versus(self.collect(ws), self.collect(ws, "no-rules"))[0]
        self.assertIn("**1 of 2 fixtures compared: 0 better, 0 worse.**", text)

    def test_the_model_alone_is_never_offered_as_the_baseline(self):
        ws = self.workspace()
        for fx in SUITE["fixtures"]:
            for n in (1, 2):
                self.ran(ws, fx, n, arm="no-rules")
        self.assertNotIn("baseline", suite.report(self.collect(ws, "no-rules"))[0])

    def test_a_result_kept_before_this_is_read_the_new_way(self):
        # Its scores counted the dead runs, and it has no reset time and no planned number of runs
        old = self.collect(self.dead_round())
        old["fixtures"]["fx-a"]["scores"]["arms"]["with-proven"] = {"runs": 4, "built": 4, "passes": {"K01": 1, "K02": 1, "R1": 4}}
        del old["planned"]
        for run in old["fixtures"]["fx-a"]["runs"].values():
            run.pop("resets", None)
            run.pop("session", None)
        path = self.folder / "old.json"
        path.write_text(json.dumps(old))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(0, suite.main(["report", str(path)]))
        self.assertIn("| fx-a | 1 | 1 | 2.0 / 2 | 1.0 / 1 |", out.getvalue())
        self.assertIn("| with-proven | fx-a | 2 | the usage limit ran out |", out.getvalue())


class Merge(Round):
    OUTCOMES = (GOOD, BAD, {**GOOD, "R1": False})

    def parts(self, **kw):
        """Three rounds of one run each: every one calls its run number 1."""
        found = []
        for outcomes in self.OUTCOMES:
            ws = self.workspace()
            for fx in SUITE["fixtures"]:
                self.ran(ws, fx, 1, outcomes, **kw)
            found.append(self.collect(ws))
        return found

    def refused(self, parts, why):
        merged, refusals = suite.merge(parts)
        self.assertIsNone(merged)
        self.assertTrue(any(why in r for r in refusals), refusals)

    def test_story_three_short_rounds_give_what_one_full_round_would(self):
        # Given the same three runs, once in three rounds and once in one
        parts = self.parts()
        self.spent = 0.0
        whole = self.workspace()
        for n, outcomes in enumerate(self.OUTCOMES, 1):
            for fx in SUITE["fixtures"]:
                self.ran(whole, fx, n, outcomes)
        # When the three are joined, then nothing in the result tells them from the one
        merged, refusals = suite.merge(parts)
        self.assertEqual([], refusals)
        self.assertEqual(self.collect(whole), merged)
        self.assertEqual(suite.report(self.collect(whole)), suite.report(merged))

    def test_story_the_runs_that_did_finish_are_kept_from_a_round_the_limit_cut(self):
        cut = self.workspace()
        self.ran(cut, "fx-a", 1)
        self.stopped(cut, "fx-a", 2, proof=None)
        self.stopped(cut, "fx-b", 1)
        self.stopped(cut, "fx-b", 2)
        rest = self.workspace()
        self.ran(rest, "fx-a", 1)
        for n in (1, 2):
            self.ran(rest, "fx-b", n)
        merged, refusals = suite.merge([self.collect(cut), self.collect(rest)])
        self.assertEqual([], refusals)
        self.assertEqual([2, 2], [fx["scores"]["arms"]["with-proven"]["runs"] for fx in merged["fixtures"].values()])
        self.assertIn("commit this result as the suite's baseline", suite.report(merged)[0])

    def test_story_a_round_cut_before_this_was_known_can_still_be_finished(self):
        # Given a result file kept the old way: dead runs tagged `error` alone, all alike, no session and no planned runs
        cut = self.workspace()
        for fx in SUITE["fixtures"]:
            self.ran(cut, fx, 1)
            for n in (2, 3):
                self.ran(cut, fx, n, UNTOUCHED, use=empty(), stderr="claude exited 1\n", proof=None)
        old = self.collect(cut)
        old["fixtures"]["fx-a"]["fixture_problems"] = ["original K01 should fail"]
        del old["planned"]
        for fx in old["fixtures"].values():
            for run in fx["runs"].values():
                del run["resets"], run["session"]
        # When a later round adds what was missing
        rest = self.workspace()
        for fx in SUITE["fixtures"]:
            self.ran(rest, fx, 1)
        for parts in ([old, self.collect(rest)], [self.collect(rest), old]):
            merged, refusals = suite.merge(parts)
            # Then only the finished runs count, and what was wrong or planned in either part is kept
            self.assertEqual([], refusals)
            self.assertEqual([2, 2], [fx["scores"]["arms"]["with-proven"]["runs"] for fx in merged["fixtures"].values()])
            self.assertEqual(["original K01 should fail"], merged["fixtures"]["fx-a"]["fixture_problems"])
            self.assertEqual(2, merged["planned"])

    def test_different_rounds_dont_mix(self):
        parts = self.parts()
        self.refused([parts[0], {**parts[1], "suite": "EV2"}], "part 2 is the suite EV2, not EVX")
        self.refused([parts[0], {**parts[1], "arm": "no-rules"}], "part 2 is the arm no-rules, not with-proven")
        self.refused([parts[0], {**parts[1], "refs": ["b" * 40]}], "part 2 ran the harness at bbbbbbb, not aaaaaaa")
        self.refused([parts[0], {**parts[1], "refs": [SHA, "b" * 40]}], "part 2's runs installed 2 commits, not one")
        self.refused([{**parts[0], "refs": []}, parts[1]], "part 1's runs installed 0 commits, not one")

    def test_the_same_name_with_other_fixtures_or_cases_doesnt_mix(self):
        parts = self.parts()
        fewer, other = copy.deepcopy(parts[1]), copy.deepcopy(parts[1])
        del fewer["fixtures"]["fx-b"]
        self.refused([parts[0], fewer], "part 2 has other fixtures")
        other["fixtures"]["fx-b"]["regressions"] = ["R1", "R2"]
        self.refused([parts[0], other], "part 2's fx-b checks other cases")

    def test_another_model_effort_or_version_doesnt_mix(self):
        for key in ("model", "effort", "version"):
            parts = self.parts()
            parts[1]["fixtures"]["fx-b"]["runs"]["1"]["loaded"][key] = "other"
            self.refused(parts, f"different {key}")

    def test_a_run_that_doesnt_prove_its_isolation_doesnt_mix(self):
        ws = self.workspace()
        self.ran(ws, "fx-a", 1, proof=record(memory="./home/.claude/projects/x/memory/"))
        self.refused([self.parts()[0], self.collect(ws)], "part 2's fx-a run 1: auto memory was on")

    def test_a_run_that_is_already_there_is_refused(self):
        parts = self.parts()
        self.refused([parts[0], parts[0]], "part 2's fx-a run 1 is part 1's run 1")
        joined, _ = suite.merge(parts[:2])
        self.refused([joined, parts[1]], "part 2's fx-a run 1 is part 1's run 2")

    def test_the_session_says_which_run_it_is_when_there_is_one(self):
        def one(session, spent):
            ws = self.workspace()
            self.spent = spent
            self.ran(ws, "fx-a", 1, transcript=[{"type": "result", "result": "Done.", "session_id": session}])
            return self.collect(ws)

        self.assertEqual([], suite.merge([one("s1", 0), one("s2", 0)])[1])
        self.refused([one("s1", 0), one("s1", 5)], "is part 1's run 1")

    def test_main_writes_the_joined_result_or_says_why_not(self):
        paths = []
        for i, part in enumerate(self.parts()):
            paths.append(str(self.folder / f"part-{i}.json"))
            pathlib.Path(paths[-1]).write_text(json.dumps(part))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(0, suite.main(["merge", *paths]))
        self.assertEqual(3, json.loads(out.getvalue())["fixtures"]["fx-a"]["scores"]["arms"]["with-proven"]["runs"])
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(2, suite.main(["merge", paths[0], paths[0]]))
            self.assertEqual(2, suite.main(["merge", paths[0]]))
        self.assertIn("::error title=eval merge::part 2's fx-a run 1 is part 1's run 1", err.getvalue())


class TheModelAlone(Round):
    def test_no_rules_by_itself_is_twelve_runs_of_it_and_nothing_else(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            suite.main(["plan", str(suite.EVALS / "suites" / "ev1.json"), "3", "no-rules"])
        runs = json.loads(out.getvalue())
        self.assertEqual((12, {"no-rules"}), (len(runs), {r["arm"] for r in runs}))
        self.assertTrue(all(r["keep"].startswith("no-rules-") for r in runs))

    def test_the_workflow_offers_it(self):
        options = re.search(r"\n      arms:\n.*?options: \[(.*?)\]", WORKFLOW.read_text(encoding="utf-8"), re.DOTALL)[1]
        self.assertEqual(["with-proven", "no-rules", "rules-only", "with-proven no-rules"], options.split(", "))

    @unittest.skipIf(os.name == "nt" or shutil.which("bash") is None, "the workflow's steps run in bash on Linux")
    def test_the_result_step_reports_the_arms_that_ran_and_only_those(self):
        script = WORKFLOW.read_text(encoding="utf-8").split("- name: The result, beside the baseline", 1)[1].split("run: |\n", 1)[1]
        script = "\n".join(line[10:] for line in script.split("\n      - ", 1)[0].splitlines())
        for arms, heads, files in (("no-rules", ["## EV1: no-rules"], ["ev1-no-rules-result.json"]),
                                   ("with-proven", ["## EV1: with-proven"], ["ev1-result.json"]),
                                   ("with-proven no-rules", ["## EV1: with-proven", "## EV1: with-proven against no-rules"],
                                    ["ev1-no-rules-result.json", "ev1-result.json"])):
            with self.subTest(arms=arms), tempfile.TemporaryDirectory() as tmp:
                work = pathlib.Path(tmp)
                (work / "tests").mkdir()
                (work / "tests" / "evals").symlink_to(suite.EVALS, target_is_directory=True)
                (work / "runs").mkdir()
                env = {"PATH": os.environ["PATH"], "RUNNER_TEMP": tmp, "GITHUB_STEP_SUMMARY": f"{tmp}/summary.md", "SUITE": "ev1", "ARMS": arms}
                ended = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", script], cwd=work, env=env, capture_output=True, text=True)
                self.assertEqual(0, ended.returncode, ended.stderr)
                self.assertEqual(heads, [line for line in ended.stdout.splitlines() if line.startswith("## ")])
                self.assertEqual(files, sorted(p.name for p in work.glob("*-result.json")))


if __name__ == "__main__":
    unittest.main()
