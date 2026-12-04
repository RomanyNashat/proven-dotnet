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


    def test_accepting_into_a_folder_that_isnt_there_yet_makes_it(self):
        agreed = self.dir / "contracts" / "visits" / "agreed.json"
        self.assertEqual(0, self.run_script("accept", self.write("built.json", self.v1), agreed).returncode)
        self.assertTrue(agreed.exists())

    def test_the_agreed_file_keeps_arabic_as_written_with_two_space_indent(self):
        doc = {**self.v1, "info": {"title": "الزيارات", "version": "1"}}
        agreed = self.dir / "agreed.json"
        self.run_script("accept", self.write("built.json", doc), agreed)
        text = agreed.read_text(encoding="utf-8")
        self.assertIn("الزيارات", text)
        self.assertTrue(text.startswith('{\n  "'))

    def test_no_command_is_a_usage_error(self):
        done = self.run_script()
        self.assertEqual(2, done.returncode)
        self.assertIn("required", done.stderr)


class Differences(unittest.TestCase):
    """Where two contracts differ, place by place."""

    @classmethod
    def setUpClass(cls):
        import importlib.util
        sys.path.insert(0, str(SCRIPT.parent))
        spec = importlib.util.spec_from_file_location("contract_check", SCRIPT)
        cls.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)

    def test_one_changed_leaf_among_equal_ones_is_one_place(self):
        a = {"x": {"type": "string", "maxLength": 60}, "y": [1, 2, 3]}
        b = {"x": {"type": "string", "maxLength": 80}, "y": [1, 2, 3]}
        self.assertEqual(["x.maxLength: 60 → 80"], self.mod.differences(a, b))

    def test_a_list_of_the_same_length_names_the_item_and_another_length_shows_both(self):
        self.assertEqual(["e[1]: \"b\" → \"c\""], self.mod.differences({"e": ["a", "b"]}, {"e": ["a", "c"]}))
        self.assertEqual(['e: ["a"] → ["a", "c"]'], self.mod.differences({"e": ["a"]}, {"e": ["a", "c"]}))

    def test_an_object_that_became_a_string_is_shown_whole(self):
        self.assertEqual(['s: {"type": "object"} → "text"'], self.mod.differences({"s": {"type": "object"}}, {"s": "text"}))

    def test_keys_on_one_side_only(self):
        self.assertEqual(["n: only in the agreed contract", "o: only in the built API"],
                         self.mod.differences({"n": 1}, {"o": 1}))

    def test_a_long_value_is_cut_at_sixty_characters_and_arabic_stays_arabic(self):
        long = json.dumps("و" * 100, ensure_ascii=False)[:60]
        self.assertEqual(f'd: {long} → "x"', self.mod.differences({"d": "و" * 100}, {"d": "x"})[0])
        self.assertEqual(f'd: "x" → {long}', self.mod.differences({"d": "x"}, {"d": "و" * 100})[0])

    def test_at_most_twenty_places(self):
        a = {f"k{i:02}": i for i in range(25)}
        b = {f"k{i:02}": i + 1 for i in range(25)}
        self.assertEqual(20, len(self.mod.differences(a, b)))


if __name__ == "__main__":
    unittest.main()
