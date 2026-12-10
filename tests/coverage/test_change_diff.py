"""change_diff.py: the change a branch makes, with the files git doesn't track yet, in one UTF-8 diff."""
import contextlib
import io
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".claude" / "skills" / "test-coverage" / "scripts"))
import change_diff  # noqa: E402
import changed_uncovered  # noqa: E402


def git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.test", *args], cwd=repo, check=True,
                   capture_output=True)


class ChangeDiff(unittest.TestCase):
    def setUp(self):
        self.repo = pathlib.Path(tempfile.mkdtemp(prefix="change diff "))
        self.addCleanup(shutil.rmtree, self.repo, True)
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "src").mkdir()
        (self.repo / "src" / "Slots.cs").write_text("class Slots\n{\n}\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "start")
        git(self.repo, "switch", "-q", "-c", "feature")

    def test_story_new_files_not_added_yet_are_in_the_review(self):
        # Given a branch that edits a file, and adds a source file and a test the developer hasn't `git add`ed
        (self.repo / "src" / "Slots.cs").write_text("class Slots\n{\n    int Free;\n}\n", encoding="utf-8")
        (self.repo / "src" / "Waitlist.cs").write_text("class Waitlist\n{\n    void Join() { }\n}\n", encoding="utf-8")
        (self.repo / "tests").mkdir()
        (self.repo / "tests" / "WaitlistTests.cs").write_text("class WaitlistTests { }\n", encoding="utf-8")
        # When the change is written for a review
        text, in_git, new = change_diff.change_diff(self.repo, "main")
        # Then the new files are in it, every line as added, beside the edited one
        self.assertEqual((1, 2), (in_git, new))
        self.assertIn("+++ b/src/Waitlist.cs\n@@ -0,0 +1,4 @@\n+class Waitlist\n", text)
        self.assertIn("+++ b/tests/WaitlistTests.cs", text)
        self.assertEqual({3, 4}, changed_uncovered.changed_lines(text)["src/Waitlist.cs"] & {3, 4})

    def test_ignored_and_binary_files_stay_out(self):
        (self.repo / ".gitignore").write_text("bin/\n", encoding="utf-8")
        git(self.repo, "add", ".gitignore")
        git(self.repo, "commit", "-q", "-m", "ignore")
        (self.repo / "bin").mkdir()
        (self.repo / "bin" / "App.cs").write_text("class Built { }\n", encoding="utf-8")
        (self.repo / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0")
        text, _, new = change_diff.change_diff(self.repo, "main")
        self.assertEqual(0, new)
        self.assertNotIn("bin/App.cs", text)

    def test_production_a_windows_file_and_a_folder_with_spaces(self):
        folder = self.repo / "src" / "Booking Api"
        folder.mkdir()
        (folder / "Rules.cs").write_bytes("﻿class Rules\r\n{\r\n}\r\n".encode("utf-8"))
        out_file = self.repo / "change.diff"
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            code = change_diff.main(["--base", "main", "--repo", str(self.repo), "--out", str(out_file)])
        self.assertEqual(0, code)
        written = out_file.read_bytes()
        self.assertNotIn(b"\r", written)
        self.assertIn("+++ b/src/Booking Api/Rules.cs\n@@ -0,0 +1,3 @@\n+class Rules\n", written.decode("utf-8"))
        self.assertIn("(1 not in git yet)", printed.getvalue())

    def test_a_base_git_doesnt_know_is_a_clear_error(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = change_diff.main(["--base", "origin/nowhere", "--repo", str(self.repo), "--out",
                                     str(self.repo / "x.diff")])
        self.assertEqual(2, code)
        self.assertIn("merge-base", err.getvalue())


if __name__ == "__main__":
    unittest.main()
