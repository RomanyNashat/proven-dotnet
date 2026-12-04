"""The hook budget: what runs on every turn is a decision, written down; a hook that blocks runs in the
foreground; and a hook's own start cost stays small (the laptop pays a scanner's toll on every launch)."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "ci" / "check-hook-budget.py"


class HookBudget(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="hook budget "))
        self.addCleanup(shutil.rmtree, self.dir, True)
        (self.dir / "hooks").mkdir()
        (self.dir / "hooks" / "fast.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
        (self.dir / "hooks" / "gate.py").write_text("import sys\nsys.exit(2)\n", encoding="utf-8")
        self.settings = {"hooks": {
            "Stop": [{"matcher": "*", "hooks": [{"type": "command", "command": "{PYTHON} {HOOKS}/fast.py", "async": True}]}],
            "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "{PYTHON} {HOOKS}/gate.py"}]}],
        }}
        self.budget = {"Stop": ["{PYTHON} {HOOKS}/fast.py"], "PreToolUse": ["{PYTHON} {HOOKS}/gate.py"]}

    def check(self, *extra):
        (self.dir / "settings.json").write_text(json.dumps(self.settings), encoding="utf-8")
        (self.dir / "budget.json").write_text(json.dumps(self.budget), encoding="utf-8")
        return subprocess.run([sys.executable, str(SCRIPT), "--settings", str(self.dir / "settings.json"),
                               "--hooks", str(self.dir / "hooks"), "--budget", str(self.dir / "budget.json"), *extra],
                              capture_output=True, text=True, encoding="utf-8")

    def test_the_settings_as_budgeted_pass(self):
        done = self.check()
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def test_a_new_hook_on_every_turn_needs_a_line_in_the_budget(self):
        (self.dir / "hooks" / "extra.py").write_text("pass\n", encoding="utf-8")
        self.settings["hooks"]["UserPromptSubmit"] = [{"hooks": [{"type": "command", "command": "{PYTHON} {HOOKS}/extra.py"}]}]
        done = self.check()
        self.assertEqual(1, done.returncode)
        self.assertIn("UserPromptSubmit: {PYTHON} {HOOKS}/extra.py", done.stdout)

    def test_a_rare_event_is_not_counted(self):
        self.settings["hooks"]["SessionStart"] = [{"hooks": [{"type": "command", "command": "{PYTHON} {HOOKS}/fast.py"}]}]
        self.assertEqual(0, self.check().returncode)

    def test_a_hook_that_can_block_must_not_run_in_the_background(self):
        self.settings["hooks"]["PreToolUse"][0]["hooks"][0]["async"] = True
        done = self.check()
        self.assertEqual(1, done.returncode)
        self.assertIn("gate.py can exit 2 but runs async", done.stdout)

    def test_a_slow_start_fails(self):
        (self.dir / "hooks" / "fast.py").write_text("import time\ntime.sleep(0.6)\n", encoding="utf-8")
        done = self.check("--timing", "--max-extra-ms", "300")
        self.assertEqual(1, done.returncode)
        self.assertIn("fast.py", done.stdout)


if __name__ == "__main__":
    unittest.main()
