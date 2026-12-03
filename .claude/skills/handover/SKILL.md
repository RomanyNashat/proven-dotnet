---
name: handover
description: "Write a vacation handover across all your repos: each repo's journal, sessions, checkpoints, ADRs and git, into one document for whoever covers you."
version: 2.1.0
---

# Handover Generation Skill

This skill contains all the knowledge needed to generate a vacation handover document
from git data, ADRs, non-code context, and interactive developer input. It is used
by `/handover` (main conversation), `handover-repo-analyst` (one per repo) and `handover-agent` (writer).

---

## 1. Git Analysis Procedures

In `references/git-analysis.md`: read it when reading a repo's git history.

## 1.7 Multi-repo handover — the default

Services are often separate git repos side by side under a parent folder. `/handover` runs from that
parent folder and works like this (full flow in `commands/handover.md`):

1. **Find the repos** — `scripts/discover_repos.py <parent> --since <date>` lists every repo where the
   developer committed since the date (matched by that repo's `user.email`/`user.name`), with commit
   count, last commit, branch, uncommitted files and never-pushed commits. The developer unticks.
2. **Analyse in parallel** — one `handover-repo-analyst` per repo, up to 6 per message. Each reads, in
   order: journal → surviving sessions (`scripts/extract_sessions.py`) → checkpoints → ADRs → git, and
   returns a fixed-shape, source-labelled summary. Every git command is `git -C "$REPO"`; never in the
   parent folder.
3. **Ask repo by repo** — never-pushed/uncommitted work first, then `[git only]` items, then confirm the
   rest in one go.
4. **Write** — `handover-agent` writes one document with a sub-section per repo, into the parent folder
   (never inside a repo).
5. **Journals** — with the developer's OK, append the analysts' reconstructed entries (§1.8).

A single repo is just the one-repo case of the same flow. §1.5 (services as folders inside ONE repo)
still applies to a monorepo.

### Source labels and precedence
Every item carries where it came from: `[journal]`, `[session YYYY-MM-DD]`, `[checkpoint YYYY-MM-DD]`,
`[ADR]`, `[git]`, `[context dump]`, or `[git only]` (no why known → becomes a question). Git wins on facts
about state; the journal wins over sessions on intent. Labels are for the developer: they stay in the
conversation and in the private gaps file (§8.1). The shared files carry none, and an item the developer
didn't confirm goes to the gaps file, not the shared document.

### Why sessions may be missing
Claude Code deletes session transcripts after `cleanupPeriodDays` (default 30; the proven-dotnet settings set 120). The
extractor reports the oldest surviving session per repo, and the summary's Coverage line shows it — so a
gap is visible, not silent.

## 1.5 Service Scoping Logic

In `references/scoping.md`: read it when deciding which services the handover covers.

## 1.8 Reconstructed journal entries

In `references/digestion.md`: read it when a repo has no journal for the period, or when digesting sessions and checkpoints.

## 1.6 Context Digestion

In `references/digestion.md`: read it when a repo has no journal for the period, or when digesting sessions and checkpoints.

## 2. ADR Collection

### 2.1 Discovery

```bash
# Find all ADR files (docs/decisions by default; also the common alternatives)
find docs/decisions docs/adr -name "*.md" -type f 2>/dev/null
find . -path "*/Decisions/ADR/*.md" -type f 2>/dev/null | grep -v node_modules
```

### 2.2 Parsing

For each ADR file, extract these fields:
- **Title**: first `# ` heading
- **Date**: line matching `**Date:**`
- **Service**: line matching `**Service:**`
- **Status**: line matching `**Status:**` — values: `in-progress` or `completed`
- **Decision**: content under `## Decision`
- **Alternatives**: content under `## Alternatives Considered`
- **Reasoning**: content under `## Reasoning`

### 2.3 Classification

| ADR Status | Still Exists? | Meaning | Handover Action |
|-----------|---------------|---------|-----------------|
| in-progress | Yes | Active decision, work ongoing | → Section 3 (Active Tickets) + Section 15 (Known Risks) |
| completed | Yes | Forgotten cleanup — work is done | → Flag for developer to delete; optionally note as context |
| (any) | Deleted | Work completed and merged | No action needed |

### 2.4 Mapping ADRs to Sections

- **In-progress ADRs** are the most valuable for handover. They represent decisions
  the covering person may need to continue or be aware of.
- Map each in-progress ADR to its related branch (by service name match or developer confirmation)
- If an ADR has no corresponding branch, it represents investigation/decision work
  that hasn't reached code yet — include in Section 15 (Known Risks / Watch Items)

---

## 3. Non-Code Context File

### 3.1 Location and Reading

```bash
# The developer's own file (the installer never writes here)
cat ~/.claude/handover/non-code-context.md 2>/dev/null
```

If it isn't there, say so, ask about the non-code sections interactively, and offer to create it from
the template the layer installs at `~/.claude/proven/non-code-context.template.md`, so next time it's
already filled.

### 3.2 Section Detection

Parse the file for these section headings (case-insensitive):
- `## On-Call` → maps to Section 7
- `## Recurring Meetings` → maps to Section 11
- `## Monitoring` → maps to Section 6
- `## Pending Communications` → maps to Section 10
- `## Upcoming Deadlines` → maps to Section 12
- `## Scheduled Jobs` → maps to Section 5
- `## Environment Notes` → maps to Section 8
- `## Services Owned` → maps to Section 4
- `## Escalation Contacts` → maps to Section 13
- `## Access & Credentials` → maps to Section 14
- `## Handover Distribution` → maps to Section 2
- `## Return Plan` → maps to Section 17
- `## Out-of-Office Plan` → maps to Section 16

### 3.3 Content vs Placeholder Detection

A section is considered **empty** if:
- It contains only `[bracketed placeholders]`
- It contains only the template text with no custom content
- It has no content below the heading

A section is considered **filled** if:
- It contains actual names, dates, links, or descriptions
- The bracketed placeholders have been replaced with real data

Empty sections become interactive questions in the enrichment step.

---

## 4. The 17-section template

The full template — every section, what goes in it, and the ordering — lives in
**`reference/template.md`** beside this skill. Read it when you are ready to generate the
document. It is kept out of this file so the skill body stays small enough to load cheaply on
every invocation.

## 5. Interactive Enrichment

### 5.1 Branch Enrichment Questions

For each unmerged branch, present in this order:

```
Branch: feature/SHOP-1234-kafka-migration
Commits: 12 commits, last on 2026-03-28
Authors: Sam Lee
Changes: 8 files (+420, -85) — mostly in src/OrderService/

My summary: This branch adds Kafka event-driven order confirmation,
replacing the synchronous HTTP approach. The work includes a new consumer
service, dead letter queue configuration, and updates to the order
publisher.

Questions:
1. What's the reasoning or context a covering person should know?
   (empty to skip)
2. Status: active / paused / blocked / abandoned?
3. Does this branch have an open PR (MR on GitLab)? If so, what's its status?
```

### 5.2 Non-Code Section Questions

For each empty section, ask in this format:

```
Section 7 — On-Call / Incident Response

This section covers: your on-call rotation status, who's covering your shift,
the escalation runbook, any recent incidents, and the incident response cheat sheet.

What should I include? (empty to skip, I'll mark it as "Ask [your name]" in the handover)
```

### 5.3 Colleague Context-Request Message Template

When a branch has commits from multiple authors, generate:

```
Hey [colleague name],

I'm preparing my vacation handover (out [start] → [end]). You have commits
on branch `[branch name]`:

[list of their commit messages, last 5]

Can you give me a quick summary of:
1. What you were working on in this branch
2. Anything the covering person should know
3. Current status from your side

Thanks!
```

### 5.4 General Gap Questions

Ask these at the end of the enrichment step:

1. "Any work that happened outside git? Investigations, POCs, conversations with
   other teams that the covering person should know about?"
2. "Any known risks or things to watch that we haven't captured above?"
3. "Who should receive this handover? (names or team channel)"
4. "Anything else you want to add to any section?"

---

## 6. Format generation rules

Markdown, Teams and Notion output rules live in **`reference/formats.md`** beside this skill.
Read it at output time, once the content exists.

## 7. Data Source → Section Master Mapping

In `references/section-mapping.md`: read it when filling the 17 sections.

## 8. Output File Handling

### 8.1 File Locations

All output files are written to the folder `/handover` was run from (never inside a repo), unless the
developer names another one in Step 0.

```
<output folder>/
├── vacation-handover.md                  # Markdown (if selected)
├── vacation-handover-teams-medium.txt    # Teams medium (if Teams selected)
├── vacation-handover-teams-short.txt     # Teams ultra-short (if Teams selected)
├── vacation-handover-notion.md           # Notion (if selected)
└── vacation-handover-gaps.md             # for the developer only: never shared
```

The gaps file holds what the shared files leave out: empty sections, unanswered questions, unconfirmed
items with their source labels. The developer reads it, answers what they can, and the answers go back
into the shared files. It is not copied to the shared location.

Links in the shared files point at the **shared location** asked for in Step 0 (a team folder, a wiki
page), relative to it. A path on the developer's machine is a broken link for every reader.

### 8.2 Post-Generation Actions

After writing all files, offer:
1. "Want me to update your `non-code-context.md` with the information you provided during the wizard?"
2. "Want me to list the ADRs that should be cleaned up (completed but not deleted)?"
3. "Anything you want to change in the generated documents before sharing?"

### 8.3 Reminder

After generation, remind the developer:
- Review the document before sharing
- Schedule a 30-min sync with backup(s) to walk through it
- Share the full Markdown doc as the source of truth; Teams messages are summaries
- Set up OOO auto-reply, calendar blocks, and Slack/Teams status

---

## 9. Gotchas

Each one cost a real handover time on its last day.

- **Late in a handover, triage yourself.** On the last day the developer has no time to sort a long
  evaluation. Keep what affects the release or needs an owner while they're away; drop backlog
  hygiene, old bugs and anything the covering colleague can't act on. Apply the short list, then report
  it as kept / dropped in a few lines. Ask only where a wrong call can't be undone.
- **Other people's areas stay out.** Ask in Step 0 which areas belong to other people, and filter every
  finding by it (Jira, code, risks). A finding in someone else's area is mentioned once in the
  conversation at most, never in the documents.
- **Ask where it will be shared before writing.** Every link is relative to that place. Before handing
  the files over, search them for absolute local paths (`C:\Users\`, `/home/`, `/Users/`, `~/`).
- **Leave out what you don't have.** No "not provided", "ask <name>", "TBD" or `[git only]` lines in a
  shared file: they go to the gaps file (§8.1). Never fill a gap with a plausible value.
- **Clean shared docs by replacing inside the line, never by dropping lines.** Deleting every line that
  matches a keyword (a table name, a folder name) takes diagram lines and half-sentences with it, and a
  Mermaid diagram stops rendering. Back up the files first; afterwards list every deleted line and read
  the list before rendering.
- **A blank line before every table.** A `|` table right after a heading or a bold line renders as
  plain pipe text in Word and in some Markdown renderers. Check before converting to `.docx`.
- **After copying into a synced folder (OneDrive, SharePoint), verify file by file.** Compare each file
  with its source, look for files the source doesn't have, and search for conflict copies (names ending
  in `-<machine name>`); an old file can win the conflict and come back. Tell the developer to wait for
  "synced" before copying, and to copy into an empty folder.
- **Verification uses absolute paths.** A loop that `cd`s in a subshell and compares relative paths
  reports 0 of N matching when all N match. Write the file list first, then compare by absolute path.
- **Show the scan before a bulk edit.** For an edit across shared docs: counts per pattern, then the
  decisions in one question, then apply. Don't apply first and report after.
