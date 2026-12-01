"""Does the skill listing still fit?

Claude Code puts every skill's and command's name and description into one listing at the start of a
session. The listing has a budget, a share of the model's context window, shared with Claude Code's own
skills and any plugin's, and when it overflows Claude Code drops the descriptions of the least-used ones:
Claude then sees only a name and can't match a request to it. In November 2026 about 20 of ours had lost
theirs. So the descriptions here are kept short, and this fails when they grow back.

A command with `disable-model-invocation: true` is left out of the listing, so it isn't counted.

The installed settings raise that budget (`skillListingBudgetFraction`, Claude Code's own setting for it):
a share of the model's window. Measured on Claude Code 2.1.333 with 400 probe skills of about 185
characters each: on a 1M window 0.01 listed 95 of them and 0.02 listed 264, so each 0.01 is about 31,000
characters, of which Claude Code's own skills took about 13,600; on a 200K window (Haiku 4.5) 0.01 listed
none and 0.08 listed 287 (`tests/evals/listing-budget/probe.sh` runs it again). This fails when ours would pass what a 200K window lists after Claude Code's
share, by the 1M rate scaled down, which comes out lower than the 200K measure: the safe side.
`--max-chars` is our own, tighter line, so descriptions stay short.

    python tools/ci/check-listing-budget.py [--claude-dir .claude ...] [--settings FILE] [--max-chars N]
                                            [--max-each N]

A team layer counts its listing with the core's, against a budget for both.
"""
import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
# The core's own line, well inside the room below, so a team layer has most of it.
MAX_CHARS = 13000
MAX_EACH = 180
# Measured 2026-12-01 (see above): fraction * window * 3.1 characters, a floor on both window sizes.
CHARS_PER_TOKEN = 3.1
SMALLEST_WINDOW = 200_000
RESERVE = 16000
FRACTION = "skillListingBudgetFraction"


def frontmatter(path):
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return {}
    head = text[4:text.index("\n---", 3)]
    fields = {}
    for line in head.splitlines():
        match = re.match(r"^([a-z-]+):\s*(.*)$", line)
        if match:
            fields[match.group(1)] = match.group(2).strip().strip('"').strip("'")
    return fields


def listing(claude_dirs):
    """(kind, name, description) for every entry Claude Code puts in the listing."""
    entries = []
    for base in claude_dirs:
        for path in sorted(base.glob("skills/*/SKILL.md")):
            entries.append(("skill", path.parent.name, frontmatter(path).get("description", "")))
        for path in sorted(base.glob("commands/*.md")):
            fields = frontmatter(path)
            if fields.get("disable-model-invocation") != "true":
                entries.append(("command", path.stem, fields.get("description", "")))
    return entries


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--claude-dir", action="append", type=pathlib.Path)
    parser.add_argument("--max-chars", type=int, default=MAX_CHARS)
    parser.add_argument("--max-each", type=int, default=MAX_EACH)
    parser.add_argument("--settings", type=pathlib.Path, default=ROOT / ".claude" / "settings.json",
                        help="the settings.json that sets the listing's budget")
    args = parser.parse_args(argv)
    entries = listing(args.claude_dir or [ROOT / ".claude"])
    total = sum(len(name) + len(desc) for _, name, desc in entries)
    long = [(name, len(desc)) for _, name, desc in entries if len(desc) > args.max_each]
    print(f"skill listing: {len(entries)} entries, {total} characters (budget {args.max_chars}), "
          f"longest description {max((len(d) for _, _, d in entries), default=0)} (limit {args.max_each})")
    for name, size in long:
        print(f"  {name}: description is {size} characters; keep it under {args.max_each}, what it does and when, keywords first")
    if total > args.max_chars:
        print(f"  the listing is over budget by {total - args.max_chars} characters: shorten descriptions, or hide a "
              f"command only the developer runs with disable-model-invocation: true")
    room = room_in_listing(args.settings, total)
    return 1 if long or total > args.max_chars or not room else 0


def room_in_listing(settings, total):
    """True when our skills fit what a 200K window lists with these settings, after Claude Code's share."""
    fraction = json.loads(settings.read_text(encoding="utf-8-sig")).get(FRACTION) if settings.exists() else None
    if not isinstance(fraction, (int, float)) or not 0 < fraction <= 1:
        print(f"  {settings} doesn't set {FRACTION}: on its default a 200K model drops our descriptions")
        return False
    room = int(fraction * SMALLEST_WINDOW * CHARS_PER_TOKEN) - RESERVE
    if total > room:
        print(f"  a 200K model would drop descriptions: ours take {total} of {room} characters ({FRACTION} "
              f"{fraction}, less {RESERVE} for Claude Code's own skills and plugins)")
        return False
    print(f"  {room - total} characters left in a 200K model's listing ({FRACTION} {fraction}, less {RESERVE})")
    return True

if __name__ == "__main__":
    sys.exit(main())
