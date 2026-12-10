"""tells_check.py: the mechanical tells in text other people read, and nothing in code."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "simplicity" / "scripts" / "tells_check.py"


def run(text, kind="doc", env=None):
    return subprocess.run([sys.executable, str(SCRIPT), "-", "--kind", kind], input=text.encode("utf-8"),
                          capture_output=True, env=env)


def hits(text, kind="doc"):
    return run(text, kind).stdout.decode("utf-8")


class Stories(unittest.TestCase):
    def test_story_a_drafted_commit_message_reads_like_a_bot_and_each_tell_is_named(self):
        # Given a draft the session wrote for the developer
        draft = ("refactor(slots): improve maintainability of the booking flow\n\n"
                 "This commit introduces a robust, seamless approach — leveraging the cache, highlighting its importance.\n")
        # When it is checked as a commit message
        out = hits(draft, "commit")
        # Then each tell is named with its line and what to do instead
        self.assertIn("-:1: a benefit instead of the change", out)
        self.assertIn('-:3: overused word: "robust"', out)
        self.assertIn("-:3: an -ing tail", out)
        self.assertEqual(1, run(draft, "commit").returncode)

    def test_story_the_rewrite_in_plain_words_passes(self):
        # Given the same change, said plainly
        plain = ("refactor(slots): split SlotBooker into a reader and a writer\n\n"
                 "The writer takes the slot lock; the reader no longer does, so a lookup can't wait on a booking.\n")
        # Then nothing is flagged
        done = run(plain, "commit")
        self.assertEqual((0, b""), (done.returncode, done.stdout))

    def test_story_an_mr_description_in_arabic_carries_the_formal_tells(self):
        text = "تجدر الإشارة إلى أن الخدمة لا تقتصر على الحجز بل تشمل الإلغاء.\n\nفي الختام، التغيير يلعب دورًا محوريًا.\n"
        out = hits(text, "message")
        for tell in ("عبارة إعلان", "لا يقتصر... بل", "ختام يكرر الكلام", "تضخيم"):
            self.assertIn(tell, out)


class Tells(unittest.TestCase):
    def test_story_a_team_message_in_dialect_drifts_into_formal_arabic(self):
        # Given a reply drafted for the developer to send the team, in Egyptian with English terms
        draft = ("عزيزي الفريق،\n"
                 "تم إضافة الـ retry في الـ SMS client، وده سوف يقلل الـ failures بشكل كبير.\n"
                 "الـ PR اللي قام بمراجعته الـ lead لسه مش متعمله merge علشان الـ pipeline.\n")
        # When it is checked as a message
        out = hits(draft, "message")
        # Then the formal opener, the translated phrasing and the formal word in dialect are each named
        self.assertIn("-:1: فاتحة رسمية", out)
        self.assertIn('-:2: ترجمة حرفية: "تم إضافة"', out)
        self.assertIn('-:2: فصحى وسط العامية: "سوف"', out)
        self.assertIn("ترجمة حرفية", hits("لقد قمت بمراجعة الـ PR.\n", "message"))
        self.assertIn('-:3: ترجمة حرفية: "قام ب', out)

    def test_story_the_same_message_said_the_way_the_team_talks_passes(self):
        # Mixed Egyptian and Gulf words, English terms, the writer's own spelling: none of it is a tell
        plain = ("ضفت الـ retry في الـ SMS client، فالـ failures هتقل آوي.\n"
                 "الـ PR إلي راجعه الليد لسا ما اتعملوش merge علشان الـ pipeline، وش رأيك نستنى؟\n"
                 "تم الميرج بالمناسبة، والتيم كله عارف كدا.\n")
        done = run(plain, "message")
        self.assertEqual((0, ""), (done.returncode, done.stdout.decode("utf-8")))

    def test_formal_words_count_only_inside_dialect(self):
        # In a formal Arabic doc, "الذي" is the language itself; in an Egyptian message it is drift.
        self.assertNotIn("فصحى وسط العامية", hits("هذا الملف الذي يصف الخدمة.\n", "message"))
        self.assertIn("فصحى وسط العامية", hits("الملف ده الذي فيه الكونفيج مش موجود عندي.\n", "message"))
        self.assertNotIn("فصحى وسط العامية", hits("الملف ده الذي فيه الكونفيج مش موجود عندي.\n", "doc"))

    def test_headings_and_bold_in_a_short_message(self):
        short = "## التحديث\nالـ **build** عدى، وفاضل الـ review بس.\n"
        self.assertIn("عناوين أو bold في رسالة قصيرة", hits(short, "message"))
        self.assertNotIn("عناوين أو bold في رسالة قصيرة", hits(short, "doc"))
        long_doc = "## التحديث\n" + "".join(f"سطر {i} من التقرير.\n" for i in range(15))
        self.assertNotIn("عناوين أو bold في رسالة قصيرة", hits(long_doc, "message"))

    def test_each_sentence_level_tell(self):
        cases = {
            "It's worth noting that the job retries.": "announcing the point",
            "This isn't just a cache, it's a strategy.": "not X but Y",
            "We changed the key. The result? Half the misses.": "question and reveal",
            "The outbox plays a crucial role in delivery.": "inflated role",
            "The table serves as a queue.": "'serves as' for 'is'",
            "At the end of the day the lock wins.": "a deep-sounding saying",
            "Experts recommend a short expiry.": "borrowed authority",
            "Let me know if you want the tests too.": "chatbot residue",
            "As of my last update the API was v2.": "knowledge-limit disclaimer",
            "This document describes the refund flow.": "writing about the text",
            "- \U0001F680 retries added": "an emoji bullet",
        }
        for text, tell in cases.items():
            with self.subTest(tell):
                self.assertIn(tell, hits(text))

    def test_a_wrap_up_opener_counts_in_a_doc_but_not_a_commit(self):
        self.assertIn("a wrap-up opener", hits("Body.\n\nIn summary, it works.\n", "doc"))
        self.assertNotIn("a wrap-up opener", hits("fix(x): y\n\nIn summary, it works.\n", "commit"))

    def test_commit_only_tells_stay_in_commits(self):
        self.assertIn("narrating the commit", hits("This commit adds retries\n", "commit"))
        self.assertNotIn("narrating the commit", hits("This commit adds retries\n", "doc"))
        self.assertNotIn("narrating the commit", hits("fix(x): y\n\nThis commit adds retries\n", "commit"), "only the subject")
        self.assertIn("curly quotes", hits("fix(x): the “slot” check\n", "commit"))
        self.assertNotIn("curly quotes", hits("the “slot” check\n", "doc"))

    def test_one_hit_per_tell_per_line(self):
        self.assertEqual(1, hits("robust robust robust\n").count("overused word"))

    def test_dashes_in_most_sentences_but_not_one_now_and_then(self):
        many = "The job runs — nightly.\nIt retries — twice.\nNothing is lost — ever.\n"
        self.assertIn("a dash in every sentence", hits(many))
        few = "The job runs — nightly.\nIt retries twice. It logs each try. It alerts once. It stops after three.\nDone.\n"
        self.assertNotIn("a dash", hits(few))

    def test_three_openings_in_a_row_but_not_two(self):
        self.assertIn("3 start with 'it'", hits("It runs. It retries. It stops.\n"))
        self.assertNotIn("same opening", hits("It runs. It retries. Then it stops.\n"))
        self.assertNotIn("same opening", hits("The job runs. The job retries. The job stops.\n"), "articles are skipped")

    def test_list_items_may_share_an_opening(self):
        self.assertNotIn("same opening", hits("- Never log a token.\n- Never log a password.\n- Never log an id.\n"))

    def test_a_do_and_dont_pair_is_fine(self):
        self.assertNotIn("emoji", hits("- \u2705 one name per thing\n- \u274c a new name each time\n"))

    def test_bold_labels_on_every_bullet_but_not_on_some(self):
        every = "".join(f"- **Item {n}:** text\n" for n in range(4))
        self.assertIn("bold as decoration", hits(every))
        some = every + "- plain bullet\n"
        self.assertNotIn("bold as decoration", hits(some))
        self.assertNotIn("bold as decoration", hits("".join(f"- **Item {n}:** text\n" for n in range(3))))

    def test_code_is_never_read_as_prose(self):
        text = "Run `leverage --robust` first.\n\n```bash\necho 'it is worth noting'\n```\nDone.\n"
        done = run(text)
        self.assertEqual((0, b""), (done.returncode, done.stdout))

    def test_a_missing_file_is_a_usage_error(self):
        done = subprocess.run([sys.executable, str(SCRIPT), "/nope/x.md"], capture_output=True, text=True)
        self.assertEqual(2, done.returncode)
        self.assertIn("can't read it", done.stderr)

    def test_files_are_named_in_each_hit(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "README.md"
            path.write_text("Plain.\n\nThis is a robust queue.\n", encoding="utf-8")
            out = subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True).stdout
            self.assertIn(f"{path}:3: overused word", out)


class Production(unittest.TestCase):
    """A message saved on Windows (BOM, CRLF) and printed to a console that isn't UTF-8."""

    def test_production_bom_and_crlf_lines_are_counted_the_same(self):
        out = run("﻿fix(x): y\r\n\r\nA robust fix.\r\n", "commit").stdout.decode("utf-8")
        self.assertIn("-:3: overused word", out)

    def test_production_arabic_prints_on_a_cp1252_console(self):
        env = dict(os.environ, PYTHONIOENCODING="cp1252")
        done = run("تجدر الإشارة إلى أن الحجز يعمل.\n", "message", env=env)
        self.assertEqual(1, done.returncode)
        self.assertIn("عبارة إعلان", done.stdout.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
