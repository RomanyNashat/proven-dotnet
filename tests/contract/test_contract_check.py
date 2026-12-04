"""contract_check.py: the API a service builds is the contract the other teams were sent, or the build says
what differs; accepting a new contract writes the handoff that tells them what changed."""
import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".claude" / "skills" / "api-contract-evolution" / "scripts" / "contract_check.py"
FIXTURE = ROOT / "tests" / "apihandoff" / "fixture"


class ContractCheck(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="contract check "))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.v1 = json.loads((FIXTURE / "v1.json").read_text(encoding="utf-8"))
        self.v2 = json.loads((FIXTURE / "v2.json").read_text(encoding="utf-8"))

    def write(self, name, doc):
        path = self.dir / name
        path.write_text(json.dumps(doc), encoding="utf-8")
        return path

    def run_script(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True, encoding="utf-8")

    def test_story_the_built_api_is_the_agreed_contract_and_the_build_goes_on(self):
        built = copy.deepcopy(self.v1)
        built["info"]["version"] = "1.0.0-build.42"     # the title, version and servers are not the contract
        built["servers"] = [{"url": "http://localhost:5123"}]
        done = self.run_script("diff", self.write("agreed.json", self.v1), self.write("built.json", built))
        self.assertEqual(0, done.returncode, done.stdout)
        self.assertIn("Contract: the built API is the agreed one", done.stdout)

    def test_story_a_field_added_after_the_contract_was_sent_stops_the_build(self):
        # Given the contract v1 was sent to the mobile and integration teams, and the code now builds v2
        done = self.run_script("diff", self.write("agreed.json", self.v1), self.write("built.json", self.v2))
        # Then the build stops and names what differs, endpoint by endpoint, with what it means for installed apps
        self.assertEqual(1, done.returncode)
        self.assertIn("Contract: the built API differs from the agreed one", done.stdout)
        self.assertIn("GET /visits/{id}", done.stdout)
        self.assertIn("contract_check.py accept", done.stdout)

    def test_a_difference_the_handoff_doesnt_explain_is_still_named(self):
        built = copy.deepcopy(self.v1)
        built.setdefault("components", {}).setdefault("securitySchemes", {})["bearer"] = {"type": "http", "scheme": "bearer"}
        done = self.run_script("diff", self.write("agreed.json", self.v1), self.write("built.json", built))
        self.assertEqual(1, done.returncode)
        self.assertIn("components.securitySchemes: only in the built API", done.stdout)

    def test_accepting_a_new_contract_writes_the_handoff_and_replaces_the_file(self):
        agreed = self.write("agreed.json", self.v1)
        handoff = self.dir / "handoff.md"
        done = self.run_script("accept", self.write("built.json", self.v2), agreed, "--handoff", handoff)
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(0, self.run_script("diff", agreed, self.dir / "built.json").returncode)
        self.assertIn("GET /visits/{id}", handoff.read_text(encoding="utf-8"))
        self.assertIn("Send", done.stdout)

    def test_the_first_contract_is_accepted_with_no_handoff(self):
        agreed = self.dir / "contracts" / "visits.openapi.json"
        done = self.run_script("accept", self.write("built.json", self.v1), agreed)
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertTrue(agreed.exists())
        self.assertIn("first contract", done.stdout)

    def test_the_agreed_file_is_written_the_same_way_every_time(self):
        agreed = self.dir / "agreed.json"
        self.run_script("accept", self.write("built.json", self.v1), agreed)
        first = agreed.read_bytes()
        shuffled = dict(reversed(list(self.v1.items())))
        self.run_script("accept", self.write("built.json", shuffled), agreed)
        self.assertEqual(first, agreed.read_bytes())


if __name__ == "__main__":
    unittest.main()
