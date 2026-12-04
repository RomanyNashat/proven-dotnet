"""changed.py: whether a workflow's jobs run, from the files a push or PR changed (instead of `paths:`,
which leaves a required check waiting forever when it skips the whole workflow)."""
import subprocess
import sys
import tempfile
import shutil
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "ci" / "changed.py"
PATTERNS = [".claude/skills/**", "tests/evals/fix-*/**", "tests/Directory.Packages.props"]


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


class Changed(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="changed "))
        self.addCleanup(shutil.rmtree, self.repo, True)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        self.commit("README.md")
        self.base = git(self.repo, "rev-parse", "HEAD")

    def commit(self, path):
        f = self.repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f"{path}\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", path)

    def run_for(self, event="pull_request", base=None):
        done = subprocess.run([sys.executable, str(SCRIPT), "--event", event, "--base", self.base if base is None else base,
                               "--", *PATTERNS], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(0, done.returncode, done.stderr)
        return done.stdout.strip()

    def test_a_change_under_a_pattern_runs_the_jobs(self):
        self.commit(".claude/skills/outbox/SKILL.md")
        self.assertEqual("run=true", self.run_for())

    def test_a_star_stays_within_one_folder_and_two_stars_go_deeper(self):
        self.commit("tests/evals/fix-labs/runs/a/b.cs")
        self.assertEqual("run=true", self.run_for())

    def test_a_change_elsewhere_skips_them(self):
        self.commit("docs/notes.md")
        self.commit("tests/evals/story-check/x.md")
        self.assertEqual("run=false", self.run_for())

    def test_an_exact_file_matches_only_itself(self):
        self.commit("tests/Directory.Packages.props.bak")
        self.assertEqual("run=false", self.run_for())
        self.commit("tests/Directory.Packages.props")
        self.assertEqual("run=true", self.run_for())

    def test_a_manual_or_scheduled_run_always_runs(self):
        for event in ("workflow_dispatch", "schedule"):
            self.assertEqual("run=true", self.run_for(event), event)

    def test_production_a_push_that_creates_the_branch_has_no_base_and_runs(self):
        self.assertEqual("run=true", self.run_for("push", "0" * 40))
        self.assertEqual("run=true", self.run_for("push", ""))

    def test_production_a_base_git_doesnt_have_runs_rather_than_skips(self):
        self.assertEqual("run=true", self.run_for("push", "1" * 40))


if __name__ == "__main__":
    unittest.main()
