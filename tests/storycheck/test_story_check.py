"""story_check.py on a real-shaped story (fixture/story.md, cancelling a visit) and the code it touches
(fixture/src/Visits/CancelVisit.cs): each story is a way a story check goes wrong before anyone reads it."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[1] / ".claude" / "skills" / "story-check" / "scripts" / "story_check.py"
FIXTURE = HERE / "fixture"


def good_items():
    return [
        {"item": "empty", "verdict": "n/a", "reason": "a visit to cancel exists by definition"},
        {"item": "maximum", "verdict": "n/a", "reason": "one visit at a time"},
        {"item": "failure", "verdict": "gap", "question": "If the booking store is down, does the app say so or keep the visit shown as booked?"},
        {"item": "permission", "verdict": "code", "where": "src/Visits/CancelVisit.cs:8",
         "snippet": "visit.PatientId != patientId"},
        {"item": "duplicates", "verdict": "stated", "quote": "Cancelling a visit that is already cancelled changes nothing"},
        {"item": "interruption", "verdict": "n/a", "reason": "one request, nothing to resume"},
        {"item": "existing-data", "verdict": "gap", "question": "Visits booked through the old call centre have no patient id: may those be cancelled in the app?"},
        {"item": "language", "verdict": "stated", "quote": "shown in Arabic or English"},
        {"item": "touches", "verdict": "gap", "question": "Does the clinic's daily schedule export need to drop cancelled visits?"},
    ]


class Stories(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="story check "))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_check(self, items, story=FIXTURE / "story.md", repo=FIXTURE):
        report = self.tmp / "report.json"
        report.write_text(json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")
        return subprocess.run([sys.executable, str(SCRIPT), str(report), "--story", str(story), "--repo", str(repo)],
                              capture_output=True, text=True, encoding="utf-8")

    def replace(self, item, **fields):
        items = good_items()
        for i in items:
            if i["item"] == item:
                i.clear()
                i.update({"item": item, **fields})
        return items

    def test_story_a_grounded_check_rules_not_ready_with_its_questions_numbered(self):
        # Given a check where every settled case has its quote or its line of code
        result = self.run_check(good_items())
        # Then it shows, ruling first, the three questions to answer before building
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertTrue(result.stdout.startswith("Story check: NOT READY (3 questions)\n"))
        self.assertIn("1. If the booking store is down, does the app say so or keep the visit shown as booked? (failure)", result.stdout)
        self.assertIn("| permission | the code: src/Visits/CancelVisit.cs:8 |", result.stdout)

    def test_story_a_quote_the_story_never_said_is_refused(self):
        # Given a check that claims the story settles duplicates with words it doesn't have
        items = self.replace("duplicates", verdict="stated", quote="A second cancel returns 409 Conflict")
        result = self.run_check(items)
        # Then it isn't shown
        self.assertEqual(1, result.returncode)
        self.assertIn("duplicates: the quote isn't in the story: \"A second cancel returns 409 Conflict\"", result.stdout)

    def test_story_code_that_doesnt_hold_the_claim_is_refused(self):
        items = self.replace("failure", verdict="code", where="src/Visits/CancelVisit.cs:12",
                             snippet="catch (TimeoutRejectedException")
        result = self.run_check(items)
        self.assertEqual(1, result.returncode)
        self.assertIn("failure: src/Visits/CancelVisit.cs:12 doesn't hold `catch (TimeoutRejectedException`", result.stdout)

    def test_a_line_two_off_still_counts(self):
        items = self.replace("permission", verdict="code", where="src/Visits/CancelVisit.cs:10",
                             snippet="visit.PatientId != patientId")
        self.assertEqual(0, self.run_check(items).returncode)

    def test_a_file_that_isnt_there_is_refused(self):
        items = self.replace("permission", verdict="code", where="src/Visits/Policy.cs:3", snippet="Owner")
        self.assertIn("permission: src/Visits/Policy.cs doesn't exist", self.run_check(items).stdout)

    def test_story_a_question_the_story_answers_is_refused_naming_the_sentence(self):
        # Given a check that asks what the story already says
        items = self.replace("maximum", verdict="gap", question="How long before it starts can a patient cancel their visit?")
        result = self.run_check(items)
        # Then it names the sentence that answers it
        self.assertEqual(1, result.returncode)
        self.assertIn("maximum: the story may already answer this: \"AC1: A patient can cancel their own booked visit up to 2 "
                      "hours before it starts.\"", result.stdout)

    def test_the_same_question_with_a_reason_the_sentence_doesnt_answer_it_is_kept(self):
        items = self.replace("maximum", verdict="gap", question="How long before it starts can a patient cancel their visit?",
                             not_answered_because="AC1 says 2 hours, but not whose clock: the clinic's or the patient's")
        self.assertEqual(0, self.run_check(items).returncode)

    def test_story_an_open_question_is_refused_and_a_reading_to_correct_is_asked(self):
        # Given gaps asked as open questions: "why", "what about", "have you considered"
        for question in ("Why can a patient only cancel up to 2 hours before?", "What about errors?",
                         "Have you considered what happens on a holiday?", "ليه الإلغاء قبلها بساعتين؟"):
            items = self.replace("touches", verdict="gap", question=question)
            # When the check runs
            result = self.run_check(items)
            # Then it is refused: the question should name the case and the choice, or state a reading to correct
            self.assertEqual(1, result.returncode, question)
            self.assertIn("touches: an open question", result.stdout, question)

    def test_a_reading_to_correct_passes(self):
        items = self.replace("touches", verdict="gap",
                             question="I read the 2 hours on the clinic's clock, not the patient's phone: right, or the phone's?")
        self.assertEqual(0, self.run_check(items).returncode, self.run_check(items).stdout)

    def test_a_routine_item_left_out_is_refused(self):
        items = [i for i in good_items() if i["item"] != "interruption"]
        self.assertIn("interruption: no entry", self.run_check(items).stdout)

    def test_gap_without_a_question_and_na_without_a_reason(self):
        items = self.replace("touches", verdict="gap")
        items = [dict(i, reason="") if i["item"] == "empty" else i for i in items]
        out = self.run_check(items).stdout
        self.assertIn("touches: a gap needs the question to ask", out)
        self.assertIn("empty: n/a needs a reason", out)

    def test_story_a_team_case_is_required_once_its_list_is_given(self):
        # Given a team whose stories must also answer consent, listed in its own file
        team = self.tmp / "items.txt"
        team.write_text("# our cases\nconsent: whose consent the action needs\n\n", encoding="utf-8")
        report = self.tmp / "report.json"
        report.write_text(json.dumps({"items": good_items()}), encoding="utf-8")
        run = lambda: subprocess.run([sys.executable, str(SCRIPT), str(report), "--story", str(FIXTURE / "story.md"),
                                      "--repo", str(FIXTURE), "--items", str(team)], capture_output=True, text=True, encoding="utf-8")
        # Then a report that leaves it out is refused, naming it
        first = run()
        self.assertEqual(1, first.returncode)
        self.assertIn("consent: no entry (whose consent the action needs)", first.stdout)
        # And once it has an entry, checked like the others, the report passes
        report.write_text(json.dumps({"items": good_items() + [{"item": "consent", "verdict": "gap",
                                      "question": "Does cancelling need the patient's consent, or only the booking's owner?"}]}), encoding="utf-8")
        second = run()
        self.assertEqual(0, second.returncode, second.stdout)
        self.assertIn("NOT READY (4 questions)", second.stdout)

    def test_everything_settled_is_ready(self):
        items = [i if i["verdict"] != "gap" else {"item": i["item"], "verdict": "n/a", "reason": "settled with the lead"}
                 for i in good_items()]
        result = self.run_check(items)
        self.assertTrue(result.stdout.startswith("Story check: READY\n"), result.stdout)


# The console a Windows developer runs this in is cp1252: the Arabic story must still come out whole.
WINDOWS_CONSOLE = dict(os.environ, PYTHONIOENCODING="cp1252")


class Production(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="story check prod "))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_an_arabic_story_from_a_windows_checkout(self):
        # A story pasted from Jira in Arabic, with diacritics and the alef with hamza, saved with CRLF and a BOM;
        # the check quotes it without them and cites the code with a Windows path
        story = self.tmp / "story.md"
        story.write_bytes("﻿# إلغاء موعد\r\n\r\n- AC1: يُمكن للمريض إلغاء موعده قبل ساعتين من بدايته.\r\n".encode("utf-8"))
        repo = self.tmp / "repo"
        shutil.copytree(FIXTURE / "src", repo / "src")
        items = good_items()
        items[4] = {"item": "duplicates", "verdict": "stated", "quote": "يمكن للمريض الغاء موعده"}
        items[7] = {"item": "language", "verdict": "gap", "question": "Is the confirmation shown in English too?"}
        items[3]["where"] = "src\\Visits\\CancelVisit.cs:8"
        report = self.tmp / "report.json"
        report.write_bytes("﻿".encode() + json.dumps({"items": items}, ensure_ascii=False).encode("utf-8"))
        out = subprocess.run([sys.executable, str(SCRIPT), str(report), "--story", str(story), "--repo", str(repo)],
                             capture_output=True, text=True, encoding="utf-8", env=WINDOWS_CONSOLE)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        self.assertIn("NOT READY (4 questions)", out.stdout)

    def test_an_arabic_question_the_story_answers(self):
        story = self.tmp / "story.md"
        story.write_text("- AC1: يمكن للمريض إلغاء موعده قبل ساعتين من بدايته.\n", encoding="utf-8")
        items = good_items()
        items[1] = {"item": "maximum", "verdict": "gap", "question": "هل يمكن للمريض إلغاء موعده قبل ساعتين؟"}
        report = self.tmp / "report.json"
        report.write_text(json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")
        out = subprocess.run([sys.executable, str(SCRIPT), str(report), "--story", str(story), "--repo", str(FIXTURE)],
                             capture_output=True, text=True, encoding="utf-8", env=WINDOWS_CONSOLE)
        self.assertEqual(1, out.returncode)
        self.assertIn("maximum: the story may already answer this: \"AC1: يمكن للمريض إلغاء موعده قبل ساعتين من بدايته.\"", out.stdout)



class Edges(unittest.TestCase):
    """Each fails if one boundary in story_check.py moves."""

    setUp, tearDown, run_check, replace = Stories.setUp, Stories.tearDown, Stories.run_check, Stories.replace

    def code_at(self, line, snippet):
        items = self.replace("permission", verdict="code", where=f"src/Visits/CancelVisit.cs:{line}", snippet=snippet)
        return self.run_check(items)

    def test_the_cited_line_window_is_two_lines_each_way(self):
        self.assertEqual(0, self.code_at(6, "visit.PatientId != patientId").returncode, "two lines after the cited one")
        self.assertIn("doesn't hold", self.code_at(5, "visit.PatientId != patientId").stdout, "three lines after")
        self.assertIn("doesn't hold", self.code_at(11, "visit.PatientId != patientId").stdout, "three lines before")
        self.assertEqual(0, self.code_at(2, "namespace Visits").returncode, "the first line, cited from the second")
        self.assertEqual(0, self.code_at(1, "namespace Visits").returncode, "line 1 itself")

    def test_a_line_past_the_end_names_the_file_and_its_length(self):
        self.assertIn("src/Visits/CancelVisit.cs has 14 lines, not 99", self.code_at(99, "x").stdout)

    def test_two_questions_are_plural(self):
        items = self.replace("touches", verdict="n/a", reason="nothing else reads visits")
        self.assertTrue(self.run_check(items).stdout.startswith("Story check: NOT READY (2 questions)\n"))

    def answers(self, story_text, question):
        story = self.tmp / "story.md"
        story.write_text(story_text, encoding="utf-8")
        items = self.replace("maximum", verdict="gap", question=question)
        return "the story may already answer this" in self.run_check(items, story=story).stdout

    def test_a_two_word_sentence_can_answer_a_two_word_question(self):
        self.assertTrue(self.answers("# Refunds\n\nRefunds instant.\n", "Refunds instant?"))

    def test_three_letter_words_count(self):
        self.assertTrue(self.answers("# Fee\n\nFee: SAR 50, kept.\n", "Is the fee kept?"))

    def test_stop_words_dont_dilute_the_question(self):
        self.assertTrue(self.answers("# Fee\n\nFee: SAR 50, kept.\n", "Is the fee kept, and what about that?"))

    def json_ready(self, items):
        report = self.tmp / "report.json"
        report.write_text(json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")
        done = subprocess.run([sys.executable, str(SCRIPT), str(report), "--story", str(FIXTURE / "story.md"),
                               "--repo", str(FIXTURE), "--json"], capture_output=True, text=True, encoding="utf-8")
        return json.loads(done.stdout)["ready"]

    def test_json_ready_only_with_no_problem_and_no_open_question(self):
        settled = [i if i["verdict"] != "gap" else {"item": i["item"], "verdict": "n/a", "reason": "settled"} for i in good_items()]
        self.assertTrue(self.json_ready(settled))
        self.assertFalse(self.json_ready(good_items()), "open questions")
        self.assertFalse(self.json_ready(settled[1:]), "a routine item missing")

    def test_the_story_is_required(self):
        done = subprocess.run([sys.executable, str(SCRIPT), str(FIXTURE / "story.md")], capture_output=True, text=True)
        self.assertEqual(2, done.returncode)


class Rounds(unittest.TestCase):
    """Questions are asked in rounds: one that waits on an open answer comes after it."""

    setUp, tearDown, run_check, replace = Stories.setUp, Stories.tearDown, Stories.run_check, Stories.replace

    def items(self, **changes):
        items = good_items()
        for item, extra in changes.items():
            for i in items:
                if i["item"] == item.replace("_", "-"):
                    i.update(extra)
        return items

    def test_story_a_question_that_depends_on_another_waits_for_its_answer(self):
        # Given the export question only matters once we know whether old call-centre visits can be cancelled
        items = self.items(touches={"after": "existing-data"},
                           existing_data={"recommend": "No: those stay with the call centre."})
        # When the check prints its questions
        out = self.run_check(items).stdout
        # Then the first round asks what waits on nothing, with the recommended answer, and the export waits
        first, then = out.split("Then, once those are answered:")
        self.assertIn("2. Visits booked through the old call centre", first)
        self.assertIn("   Recommended: No: those stay with the call centre.", first)
        self.assertNotIn("daily schedule export", first)
        self.assertIn("- Does the clinic's daily schedule export need to drop cancelled visits? (touches, after existing-data)", then)
        self.assertIn("NOT READY (3 questions)", out)

    def test_waiting_on_a_settled_item_is_asked_now(self):
        out = self.run_check(self.items(touches={"after": "permission"})).stdout
        self.assertIn("3. Does the clinic's daily schedule export", out)
        self.assertNotIn("Then, once those are answered", out)

    def test_no_recommendation_prints_no_line(self):
        self.assertNotIn("Recommended:", self.run_check(good_items()).stdout)

    def test_an_after_that_names_nothing_or_itself_is_refused(self):
        out = self.run_check(self.items(touches={"after": "pricing"})).stdout
        self.assertIn("touches: `after` names 'pricing', which isn't an item here", out)
        out = self.run_check(self.items(touches={"after": "touches"})).stdout
        self.assertIn("touches: `after` names itself", out)

    def test_a_loop_is_refused(self):
        out = self.run_check(self.items(touches={"after": "failure"}, failure={"after": "existing-data"},
                                        existing_data={"after": "touches"})).stdout
        self.assertIn("touches: `after` goes round in a loop (touches -> failure -> existing-data -> touches)", out)

    def test_a_chain_into_someone_elses_loop_isnt_called_a_loop_of_its_own(self):
        out = self.run_check(self.items(empty={"after": "failure"}, failure={"after": "existing-data"},
                                        existing_data={"after": "failure"})).stdout
        self.assertNotIn("empty: `after` goes round", out)
        self.assertIn("failure: `after` goes round in a loop", out)

if __name__ == "__main__":
    unittest.main()
