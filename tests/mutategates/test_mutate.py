"""mutate.py: where a gate script can be changed, that each change really is one change, and which lines
a branch touched."""
import ast
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("mutate", ROOT / "tools" / "ci" / "mutate.py")
mutate = importlib.util.module_from_spec(spec)
sys.modules["mutate"] = mutate
spec.loader.exec_module(mutate)

SOURCE = '''def gate(done, risk, tries):
    if not done and risk == "high":
        return False
    return tries < 3 or risk in ("low",)
'''


class Mutations(unittest.TestCase):
    def all_mutants(self):
        spots = mutate.spots(ast.parse(SOURCE))
        return [mutate.mutate(SOURCE, i) for i in range(len(spots))], [w for _, w in spots]

    def test_each_kind_of_change_is_found(self):
        _, what = self.all_mutants()
        for expected in ("not dropped", "And -> Or", "Eq -> NotEq", "Lt -> GtE", "In -> NotIn", "False -> True", "3 -> 4"):
            self.assertIn(expected, what)

    def test_each_mutant_differs_from_the_source_and_from_every_other(self):
        mutants, _ = self.all_mutants()
        plain = ast.unparse(ast.parse(SOURCE))
        self.assertNotIn(plain, mutants)
        self.assertEqual(len(mutants), len(set(mutants)))

    def test_a_mutant_still_parses(self):
        for m in self.all_mutants()[0]:
            ast.parse(m)

    def test_a_comparison_chain_mutates_each_operator_on_its_own(self):
        chain = "ok = 0 < x <= 9\n"
        mutants = [mutate.mutate(chain, i) for i, (_, w) in enumerate(mutate.spots(ast.parse(chain))) if "->" in w and "Lt" in w]
        self.assertIn("ok = 0 >= x <= 9", mutants)
        self.assertIn("ok = 0 < x > 9", mutants)

    def test_the_shards_together_are_every_mutant_once(self):
        plan = [mutate.Mutant("g.py", i, i, "x") for i in range(10)]
        parts = [mutate.shard_of(plan, f"{n}/4") for n in (1, 2, 3, 4)]
        self.assertEqual([3, 3, 2, 2], [len(p) for p in parts])
        self.assertEqual(plan, sorted((m for p in parts for m in p), key=lambda m: m.index))
        self.assertEqual(plan, mutate.shard_of(plan, "1/1"))
        for wrong in ("0/4", "5/4"):
            with self.subTest(wrong=wrong), self.assertRaises(SystemExit):
                mutate.shard_of(plan, wrong)

    def test_a_line_marked_no_mutate_is_left_alone(self):
        folder = Path(tempfile.mkdtemp(prefix="mutate "))
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / "g.py").write_text("a = 1 == 2\nb = 3 == 4  # no-mutate: equivalent here\n", encoding="utf-8")
        old = mutate.ROOT
        mutate.ROOT = folder
        try:
            lines = {m.line for m in mutate.mutants_of("g.py", None)}
        finally:
            mutate.ROOT = old
        self.assertEqual({1}, lines)


class ChangedLines(unittest.TestCase):
    def test_only_the_lines_the_branch_added_or_changed(self):
        repo = Path(tempfile.mkdtemp(prefix="mutate repo "))
        self.addCleanup(shutil.rmtree, repo, True)
        git = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True)
        git("init", "-q", "-b", "main")
        git("config", "user.email", "t@example.com")
        git("config", "user.name", "t")
        (repo / "g.py").write_text("a = 1\nb = 2\nc = 3\n", encoding="utf-8")
        git("add", ".")
        git("commit", "-q", "-m", "start")
        (repo / "g.py").write_text("a = 1\nb = 20\nc = 3\nd = 4\n", encoding="utf-8")
        old = mutate.ROOT
        mutate.ROOT = repo
        try:
            self.assertEqual({2, 4}, mutate.changed_lines("HEAD", "g.py"))
        finally:
            mutate.ROOT = old


if __name__ == "__main__":
    unittest.main()
