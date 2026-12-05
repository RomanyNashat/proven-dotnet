"""session_report.py: where a session's time went, each finding citing its transcript line."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "retrospective" / "scripts" / "session_report.py"


def prompt(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def call(n, name, **tool_input):
    return {"type": "assistant", "message": {"role": "assistant", "usage": {"output_tokens": 100, "input_tokens": 10,
            "cache_read_input_tokens": 1000 * n}, "content": [{"type": "tool_use", "id": f"t{n}", "name": name, "input": tool_input}]}}


def result(n, text, error=False):
    block = {"type": "tool_result", "tool_use_id": f"t{n}", "content": text}
    if error:
        block["is_error"] = True
    return {"type": "user", "message": {"role": "user", "content": [block]}}


class Transcript:
    def __init__(self, rows, name="s-1.jsonl", newline="\n"):
        self.dir = Path(tempfile.mkdtemp(prefix="session report "))
        self.path = self.dir / name
        with open(self.path, "w", encoding="utf-8", newline="") as f:
            f.write(newline.join(r if isinstance(r, str) else json.dumps(r) for r in rows) + newline)

    def run(self, *extra):
        return subprocess.run([sys.executable, str(SCRIPT), str(self.path), *extra], capture_output=True, text=True, encoding="utf-8")


class ReportTestCase(unittest.TestCase):
    def transcript(self, rows, **kw):
        t = Transcript(rows, **kw)
        self.addCleanup(shutil.rmtree, t.dir, True)
        return t


class Stories(ReportTestCase):
    def test_story_the_same_failing_build_ran_five_times_and_the_report_points_at_each(self):
        # Given a session that ran the same build five times, each failing the same way
        rows = [prompt("fix the build")]
        for n in range(1, 6):
            rows += [call(n, "Bash", command="dotnet build"), result(n, "error CS0246", error=True)]
        t = self.transcript(rows)
        # When the report is read
        out = t.run().stdout
        # Then it names the repeat and the stumble, with the lines to open
        self.assertIn("**Repeated work:** the same Bash call 5 times (s-1.jsonl:2, s-1.jsonl:4, s-1.jsonl:6", out)
        self.assertIn("**Stumble:** 5 failed Bash calls in a row", out)
        self.assertNotIn("dotnet build", out, "a command's text is never printed")
        self.assertNotIn("CS0246", out, "nor a tool's output")

    def test_story_the_done_gate_sent_the_turn_back_twice_and_the_report_counts_it(self):
        rows = [prompt("cancel a visit"), call(1, "Edit", file_path="/r/src/Cancel.cs"), result(1, "ok"),
                prompt("Stop hook feedback:\nDone gate: C# changed and no test result came after it."),
                call(2, "Bash", command="dotnet test"), result(2, "Failed!"),
                prompt("Stop hook feedback:\nDone gate: the last `dotnet test` was red"),
                prompt("Stop hook feedback:\nReview gate: hand-over without a review")]
        out = self.transcript(rows).run().stdout
        self.assertIn("**Sent back by the done gate:** 2 times (s-1.jsonl:4, s-1.jsonl:7)", out)
        self.assertIn("**Sent back by the review gate:** once (s-1.jsonl:8)", out)
        self.assertIn("1 prompts", out, "a hook's feedback isn't a prompt")

    def test_story_a_clean_session_says_so(self):
        out = self.transcript([prompt("what is HiLo?"), call(1, "Read", file_path="/r/a.md"), result(1, "x")]).run().stdout
        self.assertIn("- None: no repeated call, no stumble, nothing sent back.", out)


class Signals(ReportTestCase):
    def test_a_file_read_four_times_but_not_three(self):
        rows = [prompt("go")]
        for n in range(1, 5):
            rows += [call(n, "Read", file_path=f"/r/src/Slot.cs", offset=n), result(n, "x")]
        self.assertIn("**Read again:** Slot.cs 4 times", self.transcript(rows).run().stdout)
        self.assertNotIn("Read again", self.transcript(rows[:-2]).run().stdout)

    def test_two_repeats_arent_repeated_work(self):
        rows = [prompt("go"), call(1, "Bash", command="ls"), result(1, "a"), call(2, "Bash", command="ls"), result(2, "a")]
        self.assertNotIn("Repeated work", self.transcript(rows).run().stdout)

    def test_failures_of_different_tools_arent_a_stumble(self):
        rows = [prompt("go")]
        for n, tool in enumerate(("Bash", "Read", "Bash"), start=1):
            rows += [call(n, tool, x=n), result(n, "no", error=True)]
        out = self.transcript(rows).run().stdout
        self.assertNotIn("Stumble", out)
        self.assertIn("3 failed", out)

    def test_compacts_size_and_the_largest_result(self):
        rows = [prompt("go"), call(1, "Read", file_path="/r/big.cs"), result(1, "x" * 5000),
                {"type": "system", "subtype": "compact_boundary", "compactMetadata": {"preTokens": 667549}},
                call(9, "Grep", pattern="a"), result(9, "y")]
        out = self.transcript(rows).run().stdout
        self.assertIn("**Compact** at s-1.jsonl:4, from 667,549 tokens.", out)
        self.assertIn("Largest tool results: Read, 5,000 characters (s-1.jsonl:3); Grep, 1 characters", out)
        self.assertIn("the largest context 9,010 tokens (s-1.jsonl:5)", out)
        self.assertIn("200 output tokens", out)

    def test_json_carries_every_count(self):
        rows = [prompt("go"), call(1, "Bash", command="x"), result(1, "z", error=True)]
        data = json.loads(self.transcript(rows).run("--json").stdout)[0]
        self.assertEqual((1, 1, 1), (data["prompts"], data["tool_calls"], data["errors"]))

    def test_a_session_id_is_found_under_projects(self):
        home = Path(tempfile.mkdtemp(prefix="home "))
        self.addCleanup(shutil.rmtree, home, True)
        folder = home / ".claude" / "projects" / "-work-visits"
        folder.mkdir(parents=True)
        (folder / "abc.jsonl").write_text(json.dumps(prompt("hi")) + "\n", encoding="utf-8")
        done = subprocess.run([sys.executable, str(SCRIPT), "--session", "abc", "--home", str(home)], capture_output=True, text=True)
        self.assertIn("# abc.jsonl", done.stdout)
        missing = subprocess.run([sys.executable, str(SCRIPT), "--session", "nope", "--home", str(home)], capture_output=True, text=True)
        self.assertIn("no transcript for session nope", missing.stderr)

    def test_no_transcript_is_a_usage_error(self):
        self.assertEqual(2, subprocess.run([sys.executable, str(SCRIPT)], capture_output=True).returncode)


class Production(ReportTestCase):
    def test_production_crlf_a_bom_and_a_broken_line_are_read(self):
        rows = ["﻿" + json.dumps(prompt("go")), "{not json", call(1, "Bash", command="a"), result(1, "b", error=True)]
        out = self.transcript(rows, newline="\r\n").run().stdout
        self.assertIn("1 prompts, 1 tool calls, 1 failed", out)

    def test_production_an_arabic_prompt_prints_nothing_of_it(self):
        out = self.transcript([prompt("صلّح الحجز")]).run().stdout
        self.assertNotIn("الحجز", out)


if __name__ == "__main__":
    unittest.main()
