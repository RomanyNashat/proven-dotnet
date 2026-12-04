"""live_usage.py: each live run's turns, time, cost and model, and the total, from the usage claude -p reported."""
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("live_usage", ROOT / "tests" / "evals" / "tools" / "live_usage.py")
live = importlib.util.module_from_spec(spec)
spec.loader.exec_module(live)


class LiveUsage(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="live usage "))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def run_with(self, n, usage):
        d = self.dir / f"live-run-{n}"
        d.mkdir()
        if usage is not None:
            (d / "usage.json").write_text(json.dumps(usage), encoding="utf-8")

    def test_each_run_and_the_total(self):
        self.run_with(1, {"num_turns": 41, "duration_ms": 420000, "total_cost_usd": 1.46, "is_error": False,
                          "modelUsage": {"claude-opus-5-5": {}}})
        self.run_with(2, {"num_turns": 38, "duration_ms": 360000, "total_cost_usd": 1.2, "is_error": False,
                          "modelUsage": {"claude-opus-5-5": {}}})
        text = live.table(live.rows(self.dir))
        self.assertIn("| 1 | 41 | 7.0 | 1.46 | claude-opus-5-5 | no |", text)
        self.assertIn("Total: $2.66 for 2 run(s).", text)

    def test_a_run_that_left_no_usage_is_an_error_not_a_crash(self):
        self.run_with(1, None)
        self.run_with(10, {"num_turns": 3, "duration_ms": 60000, "total_cost_usd": 0.1, "is_error": True})
        found = live.rows(self.dir)
        self.assertEqual(["1", "10"], [r["run"] for r in found])
        self.assertTrue(all(r["error"] for r in found))
        self.assertIn("| 1 | ? | 0.0 | ? | ? | yes |", live.table(found))


if __name__ == "__main__":
    unittest.main()
