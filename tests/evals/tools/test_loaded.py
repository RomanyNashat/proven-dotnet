"""What a run loaded: the record each eval run keeps, and the refusal of a run whose isolation it doesn't prove.

The last class runs run-round.sh with the real Claude Code against a server on this machine that answers 400 to
everything: the session starts, loads what it loads and ends there. Taking the keys out of the environment isn't enough,
since a machine can be signed in another way, and then the test runs the eval and pays for it.
"""
import contextlib
import copy
import http.server
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
try:
    import loaded  # noqa: E402
except ImportError:
    loaded = None

RULES = ["./home/.claude/rules/proven/core.md", "./home/.claude/rules/proven/testing.md"]


def record(arm="with-proven", **session):
    """A made-up record of an isolated run of this arm."""
    has_rules, has_skills = arm != "no-rules", arm == "with-proven"
    return {
        "arm": arm, "ref": "a" * 40, "model": "claude-opus-5-5", "effort": "medium", "settings": {}, "managed": [],
        "harness": {"instructions": RULES if has_rules else [], "skills": ["caching", "outbox"], "agents": ["tdd-guide"]},
        "instructions": [{"file": f, "type": "User"} for f in (RULES if has_rules else [])],
        "sessions": [{"transcript": "transcript.jsonl", "version": "2.1.336", "model": "claude-opus-5-5", "memory": None,
                      "mcp_servers": [], "plugins": [], "skills": ["simplify"] + (["caching", "outbox"] if has_skills else []),
                      "agents": ["Explore"] + (["tdd-guide"] if has_skills else []), **session}]}


@unittest.skipIf(loaded is None, "loaded.py is missing")
class IsolationStories(unittest.TestCase):
    def refused(self, record_, arm, words):
        found = loaded.problems(record_, arm)
        self.assertTrue(any(words in p for p in found), found)

    def test_story_a_run_of_each_arm_that_loaded_only_its_own_part_is_accepted(self):
        for arm in ("with-proven", "rules-only", "no-rules"):
            with self.subTest(arm=arm):
                self.assertEqual([], loaded.problems(record(arm), arm))

    def test_story_a_baseline_that_read_the_developers_own_rules_is_refused(self):
        # Given a no-rules run whose folder sat under a folder with a CLAUDE.md
        leaked = record("no-rules")
        leaked["instructions"].append({"file": "/work/evals/CLAUDE.md", "type": "Project"})
        # Then it is refused, and the file is named
        self.refused(leaked, "no-rules", "/work/evals/CLAUDE.md")

    def test_story_a_baseline_that_had_the_harness_is_refused(self):
        for key, name in (("skills", "caching"), ("agents", "tdd-guide")):
            for arm in ("rules-only", "no-rules"):
                with self.subTest(key=key, arm=arm):
                    leaked = record(arm)
                    leaked["sessions"][0][key].append(name)
                    self.refused(leaked, arm, name)
        leaked = record("no-rules")
        leaked["instructions"].append({"file": RULES[0], "type": "User"})
        self.refused(leaked, "no-rules", RULES[0])

    def test_story_a_harness_run_that_missed_part_of_the_harness_is_refused(self):
        for key, name in (("skills", "outbox"), ("agents", "tdd-guide")):
            half = record()
            half["sessions"][0][key].remove(name)
            self.refused(half, "with-proven", name)
        for arm in ("with-proven", "rules-only"):
            half = record(arm)
            half["instructions"].pop()
            self.refused(half, arm, RULES[1])

    def test_memory_servers_plugins_and_managed_settings_are_refused(self):
        self.refused(record(memory="./home/.claude/projects/x/memory/"), "with-proven", "auto memory")
        self.refused(record(mcp_servers=["tickets"]), "with-proven", "tickets")
        self.refused(record(plugins=["mine@market"]), "with-proven", "mine@market")
        managed = record()
        managed["managed"] = ["/etc/claude-code"]
        self.refused(managed, "with-proven", "/etc/claude-code")

    def test_a_resumed_session_is_checked_too(self):
        resumed = record()
        resumed["sessions"].append({**copy.deepcopy(resumed["sessions"][0]), "transcript": "transcript-2.jsonl", "memory": "./m/"})
        self.refused(resumed, "with-proven", "transcript-2.jsonl")

    def test_no_record_or_half_a_record_is_not_a_proof(self):
        self.refused(None, "with-proven", "no record")
        self.refused({}, "with-proven", "no record")
        silent = record()
        silent["sessions"] = []
        self.refused(silent, "with-proven", "no session")
        blind = record("no-rules")
        blind["instructions"] = None  # the observer never ran: nothing seen isn't nothing loaded
        self.refused(blind, "no-rules", "what instructions")
        self.refused(record("rules-only"), "with-proven", "rules-only")
        short = record()
        del short["sessions"][0]["memory"]
        self.refused(short, "with-proven", "can't be read")

    def test_the_services_own_instructions_are_part_of_the_task(self):
        with_own = record("no-rules")
        with_own["instructions"].append({"file": "./work/Clinic/CLAUDE.md", "type": "Project"})
        self.assertEqual([], loaded.problems(with_own, "no-rules"))


CLAUDE = shutil.which("claude")


class NoModel(http.server.BaseHTTPRequestHandler):
    """Stands where the model's API would be, and refuses every request."""

    def refuse(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = b'{"type":"error","error":{"type":"invalid_request_error","message":"no model here"}}'
        self.send_response(400)  # a 401 is tried again ten times
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_HEAD = refuse

    def log_message(self, *_):
        pass


@unittest.skipIf(CLAUDE is None or os.name == "nt", "Claude Code isn't installed")
class RealClaudeCode(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="isolated run "))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), NoModel)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def round(self, arm, run):
        """run-round.sh with nowhere to reach a model: its API is the local server, and the proxy is off."""
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("ANTHROPIC_", "CLAUDE", "HTTPS_PROXY", "HTTP_PROXY"))}
        env.update(ANTHROPIC_BASE_URL=f"http://127.0.0.1:{self.server.server_port}", ANTHROPIC_API_KEY="none", NO_PROXY="127.0.0.1")
        return subprocess.run(["bash", str(HERE / "run-round.sh"), "fix-labs", arm, "HEAD", str(run)], env=env,
                              capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)

    def test_story_each_arm_proves_what_it_loaded(self):
        for arm in ("with-proven", "rules-only", "no-rules"):
            with self.subTest(arm=arm):
                run = self.root / arm
                done = self.round(arm, run)
                self.assertTrue((run / "loaded.json").exists(), done.stdout + done.stderr)
                kept = json.loads((run / "loaded.json").read_text(encoding="utf-8"))
                self.assertEqual([], loaded.problems(kept, arm))
                self.assertEqual(arm == "with-proven", bool(kept["settings"].get("hooks")))
                self.assertNotIn(str(self.root), json.dumps(kept))
                usage = json.loads((run / "usage.json").read_text(encoding="utf-8"))
                self.assertEqual((True, 0), (usage["is_error"], usage["total_cost_usd"]), "the test reached a model")

    def test_story_a_run_folder_under_a_claude_md_is_refused_before_it_is_paid_for(self):
        # Given a rounds folder inside a repo with its own instructions
        for name in ("CLAUDE.md", ".claude/rules/house.md"):
            with self.subTest(name=name):
                outer = pathlib.Path(tempfile.mkdtemp(dir=self.root))
                (outer / name).parent.mkdir(parents=True, exist_ok=True)
                (outer / name).write_text("# House rules\n", encoding="utf-8")
                run = outer / "rounds" / "no-rules-1"
                done = self.round("no-rules", run)
                # Then nothing starts, and the message names what is above it
                self.assertNotEqual(0, done.returncode)
                self.assertIn(str(outer / name.split("/")[0]), done.stderr)
                self.assertFalse((run / "transcript.jsonl").exists())


@unittest.skipIf(loaded is None, "loaded.py is missing")
class CommandLine(unittest.TestCase):
    def test_check_exits_1_and_names_the_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "loaded.json"
            path.write_text(json.dumps(record()), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, loaded.main(["check", str(path), "with-proven"]))
            path.write_text(json.dumps(record(memory="./m/")), encoding="utf-8")
            for target in (path, pathlib.Path(tmp) / "missing.json"):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(1, loaded.main(["check", str(target), "with-proven"]))
                self.assertIn("not isolated", out.getvalue())


class Present(unittest.TestCase):
    def test_loaded_exists(self):
        self.assertIsNotNone(loaded, "tests/evals/tools/loaded.py is missing")


if __name__ == "__main__":
    unittest.main()
