#!/usr/bin/env python3
"""Find the mechanical tells in text other people will read: a commit message, an MR description, a doc.

    python tells_check.py FILE [FILE ...] [--kind commit|doc|message]
    git log -1 --format=%B | python tells_check.py -

Each hit is printed as `file:line: <tell>: "<what matched>" -> <what to do>`. Exit 1 when there is any.
It finds only what a pattern can: the judgement calls (a wrap-up that repeats the body, three items for
rhythm, a heading on a five-line note) stay with the reader and the `simplicity` skill, section 5.

Code spans and fenced blocks are skipped, so a quoted command or a sample isn't read as prose.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

WORDS = ("delve", "tapestry", "testament", "seamless", "seamlessly", "robust", "leverage", "leverages",
         "leveraging", "pivotal", "vibrant", "showcase", "showcases", "underscore", "underscores", "foster",
         "fosters", "game-changer", "cutting-edge", "elevate", "elevates",
         "streamline", "streamlines", "comprehensive", "comprehensively", "meticulous", "meticulously",
         "embark", "intricate", "holistic", "synergy", "paramount")

# (name, pattern, fix, kinds it applies to: None for all)
TELLS = [
    ("announcing the point", r"\b(it'?s worth noting|it is worth noting|let'?s (take a look|dive|explore)|here'?s the thing|"
     r"it'?s important to (note|remember))\b", "delete it: the point is the sentence", None),
    ("not X but Y", r"\b(isn'?t|is not|aren'?t|are not|wasn'?t|not) (just|only|merely|simply) [^.!?\n]{1,60}?[,;:]? "
     r"(but|it'?s|it is|they'?re)\b", "say what it is", None),
    ("question and reveal", r"(^|[.!?]\s+)(the (result|answer|catch|fix|twist)|why does (this|it) matter|what changed)\?",
     "say it as a statement", None),
    ("overused word", r"\b(" + "|".join(re.escape(w) for w in WORDS) + r")\b", "a plain word, or the number", None),
    ("inflated role", r"\b(plays? an? (crucial|key|vital|pivotal|important) role|a key part of|at the heart of)\b",
     "say what it does", None),
    ("'serves as' for 'is'", r"\b(serves|stands|acts) as (a|an|the)\b", "use 'is'", None),
    ("an -ing tail", r",\s+(highlighting|underscoring|showcasing|emphasizing|emphasising|reflecting|demonstrating|"
     r"ensuring|showing) (its|the|their|how|that)\b", "end the sentence, or say it as its own sentence", None),
    ("a deep-sounding saying", r"\b(at the end of the day|in today'?s (fast-paced|digital|ever-changing)|"
     r"the (real|true) (question|magic|power) (is|lies))\b", "cut it, or say the concrete thing", None),
    ("borrowed authority", r"\b(it is widely (considered|accepted|known)|experts (agree|recommend|say)|"
     r"studies show|many believe)\b", "name who said it, or drop it", None),
    ("chatbot residue", r"\b(i hope this helps|let me know if you|happy to help|great question|certainly!|"
     r"feel free to (reach out|ask)|as an ai\b)", "cut it", None),
    ("knowledge-limit disclaimer", r"\b(as of my (last|latest) (update|knowledge)|i don'?t have (real-time|access to "
     r"current))", "check the fact, or leave it out", None),
    ("writing about the text", r"\b(this (document|page|section|readme) (describes|outlines|covers|explains|aims to)|"
     r"in this (section|document|article),? (we|i) (will|'ll))\b", "start with the subject", None),
    ("a wrap-up opener", r"(^|\n)\s*(in summary|in conclusion|overall,|to sum up|all in all)",
     "stop when you're done", ("doc", "message")),
    ("narrating the commit", r"^(this (commit|pr|change|mr) (adds|introduces|implements|updates|fixes)|in this (commit|pr|mr),? we)\b",
     "the subject is the change itself", ("commit",)),
    ("a benefit instead of the change", r"^\w+(\([^)]*\))?: [^\n]*\b(to )?(improve|enhance|increase|boost) "
     r"(maintainability|readability|performance|robustness|code quality|quality)\b", "name what changed", ("commit",)),
    ("curly quotes", r"[“”‘’]", "straight quotes in plain text", ("commit",)),
    # A do/don't pair marked with a tick and a cross is fine; pictographs as bullets or headings aren't.
    ("an emoji bullet", r"^\s*(?:[-*#]+\s*)?[✨\U0001F300-\U0001FAFF]", "plain text", None),
    # Arabic: the formal tells a model reaches for, in any register
    ("عبارة إعلان", r"(تجدر الإشارة إلى|من الجدير بالذكر|دعونا نلقي|دعونا نستكشف)", "احذفها وابدأ بالفكرة", None),
    ("لا يقتصر... بل", r"لا (يقتصر|تقتصر)[^.!؟\n]{1,60}بل", "قل ما هو مباشرة", None),
    ("ختام يكرر الكلام", r"(^|\n)\s*(في الختام|ختاماً|ختامًا|وفي النهاية)", "اقف لما الكلام يخلص", ("doc", "message")),
    ("تضخيم", r"(يلعب دوراً (محورياً|حيوياً|أساسياً)|يلعب دورًا (محوريًا|حيويًا|أساسيًا)|حجر الأساس|في عالم اليوم)",
     "قل بيعمل إيه بالظبط", None),
    # Phrasing carried over from English: "was added", "carried out", "by", "in a ... way".
    ("ترجمة حرفية", r"(?<!\w)(تم (إضافة|اضافة|تعديل|إنشاء|انشاء|تحديث|تنفيذ|حذف|إرسال|ارسال|رفع|دمج|حل|إصلاح|اصلاح|عمل)"
     r"|(قام|قامت|قاموا|قمت|قمنا) ب\w*|من قبل (الفريق|المستخدم|النظام|ال\w+)|بشكل (كبير|فعال|فعّال|سلس|ملحوظ|ملموس|احترافي|دقيق))(?!\w)",
     "قولها زي ما بتتقال: ضفت، عدّلنا، الليد راجعه، هتقل آوي", None),
]
# Words of written Arabic that stand out inside a dialect message. Mixing Egyptian and Gulf, Arabic and
# English, or the writer's own spelling is how the team writes, and is never flagged.
FORMAL_WORDS = ("سوف", "لقد", "لكي", "ليس", "الذي", "التي", "الذين", "ذلك", "لم يتم")
DIALECT_WORDS = ("ده", "دي", "دا", "كدا", "كده", "عايز", "عاوز", "مش", "إيه", "ايه", "فين", "ليه", "بتاع", "بتاعت",
                 "بتاعة", "دلوقتي", "علشان", "عشان", "احنا", "إحنا", "اللي", "إلي", "الي", "ازاي", "إزاي", "برضو", "بقا",
                 "خلاص", "وش", "ايش", "إيش", "زين", "الحين", "ابغى", "أبغى", "يبي", "لسا", "لسه")
FORMAL_OPENER = re.compile(r"^\s*(عزيزي|عزيزتي|السادة|تحية طيبة|نود (إعلامكم|اعلامكم|إفادتكم|افادتكم)|يسعدني|أود أن|"
                           r"اود ان|أتمنى أن (تكون|تكونوا) بخير|آمل أن)")
SHORT_MESSAGE = 12
COMPILED = [(name, re.compile(rx, re.I | re.M), fix, kinds) for name, rx, fix, kinds in TELLS]
DASH = "—"
FENCE = re.compile(r"^\s*(```|~~~)")
CODE_SPAN = re.compile(r"`[^`\n]*`")


def prose_lines(text: str) -> list[tuple[int, str]]:
    """The lines a person reads as prose: fenced blocks dropped, code spans blanked."""
    out, fenced = [], False
    for n, line in enumerate(text.splitlines(), start=1):
        if FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced:
            out.append((n, CODE_SPAN.sub(lambda m: " " * len(m.group()), line)))
    return out


def check(text: str, kind: str) -> list[tuple[int, str, str, str]]:
    hits = []
    lines = prose_lines(text)
    for n, line in lines:
        for name, rx, fix, kinds in COMPILED:
            if kinds and kind not in kinds:
                continue
            if name == "narrating the commit" and n != 1:
                continue
            for m in rx.finditer(line):
                hits.append((n, name, m.group().strip(), fix))
                break
    if kind == "message":
        hits += arabic_message(lines)
    hits += dash_hits(lines)
    hits += same_openings(lines)
    hits += bold_labels(lines)
    return sorted(hits)


def _word(word: str) -> re.Pattern:
    return re.compile(rf"(?<!\w){re.escape(word)}(?!\w)")


FORMAL_RX = [(w, _word(w)) for w in FORMAL_WORDS]
DIALECT_RX = [_word(w) for w in DIALECT_WORDS]


def arabic_message(lines: list[tuple[int, str]]) -> list[tuple[int, str, str, str]]:
    """A message to the team: a formal opener, written Arabic inside dialect, headings or bold in a short one."""
    hits = []
    text = "\n".join(line for _, line in lines)
    spoken = sum(1 for rx in DIALECT_RX if rx.search(text)) >= 2
    first = next(((n, line) for n, line in lines if line.strip()), None)
    if first and FORMAL_OPENER.match(first[1]):
        hits.append((first[0], "فاتحة رسمية", FORMAL_OPENER.match(first[1]).group().strip(), "ادخل في الموضوع على طول"))
    for n, line in lines:
        if spoken:
            found = next((w for w, rx in FORMAL_RX if rx.search(line)), None)
            if found:
                hits.append((n, "فصحى وسط العامية", found, "الكلمة إلي بتتقال: هـ، خلاص، علشان، مش، إلي، ده"))
    written = [(n, line) for n, line in lines if line.strip()]
    if len(written) <= SHORT_MESSAGE:
        marked = next((n for n, line in written if re.match(r"^\s*#{1,6}\s", line) or "**" in line), None)
        if marked:
            hits.append((marked, "عناوين أو bold في رسالة قصيرة", "# / **", "كلام عادي، زي ما بتكتب للتيم"))
    return hits


def dash_hits(lines: list[tuple[int, str]]) -> list[tuple[int, str, str, str]]:
    """A dash now and then is fine; one in most sentences is a tell."""
    dashed = [n for n, line in lines if DASH in line]
    sentences = sum(len(re.findall(r"[.!?؟](\s|$)", line)) or (1 if line.strip() else 0) for _, line in lines)
    if len(dashed) >= 3 and len(dashed) * 3 >= sentences:
        return [(dashed[0], "a dash in every sentence", f"{len(dashed)} lines with {DASH}", "two sentences, or a comma")]
    return []


def same_openings(lines: list[tuple[int, str]]) -> list[tuple[int, str, str, str]]:
    """Three or more sentences in a row that start with the same word."""
    starts = []
    for n, line in lines:
        if re.match(r"^\s*([-*|>#]|\d+[.)])", line):
            starts.append((n, None))  # list items and table rows share openings on purpose
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", line.strip()):
            word = re.match(r"[-*\d.)\s]*([A-Za-z؀-ۿ']+)", sentence)
            if word:
                starts.append((n, word.group(1).lower()))
    hits, run = [], 1
    for i in range(1, len(starts) + 1):
        if i < len(starts) and starts[i][1] is not None and starts[i][1] == starts[i - 1][1] and starts[i][1] not in ("the", "a"):
            run += 1
            continue
        if run >= 3:
            n, word = starts[i - run]
            hits.append((n, "the same opening, sentence after sentence", f"{run} start with '{word}'", "vary them, or join them"))
        run = 1
    return hits


def bold_labels(lines: list[tuple[int, str]]) -> list[tuple[int, str, str, str]]:
    """Every bullet starting with a bold label and a colon: decoration, not emphasis."""
    labelled = [n for n, line in lines if re.match(r"^\s*[-*]\s+\*\*[^*]+\*\*:?\s", line)]
    bullets = [n for n, line in lines if re.match(r"^\s*[-*]\s+", line)]
    if len(labelled) >= 4 and len(labelled) == len(bullets):
        return [(labelled[0], "bold as decoration", f"all {len(bullets)} bullets open with a bold label", "bold one thing, or none")]
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("files", nargs="+")
    parser.add_argument("--kind", choices=("commit", "doc", "message"), default="doc")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Arabic on a Windows console
    total = 0
    for name in args.files:
        if name == "-":
            text = sys.stdin.buffer.read().decode("utf-8-sig", errors="replace")
        else:
            try:
                text = Path(name).read_text(encoding="utf-8-sig", errors="replace")
            except OSError as problem:
                print(f"{name}: can't read it ({problem.strerror})", file=sys.stderr)
                return 2
        for n, tell, matched, fix in check(text, args.kind):
            print(f"{name}:{n}: {tell}: \"{matched}\" -> {fix}")
            total += 1
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
