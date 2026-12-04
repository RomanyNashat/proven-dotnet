"""Opt-in: a checkpoint before the auto-compact, instead of a summary that loses what was in flight.

The PreCompact hook blocks an automatic compact while the context has grown by less than a margin since
the first block; the Stop hook sends that turn back once to write the checkpoint; the next automatic
compact goes through, with summary instructions naming the checkpoint."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[2] / ".claude" / "hooks"


class CheckpointBeforeCompact(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="checkpoint home "))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.repo = self.home / "service"
        self.repo.mkdir()
        self.transcript = self.home / "session.jsonl"
        self.env = {**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home),
                    "PROVEN_CHECKPOINT_BEFORE_COMPACT": "1", "PROVEN_HOOK_PROFILE": "standard"}
        self.context(400_000)

    def context(self, tokens):
        usage = {"input_tokens": 10, "cache_read_input_tokens": tokens - 1_010, "cache_creation_input_tokens": 500,
                 "output_tokens": 500}
        lines = [{"type": "user", "message": {"role": "user", "content": "go"}},
                 {"type": "assistant", "message": {"role": "assistant", "content": [], "usage": usage}}]
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(l) for l in lines) + "\n")

    def hook(self, script, payload, env=None, args=()):
        base = {"session_id": "s1", "transcript_path": str(self.transcript), "cwd": str(self.repo)}
        return subprocess.run([sys.executable, str(HOOKS / script), *args], input=json.dumps({**base, **payload}),
                              capture_output=True, text=True, encoding="utf-8", cwd=self.repo, env=env or self.env)

    def compact(self, trigger="auto", env=None):
        return self.hook("pre-compact.py", {"hook_event_name": "PreCompact", "trigger": trigger, "custom_instructions": None}, env)

    def stop(self, active=False):
        return self.hook("tdd-gate.py", {"hook_event_name": "Stop", "stop_hook_active": active}, args=["done"])

    def write_checkpoint(self):
        folder = self.home / ".claude" / "sessions"
        folder.mkdir(parents=True, exist_ok=True)
        time.sleep(0.05)
        path = folder / "checkpoint-2026-12-04T10-00.md"
        path.write_text("# Session Checkpoint\n", encoding="utf-8")
        return path

    def test_story_the_compact_waits_for_the_checkpoint_then_names_it(self):
        # Given an opted-in session that reaches the auto-compact point mid-task
        first = self.compact()
        # Then the compact is put off, and the turn goes on
        self.assertEqual(2, first.returncode)
        self.assertIn("checkpoint", first.stderr)
        # When the turn ends, it is sent back once to write the checkpoint
        sent_back = self.stop()
        self.assertEqual(2, sent_back.returncode)
        self.assertIn("commands/checkpoint.md", sent_back.stderr)
        self.assertEqual(0, self.stop(active=True).returncode)
        # And once the checkpoint is written, the next compact goes through, told to keep it
        checkpoint = self.write_checkpoint()
        self.context(405_000)
        through = self.compact()
        self.assertEqual(0, through.returncode)
        self.assertIn(checkpoint.name, through.stdout)

    def test_the_compact_is_not_put_off_past_the_margin(self):
        self.assertEqual(2, self.compact().returncode)
        self.context(419_000)
        self.assertEqual(2, self.compact().returncode)
        self.context(421_000)
        self.assertEqual(0, self.compact().returncode)

    def test_growing_by_exactly_the_margin_lets_it_through(self):
        self.assertEqual(2, self.compact().returncode)
        self.context(420_000)
        self.assertEqual(0, self.compact().returncode)

    def test_the_turn_is_sent_back_once_even_when_the_next_stop_is_a_new_turn(self):
        self.assertEqual(2, self.compact().returncode)
        self.assertEqual(2, self.stop().returncode)
        self.assertEqual(0, self.stop().returncode)

    def test_each_session_is_put_off_on_its_own(self):
        self.assertEqual(2, self.compact().returncode)
        other = self.hook("pre-compact.py", {"hook_event_name": "PreCompact", "trigger": "auto", "session_id": "s2"})
        self.assertEqual(2, other.returncode)

    def test_a_session_id_cant_reach_outside_the_sessions_folder(self):
        sly = self.hook("pre-compact.py", {"hook_event_name": "PreCompact", "trigger": "auto",
                                           "session_id": "../../" + "x" * 200})
        self.assertEqual(2, sly.returncode)
        folder = self.home / ".claude" / "proven" / "sessions"
        self.assertEqual([f"compact-{'x' * 80}.json"], [p.name for p in folder.glob("compact-*.json")])

    def test_a_manual_compact_is_never_put_off(self):
        self.assertEqual(0, self.compact("manual").returncode)

    def test_off_unless_opted_in(self):
        env = {k: v for k, v in self.env.items() if k != "PROVEN_CHECKPOINT_BEFORE_COMPACT"}
        self.assertEqual(0, self.compact(env=env).returncode)

    def test_a_turn_with_no_compact_put_off_ends_as_usual(self):
        self.assertEqual(0, self.stop().returncode)

    def test_production_an_unreadable_transcript_never_blocks_the_compact(self):
        self.transcript.write_text("not json\n", encoding="utf-8")
        self.assertEqual(0, self.compact().returncode)


class ContextTokens(unittest.TestCase):
    def test_the_last_responses_usage_with_missing_parts_counted_as_none(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("compact_checkpoint", HOOKS / "compact-checkpoint.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        folder = Path(tempfile.mkdtemp(prefix="tokens "))
        self.addCleanup(shutil.rmtree, folder, True)
        transcript = folder / "t.jsonl"
        transcript.write_text("\n".join(json.dumps(e) for e in [
            {"type": "assistant", "message": {"usage": {"input_tokens": 999}}},
            {"type": "assistant", "message": {"usage": {"input_tokens": 7, "output_tokens": 3}}},
            {"type": "user", "message": {"usage": {"input_tokens": 50}}},
        ]) + "\n", encoding="utf-8")
        self.assertEqual(10, mod.context_tokens(str(transcript)))


class RegisteredToBlock(unittest.TestCase):
    """A hook that runs in the background (async) can't block: Claude Code doesn't wait for its exit code.
    The two that put a compact off and send the turn back must be registered to run in the foreground."""

    def hooks(self, event, script):
        settings = json.loads((HOOKS.parent / "settings.json").read_text(encoding="utf-8"))
        return [h for g in settings["hooks"].get(event, []) for h in g["hooks"] if script in h["command"]]

    def test_the_precompact_hook_runs_in_the_foreground(self):
        found = self.hooks("PreCompact", "pre-compact.py")
        self.assertTrue(found)
        self.assertFalse(any(h.get("async") for h in found))

    def test_the_turn_is_sent_back_by_a_stop_hook_that_runs_in_the_foreground(self):
        found = self.hooks("Stop", "tdd-gate.py done")
        self.assertTrue(found)
        self.assertFalse(any(h.get("async") for h in found))


if __name__ == "__main__":
    unittest.main()
