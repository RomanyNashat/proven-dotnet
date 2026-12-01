"""data_map.py: where a service keeps and sends personal and health data, read from its code: the tables,
the log lines, the cache and how long, the topics and the outside calls, where consent is checked and
where it isn't, and which tables nothing ever deletes from. Each line points at the code."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[1] / ".claude/skills/healthcare-compliance/scripts/data_map.py"
FIXTURE = HERE / "fixture"


def run(*args, repo=FIXTURE):
    done = subprocess.run([sys.executable, str(SCRIPT), str(repo), *args], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return done.stdout


class DataMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.map = json.loads(run("--json"))

    def where(self, field, kind):
        return [e for e in self.map["fields"].get(field, []) if e["kind"] == kind]

    def test_story_a_national_id_in_a_log_line_is_on_the_map_with_its_line(self):
        # Given a handler that logs the donor's national id
        logged = self.where("NationalId", "logged")
        # Then the map shows it, pointing at the line
        self.assertEqual(["src/Application/RegisterDonor.cs:7"], [e["at"] for e in logged])

    def test_the_tables_that_store_each_field(self):
        self.assertEqual(["Donor"], [e["detail"] for e in self.where("NationalId", "stored")])
        self.assertEqual(["Donation", "Donor"], sorted(e["detail"] for e in self.where("BloodType", "stored")))

    def test_a_cached_value_shows_how_long_it_is_kept(self):
        cached = self.where("Mobile", "cached")
        self.assertEqual(1, len(cached))
        self.assertIn("30 minutes", cached[0]["detail"])

    def test_a_kafka_message_names_its_topic(self):
        self.assertEqual(["topic donor-registered"], [e["detail"] for e in self.where("Mobile", "sent")
                                                       if e["detail"].startswith("topic")])

    def test_story_a_call_out_with_no_consent_check_in_its_method_is_flagged(self):
        # Given one call to the hospital after a consent check, and one without
        sent = {e["at"]: e for e in self.where("FullName", "sent") + self.where("NationalId", "sent")}
        # Then the one in NotifyAsync is flagged, the one in ShareAsync isn't
        self.assertTrue(sent["src/Application/ShareRecord.cs:16"]["no_consent"])
        self.assertFalse(sent["src/Application/ShareRecord.cs:9"]["no_consent"])

    def test_the_consent_checks_are_listed(self):
        self.assertEqual(["src/Application/ShareRecord.cs:7"], [c["at"] for c in self.map["consent_checks"]])

    def test_a_table_nothing_deletes_from_is_named(self):
        self.assertEqual({"Donation": "src/Jobs/PurgeOldDonations.cs:6"}, self.map["deleted_by"])
        self.assertIn("Donor", self.map["never_deleted"])

    def test_test_projects_are_left_out(self):
        self.assertFalse(any("Tests" in e["at"] for entries in self.map["fields"].values() for e in entries))

    def test_a_field_not_on_the_list_is_not_mapped(self):
        self.assertNotIn("City", self.map["fields"])

    def test_the_report_is_a_table_with_the_questions_it_cant_answer(self):
        text = run()
        self.assertIn("| NationalId |", text)
        self.assertIn("## What the code can't say", text)
        self.assertIn("where the logs go", text)

    def test_production_a_file_saved_on_windows_keeps_its_line_numbers(self):
        repo = Path(tempfile.mkdtemp(prefix="data map "))
        self.addCleanup(shutil.rmtree, repo, True)
        shutil.copytree(FIXTURE / "src", repo / "src")
        f = repo / "src" / "Application" / "RegisterDonor.cs"
        f.write_bytes(b"\xef\xbb\xbf" + f.read_bytes().replace(b"\n", b"\r\n"))
        mapped = json.loads(run("--json", repo=repo))
        self.assertEqual(["src/Application/RegisterDonor.cs:7"], [e["at"] for e in mapped["fields"]["NationalId"] if e["kind"] == "logged"])


if __name__ == "__main__":
    unittest.main()
