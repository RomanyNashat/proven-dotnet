"""The TDD gate in tdd-guide's frontmatter (tdd-gate.py).

Story tests drive the hook the way Claude Code does, event by event, with the inputs a real session sent
(probed 2026-11-16 on 2.1.325): a passing Bash command reaches PostToolUse with its stdout in
tool_response, a failing one reaches PostToolUseFailure with "Exit code 1" and its output in `error`, and
the agent's Stop hook arrives as SubagentStop. Production tests use a Windows machine's shapes.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(HERE, "..", "..", ".claude", "hooks", "tdd-gate.py")
REPO = "/work/visits-service"

FAILED = ("Build succeeded.\nFailed SkillSamples.CancelVisitTests.Cancel_AnHourBefore_FreesTheSlot [12 ms]\n"
          "Failed!  - Failed:     1, Passed:     4, Skipped:     0, Total:     5, Duration: 210 ms")
PASSED = "Passed!  - Failed:     0, Passed:     5, Skipped:     0, Total:     5, Duration: 190 ms"
NO_COMPILE = ("CancelVisitTests.cs(14,23): error CS0246: The type or namespace name 'CancelVisit' could not be found\n"
              "Build FAILED.")


class Session:
    """One tdd-guide run: the same session and agent id on every event, as Claude Code sends them."""

    def __init__(self, folder, agent="a400bdae", cwd=REPO):
        self.folder, self.agent, self.cwd = folder, agent, cwd

    def send(self, mode, event, env=None):
        event = {"session_id": "s-1", "agent_id": self.agent, "agent_type": "tdd-guide", "cwd": self.cwd, **event}
        environment = dict(env or os.environ, PROVEN_TDD_GATE_DIR=self.folder)
        return subprocess.run([sys.executable, GATE, mode], input=json.dumps(event), capture_output=True,
                              text=True, encoding="utf-8", env=environment)

    def edit(self, path, tool="Edit"):
        """PreToolUse, and PostToolUse when it was allowed. Returns whether the edit went through."""
        tool_input = {"file_path": path, "old_string": "a", "new_string": "b"} if tool == "Edit" else {"file_path": path, "content": "x"}
        pre = self.send("pre", {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input})
        if pre.returncode == 0:
            self.send("post", {"hook_event_name": "PostToolUse", "tool_name": tool, "tool_input": tool_input,
                               "tool_response": {"filePath": path}})
        return pre

    def test_run(self, output, failed):
        command = 'dotnet test --filter "FullyQualifiedName~CancelVisitTests"'
        if failed:
            return self.send("post", {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash",
                                      "tool_input": {"command": command}, "error": "Exit code 1\n" + output})
        return self.send("post", {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": command},
                                  "tool_response": {"stdout": output, "stderr": "", "interrupted": False}})

    def stop(self):
        return self.send("stop", {"hook_event_name": "SubagentStop", "stop_hook_active": False})


class Stories(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="tdd gate ")
        self.s = Session(self.folder)

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_story_writing_the_code_before_the_test_is_stopped_at_the_first_edit(self):
        # Given tdd-guide starts on "cancel a visit" and reaches for the handler first
        pre = self.s.edit(f"{REPO}/src/Visits.Application/CancelVisit.cs", tool="Write")
        # Then the edit is refused, saying what to do first
        self.assertEqual(2, pre.returncode)
        self.assertIn("src/Visits.Application/CancelVisit.cs waits", pre.stderr)
        self.assertIn("run `dotnet test` and see it fail", pre.stderr)

    def test_story_red_green_refactor_goes_through_and_ends_green(self):
        # Given the test is written first and doesn't compile yet: red
        self.assertEqual(0, self.s.edit(f"{REPO}/tests/Visits.Tests/CancelVisitTests.cs", tool="Write").returncode)
        self.s.test_run(NO_COMPILE, failed=True)
        # When the handler is written, the tests pass, and it's tidied
        self.assertEqual(0, self.s.edit(f"{REPO}/src/Visits.Application/CancelVisit.cs", tool="Write").returncode)
        self.s.test_run(PASSED, failed=False)
        self.assertEqual(0, self.s.edit(f"{REPO}/src/Visits.Application/CancelVisit.cs").returncode)
        # Then it can't finish on the edit after the last run, and can once the run after it is green
        stop = self.s.stop()
        self.assertEqual(2, stop.returncode)
        self.assertIn("production code changed after the last test run", stop.stderr)
        self.s.test_run(PASSED, failed=False)
        self.assertEqual(0, self.s.stop().returncode)

    def test_story_tests_qa_engineer_wrote_count_once_they_are_run_red(self):
        # Given qa-engineer's failing tests are already in the repo: tdd-guide changes no test
        self.assertEqual(2, self.s.edit(f"{REPO}/src/Visits.Application/CancelVisit.cs").returncode)
        self.s.test_run(FAILED, failed=True)
        self.assertEqual(0, self.s.edit(f"{REPO}/src/Visits.Application/CancelVisit.cs").returncode)

    def test_story_it_cannot_finish_red_but_is_let_go_after_three_asks_to_report_it(self):
        self.s.test_run(FAILED, failed=True)
        self.s.edit(f"{REPO}/src/Visits.Application/CancelVisit.cs")
        self.s.test_run(FAILED, failed=True)
        asks = [self.s.stop() for _ in range(4)]
        self.assertEqual([2, 2, 2, 0], [a.returncode for a in asks])
        self.assertIn("the last test run is red", asks[0].stderr)

    def test_tests_projects_and_settings_are_never_held_back(self):
        for path in (f"{REPO}/tests/Visits.Tests/CancelVisitTests.cs", f"{REPO}/src/Visits.Tests/Fakes.cs",
                     f"{REPO}/src/Visits.Api/Visits.Api.csproj", f"{REPO}/src/Visits.Api/appsettings.json", f"{REPO}/story.md"):
            self.assertEqual(0, self.s.edit(path, tool="Write").returncode, path)
        self.assertEqual(0, self.s.stop().returncode)  # no production code changed: nothing to prove

    def test_a_run_that_found_no_tests_or_wasnt_dotnet_test_unlocks_nothing(self):
        self.s.test_run("No test matches the given testcase filter", failed=False)
        self.s.send("post", {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash",
                             "tool_input": {"command": "dotnet build"}, "error": "Exit code 1\n" + NO_COMPILE})
        self.assertEqual(2, self.s.edit(f"{REPO}/src/Visits.Application/CancelVisit.cs").returncode)

    def test_each_agent_run_starts_locked(self):
        self.s.test_run(FAILED, failed=True)
        other = Session(self.folder, agent="b511cdef")
        self.assertEqual(2, other.edit(f"{REPO}/src/Visits.Application/CancelVisit.cs").returncode)

    def test_input_it_cant_read(self):
        env = dict(os.environ, PROVEN_TDD_GATE_DIR=self.folder)
        pre = subprocess.run([sys.executable, GATE, "pre"], input="not json", capture_output=True, text=True, env=env)
        self.assertEqual(2, pre.returncode)  # an edit fails closed
        stop = subprocess.run([sys.executable, GATE, "stop"], input="not json", capture_output=True, text=True, env=env)
        self.assertEqual(0, stop.returncode)  # finishing doesn't


FORMAT = os.path.join(HERE, "..", "..", ".claude", "hooks", "post-edit-format.py")


class MainSession(Session):
    """The developer's own session: no agent id, the Stop event from settings.json, and edits recorded by
    the format hook (the one launch per edit) instead of the agent's own post."""

    def __init__(self, folder, cwd=REPO):
        super().__init__(folder, cwd=cwd)

    def send(self, mode, event, env=None):
        event = {"session_id": "s-2", "cwd": self.cwd, **event}
        environment = dict(env or os.environ, PROVEN_TDD_GATE_DIR=self.folder, PROVEN_HOOK_PROFILE="minimal")
        script = FORMAT if mode == "format" else GATE
        args = [sys.executable, script] + ([] if mode == "format" else [mode])
        return subprocess.run(args, input=json.dumps(event), capture_output=True, text=True, encoding="utf-8",
                              env=environment)

    def edit(self, path, tool="Edit"):
        tool_input = {"file_path": path, "old_string": "a", "new_string": "b"}
        return self.send("format", {"hook_event_name": "PostToolUse", "tool_name": tool, "tool_input": tool_input,
                                    "tool_response": {"filePath": path}})

    def done(self, active=False):
        return self.send("done", {"hook_event_name": "Stop", "stop_hook_active": active})


class DoneGate(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="done gate ")
        self.s = MainSession(self.folder)

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_story_a_fix_with_no_test_run_is_sent_back_once_then_the_developer_decides(self):
        # Given the developer asks for a quick fix and the handler is changed with no test run
        self.s.edit(f"{REPO}/src/Visits.Application/CancelVisit.cs")
        # When the turn would end, it is sent back once, saying what to do
        first = self.s.done()
        self.assertEqual(2, first.returncode)
        self.assertIn("C# changed and no test result came after it", first.stderr)
        # Then the answer it gives ends the turn, whatever it says: the developer is there to judge it
        self.assertEqual(0, self.s.done(active=True).returncode)
        self.assertEqual(0, self.s.done().returncode)

    def test_story_a_change_whose_tests_ran_green_ends_without_a_word(self):
        self.s.edit(f"{REPO}/src/Visits.Application/CancelVisit.cs")
        self.s.test_run(PASSED, failed=False)
        self.assertEqual(0, self.s.done().returncode)

    def test_story_a_red_run_is_named_and_the_next_edit_asks_again(self):
        self.s.edit(f"{REPO}/src/Visits.Application/CancelVisit.cs")
        self.s.test_run(FAILED, failed=True)
        red = self.s.done()
        self.assertEqual(2, red.returncode)
        self.assertIn("the last `dotnet test` was red", red.stderr)
        self.assertEqual(0, self.s.done().returncode)
        # A later edit is a new change: the gate asks again
        self.s.edit(f"{REPO}/src/Visits.Application/CancelVisit.cs")
        self.assertEqual(2, self.s.done().returncode)

    def test_a_turn_that_changed_no_production_code_is_never_held(self):
        self.assertEqual(0, self.s.done().returncode)
        self.s.edit(f"{REPO}/tests/Visits.Tests/CancelVisitTests.cs")
        self.s.edit(f"{REPO}/README.md")
        self.assertEqual(0, self.s.done().returncode)

    def test_settings_wire_the_gate_for_the_main_session(self):
        settings = json.load(open(os.path.join(HERE, "..", "..", ".claude", "settings.json"), encoding="utf-8"))
        hooks = settings["hooks"]
        commands = lambda event: [(m.get("matcher"), h.get("if"), h["command"], h.get("async", False))
                                  for m in hooks.get(event, []) for h in m["hooks"]]
        self.assertIn(("*", None, "{PYTHON} {HOOKS}/tdd-gate.py done", False), commands("Stop"))
        for event in ("PostToolUse", "PostToolUseFailure"):
            self.assertIn(("Bash", "Bash(dotnet *)", "{PYTHON} {HOOKS}/tdd-gate.py post", False), commands(event))
        self.assertIn(("Edit|Write|MultiEdit", None, "{PYTHON} {HOOKS}/post-edit-format.py", True), commands("PostToolUse"))


OLD_RED = ("Failed Visits.Infrastructure.Tests.OutboxTests.Relay_BrokerDown_Retries [3 s]\n"
           "Failed Visits.Infrastructure.Tests.OutboxTests.Relay_TwoPods_OneSends [1 s]\n"
           "Failed!  - Failed:     2, Passed:    40, Skipped:     0, Total:    42, Duration: 9 s")
NEW_RED = OLD_RED + "\nFailed Visits.Tests.CancelVisitTests.Cancel_AnHourBefore_FreesTheSlot [12 ms]"
XUNIT_RED = ('[xUnit.net 00:00:02.10]     Visits.Tests.SlotTests.Parse_Edge(value: "a b") [FAIL]\n'
             "Test Run Failed.")


class KnownFailures(unittest.TestCase):
    """Tests that were red before the change: the done gate counts a run whose failures are all known as
    green, and names the failures it doesn't know."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="known failures ")
        self.repo = os.path.join(self.folder, "visits-service")
        os.makedirs(os.path.join(self.repo, ".claude"))
        self.s = MainSession(self.folder, cwd=self.repo)
        self.code = os.path.join(self.repo, "src", "Visits.Application", "CancelVisit.cs")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_story_tests_red_on_master_before_the_change_dont_hold_the_turn(self):
        # Given two outbox tests already fail on master, and the session runs the tests before touching anything
        self.s.test_run(OLD_RED, failed=True)
        # When the handler is changed and the same two still fail, nothing else
        self.s.edit(self.code)
        self.s.test_run(OLD_RED, failed=True)
        # Then the turn ends: the change broke nothing
        self.assertEqual(0, self.s.done().returncode)

    def test_story_a_new_failure_on_top_of_the_old_ones_is_named(self):
        self.s.test_run(OLD_RED, failed=True)
        self.s.edit(self.code)
        self.s.test_run(NEW_RED, failed=True)
        held = self.s.done()
        self.assertEqual(2, held.returncode)
        self.assertIn("CancelVisitTests.Cancel_AnHourBefore_FreesTheSlot", held.stderr)
        self.assertNotIn("Relay_BrokerDown_Retries", held.stderr)

    def test_story_the_repos_known_list_covers_a_run_after_the_first_edit(self):
        # Given the developer listed the tests that fail on master, and the first run comes after the edit
        with open(os.path.join(self.repo, ".claude", "known-failing-tests.txt"), "w", encoding="utf-8") as f:
            f.write("# red on master since the broker upgrade\n"
                    "Visits.Infrastructure.Tests.OutboxTests.Relay_BrokerDown_Retries\n"
                    "Visits.Infrastructure.Tests.OutboxTests.Relay_TwoPods_OneSends\n")
        self.s.edit(self.code)
        self.s.test_run(OLD_RED, failed=True)
        self.assertEqual(0, self.s.done().returncode)

    def test_a_red_run_after_the_first_edit_with_no_list_names_every_failure(self):
        self.s.edit(self.code)
        self.s.test_run(OLD_RED, failed=True)
        held = self.s.done()
        self.assertEqual(2, held.returncode)
        self.assertIn("Relay_BrokerDown_Retries", held.stderr)
        self.assertIn("known-failing-tests.txt", held.stderr)

    def test_a_listed_method_covers_each_of_its_theory_cases_in_xunit_output(self):
        with open(os.path.join(self.repo, ".claude", "known-failing-tests.txt"), "w", encoding="utf-8") as f:
            f.write("Visits.Tests.SlotTests.Parse_Edge\n")
        self.s.edit(self.code)
        self.s.test_run(XUNIT_RED, failed=True)
        self.assertEqual(0, self.s.done().returncode)

    def test_a_red_run_after_qa_engineer_wrote_tests_is_not_taken_as_old(self):
        # Given qa-engineer wrote the story's failing tests, and the session runs them before the code
        self.s.send("post", {"hook_event_name": "PostToolUse", "tool_name": "Agent",
                             "tool_input": {"subagent_type": "qa-engineer", "prompt": "write the tests"}})
        self.s.test_run(NEW_RED, failed=True)
        # When the code is written and its test still fails, the turn is held
        self.s.edit(self.code)
        self.s.test_run(NEW_RED, failed=True)
        self.assertEqual(2, self.s.done().returncode)

    def test_a_build_that_doesnt_compile_is_never_known(self):
        self.s.test_run(OLD_RED, failed=True)
        self.s.edit(self.code)
        self.s.test_run(OLD_RED + "\n" + NO_COMPILE, failed=True)
        self.assertEqual(2, self.s.done().returncode)

    def test_a_red_summary_whose_names_were_cut_off_stays_red(self):
        self.s.test_run(OLD_RED, failed=True)
        self.s.edit(self.code)
        self.s.test_run("Failed!  - Failed:     3, Passed:    40, Skipped:     0, Total:    43", failed=True)
        self.assertEqual(2, self.s.done().returncode)


class KnownFailuresInTddGuide(unittest.TestCase):
    """Inside the agent only the repo's list is known: its first red run is often qa-engineer's tests."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="tdd gate known ")
        self.repo = os.path.join(self.folder, "visits-service")
        os.makedirs(os.path.join(self.repo, ".claude"))
        with open(os.path.join(self.repo, ".claude", "known-failing-tests.txt"), "w", encoding="utf-8") as f:
            f.write("Visits.Infrastructure.Tests.OutboxTests.Relay_BrokerDown_Retries\n"
                    "Visits.Infrastructure.Tests.OutboxTests.Relay_TwoPods_OneSends\n")
        self.s = Session(self.folder, cwd=self.repo)
        self.code = os.path.join(self.repo, "src", "Visits.Application", "CancelVisit.cs")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_story_only_listed_failures_never_unlock_the_code(self):
        # Given tdd-guide runs the suite first and only the tests listed as red on master fail
        self.s.test_run(OLD_RED, failed=True)
        # Then that is no failing test for this change: the code still waits
        self.assertEqual(2, self.s.edit(self.code).returncode)

    def test_story_its_new_test_still_red_after_the_code_keeps_it_from_finishing(self):
        self.s.test_run(NEW_RED, failed=True)  # qa-engineer's test fails beside the listed two: unlocked
        self.assertEqual(0, self.s.edit(self.code).returncode)
        self.s.test_run(NEW_RED, failed=True)
        self.assertEqual(2, self.s.stop().returncode)
        self.s.edit(self.code)  # the fix: without it, the same run passing would be a flaky retry
        self.s.test_run(OLD_RED, failed=True)  # its test passes now; the other two are master's
        self.assertEqual(0, self.s.stop().returncode)


def transcript(folder, *rows):
    path = os.path.join(folder, "transcript.jsonl")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(json.dumps(r) for r in rows))
    return path


def tool_use(name, **tool_input):
    return {"type": "assistant", "message": {"role": "assistant",
            "content": [{"type": "tool_use", "id": "t" + str(abs(hash(json.dumps(tool_input))) % 10000), "name": name,
                         "input": tool_input}]}}


def tool_result(text, as_blocks=False):
    content = [{"type": "text", "text": text}] if as_blocks else text
    return {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1",
                                                                      "content": content}]}}


class FlakyTests(unittest.TestCase):
    """A test that fails and then passes when the same run is repeated with nothing changed is flaky: the
    retry isn't green, and the turn says so once, unless the repo already tracks it with a cause."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="flaky tests ")
        self.repo = os.path.join(self.folder, "visits-service")
        os.makedirs(os.path.join(self.repo, ".claude"))
        self.s = MainSession(self.folder, cwd=self.repo)
        self.code = os.path.join(self.repo, "src", "Visits.Application", "CancelVisit.cs")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def quarantine(self, text):
        with open(os.path.join(self.repo, ".claude", "flaky-tests.txt"), "w", encoding="utf-8") as f:
            f.write(text)

    def test_story_a_test_that_passes_on_a_retry_is_named_before_the_turn_ends(self):
        # Given the handler changed and its test failed
        self.s.edit(self.code)
        self.s.test_run(FAILED, failed=True)
        # When the same run is repeated with nothing changed, and passes
        self.s.test_run(PASSED, failed=False)
        # Then the turn is sent back once, naming the test as flaky
        first = self.s.done()
        self.assertEqual(2, first.returncode)
        self.assertIn("Flaky", first.stderr)
        self.assertIn("CancelVisitTests.Cancel_AnHourBefore_FreesTheSlot", first.stderr)
        self.assertIn("flaky-tests.txt", first.stderr)
        self.assertEqual(0, self.s.done().returncode)

    def test_a_fix_between_the_two_runs_is_not_a_retry(self):
        self.s.edit(self.code)
        self.s.test_run(FAILED, failed=True)
        self.s.edit(self.code)
        self.s.test_run(PASSED, failed=False)
        self.assertEqual(0, self.s.done().returncode)

    def test_a_changed_test_between_the_two_runs_is_not_a_retry(self):
        self.s.edit(self.code)
        self.s.test_run(FAILED, failed=True)
        self.s.edit(os.path.join(self.repo, "tests", "Visits.Tests", "CancelVisitTests.cs"))
        self.s.test_run(PASSED, failed=False)
        self.assertEqual(0, self.s.done().returncode)

    def test_a_different_run_passing_is_not_a_retry(self):
        self.s.edit(self.code)
        self.s.test_run(FAILED, failed=True)
        self.s.send("post", {"hook_event_name": "PostToolUse", "tool_name": "Bash",
                             "tool_input": {"command": "dotnet test --filter Category=Slots"},
                             "tool_response": {"stdout": PASSED, "stderr": "", "interrupted": False}})
        self.assertNotIn("Flaky", self.s.done().stderr)

    def test_story_a_flaky_test_the_repo_tracks_with_a_cause_doesnt_hold_the_turn(self):
        # Given the team listed it with the cause still to find
        self.quarantine("SkillSamples.CancelVisitTests.Cancel_AnHourBefore_FreesTheSlot  # cause: shares the slot table with SlotTests, seen 2026-12-01\n")
        self.s.edit(self.code)
        self.s.test_run(FAILED, failed=True)
        self.s.test_run(PASSED, failed=False)
        self.assertEqual(0, self.s.done().returncode)

    def test_a_listed_name_without_a_cause_still_holds(self):
        self.quarantine("SkillSamples.CancelVisitTests.Cancel_AnHourBefore_FreesTheSlot\n")
        self.s.edit(self.code)
        self.s.test_run(FAILED, failed=True)
        self.s.test_run(PASSED, failed=False)
        self.assertEqual(2, self.s.done().returncode)

    def test_story_tdd_guide_cant_finish_on_a_retry(self):
        agent = Session(self.folder, agent="b77", cwd=self.repo)
        agent.edit(os.path.join(self.repo, "tests", "Visits.Tests", "CancelVisitTests.cs"), tool="Write")
        agent.test_run(FAILED, failed=True)
        agent.edit(self.code)
        agent.test_run(FAILED, failed=True)
        agent.test_run(PASSED, failed=False)
        stop = agent.stop()
        self.assertEqual(2, stop.returncode)
        self.assertIn("Flaky", stop.stderr)

    def test_a_list_saved_in_notepad_with_windows_line_ends_is_read(self):
        with open(os.path.join(self.repo, ".claude", "flaky-tests.txt"), "w", encoding="utf-8-sig", newline="") as f:
            f.write("# Flaky, cause still to find\r\n"
                    "SkillSamples.CancelVisitTests.Cancel_AnHourBefore_FreesTheSlot  # cause: the slot clock, seen 2026-12-01\r\n")
        self.s.edit(self.code)
        self.s.test_run(FAILED.replace("\n", "\r\n"), failed=True)
        self.s.test_run(PASSED, failed=False)
        self.assertEqual(0, self.s.done().returncode)


class RunsTheGateDidntSeeAtTheTime(unittest.TestCase):
    """A run the post hook couldn't read when it happened: in the background, or inside an agent."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="unseen runs ")
        self.s = MainSession(self.folder)
        self.code = f"{REPO}/src/Visits.Application/CancelVisit.cs"

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def done(self, path):
        return self.s.send("done", {"hook_event_name": "Stop", "stop_hook_active": False, "transcript_path": path})

    def test_story_a_run_in_the_background_counts_once_its_output_was_read(self):
        # Given the handler is changed and the tests start in the background: the hook sees no result yet
        self.s.edit(self.code)
        self.s.test_run("Command running in background with ID: b1.", failed=False)
        # When the session reads the run's output file later and it is green
        path = transcript(self.folder,
                          tool_use("Edit", file_path=self.code, old_string="a", new_string="b"),
                          tool_use("Bash", command="dotnet test", run_in_background=True),
                          tool_result("Command running in background with ID: b1."),
                          tool_use("Read", file_path="/tmp/tasks/b1.output"),
                          tool_result("Build succeeded.\n" + PASSED, as_blocks=True))
        # Then the turn ends
        self.assertEqual(0, self.done(path).returncode)

    def test_a_green_summary_from_before_the_last_edit_doesnt_count(self):
        self.s.edit(self.code)
        path = transcript(self.folder, tool_result(PASSED),
                          tool_use("Edit", file_path=self.code, old_string="a", new_string="b"))
        self.assertEqual(2, self.done(path).returncode)

    def test_a_red_output_read_later_is_named(self):
        self.s.edit(self.code)
        path = transcript(self.folder, tool_use("Edit", file_path=self.code, old_string="a", new_string="b"),
                          tool_result(FAILED))
        held = self.done(path)
        self.assertEqual(2, held.returncode)
        self.assertIn("Cancel_AnHourBefore_FreesTheSlot", held.stderr)

    def test_story_tests_run_by_an_agent_after_the_change_count(self):
        # Given the main session changes the handler and hands the test run to an agent
        self.s.edit(self.code)
        helper = Session(self.folder, agent="e2e1")
        helper.send = lambda mode, event, env=None: Session.send(helper, mode, {**event, "session_id": "s-2"}, env)
        helper.test_run(PASSED, failed=False)
        # Then its green run ends the main session's turn
        self.assertEqual(0, self.s.done().returncode)

    def test_an_agents_run_from_before_the_change_doesnt_count(self):
        helper = Session(self.folder, agent="e2e1")
        helper.send = lambda mode, event, env=None: Session.send(helper, mode, {**event, "session_id": "s-2"}, env)
        helper.test_run(PASSED, failed=False)
        self.s.edit(self.code)
        self.assertEqual(2, self.s.done().returncode)

    def test_the_message_says_where_a_run_it_missed_could_be(self):
        self.s.edit(self.code)
        held = self.s.done()
        self.assertIn("in the background", held.stderr)

    def test_story_a_red_run_answered_once_doesnt_send_back_every_turn_after_it(self):
        # Given a change, a red run read from the background, and the turn sent back once and answered
        self.s.edit(self.code)
        path = transcript(self.folder, tool_use("Edit", file_path=self.code, old_string="a", new_string="b"),
                          tool_result(FAILED))
        self.assertEqual(2, self.done(path).returncode)
        # When later turns only talk (a message drafted, a question answered): no edit, no new run
        later = transcript(self.folder, tool_use("Edit", file_path=self.code, old_string="a", new_string="b"),
                           tool_result(FAILED), tool_use("Read", file_path="/work/notes.md"), tool_result("notes"))
        # Then they end: the same red output isn't a new reason to ask
        self.assertEqual(0, self.done(later).returncode)
        self.assertEqual(0, self.done(later).returncode)

    def test_a_new_red_run_read_after_the_answer_asks_again(self):
        self.s.edit(self.code)
        path = transcript(self.folder, tool_use("Edit", file_path=self.code, old_string="a", new_string="b"),
                          tool_result(FAILED))
        self.assertEqual(2, self.done(path).returncode)
        again = transcript(self.folder, tool_use("Edit", file_path=self.code, old_string="a", new_string="b"),
                           tool_result(FAILED), tool_use("Bash", command="dotnet test"),
                           tool_result(FAILED.replace("Cancel_AnHourBefore_FreesTheSlot", "Cancel_Twice_Refuses")))
        held = self.done(again)
        self.assertEqual(2, held.returncode)
        self.assertIn("Cancel_Twice_Refuses", held.stderr)

    def test_a_red_summary_with_no_names_says_how_to_get_them(self):
        self.s.edit(self.code)
        self.s.test_run("Failed!  - Failed:    21, Passed:   340, Skipped:     0, Total:   361", failed=True)
        held = self.s.done()
        self.assertEqual(2, held.returncode)
        self.assertIn("no test names", held.stderr)
        self.assertIn("without cutting", held.stderr)

    def test_story_a_line_from_claudes_own_counting_script_isnt_a_test_name(self):
        # Given a red run counted by a script Claude wrote, whose output has a line that starts with "Failed"
        self.s.edit(self.code)
        self.s.test_run("Failed outside the Move tests: []\n"
                        "Failed!  - Failed:    29, Passed:    43, Skipped:     0, Total:    72", failed=True)
        # When the turn ends
        held = self.s.done()
        # Then the gate doesn't name that line as a failing test: it says the output has no test names
        self.assertNotIn("outside the Move tests", held.stderr)
        self.assertIn("no test names", held.stderr)

    def test_story_an_agents_baseline_in_another_repo_doesnt_hold_this_one(self):
        # Given this repo's change ran green, and an agent working in another repo starts with its own red baseline
        self.s.edit(self.code)
        self.s.test_run(PASSED, failed=False)
        helper = Session(self.folder, agent="b12729", cwd="/work/blood-donation-12729")
        helper.send = lambda mode, event, env=None: Session.send(helper, mode, {**event, "session_id": "s-2"}, env)
        helper.test_run(FAILED, failed=True)
        # Then this repo's turn ends: that run says nothing about this repo
        self.assertEqual(0, self.s.done().returncode)

    def test_an_agents_green_run_in_another_repo_doesnt_cover_this_change(self):
        self.s.edit(self.code)
        helper = Session(self.folder, agent="b12729", cwd="/work/blood-donation-12729")
        helper.send = lambda mode, event, env=None: Session.send(helper, mode, {**event, "session_id": "s-2"}, env)
        helper.test_run(PASSED, failed=False)
        self.assertEqual(2, self.s.done().returncode)

    def test_an_agents_red_run_in_this_repo_still_counts(self):
        self.s.edit(self.code)
        helper = Session(self.folder, agent="e2e2", cwd=f"{REPO}/tests")
        helper.send = lambda mode, event, env=None: Session.send(helper, mode, {**event, "session_id": "s-2"}, env)
        helper.test_run(FAILED, failed=True)
        self.assertEqual(2, self.s.done().returncode)


class Production(unittest.TestCase):
    def test_a_windows_session_with_backslash_paths_and_dotnet_exe(self):
        folder = tempfile.mkdtemp(prefix="tdd gate win ")
        try:
            s = Session(folder, cwd="C:\\work\\visits-service")
            self.assertEqual(2, s.edit("C:\\work\\visits-service\\src\\Visits.Application\\CancelVisit.cs").returncode)
            s.send("post", {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash",
                            "tool_input": {"command": "dotnet.exe test tests\\Visits.Tests"}, "error": "Exit code 1\r\n" + FAILED.replace("\n", "\r\n")})
            self.assertEqual(0, s.edit("C:\\work\\visits-service\\src\\Visits.Application\\CancelVisit.cs").returncode)
            # A repo cloned under a folder named tests is still production code inside it
            # A Windows run prints CRLF; the names still match the baseline
            k = MainSession(folder, cwd="C:\\work\\visits-service")
            k.test_run(OLD_RED.replace("\n", "\r\n"), failed=True)
            k.edit("C:\\work\\visits-service\\src\\Visits.Application\\CancelVisit.cs")
            k.test_run(OLD_RED.replace("\n", "\r\n"), failed=True)
            self.assertEqual(0, k.done().returncode)
            t = Session(folder, agent="c1", cwd="C:\\tests\\visits-service")
            self.assertEqual(2, t.edit("C:\\tests\\visits-service\\src\\CancelVisit.cs").returncode)
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class TaskListGate(unittest.TestCase):
    """The ledger is the record and the task list its view: a turn that wrote the ledger and left the list
    as it was is sent back once to set it from `next_step.py --todos`."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="task list gate ")
        self.repo = os.path.join(self.folder, "visits-service")
        os.makedirs(os.path.join(self.repo, ".claude", "story", "PROJ-123"))
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.repo, check=True)
        self.s = MainSession(self.folder, cwd=self.repo)

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def turn(self, *rows, active=False):
        prompt = {"type": "user", "message": {"role": "user", "content": "carry on with the story"}}
        path = transcript(self.folder, prompt, *rows)
        return self.s.send("done", {"hook_event_name": "Stop", "stop_hook_active": active, "transcript_path": path})

    def test_story_a_task_passed_qa_and_the_list_still_showed_it_open(self):
        # Given a turn that recorded QA's pass on T1 in the ledger
        write = tool_use("Bash", command='python "$S/ledger.py" task PROJ-123 qa T1 --result pass --evidence "AC1 fails"')
        # When it ends without touching the task list
        first = self.turn(write, tool_result("ok"))
        # Then it is sent back once, to set the list from the ledger
        self.assertEqual(2, first.returncode)
        self.assertIn("Task list", first.stderr)
        self.assertIn("next_step.py PROJ-123 --todos", first.stderr)
        self.assertEqual(0, self.turn(write, tool_result("ok"), active=True).returncode)

    def test_a_list_set_after_the_write_lets_the_turn_end(self):
        write = tool_use("Bash", command="python ledger.py --repo . task PROJ-123 add T1 'free the slot' --criteria AC1")
        self.assertEqual(0, self.turn(write, tool_result("ok"), tool_use("TaskCreate", subject="PROJ-123: T1")).returncode)
        self.assertEqual(0, self.turn(write, tool_result("ok"), tool_use("TaskUpdate", taskId="3", status="completed")).returncode)

    def test_a_list_set_before_the_last_write_does_not_count(self):
        update = tool_use("TaskUpdate", taskId="3", status="in_progress")
        write = tool_use("Bash", command="python ledger.py stage PROJ-123 build --decision 'build it'")
        self.assertEqual(2, self.turn(update, write, tool_result("ok")).returncode)

    def test_reading_the_ledger_is_not_a_write(self):
        for command in ("python ledger.py show PROJ-123", "python next_step.py PROJ-123 --todos",
                        "python ledger.py escalation PROJ-123 T1"):
            self.assertEqual(0, self.turn(tool_use("Bash", command=command), tool_result("ok")).returncode, command)

    def test_the_api_answer_counts_as_a_write(self):
        write = tool_use("Bash", command="python ledger.py api PROJ-123 changes --why 'a cancel endpoint'")
        self.assertEqual(2, self.turn(write, tool_result("ok")).returncode)

    def test_the_tech_note_counts_as_a_write(self):
        write = tool_use("Bash", command="python ledger.py note PROJ-123 --approach a --touches src/ --risks r --wont w --proof p")
        self.assertEqual(2, self.turn(write, tool_result("ok")).returncode)

    def test_a_risk_raise_counts_as_a_write(self):
        write = tool_use("Bash", command="python ledger.py risk PROJ-123 high --why 'touches the refunds'")
        self.assertEqual(2, self.turn(write, tool_result("ok")).returncode)

    def test_the_short_paths_answers_count_as_writes(self):
        for command in ("size PROJ-123 small --decision yes", 'callers PROJ-123 "Visit.Cancel="', "base PROJ-123 --from main"):
            with self.subTest(command=command):
                self.setUp()
                self.assertEqual(2, self.turn(tool_use("Bash", command=f"python ledger.py {command}"), tool_result("ok")).returncode)

    def test_the_review_verdict_recorded_counts_as_a_write(self):
        write = tool_use("Bash", command="python review_verdict.py --qa q.json --findings f.json --record PROJ-123")
        self.assertEqual(2, self.turn(write, tool_result("ok")).returncode)

    def test_a_write_from_an_earlier_turn_is_not_this_turns(self):
        write = tool_use("Bash", command="python ledger.py step PROJ-123 story-check")
        path = transcript(self.folder, {"type": "user", "message": {"role": "user", "content": "check the story"}}, write,
                          tool_result("ok"), {"type": "user", "message": {"role": "user", "content": "thanks, what next?"}})
        done = self.s.send("done", {"hook_event_name": "Stop", "stop_hook_active": False, "transcript_path": path})
        self.assertEqual(0, done.returncode)

    def test_a_repo_with_no_story_is_left_alone(self):
        shutil.rmtree(os.path.join(self.repo, ".claude"))
        write = tool_use("Bash", command="python ledger.py step PROJ-123 story-check")
        self.assertEqual(0, self.turn(write, tool_result("ok")).returncode)


if __name__ == "__main__":
    unittest.main()


class ReviewedSession(MainSession):
    """The main session with its transcript, so the gate can read what the answer hands over."""

    def answer(self, text):
        path = os.path.join(self.folder, "transcript.jsonl")
        rows = [{"type": "user", "message": {"role": "user", "content": "fix the review comments and give me the commands"}},
                {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "name": "Bash", "input": {}}]}},
                {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "ok"}]}},
                {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(r) for r in rows))
        return path

    def reviewed(self, agent="code-reviewer"):
        return self.send("post", {"hook_event_name": "PostToolUse", "tool_name": "Agent",
                                  "tool_input": {"subagent_type": agent, "prompt": "review the diff"}})

    def done_after(self, text, active=False):
        return self.send("done", {"hook_event_name": "Stop", "stop_hook_active": active,
                                  "transcript_path": self.answer(text)})


PUSH = "Run these:\n```powershell\ngit add -A\ngit commit -m \"fix(merit-medals): apply the review\"\ngit push\n```"


class ReviewGate(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="review gate ")
        self.s = ReviewedSession(self.folder)
        self.s.edit(f"{REPO}/src/Visits.Domain/Batch.cs")
        self.s.test_run(PASSED, failed=False)

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_story_push_commands_for_an_unreviewed_change_are_sent_back_once(self):
        # Given the code changed and its tests are green, but no reviewer looked at it
        # When the answer hands the developer push commands
        first = self.s.done_after(PUSH)
        # Then it is sent back once, to run the review or say why not
        self.assertEqual(2, first.returncode)
        self.assertIn("Review gate", first.stderr)
        self.assertIn("/full-review", first.stderr)
        self.assertEqual(0, self.s.done_after(PUSH).returncode)

    def test_story_a_review_after_the_last_edit_lets_the_handover_through(self):
        self.s.reviewed()
        self.assertEqual(0, self.s.done_after(PUSH).returncode)

    def test_an_mr_description_counts_as_a_handover(self):
        self.assertEqual(2, self.s.done_after("Here is the MR description for the base:\n\n## What changed").returncode)

    def test_an_answer_that_hands_nothing_over_is_not_held(self):
        self.assertEqual(0, self.s.done_after("The tests pass. The entity now checks its moves first.").returncode)

    def test_an_edit_after_the_review_needs_another(self):
        self.s.reviewed()
        self.s.edit(f"{REPO}/src/Visits.Domain/Batch.cs")
        self.s.test_run(PASSED, failed=False)
        self.assertEqual(2, self.s.done_after(PUSH).returncode)

    def test_another_agent_does_not_count_as_a_review(self):
        self.s.reviewed(agent="Explore")
        self.assertEqual(2, self.s.done_after(PUSH).returncode)

    def test_a_subagents_edit_still_needs_a_review_before_the_handover(self):
        helper = Session(self.folder)
        helper.send = lambda mode, event, env=None: Session.send(helper, mode, {**event, "session_id": "s-2"}, env)
        self.s.reviewed()
        helper.test_run(FAILED, failed=True)
        helper.edit(f"{REPO}/src/Visits.Domain/Batch.cs")
        self.assertEqual(2, self.s.done_after(PUSH).returncode)


LEDGER = os.path.join(HERE, "..", "..", ".claude", "skills", "story-flow", "scripts", "ledger.py")


class StoryGate(unittest.TestCase):
    """An MR handed over while the story's ledger says it isn't READY is held once, naming the next step."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="story gate ")
        self.repo = os.path.join(self.folder, "visits-service")
        os.makedirs(self.repo)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.repo, check=True)
        self.s = ReviewedSession(self.folder, cwd=self.repo)
        self.s.edit(os.path.join(self.repo, "src", "Visits.Domain", "Batch.cs"))
        self.s.test_run(PASSED, failed=False)
        self.s.reviewed()

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def ledger(self, *args):
        done = subprocess.run([sys.executable, LEDGER, "--repo", self.repo, *args], capture_output=True, text=True)
        self.assertEqual(0, done.returncode, done.stderr)

    def built(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        self.ledger("step", "PROJ-123", "story-check")
        self.ledger("api", "PROJ-123", "none", "--why", "no endpoint changes")
        self.ledger("step", "PROJ-123", "qa-engineer")
        self.ledger("stage", "PROJ-123", "build", "--decision", "build it")
        self.ledger("task", "PROJ-123", "add", "T1", "free the slot", "--criteria", "AC1")
        self.ledger("task", "PROJ-123", "attempt", "T1", "--result", "pass", "--evidence", "green")

    def test_story_push_commands_while_a_task_waits_for_qa_are_sent_back_once(self):
        # Given a story whose only task is green but not yet passed by QA
        self.built()
        # When the answer hands over push commands
        first = self.s.done_after(PUSH)
        # Then it is held once, naming the story and its next step
        self.assertEqual(2, first.returncode)
        self.assertIn("Story gate", first.stderr)
        self.assertIn("PROJ-123", first.stderr)
        self.assertIn("qa-engineer on T1", first.stderr)
        self.assertEqual(0, self.s.done_after(PUSH).returncode)

    def test_a_story_reviewed_ready_lets_the_handover_through(self):
        self.built()
        self.ledger("task", "PROJ-123", "qa", "T1", "--result", "pass", "--evidence", "AC1 fails on a wrong slot")
        self.ledger("stage", "PROJ-123", "review", "--decision", "review it")
        self.ledger("verdict", "PROJ-123", "READY", "--evidence", "every criterion proven, no blocker")
        self.assertEqual(0, self.s.done_after(PUSH).returncode)

    def small(self):
        git = lambda *args: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=self.repo, check=True, capture_output=True)
        git("commit", "-q", "--allow-empty", "-m", "start")
        git("switch", "-q", "-c", "feature/PROJ-123/name")
        self.ledger("start", "PROJ-123", "--title", "Show the name", "--from", "main", "--touches", "src/Visits.Domain/Batch.cs")
        self.ledger("size", "PROJ-123", "small", "--decision", "yes")
        self.ledger("task", "PROJ-123", "attempt", "T1", "--result", "pass", "--evidence", "green")
        self.ledger("callers", "PROJ-123", "Batch.Name=")

    def test_story_a_small_story_ready_hands_over_with_no_reviewer_agents(self):
        # Given a small story whose code no reviewer agent read
        self.small()
        self.s.edit(os.path.join(self.repo, "src", "Visits.Domain", "Batch.cs"))
        self.s.test_run(PASSED, failed=False)
        # When its one read isn't done yet, the handover is held for it
        held = self.s.done_after(PUSH)
        self.assertEqual(2, held.returncode)
        self.assertIn("small-review on T1", held.stderr)
        # And once it is, nothing asks for a full review the short path skipped
        self.ledger("task", "PROJ-123", "qa", "T1", "--result", "pass", "--evidence", "AC1 fails without the name")
        self.assertEqual(0, self.s.done_after(PUSH).returncode)

    def test_a_small_story_on_another_branch_doesnt_cover_this_one(self):
        self.small()
        self.ledger("task", "PROJ-123", "qa", "T1", "--result", "pass", "--evidence", "AC1")
        subprocess.run(["git", "switch", "-q", "-c", "feature/PROJ-9/other"], cwd=self.repo, check=True)
        self.s.edit(os.path.join(self.repo, "src", "Visits.Domain", "Batch.cs"))
        self.s.test_run(PASSED, failed=False)
        held = self.s.done_after(PUSH)
        self.assertEqual(2, held.returncode)
        self.assertIn("/full-review", held.stderr)

    def test_no_story_in_the_repo_changes_nothing(self):
        self.assertEqual(0, self.s.done_after(PUSH).returncode)

    def test_an_answer_that_hands_nothing_over_is_not_held(self):
        self.built()
        self.assertEqual(0, self.s.done_after("T1 is green; QA checks it next.").returncode)


class AgentRunsInWhichRepo(unittest.TestCase):
    """An agent's test run speaks for the main session's change only when it ran in the same repo."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="which repo ")
        self.visits, self.donation = (self.git_repo(n) for n in ("visits-service", "blood-donation"))

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def git_repo(self, name):
        path = os.path.join(self.folder, name)
        os.makedirs(os.path.join(path, "tests"))
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=path, check=True)
        return path

    def agent_ran(self, cwd, output, failed):
        helper = Session(self.folder, agent="b1", cwd=cwd)
        helper.send = lambda mode, event, env=None: Session.send(helper, mode, {**event, "session_id": "s-2"}, env)
        helper.test_run(output, failed=failed)

    def test_a_green_run_in_this_repos_test_folder_counts(self):
        main = MainSession(self.folder, cwd=self.visits)
        main.edit(os.path.join(self.visits, "src", "CancelVisit.cs"))
        self.agent_ran(os.path.join(self.visits, "tests"), PASSED, failed=False)
        self.assertEqual(0, main.done().returncode)

    def test_a_green_run_in_another_git_repo_doesnt(self):
        main = MainSession(self.folder, cwd=self.visits)
        main.edit(os.path.join(self.visits, "src", "CancelVisit.cs"))
        self.agent_ran(self.donation, PASSED, failed=False)
        self.assertEqual(2, main.done().returncode)

    def test_without_git_a_run_in_the_folder_above_counts(self):
        main = MainSession(self.folder, cwd="/work/visits-service/src")
        main.edit("/work/visits-service/src/CancelVisit.cs")
        self.agent_ran("/work/visits-service", PASSED, failed=False)
        self.assertEqual(0, main.done().returncode)

    def test_windows_paths_compare_without_case(self):
        main = MainSession(self.folder, cwd="C:\\Work\\Visits")
        main.edit("C:\\Work\\Visits\\src\\CancelVisit.cs")
        self.agent_ran("c:/work/visits/tests", PASSED, failed=False)
        self.assertEqual(0, main.done().returncode)


class Edges(unittest.TestCase):
    """Each fails if one comparison, default or exit code in tdd-gate.py changes."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="tdd gate edges ")
        self.repo = os.path.join(self.folder, "visits-service")
        os.makedirs(os.path.join(self.repo, ".claude"))
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.repo, check=True)
        with open(os.path.join(self.repo, "README.md"), "w", encoding="utf-8") as f:
            f.write("visits\n")
        subprocess.run(["git", "add", "."], cwd=self.repo, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q", "-m", "start"],
                       cwd=self.repo, check=True)
        self.s = ReviewedSession(self.folder, cwd=self.repo)
        self.code = os.path.join(self.repo, "src", "Visits.Application", "CancelVisit.cs")
        self.known = os.path.join(self.repo, ".claude", "known-failing-tests.txt")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def raw(self, mode, text):
        env = dict(os.environ, PROVEN_TDD_GATE_DIR=self.folder)
        return subprocess.run([sys.executable, GATE, *([mode] if mode is not None else [])], input=text,
                              capture_output=True, text=True, encoding="utf-8", env=env)

    def answer_rows(self, *rows):
        path = os.path.join(self.folder, "transcript.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(r) for r in rows))
        return self.s.send("done", {"hook_event_name": "Stop", "stop_hook_active": False, "transcript_path": path})

    @staticmethod
    def said(text):
        return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}

    # State and modes

    def test_a_state_folder_that_doesnt_exist_yet_is_made(self):
        env = dict(os.environ, PROVEN_TDD_GATE_DIR=os.path.join(self.folder, "a", "b"))
        done = subprocess.run([sys.executable, GATE, "post"], input=json.dumps({"session_id": "x", "tool_name": "Read"}),
                              capture_output=True, text=True, env=env)
        self.assertEqual(0, done.returncode, done.stderr)

    def test_pre_lets_any_other_tool_through(self):
        done = self.s.send("pre", {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}})
        self.assertEqual(0, done.returncode)

    def test_post_always_exits_zero(self):
        self.assertEqual(0, self.s.test_run(FAILED, failed=True).returncode)

    def test_no_mode_is_an_error_and_an_unknown_one_is_let_through(self):
        self.assertEqual(2, self.raw(None, "{}").returncode)
        self.assertEqual(0, self.raw("later", "{}").returncode)

    # The known list, written only before any change

    def test_a_filtered_baseline_adds_its_failures_and_says_so_in_the_failures_event(self):
        out = self.s.test_run(OLD_RED, failed=True)
        self.assertTrue(os.path.exists(self.known))
        said = json.loads(out.stdout)["hookSpecificOutput"]
        self.assertEqual("PostToolUseFailure", said["hookEventName"])
        self.assertIn("Added to", said["additionalContext"])

    def test_a_red_run_after_an_edit_never_writes_the_known_list(self):
        self.s.edit(self.code)
        self.s.test_run(OLD_RED, failed=True)
        self.assertFalse(os.path.exists(self.known))

    def test_a_reviewer_run_before_the_tests_doesnt_make_the_red_run_new(self):
        self.s.reviewed()
        self.s.test_run(OLD_RED, failed=True)
        self.assertTrue(os.path.exists(self.known), "a reviewer writes no tests, so the run is still a baseline")

    # Naming the failures

    def test_six_failures_name_five_and_count_the_rest(self):
        six = "".join(f"Failed Visits.Tests.SlotTests.Case{n} [1 ms]\n" for n in range(1, 7)) + "Failed!  - Failed:     6"
        self.s.edit(self.code)
        self.s.test_run(six, failed=True)
        held = self.s.done()
        self.assertIn("Case5, and 1 more", held.stderr)
        self.assertNotIn("Case6", held.stderr)

    def test_six_flaky_tests_name_five_and_count_the_rest(self):
        six = "".join(f"Failed Visits.Tests.SlotTests.Case{n} [1 ms]\n" for n in range(1, 7)) + "Failed!  - Failed:     6"
        self.s.edit(self.code)
        self.s.test_run(six, failed=True)
        self.s.test_run(PASSED, failed=False)
        held = self.s.done()
        self.assertIn("Case5 and 1 more failed, then passed", held.stderr)

    # Runs it reads later

    def test_a_known_failure_read_later_is_still_known(self):
        with open(self.known, "w", encoding="utf-8") as f:
            f.write("Visits.Infrastructure.Tests.OutboxTests.Relay_BrokerDown_Retries\n"
                    "Visits.Infrastructure.Tests.OutboxTests.Relay_TwoPods_OneSends\n")
        self.s.edit(self.code)
        path = transcript(self.folder, tool_use("Edit", file_path=self.code, old_string="a", new_string="b"), tool_result(OLD_RED))
        done = self.s.send("done", {"hook_event_name": "Stop", "stop_hook_active": False, "transcript_path": path})
        self.assertEqual(0, done.returncode, done.stderr)

    def test_a_test_files_edit_after_a_green_read_doesnt_undo_it(self):
        self.s.edit(self.code)
        test_file = os.path.join(self.repo, "tests", "Visits.Tests", "CancelVisitTests.cs")
        path = transcript(self.folder, tool_use("Edit", file_path=self.code, old_string="a", new_string="b"),
                          tool_result(PASSED), tool_use("Edit", file_path=test_file, old_string="a", new_string="b"))
        done = self.s.send("done", {"hook_event_name": "Stop", "stop_hook_active": False, "transcript_path": path})
        self.assertEqual(0, done.returncode, done.stderr)

    def test_an_agents_older_red_doesnt_override_a_later_green(self):
        self.s.edit(self.code)
        helper = Session(self.folder, agent="e2e1", cwd=self.repo)
        helper.send = lambda mode, event, env=None: Session.send(helper, mode, {**event, "session_id": "s-2"}, env)
        helper.test_run(FAILED, failed=True)
        self.s.test_run(PASSED, failed=False)
        self.assertEqual(0, self.s.done().returncode)

    def test_an_agents_run_that_found_no_tests_doesnt_count(self):
        helper = Session(self.folder, agent="e2e1", cwd=self.repo)
        helper.send = lambda mode, event, env=None: Session.send(helper, mode, {**event, "session_id": "s-2"}, env)
        helper.test_run(PASSED, failed=False)
        self.s.edit(self.code)
        helper.test_run("No test is available in Visits.Tests.dll.", failed=False)
        self.assertEqual(2, self.s.done().returncode)

    def test_a_flaky_test_the_repo_tracks_doesnt_hold_tdd_guide(self):
        with open(os.path.join(self.repo, ".claude", "flaky-tests.txt"), "w", encoding="utf-8") as f:
            f.write("SkillSamples.CancelVisitTests.Cancel_AnHourBefore_FreesTheSlot  # cause: the slot clock\n")
        agent = Session(self.folder, agent="b78", cwd=self.repo)
        agent.edit(os.path.join(self.repo, "tests", "Visits.Tests", "CancelVisitTests.cs"), tool="Write")
        agent.test_run(FAILED, failed=True)
        agent.edit(self.code)
        agent.test_run(FAILED, failed=True)
        agent.test_run(PASSED, failed=False)
        self.assertEqual(0, agent.stop().returncode)

    # Which turn an answer belongs to

    def test_a_handover_before_the_developers_last_message_isnt_this_turns(self):
        self.s.edit(self.code)
        self.s.test_run(PASSED, failed=False)
        typed = {"type": "user", "message": {"role": "user", "content": "thanks, one more thing"}}
        as_blocks = {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "and this"}]}}
        for prompt in (typed, as_blocks):
            with self.subTest(prompt=prompt["message"]["content"]):
                self.assertEqual(0, self.answer_rows(self.said(PUSH), prompt, self.said("Done.")).returncode)

    def test_a_tool_result_doesnt_start_a_new_turn(self):
        self.s.edit(self.code)
        self.s.test_run(PASSED, failed=False)
        result = {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "ok"}]}}
        self.assertEqual(2, self.answer_rows(self.said(PUSH), result, self.said("Done.")).returncode)

    def test_only_the_assistants_rows_are_its_answer(self):
        self.s.edit(self.code)
        self.s.test_run(PASSED, failed=False)
        other = {"type": "system", "message": {"content": [{"type": "text", "text": PUSH}]}}
        self.assertEqual(0, self.answer_rows(other, self.said("Done.")).returncode)

    def test_a_handover_with_no_edit_this_session_isnt_held_for_review(self):
        self.assertEqual(0, self.s.done_after(PUSH).returncode)

    def test_editing_only_tests_needs_no_review(self):
        self.s.edit(os.path.join(self.repo, "tests", "Visits.Tests", "CancelVisitTests.cs"))
        self.assertEqual(0, self.s.done_after(PUSH).returncode)

    # Stories and the task list, from a folder inside the repo

    def ledger(self, *args):
        done = subprocess.run([sys.executable, LEDGER, "--repo", self.repo, *args], capture_output=True, text=True)
        self.assertEqual(0, done.returncode, done.stderr)

    def test_the_story_gate_finds_the_repo_from_a_subfolder(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        sub = os.path.join(self.repo, "src")
        os.makedirs(sub)
        self.s.cwd = sub
        self.s.edit(os.path.join(sub, "Visits.Application", "CancelVisit.cs"))
        self.s.test_run(PASSED, failed=False)
        self.s.reviewed()
        held = self.s.done_after(PUSH)
        self.assertEqual(2, held.returncode)
        self.assertIn("Story gate", held.stderr)

    def test_the_task_list_gate_finds_the_repo_from_a_subfolder(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        sub = os.path.join(self.repo, "src")
        os.makedirs(sub)
        self.s.cwd = sub
        write = tool_use("Bash", command="python ledger.py step PROJ-123 story-check")
        held = self.answer_rows({"type": "user", "message": {"role": "user", "content": "go on"}}, write, tool_result("ok"))
        self.assertIn("Task list", held.stderr)

    def test_a_handover_with_no_folder_at_all_is_let_through(self):
        s = ReviewedSession(self.folder, cwd="")
        self.assertEqual(0, s.done_after(PUSH).returncode)

    # The checkpoint before the auto-compact, sent back from the done gate

    def test_a_broken_checkpoint_module_never_blocks(self):
        hooks = os.path.join(self.folder, "hooks")
        shutil.copytree(os.path.dirname(GATE), hooks)
        os.remove(os.path.join(hooks, "compact-checkpoint.py"))
        env = dict(os.environ, PROVEN_TDD_GATE_DIR=self.folder)
        done = subprocess.run([sys.executable, os.path.join(hooks, "tdd-gate.py"), "done"],
                              input=json.dumps({"session_id": "s-9", "hook_event_name": "Stop"}),
                              capture_output=True, text=True, env=env)
        self.assertEqual(0, done.returncode, done.stderr)

    def test_a_checkpoint_due_sends_the_done_turn_back_and_the_stop_turn_never(self):
        hooks = os.path.join(self.folder, "hooks")
        shutil.copytree(os.path.dirname(GATE), hooks)
        with open(os.path.join(hooks, "compact-checkpoint.py"), "w", encoding="utf-8") as f:
            f.write("def stop(event):\n    return 'write the checkpoint'\n")
        env = dict(os.environ, PROVEN_TDD_GATE_DIR=self.folder)
        run = lambda mode: subprocess.run([sys.executable, os.path.join(hooks, "tdd-gate.py"), mode],
                                          input=json.dumps({"session_id": "s-9", "hook_event_name": "Stop"}),
                                          capture_output=True, text=True, env=env)
        done = run("done")
        self.assertEqual((2, "write the checkpoint"), (done.returncode, done.stderr.strip()))
        self.assertEqual(0, run("stop").returncode)

    def test_a_full_baseline_run_replaces_the_list_instead_of_adding(self):
        out = self.s.send("post", {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash",
                                   "tool_input": {"command": "dotnet test"}, "error": "Exit code 1\n" + OLD_RED})
        self.assertIn("already red here are in", json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"])

    def test_in_a_repo_under_a_folder_named_tests_a_later_edit_still_undoes_a_green_read(self):
        repo = os.path.join(self.folder, "tests", "visits-service")
        os.makedirs(repo)
        s = MainSession(self.folder, cwd=repo)
        code = os.path.join(repo, "src", "CancelVisit.cs")
        s.edit(code)
        path = transcript(self.folder, tool_result(PASSED), tool_use("Edit", file_path=code, old_string="a", new_string="b"))
        done = s.send("done", {"hook_event_name": "Stop", "stop_hook_active": False, "transcript_path": path})
        self.assertEqual(2, done.returncode)

    def test_a_green_read_after_a_red_run_ends_the_turn(self):
        self.s.edit(self.code)
        self.s.test_run(FAILED, failed=True)
        path = transcript(self.folder, tool_result("Build succeeded.\n" + PASSED, as_blocks=True))
        done = self.s.send("done", {"hook_event_name": "Stop", "stop_hook_active": False, "transcript_path": path})
        self.assertEqual(0, done.returncode, done.stderr)

    def test_a_ledger_write_before_a_message_in_blocks_isnt_this_turns(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        write = tool_use("Bash", command="python ledger.py step PROJ-123 story-check")
        typed = {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "what next?"}]}}
        self.assertEqual(0, self.answer_rows(write, tool_result("ok"), typed).returncode)

    def test_a_tool_call_outside_the_assistants_rows_isnt_this_turns(self):
        self.ledger("start", "PROJ-123", "--title", "Cancel a visit")
        other = {"type": "system", "message": {"content": [{"type": "tool_use", "name": "Bash",
                                                            "input": {"command": "python ledger.py step PROJ-123 story-check"}}]}}
        self.assertEqual(0, self.answer_rows({"type": "user", "message": {"role": "user", "content": "go"}}, other).returncode)


# Built, not written, so this file holds no probe tag of its own.
PROBE = "[probe" + ":"


class ProbeTags(unittest.TestCase):
    """Lines added to chase a bug carry `[probe:<id>]`; the done gate names any left in the change, once."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="probe tags ")
        self.repo = os.path.join(self.folder, "visits-service")
        self.code = os.path.join(self.repo, "src", "Visits.Application", "CancelVisit.cs")
        os.makedirs(os.path.dirname(self.code))
        self.write(self.code, "class CancelVisit\n{\n    void Run() { }\n}\n")
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.repo, check=True)
        subprocess.run(["git", "add", "."], cwd=self.repo, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q", "-m", "start"],
                       cwd=self.repo, check=True)
        self.s = MainSession(self.folder, cwd=self.repo)

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    @staticmethod
    def write(path, text):
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def changed_green(self, text):
        self.write(self.code, text)
        self.s.edit(self.code)
        self.s.test_run(PASSED, failed=False)

    def test_story_a_probe_left_in_after_the_fix_is_named_once(self):
        # Given the bug was chased with a tagged log, and the fix is green
        self.changed_green("class CancelVisit\n{\n    void Run() { Log(\"" + PROBE + "a4f2] slot\"); }\n    void Fix() { }\n}\n")
        # When the turn ends with the probe still there
        held = self.s.done()
        # Then it is named with its line, once
        self.assertEqual(2, held.returncode)
        self.assertIn("src/Visits.Application/CancelVisit.cs:3", held.stderr)
        self.assertIn("[probe:", held.stderr)
        self.assertEqual(0, self.s.done().returncode)

    def test_removing_the_probe_lets_the_turn_end(self):
        self.changed_green("class CancelVisit\n{\n    void Run() { }\n    void Fix() { }\n}\n")
        self.assertEqual(0, self.s.done().returncode)

    def test_a_new_file_with_a_probe_is_named(self):
        self.changed_green("class CancelVisit\n{\n    void Run() { }\n    void Fix() { }\n}\n")
        self.write(os.path.join(self.repo, "src", "Visits.Application", "Trace.cs"), "// a\n// " + PROBE + "b7] count\n")
        held = self.s.done()
        self.assertIn("src/Visits.Application/Trace.cs:2", held.stderr)

    def test_a_probe_already_committed_isnt_this_changes(self):
        self.write(self.code, "class CancelVisit\n{\n    void Run() { Log(\"" + PROBE + "old1]\"); }\n}\n")
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-qam", "old"], cwd=self.repo, check=True)
        self.changed_green("class CancelVisit\n{\n    void Run() { Log(\"" + PROBE + "old1]\"); }\n    void Fix() { }\n}\n")
        self.assertEqual(0, self.s.done().returncode)

    def test_a_session_that_changed_no_code_isnt_asked(self):
        self.write(self.code, "class CancelVisit\n{\n    void Run() { Log(\"" + PROBE + "a4f2]\"); }\n}\n")
        self.assertEqual(0, self.s.done().returncode)

    def test_the_line_counts_past_a_removed_line_and_a_second_hunk(self):
        body = "\n".join(f"// {n}" for n in range(1, 21)) + "\n"
        self.write(self.code, body)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-qam", "long"], cwd=self.repo, check=True)
        lines = body.splitlines()
        lines[1] = "// two changed"
        lines[14] = "// " + PROBE + "c3] fifteen"
        self.changed_green("\n".join(lines) + "\n")
        self.assertIn("CancelVisit.cs:15", self.s.done().stderr)

    def test_production_crlf_and_six_probes_name_five_and_count_the_rest(self):
        text = "class CancelVisit\r\n{\r\n" + "".join(f"    // [probe:p{n}] x\r\n" for n in range(6)) + "}\r\n"
        self.changed_green(text)
        held = self.s.done()
        self.assertIn("and 1 more", held.stderr)

    def test_a_relative_cwd_is_never_read(self):
        self.changed_green("class CancelVisit\n{\n    void Run() { Log(\"" + PROBE + "a4f2] slot\"); }\n}\n")
        s = MainSession(self.folder, cwd="visits-service")
        s.edit("visits-service/src/Visits.Application/CancelVisit.cs")
        s.test_run(PASSED, failed=False)
        env = dict(os.environ, PROVEN_TDD_GATE_DIR=self.folder, PROVEN_HOOK_PROFILE="minimal")
        done = subprocess.run([sys.executable, GATE, "done"], cwd=self.folder, capture_output=True, text=True,
                              input=json.dumps({"session_id": "s-2", "cwd": "visits-service", "hook_event_name": "Stop"}), env=env)
        self.assertEqual(0, done.returncode, done.stderr)
