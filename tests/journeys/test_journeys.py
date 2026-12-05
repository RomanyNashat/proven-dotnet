"""journeys.py: a service's end-to-end journeys in one file, and a quarantine that names its cause and ends."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[1] / ".claude" / "skills" / "testing-integration" / "scripts" / "journeys.py"

TESTS = """
public sealed class RefundTests
{
    [Fact]
    public async Task Cancel_RefundShows() { }

    [Fact]
    public async Task Outage_RefundsOnce() { }

    [Fact]
    public void Audit_RowWritten() { }
}
"""

GOOD = """# name | test | write -> read back
cancel-refund | RefundTests.Cancel_RefundShows | POST /visits/{id}/cancel -> GET /visits/{id}/refunds
outage-refund | RefundTests.Outage_RefundsOnce | POST /visits/{id}/cancel -> GET /visits/{id}/refunds
"""


class Repo:
    def __init__(self, journeys: str, tests: str = TESTS, encoding: str = "utf-8", newline: str = "\n"):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "tests" / "Refunds.Tests").mkdir(parents=True)
        (self.root / "tests" / "Refunds.Tests" / "RefundTests.cs").write_text(tests, encoding="utf-8")
        with open(self.root / "tests" / "journeys.txt", "w", encoding=encoding, newline=newline) as f:
            f.write(journeys)

    def run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root, capture_output=True, text=True,
                              encoding="utf-8")

    def check(self, today: str = "2026-12-05") -> subprocess.CompletedProcess:
        return self.run("check", "--today", today)

    def close(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


class JourneysTestCase(unittest.TestCase):
    def repo(self, journeys: str, **kw) -> Repo:
        repo = Repo(journeys, **kw)
        self.addCleanup(repo.close)
        return repo


class Stories(JourneysTestCase):
    def test_story_a_journey_flakes_it_is_quarantined_two_weeks_later_the_check_fails(self):
        # Given a journey quarantined on 18 November with its cause and its issue
        held = GOOD.replace("GET /visits/{id}/refunds\n",
                            "GET /visits/{id}/refunds  # quarantined: Kafka rebalance on start, #412, since 2026-11-18\n", 1)
        repo = self.repo(held)

        # When the check runs within the two weeks, it passes and says one is held
        early = repo.check(today="2026-11-30")
        self.assertEqual(early.returncode, 0, early.stdout)
        self.assertIn("1 quarantined", early.stdout)

        # Then on 5 December, 17 days on, it fails and says what to do
        late = repo.check(today="2026-12-05")
        self.assertEqual(late.returncode, 1)
        self.assertIn("quarantined 17 days", late.stdout)
        self.assertIn("fix its cause or take the journey out", late.stdout)

    def test_story_a_test_is_renamed_the_journeys_file_says_so(self):
        # Given the outage test renamed in a refactor
        repo = self.repo(GOOD, tests=TESTS.replace("Outage_RefundsOnce", "Outage_RefundsExactlyOnce"))

        # When the journeys are checked
        result = repo.check()

        # Then the journey whose test is gone is named
        self.assertEqual(result.returncode, 1)
        self.assertIn("outage-refund", result.stdout)
        self.assertIn("Outage_RefundsOnce", result.stdout)

    def test_story_a_quarantined_journey_leaves_the_gate_and_runs_on_its_own(self):
        # Given one journey quarantined
        held = GOOD.replace("GET /visits/{id}/refunds\n",
                            "GET /visits/{id}/refunds  # quarantined: slow topic, PROJ-7, since 2026-12-01\n", 1)
        repo = self.repo(held)

        # When the pipeline asks for its two filters
        gate = repo.run("filter").stdout.strip()
        apart = repo.run("filter", "--quarantined").stdout.strip()

        # Then the gate leaves it out and the quarantine step takes only it
        self.assertEqual(gate, "FullyQualifiedName!~RefundTests.Cancel_RefundShows")
        self.assertEqual(apart, "FullyQualifiedName~RefundTests.Cancel_RefundShows")


class Check(JourneysTestCase):
    def test_check_good_file_passes(self):
        result = self.repo(GOOD).check()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("2 journeys, 0 quarantined", result.stdout)

    def test_check_read_back_from_the_database_needs_a_reason(self):
        bare = self.repo("audit | RefundTests.Audit_RowWritten | POST /visits/{id}/cancel -> db:\n").check()
        why = self.repo("audit | RefundTests.Audit_RowWritten | POST /visits/{id}/cancel -> db: the audit row has no endpoint\n").check()
        self.assertEqual(bare.returncode, 1)
        self.assertIn("db: <why", bare.stdout)
        self.assertEqual(why.returncode, 0, why.stdout)

    def test_check_read_back_through_a_write_fails(self):
        result = self.repo("cancel-refund | RefundTests.Cancel_RefundShows | POST /a -> POST /b\n").check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("read back with a GET", result.stdout)

    def test_check_no_arrow_fails(self):
        result = self.repo("cancel-refund | RefundTests.Cancel_RefundShows | cancels a visit\n").check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("'POST /x -> GET /x/{id}'", result.stdout)

    def test_check_nothing_written_fails(self):
        result = self.repo("cancel-refund | RefundTests.Cancel_RefundShows |  -> GET /x\n").check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("nothing before '->'", result.stdout)

    def test_check_duplicate_name_and_test_fail(self):
        doubled = GOOD + "cancel-refund | RefundTests.Cancel_RefundShows | POST /a -> GET /a\n"
        result = self.repo(doubled).check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("the name is already on line 2", result.stdout)
        self.assertIn("the test is already on line 2", result.stdout)

    def test_check_name_not_kebab_fails(self):
        result = self.repo("Cancel_Refund | RefundTests.Cancel_RefundShows | POST /a -> GET /a\n").check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("lowercase words joined by '-'", result.stdout)

    def test_check_test_with_spaces_fails(self):
        result = self.repo("cancel-refund | cancel then refund | POST /a -> GET /a\n").check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("a name like Class.Method", result.stdout)

    def test_check_two_fields_fails(self):
        result = self.repo("cancel-refund | RefundTests.Cancel_RefundShows\n").check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("line 1: expected 'name | test | write -> read back'", result.stdout)

    def test_check_quarantine_without_cause_issue_or_date_names_each(self):
        bare = GOOD.replace("GET /visits/{id}/refunds\n", "GET /visits/{id}/refunds  # quarantined:\n", 1)
        result = self.repo(bare).check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("says the cause", result.stdout)
        self.assertIn("names its issue", result.stdout)
        self.assertIn("ends with 'since YYYY-MM-DD'", result.stdout)

    def test_check_quarantine_issue_only_still_needs_a_cause(self):
        held = GOOD.replace("GET /visits/{id}/refunds\n", "GET /visits/{id}/refunds  # quarantined: #9, since 2026-12-01\n", 1)
        result = self.repo(held).check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("says the cause", result.stdout)

    def test_check_quarantine_on_the_last_allowed_day_passes(self):
        held = GOOD.replace("GET /visits/{id}/refunds\n",
                            "GET /visits/{id}/refunds  # quarantined: clock, https://example.test/i/3, since 2026-11-21\n", 1)
        self.assertEqual(self.repo(held).check(today="2026-12-05").returncode, 0)
        self.assertEqual(self.repo(held).check(today="2026-12-06").returncode, 1)

    def test_check_quarantine_bad_date_fails(self):
        held = GOOD.replace("GET /visits/{id}/refunds\n", "GET /visits/{id}/refunds  # quarantined: clock, #3, since 2026-13-40\n", 1)
        result = self.repo(held).check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("isn't a date", result.stdout)

    def test_check_empty_file_fails(self):
        result = self.repo("# nothing yet\n").check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("names no journey", result.stdout)

    def test_check_no_file_fails_but_filter_prints_nothing(self):
        repo = self.repo(GOOD)
        (repo.root / "tests" / "journeys.txt").unlink()
        self.assertEqual(repo.check().returncode, 1)
        quiet = repo.run("filter")
        self.assertEqual((quiet.returncode, quiet.stdout.strip()), (0, ""))

    def test_check_tests_under_bin_or_obj_dont_count(self):
        repo = self.repo(GOOD, tests="// none here\n")
        built = repo.root / "tests" / "Refunds.Tests" / "obj" / "Gen.cs"
        built.parent.mkdir(parents=True)
        built.write_text(TESTS, encoding="utf-8")
        self.assertEqual(repo.check().returncode, 1)


class FilterAndList(JourneysTestCase):
    def test_filter_none_quarantined_prints_nothing(self):
        repo = self.repo(GOOD)
        self.assertEqual(repo.run("filter").stdout.strip(), "")
        self.assertEqual(repo.run("filter", "--quarantined").stdout.strip(), "")

    def test_filter_two_quarantined_joins_them(self):
        held = GOOD.replace("refunds\n", "refunds  # quarantined: rebalance, #1, since 2026-12-01\n")
        repo = self.repo(held)
        self.assertEqual(repo.run("filter").stdout.strip(),
                         "FullyQualifiedName!~RefundTests.Cancel_RefundShows&FullyQualifiedName!~RefundTests.Outage_RefundsOnce")
        self.assertEqual(repo.run("filter", "--quarantined").stdout.strip(),
                         "FullyQualifiedName~RefundTests.Cancel_RefundShows|FullyQualifiedName~RefundTests.Outage_RefundsOnce")

    def test_list_shows_each_journey_and_its_state(self):
        held = GOOD.replace("GET /visits/{id}/refunds\n", "GET /visits/{id}/refunds  # quarantined: rebalance, #1, since 2026-12-01\n", 1)
        out = self.repo(held).run("list").stdout.splitlines()
        self.assertEqual(len(out), 2)
        self.assertIn("cancel-refund", out[0])
        self.assertIn("QUARANTINED (rebalance, #1, since 2026-12-01)", out[0])
        self.assertTrue(out[1].endswith("runs"))


class Production(JourneysTestCase):
    """The file as Windows writes it: a BOM and CRLF line endings."""

    def test_production_bom_and_crlf_read_the_same(self):
        repo = self.repo(GOOD, encoding="utf-8-sig", newline="\r\n")
        result = repo.check()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("2 journeys", result.stdout)

    def test_production_bom_and_crlf_quarantine_date_still_read(self):
        held = GOOD.replace("GET /visits/{id}/refunds\n", "GET /visits/{id}/refunds  # quarantined: rebalance, #1, since 2026-11-01\n", 1)
        result = self.repo(held, encoding="utf-8-sig", newline="\r\n").check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("quarantined 34 days", result.stdout)


if __name__ == "__main__":
    unittest.main()
