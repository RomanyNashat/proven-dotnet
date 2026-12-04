"""The risk floor: a story's risk follows the files its branch touches, raised by hand, never lowered."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "story-flow" / "scripts"


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


class RiskFloor(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="risk floor "))
        self.addCleanup(shutil.rmtree, self.repo, True)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        (self.repo / "src" / "Visits").mkdir(parents=True)
        (self.repo / "src" / "Visits" / "VisitList.cs").write_text("class VisitList { }\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "start")
        git(self.repo, "switch", "-q", "-c", "feature/PROJ-123/cancel")
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        self.ledger("step", "PROJ-123", "story-check")
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint")
        self.ledger("step", "PROJ-123", "qa-engineer")
        self.ledger("stage", "PROJ-123", "build", "--decision", "build it")
        self.ledger("task", "PROJ-123", "add", "T1", "cancel", "--criteria", "AC1")

    def ledger(self, *args, ok=True):
        done = subprocess.run([sys.executable, str(SCRIPTS / "ledger.py"), "--repo", str(self.repo), *args],
                              capture_output=True, text=True, encoding="utf-8")
        if ok:
            self.assertEqual(0, done.returncode, done.stderr)
        return done

    def next(self):
        done = subprocess.run([sys.executable, str(SCRIPTS / "next_step.py"), "--repo", str(self.repo), "PROJ-123",
                               "--json", "--base", "main"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def touch(self, path):
        f = self.repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("class X { }\n", encoding="utf-8")

    def test_story_a_normal_story_whose_branch_touches_payments_becomes_high_and_adversary_runs(self):
        # Given a normal-risk story, and a build that reaches into the refund code
        self.touch("src/Payments/RefundService.cs")
        # When the session asks for the next step
        raise_it = self.next()
        # Then it is told to raise the risk, naming the file, before anything else
        self.assertEqual("record", raise_it["action"])
        self.assertIn("ledger.py risk PROJ-123 high", raise_it["command"])
        self.assertIn("src/Payments/RefundService.cs", raise_it["why"])
        self.assertIn({"subject": "PROJ-123: Raise the risk to high: the change touches a high-risk path",
                       "activeForm": "Raising the risk", "status": "in_progress"}, raise_it["todos"])
        self.ledger("risk", "PROJ-123", "high", "--why", "touches src/Payments/RefundService.cs")
        # And the abuse cases are written before the next task
        self.assertEqual(["adversary"], self.next()["agents"])
        self.ledger("step", "PROJ-123", "adversary")
        after = self.next()
        self.assertEqual(["tdd-guide"], after["agents"])
        abuse = [t for t in after["todos"] if "Abuse cases" in t["subject"]]
        self.assertEqual(["completed"], [t["status"] for t in abuse])
        self.assertIn("risk raised in build: touches src/Payments/RefundService.cs",
                      self.ledger("show", "PROJ-123").stdout)

    def test_the_risk_is_never_lowered(self):
        self.ledger("risk", "PROJ-123", "high", "--why", "touches the refunds")
        refused = self.ledger("risk", "PROJ-123", "normal", "--why", "it's small", ok=False)
        self.assertNotEqual(0, refused.returncode)
        self.assertIn("never lowered", refused.stderr)

    def test_a_raise_takes_the_default_build_style_to_normal(self):
        self.ledger("risk", "PROJ-123", "high", "--why", "touches the refunds")
        shown = json.loads(self.ledger("show", "PROJ-123", "--json").stdout)
        self.assertEqual("normal", shown["style"]["style"])

    def test_a_branch_that_touches_nothing_risky_keeps_its_risk(self):
        self.touch("src/Visits/VisitList.cs")
        self.assertEqual(["tdd-guide"], self.next()["agents"])

    def test_a_test_file_with_a_risky_name_does_not_raise_it(self):
        self.touch("tests/Payments.Tests/RefundServiceTests.cs")
        self.assertEqual(["tdd-guide"], self.next()["agents"])

    def test_the_repos_own_list_adds_paths(self):
        (self.repo / ".claude").mkdir(exist_ok=True)
        (self.repo / ".claude" / "high-risk-paths.txt").write_text("# vitals hold patient readings\nVitals/\n", encoding="utf-8")
        self.touch("src/Vitals/Reading.cs")
        self.assertEqual("record", self.next()["action"])


class InstalledList(unittest.TestCase):
    """The harness's own list, `high-risk-paths.txt` beside its skills (~/.claude when installed), so a team
    layer can ship the words of its domain to every repo."""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="harness home "))
        self.addCleanup(shutil.rmtree, self.home, True)
        shutil.copytree(SCRIPTS, self.home / ".claude" / "skills" / "story-flow" / "scripts")
        self.repo = self.home / "service"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        f = self.repo / "src" / "Vitals" / "Reading.cs"
        f.parent.mkdir(parents=True)
        f.write_text("class Reading { }\n", encoding="utf-8")

    def floor(self):
        script = self.home / ".claude" / "skills" / "story-flow" / "scripts" / "risk_floor.py"
        done = subprocess.run([sys.executable, str(script), "--repo", str(self.repo), "--json"],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def test_the_installed_harness_list_raises_a_path_in_any_repo(self):
        (self.home / ".claude" / "high-risk-paths.txt").write_text("# patient readings\nvitals/\n", encoding="utf-8")
        self.assertEqual(("high", ["src/Vitals/Reading.cs"]), (self.floor()["risk"], self.floor()["files"]))

    def test_a_layers_list_in_its_own_folder_raises_it_too(self):
        layer = self.home / ".claude" / "proven-team"
        layer.mkdir()
        (layer / "high-risk-paths.txt").write_text("Vitals/\n", encoding="utf-8")
        self.assertEqual("high", self.floor()["risk"])

    def test_without_the_list_the_same_path_is_normal(self):
        self.assertEqual("normal", self.floor()["risk"])


if __name__ == "__main__":
    unittest.main()
