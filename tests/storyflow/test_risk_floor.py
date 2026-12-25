"""The risk floor: a story's risk follows the files its branch touches, raised on its own, lowered only by the developer."""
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

    def test_the_session_never_lowers_the_risk_by_itself(self):
        self.ledger("risk", "PROJ-123", "high", "--why", "touches the refunds")
        refused = self.ledger("risk", "PROJ-123", "normal", "--why", "it's small", ok=False)
        self.assertNotEqual(0, refused.returncode)
        self.assertIn("only the developer lowers a risk", refused.stderr)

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


class FloorItself(unittest.TestCase):
    """risk_floor.py on its own: which base it compares with, and what counts as changed."""

    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="floor itself "))
        self.addCleanup(shutil.rmtree, self.repo, True)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        self.commit("src/Visits/VisitList.cs")

    def write(self, path, text=None):
        # Each file's own content: identical files would be read by git as one file renamed.
        f = self.repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text or f"class {Path(path).stem} {{ }}\n", encoding="utf-8")

    def commit(self, path):
        self.write(path)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", path)

    def floor(self, *args):
        done = subprocess.run([sys.executable, str(SCRIPTS / "risk_floor.py"), "--repo", str(self.repo), *args],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, done.returncode, done.stderr)
        return done.stdout.strip()

    def test_a_committed_change_on_the_branch_counts_against_main_found_by_itself(self):
        git(self.repo, "switch", "-q", "-c", "feature/PROJ-1/x")
        self.commit("src/Payments/RefundService.cs")
        self.assertEqual({"risk": "high", "files": ["src/Payments/RefundService.cs"], "base": "main"},
                         json.loads(self.floor("--json")))

    def test_what_main_had_before_the_branch_or_got_after_it_doesnt_count(self):
        self.commit("src/Payments/Old.cs")
        git(self.repo, "switch", "-q", "-c", "feature/PROJ-1/x")
        self.commit("src/Visits/Next.cs")
        git(self.repo, "switch", "-q", "main")
        self.commit("src/Payments/Later.cs")
        git(self.repo, "switch", "-q", "feature/PROJ-1/x")
        self.assertEqual("normal: nothing on a high-risk path since main", self.floor())

    def test_a_base_given_by_hand_wins_over_the_one_found(self):
        git(self.repo, "switch", "-q", "-c", "release")
        self.commit("src/Payments/RefundService.cs")
        git(self.repo, "switch", "-q", "-c", "feature/PROJ-1/x")
        self.assertEqual("high: src/Payments/RefundService.cs", self.floor())
        self.assertEqual("normal: nothing on a high-risk path since release", self.floor("--base", "release"))

    def test_on_main_with_no_other_base_an_edit_not_yet_committed_counts(self):
        self.write("src/Payments/RefundService.cs")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "refunds")
        self.write("src/Payments/RefundService.cs", "class X { int y; }\n")
        self.assertEqual("high: src/Payments/RefundService.cs", self.floor())

    def test_on_main_with_nothing_changed_it_says_since_the_last_commit(self):
        self.assertEqual("normal: nothing on a high-risk path since the last commit", self.floor())

    def test_a_sql_file_or_a_harness_file(self):
        git(self.repo, "switch", "-q", "-c", "feature/PROJ-1/x")
        self.write("db/V12__add_column.SQL")
        self.write(".claude/skills/payments/SKILL.md")
        self.assertEqual("high: db/V12__add_column.SQL", self.floor())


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
