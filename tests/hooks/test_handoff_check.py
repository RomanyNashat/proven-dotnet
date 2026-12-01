"""handoff-check.py: an agent in a story's flow ends with the same handoff block (done, files, decisions,
open, next_needs, evidence), so the next agent and the ledger get what they need without reading the
whole conversation. A block missing a field sends the agent back once or twice, then lets it finish."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.join(HERE, "..", "..", ".claude", "hooks", "handoff-check.py")

GOOD = {"done": "T1: a cancelled visit frees its slot", "files": ["src/Visits/CancelVisit.cs"],
        "decisions": ["kept the slot row, cleared its visit id"], "open": [],
        "next_needs": "QA checks AC1 and EC1 each fail on a wrong slot", "evidence": ["CancelVisitTests: 4 passed"]}


def answer(block, prose="Done. Here is the handoff."):
    return f"{prose}\n\n```json\n{json.dumps(block, indent=1)}\n```\n"


class HandoffCheck(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="handoff ")
        self.addCleanup(shutil.rmtree, self.home, True)

    def stop(self, message=None, transcript=None, agent="tdd-guide", active=False):
        event = {"hook_event_name": "SubagentStop", "session_id": "s1", "agent_id": "a1", "agent_type": agent,
                 "stop_hook_active": active}
        if message is not None:
            event["last_assistant_message"] = message
        if transcript:
            event["agent_transcript_path"] = transcript
        env = {**os.environ, "HOME": self.home, "USERPROFILE": self.home}
        return subprocess.run([sys.executable, HOOK], input=json.dumps(event), capture_output=True, text=True,
                              encoding="utf-8", env=env)

    def test_an_answer_ending_with_the_whole_handoff_passes(self):
        self.assertEqual(0, self.stop(answer(GOOD)).returncode)

    def test_story_tdd_guide_finished_without_saying_what_the_next_agent_needs(self):
        # Given tdd-guide's answer whose handoff leaves out next_needs and evidence
        block = {k: v for k, v in GOOD.items() if k not in ("next_needs", "evidence")}
        # When it stops
        done = self.stop(answer(block))
        # Then it is sent back, told which fields are missing and the shape
        self.assertEqual(2, done.returncode)
        self.assertIn("next_needs", done.stderr)
        self.assertIn("evidence", done.stderr)
        self.assertIn('"done"', done.stderr)

    def test_an_answer_with_no_block_is_sent_back(self):
        done = self.stop("All done, the tests pass.")
        self.assertEqual(2, done.returncode)
        self.assertIn("```json", done.stderr)

    def test_a_field_of_the_wrong_kind_is_named(self):
        done = self.stop(answer({**GOOD, "files": "src/Visits/CancelVisit.cs"}))
        self.assertEqual(2, done.returncode)
        self.assertIn("files: a list", done.stderr)

    def test_done_with_no_evidence_is_sent_back(self):
        done = self.stop(answer({**GOOD, "evidence": []}))
        self.assertEqual(2, done.returncode)
        self.assertIn("evidence", done.stderr)

    def test_story_the_context_ran_out_and_the_agent_says_so_instead_of_cutting_it_short(self):
        # Given an agent that couldn't fit the work, and says where it stopped
        block = {**GOOD, "done": "T1 half: the endpoint, not the slot release", "evidence": [],
                 "stopped": "context: the slot code and its tests didn't fit; start T1 again from SlotStore"}
        # Then the handoff is accepted without evidence, because it says why
        self.assertEqual(0, self.stop(answer(block)).returncode)

    def test_after_two_asks_it_lets_the_agent_finish(self):
        self.assertEqual(2, self.stop("no block").returncode)
        self.assertEqual(2, self.stop("no block", active=True).returncode)
        self.assertEqual(0, self.stop("no block", active=True).returncode)

    def test_the_answer_is_read_from_the_agents_transcript_when_the_event_has_no_message(self):
        path = os.path.join(self.home, "agent.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "message": {"content": "build T1"}}) + "\n")
            f.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": answer(GOOD)}]}}) + "\n")
        self.assertEqual(0, self.stop(transcript=path).returncode)

    def test_production_an_answer_with_windows_line_ends(self):
        self.assertEqual(0, self.stop(answer(GOOD).replace("\n", "\r\n")).returncode)

    def test_the_schema_the_hook_checks_is_the_one_shipped_for_workflows(self):
        schema = os.path.join(HERE, "..", "..", ".claude", "skills", "story-flow", "handoff.schema.json")
        with open(schema, encoding="utf-8") as f:
            required = json.load(f)["required"]
        self.assertEqual(["done", "files", "decisions", "open", "next_needs", "evidence"], required)


if __name__ == "__main__":
    unittest.main()
