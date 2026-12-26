"""The arm between the two: the rules alone, with no skills, agents, commands or hooks.

The workflow's grading and result steps are run in bash as the workflow holds them, on made-up runs. `docker` is a
stand-in that writes what grade-one.sh would, so nothing here starts Claude Code, a container or a build.
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import suite  # noqa: E402
from test_loaded import record  # noqa: E402
from test_suite import SUITE, Workspace, usage  # noqa: E402

WORKFLOW = suite.EVALS.parents[1] / ".github" / "workflows" / "eval-suite.yml"
EV1 = suite.EVALS / "suites" / "ev1.json"
DOCKER = r'''#!{python}
import json, pathlib, sys
src, name, results = sys.argv[-3:]
fixture = pathlib.Path(results).name
manifest = json.loads(pathlib.Path("tests/evals", fixture, "fixture.json").read_text())
assert name == "original" or (pathlib.Path(src) / manifest["service"]).is_dir(), src
out = pathlib.Path("results", fixture, name)
out.mkdir(parents=True)
out.joinpath("build.txt").write_text("pass")
rows = ""
for key in manifest["findings"] + manifest["regressions"]:
    ok = name != "original" or key in manifest["regressions"]
    if key in manifest.get("files", {{}}):
        out.joinpath(manifest["files"][key]).write_text("pass" if ok else "fail")
    else:
        rows += f'<UnitTestResult testName="T.{{key}}_x" outcome="{{"Passed" if ok else "Failed"}}" />'
out.joinpath("main.trx").write_text(
    '<TestRun xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010"><Results>' + rows + "</Results></TestRun>")
'''


def step(name):
    text = WORKFLOW.read_text(encoding="utf-8").split(f"- name: {name}\n", 1)[1].split("run: |\n", 1)[1].split("\n      - ", 1)[0]
    return "\n".join(line[10:] for line in text.splitlines())


class ThePlan(unittest.TestCase):
    def test_one_run_of_the_rules_alone_is_four_runs_of_it_and_nothing_else(self):
        runs = suite.plan(suite.load(EV1), "1", ["rules-only"])
        self.assertEqual(["rules-only-fix-abuse-1", "rules-only-fix-labs-1", "rules-only-fix-qa-1", "rules-only-fix-upgrade-1"],
                         sorted(r["keep"] for r in runs))
        self.assertEqual({"rules-only"}, {r["arm"] for r in runs})


@unittest.skipIf(os.name == "nt" or shutil.which("bash") is None, "the workflow's steps run in bash on Linux")
class TheWorkflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = pathlib.Path(tmp.name)

    def round(self, arms):
        """A round of one run each, through the workflow's grading and result steps. Gives the summary it writes."""
        work = self.work / arms.replace(" ", "+")
        (work / "tests").mkdir(parents=True)
        (work / "tests" / "evals").symlink_to(suite.EVALS, target_is_directory=True)
        (work / "bin").mkdir()
        (work / "bin" / "docker").write_text(DOCKER.format(python=sys.executable))
        (work / "bin" / "docker").chmod(0o755)
        for run in suite.plan(suite.load(EV1), "1", arms.split()):
            kept = work / "runs" / run["keep"]
            service = suite.load(suite.EVALS / run["fixture"] / "fixture.json")["service"]
            (kept / service).mkdir(parents=True)
            (kept / service / "A.cs").write_text("class A;")
            (kept / "usage.json").write_text(json.dumps(usage(40, 3.5, 20000)))
            (kept / "ref.txt").write_text("a" * 40)
            (kept / "loaded.json").write_text(json.dumps(record(arm=run["arm"])))
        env = {"PATH": f"{work / 'bin'}:{os.environ['PATH']}", "RUNNER_TEMP": str(work), "GITHUB_STEP_SUMMARY": str(work / "summary.md"),
               "SUITE": "ev1", "ARMS": arms, "EVAL_PG": "none"}
        for name in ("Grade each fixture's original and runs", "The result, beside the baseline"):
            ended = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", step(name)], cwd=work, env=env, capture_output=True, text=True)
            self.assertEqual(0, ended.returncode, ended.stdout + ended.stderr)
        return work, (work / "summary.md").read_text(encoding="utf-8")

    def test_story_a_round_of_the_rules_alone_is_graded_and_reported_as_that_arm(self):
        # Given a round of rules-only runs that each fixed everything, when the workflow grades and reports it
        work, text = self.round("rules-only")
        # Then every run is found, scored as rules-only, and written to its own file
        self.assertEqual(["ev1-rules-only-result.json"], [p.name for p in work.glob("*-result.json")])
        result = suite.load(work / "ev1-rules-only-result.json")
        self.assertEqual("rules-only", result["arm"])
        for name, fx in result["fixtures"].items():
            self.assertEqual([1, 1], [fx["scores"]["arms"]["rules-only"][k] for k in ("runs", "built")], name)
            self.assertEqual([], fx["runs"]["1"]["tags"], name)
            self.assertTrue((work / "results" / name / "rules-only-1").is_dir(), name)
        self.assertEqual(["## EV1: rules-only"], [line for line in text.splitlines() if line.startswith("## ")])
        self.assertNotIn("baseline", text)

    def test_the_other_choices_grade_and_write_what_they_did(self):
        for arms, files, heads in (
                ("with-proven", {"ev1-result.json": "with-proven"}, ["## EV1: with-proven"]),
                ("no-rules", {"ev1-no-rules-result.json": "no-rules"}, ["## EV1: no-rules"]),
                ("with-proven no-rules", {"ev1-result.json": "with-proven", "ev1-no-rules-result.json": "no-rules"},
                 ["## EV1: with-proven", "## EV1: with-proven against no-rules"])):
            with self.subTest(arms=arms):
                work, text = self.round(arms)
                self.assertEqual(files, {p.name: suite.load(p)["arm"] for p in work.glob("*-result.json")})
                for name, arm in files.items():
                    for fx in suite.load(work / name)["fixtures"].values():
                        self.assertEqual(1, fx["scores"]["arms"][arm]["runs"])
                self.assertEqual(heads, [line for line in text.splitlines() if line.startswith("## ")])

    def test_the_result_is_kept_with_the_others(self):
        upload = WORKFLOW.read_text(encoding="utf-8").split("name: suite-result\n", 1)[1]
        kept = re.findall(r"inputs\.suite \}\}(\S+)", upload)
        self.assertEqual(["-result.json", "-no-rules-result.json", "-rules-only-result.json"], kept)


class NeverTheBaseline(unittest.TestCase):
    MODEL_ALONE = "This is the model alone. Set it beside the harness's own result with `suite.py versus`."

    def full(self, arm):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ws = Workspace(tmp.name)
        for fx in SUITE["fixtures"]:
            for n in (1, 2):
                d = ws.runs / f"{'suite' if arm == 'with-proven' else arm}-{fx}-{n}"
                d.mkdir(parents=True)
                (d / "usage.json").write_text(json.dumps(usage(40, 3.5, 20000)))
                (d / "ref.txt").write_text("a" * 40)
                (d / "loaded.json").write_text(json.dumps(record(arm=arm)))
                ws.graded(fx, f"{arm}-{n}", True, {"K01": True, "K02": True, "R1": True})
        return suite.collect(SUITE, ws.runs, ws.results, evals=ws.evals, arm=arm)

    def test_only_the_suites_own_arm_is_offered(self):
        self.assertIn("commit this result as the suite's baseline", suite.report(self.full("with-proven"))[0])
        self.assertTrue(suite.report(self.full("no-rules"))[0].endswith("\n" + self.MODEL_ALONE))
        text = suite.report(self.full("rules-only"))[0]
        self.assertNotIn("baseline", text)
        self.assertTrue(text.endswith("\nThis is the rules-only arm. Set it beside the harness's own result with `suite.py versus`."), text)

    def test_the_own_arm_is_the_one_the_suite_names(self):
        # Given a suite measured on the rules alone
        result = {arm: self.full(arm) for arm in ("with-proven", "rules-only")}
        with tempfile.TemporaryDirectory() as tmp:
            (pathlib.Path(tmp) / "suites").mkdir()
            (pathlib.Path(tmp) / "suites" / "evx.json").write_text(json.dumps({**SUITE, "arm": "rules-only"}))
            # A baseline kept beside the suites is a result, not a suite
            (pathlib.Path(tmp) / "suites" / "evx-baseline.json").write_text(json.dumps(result["with-proven"]))
            with mock.patch.object(suite, "EVALS", pathlib.Path(tmp)):
                self.assertIn("commit this result as the suite's baseline", suite.report(result["rules-only"])[0])
                self.assertNotIn("baseline", suite.report(result["with-proven"])[0])


if __name__ == "__main__":
    unittest.main()
