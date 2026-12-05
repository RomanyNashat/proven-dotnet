"""incident.py: an incident while it runs, kept as a timeline a postmortem can read."""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[1] / ".claude" / "skills" / "production-diagnostics" / "scripts" / "incident.py"


class IncidentTestCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.dir = self.root / "2026-12-05-bookings"

    def run_cmd(self, *args: str, at: str, env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), args[0], "--dir", str(self.dir), "--now", at, *args[1:]],
                              capture_output=True, text=True, encoding="utf-8", env={**os.environ, **(env or {})})

    def ok(self, *args: str, at: str) -> str:
        result = self.run_cmd(*args, at=at)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def fails(self, *args: str, at: str) -> str:
        result = self.run_cmd(*args, at=at)
        self.assertEqual(result.returncode, 1, result.stdout)
        return result.stderr

    def events(self) -> list[dict]:
        with open(self.dir / "events.csv", encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def started(self, severity: str = "1", at: str = "2026-12-05T21:00:00+03:00") -> None:
        self.ok("start", "--severity", severity, "--summary", "Bookings fail with 500", "--tz", "+03:00", at=at)


class Stories(IncidentTestCase):
    def test_story_bookings_fail_at_night_a_hypothesis_overruns_an_update_is_late_then_the_fix(self):
        # Given bookings failing since 21:00 Riyadh time, opened as severity 1
        self.started()
        self.ok("note", "Release 4.2 deployed at 20:55", "--source", "deploy history", at="2026-12-05T21:02:00+03:00")

        # When the first hypothesis runs past its fifteen minutes
        self.assertIn("H1 until 21:18 (+03:00)", self.ok("try", "Database pool exhausted", "--predicts", "the chart shows it", at="2026-12-05T21:03:00+03:00"))
        over = self.ok("status", at="2026-12-05T21:20:00+03:00")

        # Then status says so, and says what to do
        self.assertIn("H1 OVER ITS BOX by 2 min", over)
        self.assertIn("Rule it in or out", over)

        # When it is ruled out and the next one is confirmed, and the half-hour passes with no update
        self.ok("result", "H1", "ruled-out", "--evidence", "pool at 12/100 on the APM chart 21:00-21:20", at="2026-12-05T21:21:00+03:00")
        self.ok("try", "Cache port changed in the release", "--predicts", "the chart shows it", at="2026-12-05T21:22:00+03:00")
        self.ok("result", "H2", "confirmed", "--evidence", "connection timeouts to cache:6379 from 20:56", at="2026-12-05T21:27:00+03:00")
        late = self.ok("status", at="2026-12-05T21:31:00+03:00")
        self.assertIn("UPDATE LATE since 21:30 (+03:00)", late)

        # Then the drafted update says what was found and ruled out, and when the next one comes
        draft = self.ok("update", "--impact", "about 40 bookings failed", at="2026-12-05T21:32:00+03:00")
        self.assertIn("Cause found: Cache port changed in the release", draft)
        self.assertIn("Ruled out: Database pool exhausted", draft)
        self.assertIn("Next update by 22:02 (+03:00)", draft)
        self.assertIn("send it yourself", draft)

        # And on close, the timeline holds every step in order, in UTC, for the postmortem
        self.ok("close", "--fix", "Port set back; pods restarted", at="2026-12-05T21:40:00+03:00")
        rows = self.events()
        self.assertEqual([r["time"] for r in rows], sorted(r["time"] for r in rows))
        self.assertEqual(rows[0]["time"], "2026-12-05T18:00:00Z")
        self.assertEqual(rows[-1]["what"], "Closed: Port set back; pods restarted")
        self.assertTrue(any(r["what"].startswith("H1 ruled-out") for r in rows))
        self.assertIn("Closed 21:40", self.ok("status", at="2026-12-05T22:00:00+03:00"))

    def test_story_a_note_with_a_patient_id_and_an_email_reaches_the_timeline_masked(self):
        # Given an incident, and a note pasted from a support thread
        self.started()

        # When it carries a national id and an email
        self.ok("note", "Patient 1098765432 (a.person@example.test) could not book", at="2026-12-05T21:05:00+03:00")

        # Then the shared timeline keeps neither
        text = (self.dir / "events.csv").read_text(encoding="utf-8")
        self.assertNotIn("1098765432", text)
        self.assertNotIn("a.person@example.test", text)
        self.assertIn("******5432", text)


class Rules(IncidentTestCase):
    def test_one_hypothesis_at_a_time(self):
        self.started()
        self.ok("try", "pool", "--predicts", "the chart shows it", at="2026-12-05T21:01:00+03:00")
        self.assertIn("H1 is still open", self.fails("try", "cache", "--predicts", "x", at="2026-12-05T21:02:00+03:00"))

    def test_result_needs_evidence(self):
        self.started()
        self.ok("try", "pool", "--predicts", "the chart shows it", at="2026-12-05T21:01:00+03:00")
        self.assertIn("names its evidence", self.fails("result", "H1", "ruled-out", "--evidence", " ", at="2026-12-05T21:02:00+03:00"))

    def test_result_twice_or_unknown_fails(self):
        self.started()
        self.ok("try", "pool", "--predicts", "the chart shows it", at="2026-12-05T21:01:00+03:00")
        self.ok("result", "H1", "ruled-out", "--evidence", "chart", at="2026-12-05T21:02:00+03:00")
        self.assertIn("already ruled-out", self.fails("result", "H1", "confirmed", "--evidence", "x", at="2026-12-05T21:03:00+03:00"))
        self.assertIn("no hypothesis H9", self.fails("result", "H9", "confirmed", "--evidence", "x", at="2026-12-05T21:03:00+03:00"))

    def test_close_with_an_open_hypothesis_fails(self):
        self.started()
        self.ok("try", "pool", "--predicts", "the chart shows it", at="2026-12-05T21:01:00+03:00")
        self.assertIn("H1 still open", self.fails("close", "--fix", "restart", at="2026-12-05T21:10:00+03:00"))

    def test_nothing_after_close(self):
        self.started()
        self.ok("close", "--fix", "restart", at="2026-12-05T21:10:00+03:00")
        self.assertIn("closed", self.fails("note", "late", at="2026-12-05T21:11:00+03:00"))

    def test_start_twice_fails(self):
        self.started()
        self.assertIn("already holds", self.fails("start", "--severity", "2", "--summary", "x", at="2026-12-05T21:01:00+03:00"))

    def test_severity_out_of_range_fails(self):
        self.assertIn("1 (worst) to 4", self.fails("start", "--severity", "5", "--summary", "x", at="2026-12-05T21:00:00Z"))

    def test_a_command_before_start_fails(self):
        self.assertIn("run 'start' first", self.fails("status", at="2026-12-05T21:00:00Z"))

    def test_now_without_an_offset_fails(self):
        result = self.run_cmd("start", "--severity", "1", "--summary", "x", at="2026-12-05T21:00:00")
        self.assertEqual(result.returncode, 1)
        self.assertIn("needs an offset", result.stderr)

    def test_bad_tz_fails(self):
        self.assertIn("fixed offset", self.fails("start", "--severity", "1", "--summary", "x", "--tz", "Asia/Riyadh", at="2026-12-05T21:00:00Z"))

    def test_cadence_by_severity(self):
        self.started(severity="2")
        self.assertIn("Next update due 22:00", self.ok("status", at="2026-12-05T21:10:00+03:00"))

    def test_severity_four_has_no_cadence_unless_set(self):
        self.started(severity="4")
        self.assertIn("No update cadence", self.ok("status", at="2026-12-05T23:00:00+03:00"))

    def test_status_with_no_hypothesis_asks_for_one(self):
        self.started()
        self.assertIn("No hypothesis yet", self.ok("status", at="2026-12-05T21:05:00+03:00"))

    def test_status_open_hypothesis_shows_minutes_left(self):
        self.started()
        self.ok("try", "pool", "--predicts", "the chart shows it", at="2026-12-05T21:01:00+03:00")
        self.assertIn("H1 open, 11 min left", self.ok("status", at="2026-12-05T21:05:00+03:00"))

    def test_note_at_an_earlier_time_lands_in_order(self):
        self.started(at="2026-12-05T21:10:00+03:00")
        self.ok("note", "Release 4.2 deployed", "--at", "2026-12-05T20:55:00+03:00", at="2026-12-05T21:12:00+03:00")
        rows = self.events()
        self.assertEqual([r["what"] for r in rows][0], "Release 4.2 deployed")
        self.assertEqual(rows[0]["time"], "2026-12-05T17:55:00Z")

    def test_note_at_a_later_time_fails(self):
        self.started()
        self.assertIn("can't be later than now",
                      self.fails("note", "soon", "--at", "2026-12-05T22:00:00+03:00", at="2026-12-05T21:01:00+03:00"))

    def test_state_file_is_json_with_the_summary(self):
        self.started()
        state = json.loads((self.dir / "incident.json").read_text(encoding="utf-8"))
        self.assertEqual((state["severity"], state["every"], state["tz"]), (1, 30, "+03:00"))


class Production(IncidentTestCase):
    """On a slim machine: no tzdata, UTC, and a timeline that opens the same on Windows."""

    def test_production_no_tzdata_utc_the_shown_times_use_the_fixed_offset(self):
        env = {"TZ": "UTC", "TZDIR": "/nonexistent-tzdata"}
        result = self.run_cmd("start", "--severity", "1", "--summary", "x", "--tz", "+03:00", at="2026-12-05T18:00:00Z", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("first update due 21:30 (+03:00)", result.stdout)

    def test_production_events_file_has_one_header_and_no_blank_lines(self):
        self.started()
        self.ok("note", "a, with a comma", at="2026-12-05T21:01:00+03:00")
        raw = (self.dir / "events.csv").read_bytes()
        self.assertEqual(raw.count(b"time,what,source"), 1)
        self.assertNotIn(b"\r\n\r\n", raw)
        self.assertEqual(self.events()[1]["what"], "a, with a comma")



class Predictions(IncidentTestCase):
    def test_a_hypothesis_without_a_prediction_is_refused(self):
        self.started()
        self.assertIn("says what it predicts", self.fails("try", "pool", "--predicts", " ", at="2026-12-05T21:01:00+03:00"))

    def test_the_prediction_shows_in_the_status_and_the_timeline(self):
        self.started()
        self.ok("try", "Database pool exhausted", "--predicts", "pool at 100/100 on the APM chart", at="2026-12-05T21:01:00+03:00")
        self.assertIn("(predicts: pool at 100/100 on the APM chart)", self.ok("status", at="2026-12-05T21:02:00+03:00"))
        self.assertIn("predicts: pool at 100/100", self.events()[-1]["what"])

if __name__ == "__main__":
    unittest.main()
