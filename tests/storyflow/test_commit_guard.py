"""No commit while one of a story's agents is still working: in the laptop trial the developer committed
everything while tdd-guide was mid-rework, and the commit took its half-done work and a red test.

`ledger.py agent KEY start|done NAME` marks an agent at work; `ledger.py start` writes a pre-commit hook
(in the repo's own .git/hooks, never shared) that refuses a commit while a mark is fresh."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / ".claude/skills/story-flow/scripts"
sys.path.insert(0, str(SCRIPTS))
import commit_guard  # noqa: E402


def git(repo, *args, ok=True):
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=repo,
                          capture_output=True, text=True, encoding="utf-8")
    if ok:
        assert done.returncode == 0, done.stdout + done.stderr
    return done


class CommitGuard(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="commit guard "))
        self.addCleanup(shutil.rmtree, self.repo, True)
        git(self.repo, "init", "-q", "-b", "main")

    def ledger(self, *args):
        done = subprocess.run([sys.executable, str(SCRIPTS / "ledger.py"), "--repo", str(self.repo), *args],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return done

    def commit(self, name="Visit.cs"):
        (self.repo / name).write_text(f"// {time.time()}\n", encoding="utf-8")
        git(self.repo, "add", name)
        return git(self.repo, "commit", "-q", "-m", "work", ok=False)

    def commits(self):
        return git(self.repo, "rev-list", "--all", "--count").stdout.strip()

    def test_story_a_commit_while_tdd_guide_is_working_is_refused(self):
        # Given a story whose T1 went back to tdd-guide, still working in the background
        self.ledger("start", "DEMO-1", "--title", "Move an appointment")
        self.ledger("agent", "DEMO-1", "start", "tdd-guide", "--task", "T1")
        # When the developer commits everything
        done = self.commit()
        # Then the commit is refused, says who is still working, and nothing is committed
        self.assertNotEqual(0, done.returncode)
        self.assertIn("tdd-guide", done.stderr)
        self.assertIn("DEMO-1", done.stderr)
        self.assertIn("--no-verify", done.stderr)
        self.assertEqual("0", git(self.repo, "rev-list", "--all", "--count", ok=False).stdout.strip() or "0")

    def test_once_the_agent_is_done_the_commit_goes_through(self):
        self.ledger("start", "DEMO-1", "--title", "Move an appointment")
        self.ledger("agent", "DEMO-1", "start", "tdd-guide", "--task", "T1")
        self.ledger("agent", "DEMO-1", "done", "tdd-guide")
        self.assertEqual(0, self.commit().returncode)

    def test_with_no_agent_at_work_a_commit_goes_through(self):
        self.ledger("start", "DEMO-1", "--title", "Move an appointment")
        self.assertEqual(0, self.commit().returncode)

    def test_one_of_three_reviewers_still_working_still_refuses(self):
        self.ledger("start", "DEMO-1", "--title", "Move an appointment")
        for agent in ("code-reviewer", "security-reviewer", "dba-reviewer"):
            self.ledger("agent", "DEMO-1", "start", agent)
        self.ledger("agent", "DEMO-1", "done", "code-reviewer")
        self.ledger("agent", "DEMO-1", "done", "security-reviewer")
        done = self.commit()
        self.assertNotEqual(0, done.returncode)
        self.assertIn("dba-reviewer", done.stderr)

    def test_a_mark_left_from_hours_ago_doesnt_block(self):
        # A session that died never says done: after three hours the mark no longer stops a commit.
        self.ledger("start", "DEMO-1", "--title", "Move an appointment")
        self.ledger("agent", "DEMO-1", "start", "tdd-guide", "--task", "T1")
        mark = self.repo / ".claude" / "story" / "DEMO-1" / "running" / "tdd-guide"
        old = time.time() - 4 * 3600
        os.utime(mark, (old, old))
        self.assertEqual(0, self.commit().returncode)

    def test_a_mark_counts_for_three_hours_and_no_more(self):
        self.ledger("start", "DEMO-1", "--title", "Move an appointment")
        self.ledger("agent", "DEMO-1", "start", "tdd-guide")
        made = (self.repo / ".claude" / "story" / "DEMO-1" / "running" / "tdd-guide").stat().st_mtime
        self.assertEqual(1, len(commit_guard.at_work(self.repo, made + 3 * 3600 - 0.5)))
        self.assertEqual([], commit_guard.at_work(self.repo, made + 3 * 3600))

    def test_start_says_it_wrote_the_hook(self):
        done = self.ledger("start", "DEMO-1", "--title", "Move an appointment")
        self.assertIn("pre-commit", done.stdout)

    def test_a_repo_with_its_own_pre_commit_hook_keeps_it(self):
        hook = self.repo / ".git" / "hooks" / "pre-commit"
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text("#!/bin/sh\necho team hook\n", encoding="utf-8")
        done = self.ledger("start", "DEMO-1", "--title", "Move an appointment")
        self.assertEqual("#!/bin/sh\necho team hook\n", hook.read_text(encoding="utf-8"))
        self.assertIn("own pre-commit hook", done.stdout)

    def test_a_repo_with_a_shared_hooks_folder_gets_nothing_written_in_it(self):
        (self.repo / ".husky").mkdir()
        git(self.repo, "config", "core.hooksPath", ".husky")
        done = self.ledger("start", "DEMO-1", "--title", "Move an appointment")
        self.assertEqual([], list((self.repo / ".husky").iterdir()))
        self.assertIn("core.hooksPath", done.stdout)

    def test_a_second_story_rewrites_its_own_hook_once(self):
        self.ledger("start", "DEMO-1", "--title", "Move an appointment")
        hook = (self.repo / ".git" / "hooks" / "pre-commit").read_text(encoding="utf-8")
        done = self.ledger("start", "DEMO-2", "--title", "Cancel window")
        self.assertIn("hook in place", done.stdout)
        self.assertEqual(hook, (self.repo / ".git" / "hooks" / "pre-commit").read_text(encoding="utf-8"))

    def test_done_for_an_agent_never_started_is_harmless(self):
        self.ledger("start", "DEMO-1", "--title", "Move an appointment")
        self.ledger("agent", "DEMO-1", "done", "tdd-guide")
        self.assertEqual(0, self.commit().returncode)


if __name__ == "__main__":
    unittest.main()
