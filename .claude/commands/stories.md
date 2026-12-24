---
name: stories
description: "Generate epics, user stories and sub-tasks from requirements or code, as Markdown, a Jira CSV, or tickets after a yes."
allowed-tools: Read, Write, Edit, Bash, Grep, Glob, Agent
---

## Story Engine

A single wizard that works in three directions. Run `/stories` and pick a direction first —
the command routes to the right agent from there.

### Step 0 — Direction (the first question)

```
/stories
  │
  └── "What do you want to do?"
       A. Generate stories FROM requirements   → business-analyst agent
       B. Extract stories FROM existing code    → code-analyst agent
       C. Turn existing stories INTO code       → hand off to /plan-feature
```

### Direction A — Requirements → Stories  (business-analyst)

```
├── Elicit: personas, goal/benefit, scope, constraints (one focused round)
├── The team's own format, if one is installed (story-engine, top): read it first
├── The tracker: a ticket that covers it already? how do your newest ones look? (story-engine §7.3)
├── Up-front questions: how many epics? · story split (per component / grouped)?
├── Generate: Epic → Story → Sub-task hierarchy, INVEST-checked
├── Stories: one per component (endpoint / job / consumer / cron), behavior-level
├── Acceptance criteria: one bullet per real case (Gherkin only if the developer chose it)
├── Sub-tasks: a title and a line or a short body, grouped by real work
├── Estimation? (Fibonacci — default no)
├── Review (story-reviewer): score the draft → auto-fix fails → report grade + fixes
├── The draft in a file, then the CSV, or the tickets after a yes (story-engine §7.3)
└── Offer hand-off to /plan-feature to start building
```

### Direction B — Code → Stories  (code-analyst)

```
├── Scope: source path → list folders → multi-select → "another path?" loop
│         (+ "include git history for context?" — default no)
├── The team's own format, if one is installed (story-engine, top): read it first
├── The tracker: a ticket that covers it already? how do your newest ones look? (story-engine §7.3)
├── Up-front questions: how many epics? · story split (per component / grouped)?
├── Read: code (primary, drives structure) + ADRs (rationale) [+ git if opted in]
├── Extract: service→Epic, component (endpoint/job/consumer/cron)→Story, class/method/repo/SP→Sub-task
├── Acceptance criteria: one bullet per case the code enforces (Gherkin only if the developer chose it)
├── Sub-tasks: a title and a line or a short body, grouped by real work
├── Translate cryptic names (e.g. funnel) in the story, keep the real reference
├── Rationale: attach ADR "why" as Design Rationale notes on the matching stories
├── Flag (never encode) anything that looks like a bug
├── Estimation? (Fibonacci — default no)
├── Review (story-reviewer): score the draft → auto-fix fails → report grade + fixes
└── The draft in a file, then the CSV, or the tickets after a yes (story-engine §7.3)
```

### Direction C — Stories → Code

```
├── Take the approved stories + their acceptance criteria
├── Hand each to /plan-feature (planner agent) → ordered, agent-assigned tasks
├── Implement via /tdd (test-first for the NEW code)
└── Review via /full-review, verify via /verify
```

### Key Design

- **Two questions up front.** Before generating, ask how many epics, and how to split into stories
  (one per component or grouped). Honor both. Titles carry no tag, so there is nothing to ask about one.
- **Criteria are bullets, and Gherkin is a choice.** One plain bullet per real case. A developer who asks
  for Gherkin gets it, and the draft's `Fields:` line says so (`Criteria: Gherkin`). The same goes for an
  "As a ..., I want ..." sentence (`Sentence: As a`). Never pick either for them.
- **A team's format wins.** An installed `story-format.md` says how that team writes stories: where it
  differs from this command, follow it.
- **Stories are per meaningful component, not strictly per endpoint.** A component is an endpoint,
  a background job, a consumer, a cron/console job, or a scheduled task. The story describes what
  that component does for the user/business — never at DTO/artifact level.
- **Translate jargon, keep the reference.** Cryptic names (e.g. a `funnel` route) get plain-word
  story text, but the real endpoint/component name stays as a reference.
- **Sub-tasks are grouped by real work.** Each is a title plus one line (in full style, a short
  written description), carries the technical detail, and is grouped by the actual work — not one per
  code artifact, not a fixed template.
- **Write plain, precise, and human** at every level — epics, stories, sub-tasks. Like a clear
  ticket: conversational but exact. Avoid both failure modes — too stiff (AI tells: leverage,
  utilize, ensure, enable…) and too loose (figurative/hallway shorthand and borrowed UI metaphors:
  drill into, one-shot, fan out, paints, breadcrumb, badge…). Name the real thing; don't presume a
  UI. (See `skills/story-engine/` §1.5.)
- **Simplicity layer defaults to simple here.** Don't ask "simple or full?" (the one exception to the
  `simplicity` rule) — say it's simple, and switch to full if the developer asks.
- **A review gate runs before you see the map.** `/stories` runs three stages: generate → review →
  present. After generation, the `story-reviewer` agent scores the draft against INVEST and the story
  rules (voice/precision, real actor, granularity, sub-task hygiene, AC coverage, flags), auto-fixes
  what fails, and reports a pre-fix grade plus the fixes it made. This is a guard pointed at
  its own output — slop is caught here, not by you. (See `skills/story-review/`.) The format itself
  is checked by `story_format.py`, not by eye: run it on the reviewed draft, and fix what it names.
- **You talk to the tracker, the agents don't.** `business-analyst` and `code-analyst` have no tracker
  tools. The steps before writing and before creating are in `skills/story-engine/` §7.3 and nowhere
  else: read them before starting either agent, and again before creating a ticket.
- **Code drives structure, ADRs drive rationale** (Direction B). ADRs attach as notes; they don't
  define structure.
- **Two different test philosophies, kept separate.** Direction B reads existing behavior
  (characterization — same principle as `/coverage`). Direction C builds new code (TDD via `/tdd`).
- **The hierarchy is Epic → Story → Sub-task**, unless the team's format says its steps are Tasks.
- **Estimation is optional and off by default.** Fibonacci points only when you ask.

### Export Formats

| Format | File | Notes |
|--------|------|-------|
| Markdown | `stories.md` | Human-readable hierarchy tree with acceptance criteria and rationale |
| Jira CSV | `stories-jira.csv` | Imports via Jira's External System Import (handles Epic→Story→Sub-task). Includes Issue id / Issue Type / Parent / Epic Name columns. |
| Tickets | — | With a tracker connected, and only after a yes: `skills/story-engine/` §7.3. |

### Rules
- Nothing is created or changed in a tracker outside `skills/story-engine/` §7.3.
- Never auto-commit generated files (the developer commits, per the git rules).
- Read-only on the codebase in Direction B — produces stories, never modifies code.
- Never invent story points the developer didn't ask for.

### Skills & Agents
- Skill: `story-engine/` (formats, hierarchy, both extraction directions, exports)
- Skill: `story-review/` (the review-gate rubric, grading, auto-fix, report)
- Agents: `business-analyst` (Direction A), `code-analyst` (Direction B), `story-reviewer` (review gate)
- Reuses: `handover/` scoped directory-picker (Direction B scope), and the
  `/plan-feature` → `/tdd` → `/full-review` pipeline (Direction C)
