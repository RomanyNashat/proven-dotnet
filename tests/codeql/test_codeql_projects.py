import contextlib
import importlib.util
import io
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("codeql_projects", ROOT / "tools/ci/codeql-projects.py")
projects = importlib.util.module_from_spec(spec)
spec.loader.exec_module(projects)

LISTS = """# what CodeQL builds
build src/Api
skip fixtures/ planted bugs
"""


class Repo:
    def __init__(self, lists=LISTS):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        (self.root / "tools/ci").mkdir(parents=True)
        (self.root / "tools/ci/codeql-projects.txt").write_text(lists, encoding="utf-8")
        self.project("src/Api/Api.csproj", refs=["../Domain/Domain.csproj"])
        self.project("src/Domain/Domain.csproj")
        self.project("fixtures/Buggy/Buggy.csproj")

    def project(self, path, refs=()):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        items = "".join(f'<ProjectReference Include="{r}" />' for r in refs)
        p.write_text(f'<Project Sdk="Microsoft.NET.Sdk"><ItemGroup>{items}</ItemGroup></Project>', encoding="utf-8")


class CodeQLProjects(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.tmp.cleanup)

    def test_check_built_referenced_and_skipped_projects_pass(self):
        self.assertEqual(projects.check(self.repo.root), [])

    def test_check_a_new_project_no_one_listed_fails(self):
        # Given a teammate adds a project and doesn't touch the CodeQL lists
        self.repo.project("src/Worker/Worker.csproj")
        # Then the check names it and says where to add it
        problems = projects.check(self.repo.root)
        self.assertEqual(len(problems), 1)
        self.assertIn("src/Worker/Worker.csproj isn't scanned", problems[0])

    def test_check_a_reference_with_backslashes_counts_as_scanned(self):
        self.repo.project("src/Api/Api.csproj", refs=["..\\Domain\\Domain.csproj", "../Shared/Shared.csproj"])
        self.repo.project("src/Shared/Shared.csproj")
        self.assertEqual(projects.check(self.repo.root), [])

    def test_check_a_build_line_with_no_project_fails(self):
        (self.repo.root / "tools/ci/codeql-projects.txt").write_text(LISTS + "build src/Gone\n", encoding="utf-8")
        self.assertIn("build src/Gone: no .csproj in that folder", projects.check(self.repo.root))

    def test_check_a_skip_line_that_matches_nothing_fails(self):
        (self.repo.root / "tools/ci/codeql-projects.txt").write_text(LISTS + "skip old/ moved away\n", encoding="utf-8")
        self.assertTrue(any(p.startswith("skip old/") for p in projects.check(self.repo.root)))

    def test_check_bin_and_obj_copies_are_not_projects(self):
        self.repo.project("src/Api/obj/Copy/Copy.csproj")
        self.assertEqual(projects.check(self.repo.root), [])

    def test_main_list_prints_the_build_folders(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = projects.main(["list", "--root", str(self.repo.root)])
        self.assertEqual((code, out.getvalue().split()), (0, ["src/Api"]))

    def test_main_check_exit_code_follows_the_problems(self):
        self.repo.project("src/Worker/Worker.csproj")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(projects.main(["check", "--root", str(self.repo.root)]), 1)

    def test_check_the_real_repository_lists_every_project(self):
        self.assertEqual(projects.check(ROOT), [])


if __name__ == "__main__":
    unittest.main()
