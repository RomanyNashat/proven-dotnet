"""coverage_ready.py: a test project without coverlet.collector is named before coverage is measured."""
import pathlib
import shutil
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".claude" / "skills" / "test-coverage" / "scripts"))
import coverage_ready  # noqa: E402

TEST_PROJECT = """<Project Sdk="Microsoft.NET.Sdk">
  <ItemGroup>
    <PackageReference Include="Microsoft.NET.Test.Sdk" />
    <PackageReference Include="xunit" />{extra}
  </ItemGroup>
</Project>
"""


class CoverageReady(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="coverage ready "))
        self.addCleanup(shutil.rmtree, self.root, True)

    def project(self, path, extra="", text=None):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text if text is not None else TEST_PROJECT.format(extra=extra), encoding="utf-8")

    def test_story_the_gate_failed_because_one_test_project_measured_nothing(self):
        # Given two test projects, one with the collector and one without, and a service project
        self.project("tests/Api.Tests/Api.Tests.csproj", '\n    <PackageReference Include="coverlet.collector" />')
        self.project("tests/Worker.Tests/Worker.Tests.csproj")
        self.project("src/Api/Api.csproj", text='<Project Sdk="Microsoft.NET.Sdk.Web" />')
        # When /coverage checks before measuring
        problems = coverage_ready.check(self.root)
        # Then the one without it is named, and the service project isn't a test project
        self.assertEqual([pathlib.Path("tests/Worker.Tests/Worker.Tests.csproj")], [p for p, _ in problems])
        self.assertIn("measures nothing", problems[0][1])
        self.assertEqual(1, coverage_ready.main([str(self.root)]))

    def test_a_collector_from_directory_build_props_counts(self):
        self.project("tests/Directory.Build.props", text='<Project><ItemGroup>'
                     '<PackageReference Include="coverlet.collector" /></ItemGroup></Project>')
        self.project("tests/Worker.Tests/Worker.Tests.csproj")
        self.assertEqual([], coverage_ready.check(self.root))
        self.assertEqual(0, coverage_ready.main([str(self.root)]))

    def test_msbuild_coverlet_alone_is_named_with_how_to_measure_it(self):
        self.project("tests/Old.Tests/Old.Tests.csproj", '\n    <PackageReference Include="coverlet.msbuild" />')
        self.assertIn("/p:CollectCoverage=true", coverage_ready.check(self.root)[0][1])

    def test_production_bin_and_obj_copies_and_a_bom_are_handled(self):
        self.project("tests/A.Tests/A.Tests.csproj", '\n    <PackageReference Include="coverlet.collector" />')
        self.project("tests/A.Tests/obj/A.Tests.csproj")  # a generated copy, not a project of its own
        (self.root / "tests/A.Tests/A.Tests.csproj").write_bytes(
            "﻿".encode("utf-8") + (self.root / "tests/A.Tests/A.Tests.csproj").read_bytes())
        self.assertEqual([], coverage_ready.check(self.root))


if __name__ == "__main__":
    unittest.main()
