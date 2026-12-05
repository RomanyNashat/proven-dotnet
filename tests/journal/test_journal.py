"""journal.py: what reaches the journal, and what a developer marks private never does."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[2] / ".claude" / "hooks" / "journal.py"


class Journal(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="journal "))
        self.addCleanup(shutil.rmtree, self.repo, True)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.repo, check=True)
        self.raw = self.repo / ".claude" / ".journal-raw.md"
        self.journal = self.repo / ".claude" / "journal.md"

    def send(self, mode, **event):
        return subprocess.run([sys.executable, str(HOOK), mode], input=json.dumps({"cwd": str(self.repo), **event}),
                              capture_output=True, text=True, encoding="utf-8")

    def test_story_a_pasted_connection_string_marked_private_never_reaches_the_journal(self):
        # Given the developer pastes a value they marked private while debugging
        self.send("prompt", prompt="why does it fail? <private>Server=db;User=sa;Pwd=Hunter2!</private> it times out")
        # Then the journal keeps the question and not the value
        text = self.raw.read_text(encoding="utf-8")
        self.assertIn("why does it fail? [private] it times out", text)
        self.assertNotIn("Hunter2", text)

    def test_an_unclosed_marker_in_a_prompt_hides_the_rest(self):
        self.send("prompt", prompt="check this <private>patient Ahmed, file 7781\nand more")
        text = self.raw.read_text(encoding="utf-8")
        self.assertIn("check this [private]", text)
        self.assertNotIn("Ahmed", text)

    def test_marked_text_typed_into_journal_md_is_removed_on_the_next_reply(self):
        self.send("prompt", prompt="start")
        self.journal.write_text("## 2026-12-05\nAsked: fix it. <private>the patient's name</private> Did: x.\n", encoding="utf-8")
        self.send("reply")
        self.assertEqual("## 2026-12-05\nAsked: fix it. [private] Did: x.\n", self.journal.read_text(encoding="utf-8"))

    def test_a_mention_of_the_marker_in_the_journal_wipes_nothing(self):
        self.send("prompt", prompt="start")
        entry = "## 2026-12-05\nAdded the <private> marker to the journal hook.\n## 2026-12-06\nNext entry.\n"
        self.journal.write_text(entry, encoding="utf-8")
        self.send("reply")
        self.assertEqual(entry, self.journal.read_text(encoding="utf-8"))

    def test_the_marker_spans_lines_and_any_case(self):
        self.send("prompt", prompt="a <PRIVATE>one\ntwo</Private> b")
        self.assertIn("a [private] b", self.raw.read_text(encoding="utf-8"))

    def test_the_other_masks_still_apply(self):
        self.send("prompt", prompt="id 1098765432 mail a.b@example.test token=abc123")
        text = self.raw.read_text(encoding="utf-8")
        self.assertIn("[number]", text)
        self.assertIn("[email]", text)
        self.assertIn("token=[secret]", text)

    def test_outside_a_repo_nothing_is_written(self):
        folder = Path(tempfile.mkdtemp(prefix="not a repo "))
        self.addCleanup(shutil.rmtree, folder, True)
        subprocess.run([sys.executable, str(HOOK), "prompt"], input=json.dumps({"cwd": str(folder), "prompt": "x"}),
                       capture_output=True, text=True)
        self.assertFalse((folder / ".claude").exists())


class Production(unittest.TestCase):
    def test_production_a_windows_journal_with_a_bom_and_crlf_is_masked_in_place(self):
        repo = Path(tempfile.mkdtemp(prefix="journal win "))
        self.addCleanup(shutil.rmtree, repo, True)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
        (repo / ".claude").mkdir()
        journal = repo / ".claude" / "journal.md"
        journal.write_bytes("﻿## entry\r\nAsked: <private>secret plan</private>\r\n".encode("utf-8"))
        subprocess.run([sys.executable, str(HOOK), "reply"], input=json.dumps({"cwd": str(repo)}), capture_output=True, text=True)
        self.assertNotIn("secret plan", journal.read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
