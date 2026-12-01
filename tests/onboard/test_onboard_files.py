"""onboard_files.py: an onboarding page says which files it was written from and which it wasn't, so a
reader knows where the page is thin. Files are grouped by project, the biggest unread first."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / ".claude/skills/service-documentation/scripts/onboard_files.py"


class OnboardFiles(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="onboard "))
        self.addCleanup(shutil.rmtree, self.repo, True)
        files = {"src/Donors.Api/Program.cs": 40, "src/Donors.Api/Endpoints/DonorEndpoints.cs": 120,
                 "src/Donors.Application/RegisterDonor.cs": 60, "src/Donors.Application/ShareRecord.cs": 300,
                 "src/Donors.Infrastructure/DonorsDbContext.cs": 30, "src/Donors.Api/appsettings.json": 25,
                 "src/Donors.Api/bin/Debug/x.cs": 999, "src/Donors.Api/obj/y.cs": 999, "README.md": 10}
        for name, lines in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("\n".join(f"line {n}" for n in range(lines)), encoding="utf-8")

    def run_(self, read, *args):
        (self.repo / "read.txt").write_text(read, encoding="utf-8")
        done = subprocess.run([sys.executable, str(SCRIPT), str(self.repo), "--read", str(self.repo / "read.txt"), *args],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, done.returncode, done.stderr)
        return done.stdout

    def test_story_the_page_says_it_never_opened_the_biggest_file(self):
        # Given a page written from the API and the registration handler
        read = "src/Donors.Api/Program.cs\nsrc/Donors.Api/Endpoints/DonorEndpoints.cs\nsrc/Donors.Application/RegisterDonor.cs\n"
        # When the list is made
        out = json.loads(self.run_(read, "--json"))
        # Then the unread files are named, the 300-line one first, grouped by project
        app = next(g for g in out["groups"] if g["group"] == "src/Donors.Application")
        self.assertEqual(["src/Donors.Application/ShareRecord.cs"], [f["path"] for f in app["unread"]])
        self.assertEqual("src/Donors.Application/ShareRecord.cs", out["unread_biggest"][0]["path"])
        self.assertEqual((3, 7), (out["read_files"], out["files"]))

    def test_build_output_is_never_counted(self):
        out = json.loads(self.run_("", "--json"))
        self.assertFalse(any("/bin/" in f["path"] or "/obj/" in f["path"] for f in out["unread_biggest"]))

    def test_the_text_is_a_section_ready_for_the_page(self):
        out = self.run_("src/Donors.Api/Program.cs\n")
        self.assertIn("## Read and not read", out)
        self.assertIn("src/Donors.Application/ShareRecord.cs (300 lines)", out)

    def test_production_paths_read_on_windows_still_match(self):
        read = f"{self.repo}\\src\\Donors.Api\\Program.cs\r\n.\\src\\Donors.Application\\ShareRecord.cs\r\n".replace("/", "\\")
        out = json.loads(self.run_(read, "--json"))
        self.assertEqual(2, out["read_files"])


if __name__ == "__main__":
    unittest.main()
