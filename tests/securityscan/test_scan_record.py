"""scan_record.py: a security scan keeps what it found, what disproved the rest, and what it looked at."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "owasp-aspnetcore" / "scripts" / "scan_record.py"

ENDPOINTS = "\n".join(f"// line {n}" for n in range(1, 41)) + "\n"
PROGRAM = "\n".join(f"// line {n}" for n in range(1, 31)) + "\n"


def idor(**over):
    base = {"id": "F1", "verdict": "confirmed", "severity": "high", "category": "A01", "where": "src/Visits/Endpoints.cs:22",
            "who": "another patient", "input": "GET /visits/{id} with an id that isn't theirs",
            "guard": "the query filters by the caller's patient id", "crossed": "one patient's records from another's",
            "harm": "reads another patient's visit", "verified": "the query has no patient filter (VisitQueries.cs:30)"}
    return {**base, **over}


def unit(surface="GET /visits/{id}", category="A01", status="checked", files=("src/Visits/Endpoints.cs",), **over):
    u = {"surface": surface, "category": category, "status": status, "files": list(files)}
    u.update({"evidence": "Endpoints.cs:22 reads by id"} if status == "checked" else {"reason": "out of time"})
    return {**u, **over}


class Repo:
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="scan record "))
        self.git("init", "-q", "-b", "main")
        self.write("src/Visits/Endpoints.cs", ENDPOINTS)
        self.write("src/Payments/Program.cs", PROGRAM)
        self.commit("start")

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.test", *args], cwd=self.root,
                              check=True, capture_output=True, text=True).stdout.strip()

    def write(self, rel, content):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def record(self, folder, findings, units, commit=None):
        d = self.root / ".claude" / "security" / folder
        d.mkdir(parents=True, exist_ok=True)
        sha = commit or self.git("rev-parse", "HEAD")
        (d / "findings.json").write_text(json.dumps({"commit": sha, "findings": findings}), encoding="utf-8")
        (d / "coverage.json").write_text(json.dumps({"commit": sha, "units": units}), encoding="utf-8")
        return d

    def run(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], cwd=self.root, capture_output=True,
                              text=True, encoding="utf-8")


class ScanTestCase(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(shutil.rmtree, self.repo.root, True)

    def check(self, findings, units=None):
        d = self.repo.record("run-1", findings, units or [unit()])
        return self.repo.run("check", d, "--repo", self.repo.root)


class Stories(ScanTestCase):
    def test_story_a_flagged_idor_that_the_global_filter_blocks_is_rejected_and_reported_as_such(self):
        # Given the reviewer flagged an id lookup, and the fresh verifier found the global ownership filter
        rejected = idor(verdict="rejected", severity=None, verified=None,
                        disproved_by="the patient query filter applies to every Visit query (Program.cs:12)")
        rejected = {k: v for k, v in rejected.items() if v is not None}
        d = self.repo.record("run-1", [rejected], [unit()])

        # When the record is checked and reported
        self.assertEqual(0, self.repo.run("check", d, "--repo", self.repo.root).returncode)
        out = self.repo.run("report", d).stdout

        # Then it is listed as rejected with its disproof, and nothing reads as high
        self.assertIn("Confirmed 0, needs checking 0, rejected 1.", out)
        self.assertIn("Disproved by the patient query filter applies to every Visit query (Program.cs:12)", out)
        self.assertNotIn("**high**", out)

    def test_story_the_scan_ran_out_of_time_on_payments_and_says_so_instead_of_all_clear(self):
        # Given the visits endpoints were checked and the payments ones weren't
        d = self.repo.record("run-1", [], [unit(), unit("POST /payments/{id}/refund", "A01", "not-checked",
                                                         ("src/Payments/Program.cs",), reason="out of time")])

        # When the report is read
        out = self.repo.run("report", d).stdout

        # Then "no finding" covers only what was checked, and the payments unit is named as not checked
        self.assertIn("Checked 1 of 2 units.", out)
        self.assertIn("No finding in the units checked. That says nothing about the units below.", out)
        self.assertIn("Not checked: POST /payments/{id}/refund (A01): out of time", out)

    def test_story_the_next_scan_rechecks_only_what_changed_and_carries_the_rest(self):
        # Given last week's scan checked both surfaces and confirmed one finding on payments
        first = self.repo.record("run-1", [idor(where="src/Payments/Program.cs:5"), idor(id="F2")],
                                 [unit(), unit("POST /payments/{id}/refund", files=("src/Payments/Program.cs",))])
        # When payments changes, and the next scan starts from the last one
        self.repo.write("src/Payments/Program.cs", PROGRAM + "// refund retries\n")
        self.repo.commit("retry refunds")
        second = self.repo.root / ".claude" / "security" / "run-2"
        done = self.repo.run("carry", first, second, "--repo", self.repo.root)
        self.assertEqual(0, done.returncode, done.stderr)

        # Then the visits unit and its finding are carried, and payments is checked again
        units = {u["surface"]: u for u in json.loads((second / "coverage.json").read_text())["units"]}
        self.assertEqual("checked", units["GET /visits/{id}"]["status"])
        self.assertEqual("recheck", units["POST /payments/{id}/refund"]["status"])
        self.assertNotIn("evidence", units["POST /payments/{id}/refund"])
        carried = json.loads((second / "findings.json").read_text())["findings"]
        again = json.loads((second / "to-verify.json").read_text())
        self.assertEqual((["F2"], ["F1"]), ([f["id"] for f in carried], [f["id"] for f in again]))
        self.assertIn("carried 1 checked units and 1 findings; 1 units to recheck and 1 findings back", done.stdout)


class FindingRules(ScanTestCase):
    def test_a_complete_record_passes(self):
        done = self.check([idor()])
        self.assertEqual(0, done.returncode, done.stdout)
        self.assertIn("record complete", done.stdout)

    def test_a_finding_without_who_or_harm_is_a_worry_not_a_finding(self):
        done = self.check([idor(who="", harm=" ")])
        self.assertEqual(1, done.returncode)
        self.assertIn("F1: a finding names who, harm", done.stdout)

    def test_each_verdict_needs_its_own_field(self):
        cases = ((idor(verified=""), "a confirmed finding needs verified"),
                 (idor(severity=None), "a confirmed finding needs severity"),
                 ({**idor(verdict="needs-check"), "severity": None}, "a needs-check finding needs open_fact"),
                 ({**idor(verdict="rejected"), "severity": None}, "a rejected finding needs disproved_by"))
        for finding, message in cases:
            with self.subTest(message):
                self.assertIn(message, self.check([finding]).stdout)

    def test_only_a_confirmed_finding_has_a_severity(self):
        done = self.check([idor(verdict="needs-check", open_fact="whether the gateway checks the patient")])
        self.assertIn("only a confirmed finding has a severity", done.stdout)

    def test_bad_values_are_named(self):
        done = self.check([idor(verdict="maybe")])
        self.assertIn("verdict is confirmed, needs-check or rejected", done.stdout)
        done = self.check([idor(category="A11", severity="urgent")])
        self.assertIn("category is A01..A10, config or packages", done.stdout)
        self.assertIn("severity is critical, high, medium or low", done.stdout)

    def test_where_must_be_a_real_line(self):
        cases = (("Endpoints.cs", "where is path:line"), ("src/Visits/Gone.cs:3", "isn't in the repo"),
                 ("src/Visits/Endpoints.cs:41", "has 40 lines, not 41"), ("src/Visits/Endpoints.cs:0", "has 40 lines, not 0"))
        for where, message in cases:
            with self.subTest(where):
                self.assertIn(message, self.check([idor(where=where)]).stdout)

    def test_the_last_line_and_the_first_are_real(self):
        self.assertEqual(0, self.check([idor(where="src/Visits/Endpoints.cs:40"), idor(id="F2", where="./src/Visits/Endpoints.cs:1")]).returncode)

    def test_ids_are_unique_and_each_finding_an_object(self):
        done = self.check([idor(), idor(), "F3"])
        self.assertIn("F1: the id is used twice", done.stdout)
        self.assertIn("finding 3 isn't an object", done.stdout)

    def test_the_record_names_its_commit_and_its_list(self):
        d = self.repo.record("run-1", [], [unit()])
        (d / "findings.json").write_text(json.dumps({"findings": []}), encoding="utf-8")
        self.assertIn("findings.json names no commit", self.repo.run("check", d, "--repo", self.repo.root).stdout)
        (d / "findings.json").write_text(json.dumps({"commit": "a"}), encoding="utf-8")
        self.assertIn("has no findings list", self.repo.run("check", d, "--repo", self.repo.root).stdout)


class CoverageRules(ScanTestCase):
    def test_a_scan_says_what_it_looked_at(self):
        d = self.repo.record("run-1", [], [])
        self.assertIn("has no units", self.repo.run("check", d, "--repo", self.repo.root).stdout)

    def test_checked_needs_evidence_and_the_rest_a_reason(self):
        done = self.check([], [unit(evidence=""), unit("POST /x", status="not-checked", reason="")])
        self.assertIn("checked says what showed it", done.stdout)
        self.assertIn("not-checked says why", done.stdout)

    def test_a_unit_names_real_files_and_isnt_listed_twice(self):
        done = self.check([], [unit(files=()), unit(), unit("POST /y", files=("src/Nope.cs",)), unit("GET /z", status="done")])
        self.assertIn("names no files", done.stdout)
        self.assertIn("GET /visits/{id} / A01: listed twice", done.stdout)
        self.assertIn("src/Nope.cs isn't in the repo", done.stdout)
        self.assertIn("status is checked, not-checked, out-of-scope or recheck", done.stdout)

    def test_a_unit_needs_a_surface_and_a_category(self):
        done = self.check([], [unit(surface="", category="web")])
        self.assertIn("unit 1: names no surface", done.stdout)
        self.assertIn("category is A01..A10, config or packages", done.stdout)


class Carry(ScanTestCase):
    def test_a_needs_check_finding_goes_back_even_on_an_untouched_file(self):
        first = self.repo.record("run-1", [{**idor(verdict="needs-check", open_fact="gateway"), "severity": None}], [unit()])
        second = self.repo.root / "run-2"
        self.repo.run("carry", first, second, "--repo", self.repo.root)
        self.assertEqual("still open", json.loads((second / "to-verify.json").read_text())[0]["why_again"])

    def test_a_rejected_claim_on_an_untouched_file_is_kept_so_it_isnt_raised_again(self):
        rejected = {**idor(verdict="rejected", disproved_by="global filter (Program.cs:12)"), "severity": None}
        first = self.repo.record("run-1", [rejected], [unit()])
        second = self.repo.root / "run-2"
        self.repo.run("carry", first, second, "--repo", self.repo.root)
        self.assertEqual("rejected", json.loads((second / "findings.json").read_text())["findings"][0]["verdict"])

    def test_units_not_checked_last_time_are_checked_now_and_out_of_scope_stays(self):
        first = self.repo.record("run-1", [], [unit("GET /a", status="not-checked"), unit("GET /b", status="out-of-scope")])
        second = self.repo.root / "run-2"
        self.repo.run("carry", first, second, "--repo", self.repo.root)
        units = {u["surface"]: u for u in json.loads((second / "coverage.json").read_text())["units"]}
        self.assertEqual(("recheck", "was not-checked last time"), (units["GET /a"]["status"], units["GET /a"]["reason"]))
        self.assertEqual("out-of-scope", units["GET /b"]["status"])

    def test_an_uncommitted_change_counts_as_changed(self):
        first = self.repo.record("run-1", [], [unit()])
        self.repo.write("src/Visits/Endpoints.cs", ENDPOINTS + "// new\n")
        second = self.repo.root / "run-2"
        self.repo.run("carry", first, second, "--repo", self.repo.root)
        self.assertEqual("recheck", json.loads((second / "coverage.json").read_text())["units"][0]["status"])

    def test_a_commit_git_doesnt_know_starts_a_fresh_scan(self):
        first = self.repo.record("run-1", [], [unit()], commit="0" * 40)
        done = self.repo.run("carry", first, self.repo.root / "run-2", "--repo", self.repo.root)
        self.assertEqual(1, done.returncode)
        self.assertIn("start a fresh scan", done.stderr)

    def test_the_carried_record_names_the_new_commit(self):
        first = self.repo.record("run-1", [], [unit()])
        sha = self.repo.git("rev-parse", "HEAD")
        second = self.repo.root / "run-2"
        self.repo.run("carry", first, second, "--repo", self.repo.root)
        self.assertEqual(sha, json.loads((second / "coverage.json").read_text())["commit"])


class Reporting(ScanTestCase):
    def test_confirmed_findings_go_worst_first_with_the_whole_story(self):
        d = self.repo.record("run-1", [idor(id="F1", severity="low"), idor(id="F2", severity="critical")], [unit()])
        out = self.repo.run("report", d).stdout
        self.assertLess(out.index("**critical**"), out.index("**low**"))
        self.assertIn("another patient sends GET /visits/{id} with an id that isn't theirs past the query filters", out)

    def test_open_findings_name_the_fact_that_settles_them(self):
        open_ = {**idor(verdict="needs-check", open_fact="whether the gateway strips X-Patient-Id"), "severity": None}
        out = self.repo.run("report", self.repo.record("run-1", [open_], [unit()])).stdout
        self.assertIn("Settles it: whether the gateway strips X-Patient-Id", out)
        self.assertNotIn("No finding in the units checked", out)

    def test_a_missing_file_or_broken_json_is_named(self):
        d = self.repo.root / "empty"
        d.mkdir()
        self.assertIn("no findings.json", self.repo.run("report", d).stderr)
        (d / "findings.json").write_text("{", encoding="utf-8")
        self.assertIn("findings.json isn't JSON", self.repo.run("check", d).stderr)
        (d / "findings.json").write_text("[]", encoding="utf-8")
        self.assertIn("is an object", self.repo.run("check", d).stderr)


class Production(ScanTestCase):
    """A record written on Windows: backslash paths, a BOM, CRLF."""

    def test_production_windows_paths_and_a_bom_check_the_same(self):
        d = self.repo.record("run-1", [], [])
        sha = self.repo.git("rev-parse", "HEAD")
        findings = json.dumps({"commit": sha, "findings": [idor(where="src\\Visits\\Endpoints.cs:22")]}, indent=2).replace("\n", "\r\n")
        coverage = json.dumps({"commit": sha, "units": [unit(files=("src\\Visits\\Endpoints.cs",))]}, indent=2).replace("\n", "\r\n")
        (d / "findings.json").write_text("﻿" + findings, encoding="utf-8")
        (d / "coverage.json").write_text("﻿" + coverage, encoding="utf-8")
        done = self.repo.run("check", d, "--repo", self.repo.root)
        self.assertEqual(0, done.returncode, done.stdout)

    def test_production_a_windows_path_change_is_seen_when_carrying(self):
        d = self.repo.record("run-1", [], [unit(files=("src\\Visits\\Endpoints.cs",))])
        self.repo.write("src/Visits/Endpoints.cs", ENDPOINTS + "// changed\n")
        second = self.repo.root / "run-2"
        self.repo.run("carry", d, second, "--repo", self.repo.root)
        self.assertEqual("recheck", json.loads((second / "coverage.json").read_text())["units"][0]["status"])


if __name__ == "__main__":
    unittest.main()
