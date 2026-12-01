#!/usr/bin/env bash
# How far Claude Code's skill listing reaches at a given skillListingBudgetFraction: 400 probe skills of
# about 185 characters each, one headless session that names the ones it sees with their description.
#   bash probe.sh 0.08 [model]      prints a range like 000-286
# Costs one short session. Results so far are in check-listing-budget.py's docstring.
set -euo pipefail
FRACTION="$1"; MODEL="${2:-}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/.claude/skills"
printf '{"skillListingBudgetFraction": %s}\n' "$FRACTION" > "$WORK/.claude/settings.json"
FILLER="Filler text for the probe so the listing grows past the default budget."
for i in $(seq -w 0 399); do
  mkdir -p "$WORK/.claude/skills/probe-$i"
  printf -- '---\nname: probe-%s\ndescription: "Probe %s. Secret word w%s. %s %s"\n---\nNothing here.\n' \
    "$i" "$i" "$i" "$FILLER" "$FILLER" > "$WORK/.claude/skills/probe-$i/SKILL.md"
done
ASK="Without opening any skill or file, look at your skill listing. Which probe-NNN skills show a secret word in their description? Reply with the lowest and highest number only, like 000-123, or NONE."
cd "$WORK" && claude -p "$ASK" ${MODEL:+--model "$MODEL"} --setting-sources project --max-turns 1 --allowedTools Skill < /dev/null
