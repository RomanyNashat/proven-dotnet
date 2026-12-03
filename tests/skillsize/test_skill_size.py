import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_skill_size", ROOT / "tools" / "ci" / "check-skill-size.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


class SkillSize(unittest.TestCase):
    def skills(self, **sizes):
        folder = Path(tempfile.mkdtemp(prefix="skill size "))
        for name, size in sizes.items():
            (folder / "skills" / name).mkdir(parents=True)
            (folder / "skills" / name / "SKILL.md").write_text("x" * size, encoding="utf-8")
        return folder

    def test_a_skill_past_the_compact_cut_fails_and_is_named(self):
        folder = self.skills(small=19_999, big=20_000)
        self.assertEqual([("big", 20_000)], check.too_big(folder / "skills", 20_000))
        self.assertEqual(1, check.main(["--claude-dir", str(folder)]))

    def test_reference_files_do_not_count(self):
        folder = self.skills(small=100)
        (folder / "skills" / "small" / "references").mkdir()
        (folder / "skills" / "small" / "references" / "long.md").write_text("x" * 50_000, encoding="utf-8")
        self.assertEqual(0, check.main(["--claude-dir", str(folder)]))

    def test_every_skill_in_the_core_fits(self):
        self.assertEqual([], check.too_big(ROOT / ".claude" / "skills", check.MAX_CHARS))


if __name__ == "__main__":
    unittest.main()
