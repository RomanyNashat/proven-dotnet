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


REPO = SCRIPT.parents[4]
sys.path.insert(0, str(SCRIPT.parent))
import session_report  # noqa: E402

OPUS = "claude-opus-5-6"


def at(row, minute, branch="main", **more):
    """The row as Claude Code writes it: when, and on which branch."""
    hour, left = divmod(minute, 60)
    return {**row, "timestamp": f"2026-12-20T{8 + hour:02d}:{left:02d}:00.000Z", "gitBranch": branch, "uuid": f"u{minute}-{branch}-{id(row)}", **more}


def answer(message_id, model=OPUS, output=1_000_000, blocks=1, **usage):
    """One answer of the model, written as Claude Code does: a row for each block, every row with the same usage."""
    row = {"type": "assistant", "message": {"role": "assistant", "id": message_id, "model": model, "content": [{"type": "text", "text": "x"}],
                                            "usage": {"input_tokens": 0, "output_tokens": output, **usage}}}
    return [dict(row) for _ in range(blocks)]


def ledger(n, command, minute, branch="main"):
    return [at(call(n, "Bash", command=f"python ~/.claude/skills/story-flow/scripts/ledger.py {command}"), minute, branch),
            at(result(n, "ok"), minute, branch)]


class CostAndTime(ReportTestCase):
    def report(self, rows, **kw):
        t = self.transcript(rows, **kw)
        done = t.run()
        self.assertEqual("", done.stderr)
        return done.stdout, json.loads(t.run("--json").stdout)[0]["stories"]

    def test_story_two_stories_in_one_session_each_show_their_cost_and_time(self):
        # Given a demo session: a question on main, DEMO-1 for 30 minutes with a 20-minute wait in it, then DEMO-2
        rows = [at(prompt("what is HiLo?"), 0), at(answer("m0", output=50_000)[0], 1),
                at(prompt("build it"), 5, "feature/DEMO-1/cancel-visit"), at(answer("m1", output=100_000)[0], 15, "feature/DEMO-1/cancel-visit"),
                at(prompt("yes"), 35, "feature/DEMO-1/cancel-visit"), at(answer("m2", output=50_000)[0], 40, "feature/DEMO-1/cancel-visit"),
                at(prompt("next"), 41, "feature/DEMO-2/slots"), at(answer("m3", output=10_000)[0], 44, "feature/DEMO-2/slots")]
        # When the report is read
        out, stories = self.report(rows)
        # Then each story has its own line: 150,000 output tokens at $20 a million is $3.00, 15 minutes working, 20 waiting.
        # The minutes between two stories belong to neither
        self.assertIn("| DEMO-1 | $3.00 | 15 min | 20 min | 150,000 | 2 |", out)
        self.assertIn("| DEMO-2 | $0.20 | 3 min | 0 min | 10,000 | 1 |", out)
        self.assertIn("| no story | $1.00 | 1 min | 0 min | 50,000 | 1 |", out)
        self.assertEqual(["DEMO-1", "DEMO-2", None], [s["story"] for s in stories])
        # And it says what the money is, and what it can't show
        self.assertIn("list prices of 2026-12-25", out)
        self.assertIn("not a bill", out)
        self.assertNotIn("saved", out)

    def test_story_the_prepare_stage_on_main_belongs_to_its_story(self):
        # Given a story started in the ledger before its branch exists, then finished, then other work on main
        rows = [at(prompt("start DEMO-7"), 0), *ledger(1, 'start DEMO-7 --title "Cancel a visit"', 1), at(answer("m1")[0], 5),
                *ledger(2, 'stage DEMO-7 done --decision "yes"', 6), at(prompt("something else"), 8), at(answer("m2")[0], 9)]
        out, stories = self.report(rows)
        by = {s["story"]: s for s in stories}
        self.assertEqual(20.0, round(by["DEMO-7"]["cost"], 2))
        self.assertEqual(20.0, round(by[None]["cost"], 2))
        self.assertNotIn("Cancel a visit", out)

    def test_an_agent_that_is_done_doesnt_end_the_story(self):
        rows = [*ledger(1, "start DEMO-7", 0), *ledger(2, "agent DEMO-7 done code-reviewer", 1), at(answer("m1")[0], 5)]
        self.assertEqual(["DEMO-7"], [s["story"] for s in self.report(rows)[1]])

    def test_a_key_is_where_a_branch_name_starts_a_part(self):
        for branch, key in (("feature/DEMO-3/words", "DEMO-3"), ("fix/demo-3-words", "DEMO-3"), ("DEMO-3", "DEMO-3"),
                            ("fix/hooks-read-utf-8", None), ("main", None), ("HEAD", None), ("", None)):
            with self.subTest(branch=branch):
                self.assertEqual(key, session_report.on_branch({"gitBranch": branch}))

    def test_story_a_reviewer_that_ran_beside_the_session_is_paid_for_by_its_story(self):
        # Given a session whose subagent wrote its own transcript, on no named branch
        t = self.transcript([at(prompt("review it"), 0, "feature/DEMO-1/x"), at(answer("m1")[0], 1, "feature/DEMO-1/x"),
                             at(result(1, "done"), 9, "feature/DEMO-1/x")])
        folder = t.dir / "s-1" / "subagents"
        folder.mkdir(parents=True)
        (folder / "agent-a1.jsonl").write_text("\n".join(json.dumps(r) for r in [
            at(prompt("look for leaks"), 2, "HEAD", isSidechain=True), at(answer("sub1")[0], 5, "HEAD", isSidechain=True)]), encoding="utf-8")
        story, = json.loads(t.run("--json").stdout)[0]["stories"]
        # Then its cost is in the story, and its time, which ran beside the session's, isn't added
        self.assertEqual(("DEMO-1", 40.0, 9), (story["story"], round(story["cost"], 2), story["working_minutes"]))

    def test_an_answer_written_as_several_rows_is_counted_once(self):
        out, stories = self.report([at(prompt("go"), 0), *(at(r, 1) for r in answer("m1", blocks=4))])
        self.assertEqual((1_000_000, 1, 20.0), (stories[0]["output_tokens"], stories[0]["requests"], round(stories[0]["cost"], 2)))
        self.assertIn("1,000,000 output tokens", out)

    def test_a_question_to_the_developer_and_a_long_silence_are_waiting(self):
        ask = {**call(1, "AskUserQuestion", questions=[]), "message": {**call(1, "AskUserQuestion")["message"], "id": "q1", "model": OPUS}}
        rows = [at(prompt("go"), 0), at(ask, 2), at(result(1, "the first"), 12), at(answer("m1")[0], 13),
                at(result(9, "the laptop slept"), 100)]
        story, = self.report(rows)[1]
        self.assertEqual((3, 97), (story["working_minutes"], story["waiting_minutes"]))

    def test_a_model_with_no_price_is_named_and_not_called_free(self):
        out, stories = self.report([at(prompt("go"), 0), at(answer("m1", model="claude-next-9")[0], 1), at(answer("m2")[0], 2)])
        self.assertIn("| no story | $20.00 + ? |", out)
        self.assertIn("no price for claude-next-9", out)
        self.assertEqual(["claude-next-9"], stories[0]["unpriced"])

    def test_an_old_transcript_with_no_times_or_models_still_reports(self):
        out = self.transcript([prompt("go"), call(1, "Bash", command="a"), result(1, "b")]).run()
        self.assertEqual(0, out.returncode, out.stderr)
        self.assertIn("| no story | ? | ? | ? | 100 | 1 |", out.stdout)

    def test_claude_codes_own_total_is_shown_beside_it(self):
        rows = [at(prompt("go"), 0), at(answer("m1")[0], 1), {"type": "cost-state", "totalCostUSD": 12.5}, {"type": "cost-state", "totalCostUSD": 21.25}]
        self.assertIn("Claude Code's own total for the whole session: $21.25", self.report(rows)[0])


class OneStory(ReportTestCase):
    def test_story_the_cost_of_a_story_that_took_three_sessions(self):
        # Given DEMO-1 worked on in two sessions of one repo and one of another, one of them resumed with its old rows copied
        home = Path(tempfile.mkdtemp(prefix="home "))
        self.addCleanup(shutil.rmtree, home, True)
        branch = "feature/DEMO-1/cancel"
        first = [at(prompt("go"), 0, branch), at(answer("a1")[0], 10, branch)]
        sessions = {"-work-visits/one.jsonl": first,
                    "-work-visits/two.jsonl": first + [at(prompt("go on"), 20, branch), at(answer("a2")[0], 25, branch)],
                    "-work-desk/three.jsonl": [at(prompt("go"), 60, branch), at(answer("a3")[0], 62, branch),
                                               at(prompt("another"), 63, "feature/DEMO-11/x"), at(answer("a4")[0], 64, "feature/DEMO-11/x")],
                    "-work-desk/other.jsonl": [at(prompt("DEMO-11"), 0, "feature/DEMO-11/x"), at(answer("a5")[0], 1, "feature/DEMO-11/x")]}
        for name, rows in sessions.items():
            path = home / ".claude" / "projects" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        run = lambda key: subprocess.run([sys.executable, str(SCRIPT), "--story", key, "--home", str(home)], capture_output=True, text=True, encoding="utf-8")  # noqa: E731
        out = run("DEMO-1").stdout
        # Then one table has a line for each session and a total, and the copied rows count once
        self.assertIn("# DEMO-1", out)
        self.assertIn("| **Total** | $60.00 | 17 min | 10 min | 3,000,000 | 3 |", out)
        for name in ("one.jsonl", "two.jsonl", "three.jsonl"):
            self.assertIn(f"| {name} |", out)
        self.assertNotIn("other.jsonl", out)
        self.assertNotIn("DEMO-11", out)
        missing = run("DEMO-404")
        self.assertEqual(1, missing.returncode)
        self.assertIn("no session worked on DEMO-404", missing.stderr)


class Prices(unittest.TestCase):
    def test_the_prices_give_what_claude_code_itself_reported_for_real_runs(self):
        # The eval runs this repo keeps carry Claude Code's own cost for each model
        checked = 0
        for path in (REPO / "tests" / "evals").glob("**/usage.json"):
            text = path.read_text(encoding="utf-8").strip()
            for model, used in ((json.loads(text).get("modelUsage") or {}) if text else {}).items():
                if used.get("costBasis") != "list":
                    continue
                usage = {"input_tokens": used["inputTokens"], "output_tokens": used["outputTokens"], "cache_read_input_tokens": used["cacheReadInputTokens"],
                         "cache_creation_input_tokens": used["cacheCreationInputTokens"],
                         "cache_creation": {"ephemeral_5m_input_tokens": used["cacheCreationEphemeral5mInputTokens"],
                                            "ephemeral_1h_input_tokens": used["cacheCreationEphemeral1hInputTokens"]},
                         "server_tool_use": {"web_search_requests": used["webSearchRequests"]}}
                self.assertAlmostEqual(used["costUSD"], session_report.price(model, usage), places=6, msg=str(path))
                checked += 1
        self.assertGreater(checked, 0, "no kept run to check the prices against")

    def test_what_changes_a_price(self):
        price = session_report.price
        million = {"input_tokens": 1_000_000}
        self.assertEqual(4.0, price("claude-opus-5-6", million))
        self.assertEqual(4.0, price("claude-opus-5-6[1m]", million))
        self.assertEqual(1.0, price("claude-haiku-4-5-20251001", million))
        self.assertEqual(8.0, price("claude-opus-5-6", {**million, "speed": "fast"}))
        self.assertAlmostEqual(4.4, price("claude-opus-5-6", {**million, "inference_geo": "us"}))
        self.assertEqual(5.0, price("claude-opus-5-6", {"cache_creation_input_tokens": 1_000_000}))
        self.assertAlmostEqual(0.01, price("claude-opus-5-6", {"server_tool_use": {"web_search_requests": 1}}))
        # Haiku 5.5 costs more once the whole prompt, its cache reads included, passes 100,000 tokens
        self.assertAlmostEqual(0.01, price("claude-haiku-5-5", {"input_tokens": 100_000}))
        self.assertAlmostEqual(0.0050005 + 0.00005 * 0 + 0.05 * 0.1, price("claude-haiku-5-5", {"input_tokens": 10_001, "cache_read_input_tokens": 100_000}))
        for unknown in ("claude-opus-9", "claude-opus-5-61", "gpt-x", "", None):
            self.assertIsNone(price(unknown, million))


class NoClaimOfASaving(unittest.TestCase):
    def test_skill_evals_says_a_saving_needs_a_measured_baseline(self):
        text = (REPO / ".claude" / "skills" / "skill-evals" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("No report says it saved time, tokens or money without a baseline that was measured", " ".join(text.split()))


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
