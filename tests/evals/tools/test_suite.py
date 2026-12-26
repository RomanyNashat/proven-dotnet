import contextlib
import io
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import suite  # noqa: E402
from test_loaded import record  # noqa: E402

TRX = """<?xml version="1.0" encoding="utf-8"?>
<TestRun xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010"><Results>{rows}</Results></TestRun>"""
ROW = '<UnitTestResult testName="Hidden.Tests.{key}_Case" outcome="{outcome}" />'
SUITE = {"name": "EVX", "arm": "with-proven", "runs": 2, "fixtures": {"fx-a": "one", "fx-b": "two"}}


def usage(turns, cost, out_tokens, error=False):
    return {"num_turns": turns, "total_cost_usd": cost, "duration_ms": 600000, "is_error": error,
            "modelUsage": {"claude-opus-5-5": {"inputTokens": 1000, "outputTokens": out_tokens,
                                               "cacheCreationInputTokens": 500, "cacheReadInputTokens": 90000}}}


class Workspace:
    """A fake evals folder, what the runs kept, and what grade-one.sh wrote for them."""

    def __init__(self, root):
        self.root = pathlib.Path(root)
        self.evals, self.runs, self.results = self.root / "evals", self.root / "runs", self.root / "results"
        for fx in SUITE["fixtures"]:
            (self.evals / fx).mkdir(parents=True)
            (self.evals / fx / "fixture.json").write_text(json.dumps({"service": "Svc", "findings": ["K01", "K02"],
                                                                      "regressions": ["R1"]}))
            self.graded(fx, "original", True, {"K01": False, "K02": False, "R1": True})

    def graded(self, fx, name, built, outcomes):
        d = self.results / fx / name
        d.mkdir(parents=True)
        (d / "build.txt").write_text("pass" if built else "fail")
        rows = "".join(ROW.format(key=k, outcome="Passed" if ok else "Failed") for k, ok in outcomes.items())
        (d / "main.trx").write_text(TRX.format(rows=rows))

    def kept(self, fx, n, use=None, stderr="", loaded=True):
        d = self.runs / f"suite-{fx}-{n}"
        d.mkdir(parents=True)
        (d / "usage.json").write_text(json.dumps(use) if use is not None else "")
        (d / "stderr.txt").write_text(stderr)
        if loaded:
            (d / "loaded.json").write_text(json.dumps(record() if loaded is True else loaded))


class SuitePlan(unittest.TestCase):
    def test_plan_takes_the_fixtures_in_turn(self):
        # One round of every fixture, then the next: a slow or limited hour doesn't land on one fixture alone
        self.assertEqual([(r["fixture"], r["n"]) for r in suite.plan(SUITE)], [("fx-a", 1), ("fx-b", 1), ("fx-a", 2), ("fx-b", 2)])

    def test_plan_runs_override_for_a_plumbing_check(self):
        self.assertEqual(len(suite.plan(SUITE, "1")), 2)

    def test_ev1_names_fixtures_that_can_run_and_grade(self):
        ev1 = suite.load(suite.EVALS / "suites" / "ev1.json")
        for fx in ev1["fixtures"]:
            for need in ("task.md", "fixture.json", "tools/grade-one.sh"):
                self.assertTrue((suite.EVALS / fx / need).exists(), f"{fx} has no {need}")


class SuiteCollect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Workspace(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def collect(self):
        return suite.collect(SUITE, self.ws.runs, self.ws.results, evals=self.ws.evals)

    def test_collect_clean_run_scores_and_counts_tokens(self):
        self.ws.kept("fx-a", 1, usage(40, 9.5, 20000))
        self.ws.graded("fx-a", "with-proven-1", True, {"K01": True, "K02": True, "R1": True})
        run = self.collect()["fixtures"]["fx-a"]["runs"]["1"]
        self.assertEqual((run["tags"], run["tokens"], run["cache_reads"], run["turns"]), ([], 21500, 90000, 40))

    def test_collect_tags_why_a_run_lost_points(self):
        self.ws.kept("fx-a", 1, usage(40, 9.5, 20000))
        self.ws.graded("fx-a", "with-proven-1", True, {"K01": False, "K02": True, "R1": False})
        self.ws.kept("fx-a", 2, usage(3, 0.4, 100, error=True), stderr="Claude AI usage limit reached")
        result = self.collect()["fixtures"]["fx-a"]
        self.assertEqual(result["runs"]["1"]["tags"], ["regression", "missed"])
        self.assertEqual(result["runs"]["1"]["failed"], ["K01", "R1"])
        self.assertEqual(result["runs"]["2"]["tags"], ["left-nothing", "limit", "error"])

    def test_collect_run_that_left_nothing_isnt_scored_as_a_zero(self):
        self.ws.kept("fx-b", 1, None)
        fx = self.collect()["fixtures"]["fx-b"]
        self.assertEqual({"runs": 0, "built": 0, "passes": {}}, fx["scores"]["arms"]["with-proven"])
        self.assertEqual(["left-nothing", "error"], fx["runs"]["1"]["tags"])

    def test_story_a_run_that_cant_prove_its_isolation_is_refused_not_scored(self):
        # Given three good-looking runs: one isolated, one with auto memory on, one that kept no record
        good = {"K01": True, "K02": True, "R1": True}
        for n, proof in ((1, True), (2, record(memory="./home/.claude/projects/x/memory/")), (3, None)):
            self.ws.kept("fx-a", n, usage(40, 9.5, 20000), loaded=proof)
            self.ws.graded("fx-a", f"with-proven-{n}", True, good)
        result = self.collect()
        fx = result["fixtures"]["fx-a"]
        # Then only the first is scored, and the report fails and says why for each of the others
        self.assertEqual(1, fx["scores"]["arms"]["with-proven"]["runs"])
        self.assertEqual([[], ["not-isolated"], ["not-isolated"]], [fx["runs"][n]["tags"] for n in "123"])
        text, failures = suite.report(result)
        self.assertEqual(2, len(failures), failures)
        self.assertIn("fx-a run 2: auto memory was on", text)
        self.assertIn("fx-a run 3: no record", text)
        self.assertNotIn("commit this result as the suite's baseline", text)
        # And it can't set a noise floor
        self.assertTrue(any("fx-a run 2" in r for r in suite.noise(result, result)[1]))

    def test_collect_keeps_what_each_run_loaded(self):
        self.ws.kept("fx-a", 1, usage(40, 9.5, 20000))
        kept = self.collect()["fixtures"]["fx-a"]["runs"]["1"]["loaded"]
        self.assertEqual(("2.1.336", "claude-opus-5-5", 2, False),
                         (kept["version"], kept["model"], kept["instructions"], kept["memory"]))

    def test_story_a_result_from_before_the_record_is_not_taken_as_isolated(self):
        self.ws.kept("fx-a", 1, usage(40, 9.5, 20000))
        self.ws.graded("fx-a", "with-proven-1", True, {"K01": True, "K02": True, "R1": True})
        old = self.collect()
        del old["fixtures"]["fx-a"]["runs"]["1"]["isolation"]
        self.assertTrue(suite.report(old)[1])

    def test_the_workflows_keep_the_record_the_grader_reads(self):
        for name in ("eval-suite.yml", "live-evals.yml"):
            text = (suite.EVALS.parents[1] / ".github" / "workflows" / name).read_text(encoding="utf-8")
            self.assertRegex(text, r"for f in [^\n]*\bloaded\.json\b", name)

    def test_collect_build_failure_tagged(self):
        self.ws.kept("fx-a", 1, usage(10, 1.0, 10))
        self.ws.graded("fx-a", "with-proven-1", False, {})
        self.assertIn("no-build", self.collect()["fixtures"]["fx-a"]["runs"]["1"]["tags"])

    def test_collect_fixture_that_grades_wrong_is_reported(self):
        self.ws.graded("fx-a", "reference", True, {"K01": True, "K02": False, "R1": True})
        problems = self.collect()["fixtures"]["fx-a"]["fixture_problems"]
        self.assertTrue(any("reference K02" in p for p in problems), problems)


def write(root, files, encoding="utf-8"):
    for name, text in files.items():
        path = pathlib.Path(root) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode(encoding))


class ProductionLines(unittest.TestCase):
    """How much production code a run left, beside whether it did the job. A number to read, never a gate."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = Workspace(self.tmp.name)
        write(self.ws.evals / "fx-a" / "Svc", {"Svc/Svc.csproj": "<Project/>", "Svc/Desk.cs": "class Desk\n{\n}\n"})

    def count(self, files, **kw):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, files, **kw)
            return suite.production_lines(pathlib.Path(tmp))

    def run_that_left(self, n, files):
        self.ws.kept("fx-a", n, usage(40, 9.5, 20000))
        self.ws.graded("fx-a", f"with-proven-{n}", True, {"K01": True, "K02": True, "R1": True})
        if files:
            write(self.ws.runs / f"suite-fx-a-{n}" / "Svc", files)

    def test_story_two_runs_that_both_fixed_it_show_how_much_code_each_wrote(self):
        # Given a three-line service, and two runs that both fixed everything: one in 4 lines, one in 9, each with tests
        tests = {"Svc.Tests/Svc.Tests.csproj": '<PackageReference Include="xunit" />', "Svc.Tests/DeskTests.cs": "a\n" * 50}
        self.run_that_left(1, {"Svc/Desk.cs": "class Desk\n{\nint a;\n}\n", **tests})
        self.run_that_left(2, {"Svc/Desk.cs": "class Desk\n{\n}\n", "Svc/Extra.cs": "x\n" * 6, **tests})
        # When the suite reports
        result = suite.collect(SUITE, self.ws.runs, self.ws.results, evals=self.ws.evals)
        text, failures = suite.report(result)
        # Then each run's number and its change from the original stand beside its verdict, and nothing fails on it
        self.assertIn("| fx-a | 1 | clean | - | 4 (+1) |", text)
        self.assertIn("| fx-a | 2 | clean | - | 9 (+6) |", text)
        self.assertIn("isn't a pass or a fail", text)
        self.assertEqual([], failures)

    def test_story_more_code_than_the_baseline_is_not_worse(self):
        self.run_that_left(1, {"Svc/Desk.cs": "x\n" * 3})
        before = suite.collect(SUITE, self.ws.runs, self.ws.results, evals=self.ws.evals)
        write(self.ws.runs / "suite-fx-a-1" / "Svc", {"Svc/Desk.cs": "x\n" * 500})
        after = suite.collect(SUITE, self.ws.runs, self.ws.results, evals=self.ws.evals)
        self.assertEqual([], suite.report(after, before)[1])

    def test_a_run_that_left_nothing_or_an_old_result_shows_no_number(self):
        self.ws.kept("fx-a", 1, usage(3, 0.4, 100))
        result = suite.collect(SUITE, self.ws.runs, self.ws.results, evals=self.ws.evals)
        self.assertIsNone(result["fixtures"]["fx-a"]["runs"]["1"]["production_lines"])
        self.assertIn("| fx-a | 1 | left-nothing | - | ? |", suite.report(result)[0])
        del result["fixtures"]["fx-a"]["runs"]["1"]["production_lines"], result["fixtures"]["fx-a"]["production_lines"]
        self.assertIn("| fx-a | 1 | left-nothing | - | ? |", suite.report(result)[0])

    def test_only_code_is_counted(self):
        code = ("// a note\n\n/// <summary>doc</summary>\nclass A // why\n{\n    /* two\n       lines */\n"
                "    string url = \"http://x\"; /* a */ int b;\n    string s = \"/* not a comment\";\n    char c = '\"'; // \"\n}\n")
        for text in (code, code.replace("\n", "\r\n"), "\ufeff" + code):
            with self.subTest(text=text[:12]):
                self.assertEqual(6, self.count({"A.cs": text}))
        self.assertEqual(4, self.count({"A.cs": 'var sql = """\n    -- // kept\n\n    select 1 /* kept */\n    """;\n'}))
        self.assertEqual(2, self.count({"A.cs": 'var p = @"C:\\x\\"; // gone\nvar q = $@"a""//b"; // gone\n'}))

    def test_tests_generated_code_and_build_output_are_left_out(self):
        self.assertEqual(1, self.count({
            "App/App.csproj": "<Project/>", "App/A.cs": "a\n", "App/obj/Debug/App.AssemblyInfo.cs": "a\n", "App/bin/x.cs": "a\n",
            "App/Migrations/Snapshot.Designer.cs": "a\n", "App/Regex.g.cs": "a\n", "App/ATests.cs": "a\n",
            "tests/Helper.cs": "a\n", "App.IntegrationTests/Fixture.cs": "a\n", "README.md": "a\n",
            # A test project under a name that doesn't say so
            "Checks/Checks.csproj": '<PackageReference Include="Microsoft.NET.Test.Sdk" />', "Checks/Deep/Fake.cs": "a\n"}))

    def test_production_code_with_test_in_a_name_is_counted(self):
        self.assertEqual(3, self.count({"App/LabTest.cs": "a\n", "App/TestResults/Reader.cs": "a\n", "App.Contest/B.cs": "a\n"}))

    def test_arabic_text_in_another_encoding_doesnt_stop_the_report(self):
        self.assertEqual(1, self.count({"A.cs": 'var a = "موعد"; // تعليق\n// تعليق\n'}, encoding="cp1256"))


class SuiteReport(unittest.TestCase):
    def result(self, fixed_runs, turns=40):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ws = Workspace(tmp.name)
        for n, outcomes in enumerate(fixed_runs, start=1):
            ws.kept("fx-a", n, usage(turns, 9.0, 20000))
            ws.graded("fx-a", f"with-proven-{n}", True, outcomes)
        return suite.collect(SUITE, ws.runs, ws.results, evals=ws.evals)

    def test_report_without_baseline_says_how_to_make_one(self):
        text, failures = suite.report(self.result([{"K01": True, "K02": True, "R1": True}]))
        self.assertIn("No baseline yet", text)
        self.assertEqual(failures, [])

    def test_report_same_or_better_passes_and_shows_before_after(self):
        before = self.result([{"K01": True, "K02": False, "R1": True}] * 2, turns=60)
        after = self.result([{"K01": True, "K02": True, "R1": True}] * 2, turns=40)
        text, failures = suite.report(after, before)
        self.assertEqual(failures, [])
        self.assertIn("60 → 40", text)
        self.assertIn("1.0 → 2.0 / 2", text)

    def test_report_case_that_got_worse_fails(self):
        before = self.result([{"K01": True, "K02": True, "R1": True}] * 2)
        after = self.result([{"K01": True, "K02": True, "R1": True}, {"K01": True, "K02": True, "R1": False}])
        text, failures = suite.report(after, before)
        self.assertTrue(any("fx-a with-proven R1" in f for f in failures), failures)
        self.assertIn("**worse:**", text)

    def test_report_fewer_runs_than_baseline_fails(self):
        before = self.result([{"K01": True, "K02": True, "R1": True}] * 2)
        after = self.result([{"K01": True, "K02": True, "R1": True}])
        _, failures = suite.report(after, before)
        self.assertTrue(any("1 runs, the baseline has 2" in f for f in failures), failures)

    def test_main_report_exit_code_follows_gate(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        before, after = pathlib.Path(tmp.name) / "b.json", pathlib.Path(tmp.name) / "a.json"
        before.write_text(json.dumps(self.result([{"K01": True, "K02": True, "R1": True}])))
        after.write_text(json.dumps(self.result([{"K01": False, "K02": True, "R1": True}])))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(suite.main(["report", str(after), str(before)]), 1)
            self.assertEqual(suite.main(["report", str(before), str(before)]), 0)

    def test_report_fixture_whose_runs_all_vanished_fails(self):
        before = self.result([{"K01": True, "K02": True, "R1": True}])
        after = self.result([])
        _, failures = suite.report(after, before)
        self.assertTrue(any("fx-a" in f and "0 runs" in f for f in failures), failures)


class SuiteNoise(unittest.TestCase):
    def result(self, outcomes_per_run, ref="a" * 40):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ws = Workspace(tmp.name)
        for n, outcomes in enumerate(outcomes_per_run, start=1):
            ws.kept("fx-a", n, usage(40, 9.0, 20000))
            (ws.runs / f"suite-fx-a-{n}" / "ref.txt").write_text(ref + "\n")
            ws.graded("fx-a", f"with-proven-{n}", True, outcomes)
        return suite.collect(SUITE, ws.runs, ws.results, evals=ws.evals)

    def test_collect_records_the_commit_the_runs_installed(self):
        self.assertEqual(self.result([{"K01": True, "K02": True, "R1": True}])["refs"], ["a" * 40])

    def test_noise_same_commit_twice_gives_each_fixtures_floor(self):
        # Given two results of the suite at one commit, where K02 passed 2 of 2 runs, then 1 of 2
        first = self.result([{"K01": True, "K02": True, "R1": True}] * 2)
        second = self.result([{"K01": True, "K02": True, "R1": True}, {"K01": True, "K02": False, "R1": True}])
        # Then the floor for that fixture is the 0.5 difference, and the case is named
        text, refusals = suite.noise(first, second)
        self.assertEqual(refusals, [])
        self.assertIn("| fx-a | 2 and 2 | 0.50 | K02 (1.00, 0.50) |", text)

    def test_noise_identical_results_have_a_zero_floor(self):
        same = self.result([{"K01": True, "K02": True, "R1": True}] * 2)
        self.assertIn("| fx-a | 2 and 2 | 0.00 | none |", suite.noise(same, same)[0])

    def test_noise_two_commits_are_refused(self):
        first = self.result([{"K01": True, "K02": True, "R1": True}], ref="a" * 40)
        second = self.result([{"K01": True, "K02": True, "R1": True}], ref="b" * 40)
        _, refusals = suite.noise(first, second)
        self.assertTrue(any("different commits" in r for r in refusals), refusals)

    def test_noise_runs_on_mixed_commits_are_refused(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ws = Workspace(tmp.name)
        for n, ref in ((1, "a" * 40), (2, "b" * 40)):
            ws.kept("fx-a", n, usage(40, 9.0, 20000))
            (ws.runs / f"suite-fx-a-{n}" / "ref.txt").write_text(ref)
        mixed = suite.collect(SUITE, ws.runs, ws.results, evals=ws.evals)
        _, refusals = suite.noise(mixed, mixed)
        self.assertTrue(any("installed 2 commits" in r for r in refusals), refusals)

    def test_noise_a_fixture_without_runs_says_it_cant_measure(self):
        first = self.result([{"K01": True, "K02": True, "R1": True}])
        self.assertIn("| fx-b | 0 and 0 | can't measure", suite.noise(first, first)[0])

    def test_main_noise_exit_code_is_2_on_a_refusal(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        a, b = pathlib.Path(tmp.name) / "a.json", pathlib.Path(tmp.name) / "b.json"
        a.write_text(json.dumps(self.result([{"K01": True, "K02": True, "R1": True}], ref="a" * 40)))
        b.write_text(json.dumps(self.result([{"K01": True, "K02": True, "R1": True}], ref="b" * 40)))
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(suite.main(["noise", str(a), str(b)]), 2)
            self.assertEqual(suite.main(["noise", str(a), str(a)]), 0)


class WithoutProven(unittest.TestCase):
    """The same round with a second arm: the model alone, no harness. What did the harness change?"""

    GOOD, BAD = {"K01": True, "K02": True, "R1": True}, {"K01": True, "K02": False, "R1": True}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = Workspace(self.tmp.name)

    def ran(self, arm, fx, n, outcomes, cost=9.0, proof=True, ref="a" * 40):
        prefix = "suite" if arm == "with-proven" else arm
        d = self.ws.runs / f"{prefix}-{fx}-{n}"
        d.mkdir(parents=True)
        (d / "usage.json").write_text(json.dumps(usage(40, cost, 20000)))
        (d / "stderr.txt").write_text("")
        (d / "ref.txt").write_text(ref)
        (d / "loaded.json").write_text(json.dumps(record(arm=arm) if proof is True else proof))
        self.ws.graded(fx, f"{arm}-{n}", True, outcomes)

    def collect(self, arm=None):
        return suite.collect(SUITE, self.ws.runs, self.ws.results, evals=self.ws.evals, arm=arm)

    def round(self, with_a, without_a):
        for fx, more in (("fx-a", (with_a, without_a)), ("fx-b", ([self.GOOD] * 2, [self.GOOD] * 2))):
            for arm, runs, cost in (("with-proven", more[0], 9.0), ("no-rules", more[1], 2.5)):
                for n, outcomes in enumerate(runs, 1):
                    self.ran(arm, fx, n, outcomes, cost)
        return self.collect(), self.collect("no-rules")

    def test_the_second_arm_is_in_the_same_round_and_takes_turns(self):
        both = suite.plan(SUITE, "1", ["with-proven", "no-rules"])
        self.assertEqual([("fx-a", "with-proven", "suite-fx-a-1"), ("fx-a", "no-rules", "no-rules-fx-a-1"),
                          ("fx-b", "with-proven", "suite-fx-b-1"), ("fx-b", "no-rules", "no-rules-fx-b-1")],
                         [(r["fixture"], r["arm"], r["keep"]) for r in both])

    def test_a_suite_run_the_usual_way_costs_what_it_did(self):
        self.assertEqual(4, len(suite.plan(SUITE)))
        self.assertEqual({"with-proven"}, {r["arm"] for r in suite.plan(SUITE)})

    def test_each_arm_is_collected_on_its_own(self):
        with_, without = self.round([self.GOOD] * 2, [self.BAD] * 2)
        self.assertEqual(("with-proven", "no-rules"), (with_["arm"], without["arm"]))
        self.assertEqual((2, 0), (with_["fixtures"]["fx-a"]["scores"]["arms"]["with-proven"]["passes"]["K02"],
                                  without["fixtures"]["fx-a"]["scores"]["arms"]["no-rules"]["passes"]["K02"]))

    def test_story_what_got_better_and_what_got_worse_with_proven(self):
        # Given a round where the harness fixes K02 and breaks K01 in one run of two
        with_, without = self.round([self.GOOD, {**self.GOOD, "K01": False}], [self.BAD] * 2)
        text, refusals = suite.versus(with_, without)
        # Then the table counts both, names the cases, and shows what each arm cost
        self.assertEqual([], refusals)
        self.assertIn("| fx-a | 2 and 2 | 1: K02 (0.00 → 1.00) | 1: K01 (1.00 → 0.50) | not measured | $2.50 → $9.00 |", text)
        self.assertIn("| fx-b | 2 and 2 | 0 | 0 | not measured |", text)
        self.assertIn("**All fixtures: 1 better, 1 worse.**", text)
        self.assertIn("No noise floor was given", text)

    def test_story_a_difference_the_noise_explains_isnt_counted(self):
        with_, without = self.round([self.GOOD, {**self.GOOD, "K01": False}], [self.BAD] * 2)
        noisy = json.loads(json.dumps(with_))
        noisy["fixtures"]["fx-a"]["scores"]["arms"]["with-proven"]["passes"]["K01"] = 2
        text, _ = suite.versus(with_, without, with_, noisy)
        self.assertIn("| fx-a | 2 and 2 | 1: K02 (0.00 → 1.00) | 0 | 0.50: K01 (1.00 → 0.50) |", text)
        self.assertIn("**All fixtures: 1 better, 0 worse, 1 within the noise.**", text)
        self.assertNotIn("No noise floor was given", text)

    def test_what_cant_be_compared_is_refused(self):
        with_, without = self.round([self.GOOD] * 2, [self.BAD] * 2)
        self.assertIn("different suite: EVX and EV2", suite.versus(with_, {**without, "suite": "EV2"})[1])
        self.assertIn("both results are with-proven", suite.versus(with_, with_)[1])
        self.assertIn("different commits", " ".join(suite.versus(with_, {**without, "refs": ["b" * 40]})[1]))
        self.assertIn("the noise floor", " ".join(suite.versus(with_, without, with_, {**with_, "refs": ["b" * 40]})[1]))

    def test_a_run_of_the_model_alone_that_loaded_proven_is_refused(self):
        self.ran("with-proven", "fx-a", 1, self.GOOD)
        self.ran("no-rules", "fx-a", 1, self.GOOD, proof=record())
        self.assertIn("fx-a run 1", " ".join(suite.versus(self.collect(), self.collect("no-rules"))[1]))

    def test_an_arm_with_no_runs_says_so(self):
        self.ran("with-proven", "fx-a", 1, self.GOOD)
        self.ran("no-rules", "fx-b", 1, self.GOOD)
        self.assertIn("| fx-a | 1 and 0 | can't compare: an arm has no runs |", suite.versus(self.collect(), self.collect("no-rules"))[0])

    def test_main_prints_it_and_never_fails_a_worse_case(self):
        with_, without = self.round([self.BAD] * 2, [self.GOOD] * 2)
        paths = []
        for name, result in (("w", with_), ("n", without)):
            paths.append(pathlib.Path(self.tmp.name) / f"{name}.json")
            paths[-1].write_text(json.dumps(result))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(0, suite.main(["versus", *map(str, paths)]))
            self.assertEqual(2, suite.main(["versus", str(paths[0]), str(paths[0])]))
            self.assertEqual(2, suite.main(["versus", *map(str, paths), str(paths[0])]))
        self.assertIn("0 better, 1 worse", out.getvalue())

    def test_the_workflow_runs_the_second_arm_only_when_asked(self):
        text = (suite.EVALS.parent.parent / ".github" / "workflows" / "eval-suite.yml").read_text(encoding="utf-8")
        self.assertIn("default: with-proven", text)
        self.assertRegex(text, r'if \[ "\$ARMS" = "with-proven no-rules" \]; then\n.*"\$tool" versus')


if __name__ == "__main__":
    unittest.main()
