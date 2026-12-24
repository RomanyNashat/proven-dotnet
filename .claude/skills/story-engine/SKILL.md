---
name: story-engine
description: "Turn requirements or code into epics, user stories and sub-tasks with acceptance criteria; export Markdown or a Jira CSV, or create the tickets after a yes."
version: 1.3.0
---

# Story Engine Skill

This skill is the knowledge core for turning work into structured agile artifacts — in both
directions:

- **Requirements → Stories** — a developer/PO describes a feature; produce epics, stories, tasks
- **Code → Stories** — analyze an existing service; reverse-engineer what it does into epics,
  stories, and tasks, with ADRs layered in as design rationale
- **Stories → Code** — take approved stories and hand them to the build pipeline
  (`/plan-feature` → `/tdd` → `/full-review`)

It powers the `/stories` command via two agents: **business-analyst** (requirements-driven) and
**code-analyst** (code-driven). The command picks the agent based on the chosen direction.

**Design principle (locked):** When generating from code, **the code drives the structure** —
the epic/story/task hierarchy mirrors the actual implementation. **ADRs drive the rationale** —
they answer "why this design, why this choice over the alternative" and attach as a Design Rationale
note on the relevant story. ADRs never define the hierarchy; they enrich it.

**A team's own format wins.** Before writing or reviewing a story, look for `story-format.md` in
`~/.claude/` and in the folders one level under it (a team layer's folder). When there is one, read it and
follow it wherever it differs from this skill: what a story's steps are, their tag, the fields a story needs.
What follows is the default, for when there is none. `story-review/scripts/story_format.py` checks a draft
against whichever applies.

---

## 1. Story Format Standards

### 1.1 The Story

```markdown
### Story: Add a user to a group
Endpoint to give the admin the ability to add a user to a group.

Reference: `POST /api/groups/{id}/members`

**Acceptance criteria**
- A user who isn't in the group is added, and the answer is 200.
- When the group is full, nothing is added and the answer is 409.
- A caller who can't manage the group gets 403.

#### Sub-task: Add the membership endpoint and its rules
```

- **The title carries no tag** and says what the component does.
- **One line under it**, verb-led, with a real actor. Leave it out when the title, the reference and the
  criteria already say it.
- **The benefit is one you can name**, whether or not the line says it. If nobody gains anything, it's a
  task, not a story: question whether it belongs.
- **The "As a ..., I want ..., so that ..." sentence is the developer's choice**, in either style. When they
  choose it, the draft's `Fields:` line says `Sentence: As a`.

The `Fields:` line sits above the draft, for the reviewer, and isn't part of any ticket. The same line under
one story's heading is for that story alone. Several fields are separated by `|`.

### 1.2 INVEST Quality Criteria

Every story should satisfy INVEST. Use this as the quality gate before finalizing:

| Letter | Criterion | Check |
|--------|-----------|-------|
| **I** | Independent | Can be built without depending on another story being done first (minimize coupling) |
| **N** | Negotiable | Describes intent, not a rigid spec — leaves room for implementation choices |
| **V** | Valuable | Delivers visible value to a user or stakeholder |
| **E** | Estimable | Team can size it; if not, it's too vague or too big |
| **S** | Small | Fits in a sprint; if not, split it |
| **T** | Testable | Has clear, verifiable acceptance criteria |

If a story fails a criterion, fix it: split if too big (S), clarify if not estimable (E), add
acceptance criteria if not testable (T), etc.

### 1.3 Acceptance Criteria — Bullets

One bullet per case: what happens, and what the caller gets. **Cover the component's real cases** — the happy
path plus every meaningful branch the code actually handles: success, each error/status code
(400/403/404/409/204…), edge cases (empty page, out-of-range, deleted/missing), and important
variations (live vs ended, group vs individual). Write as many as the behavior needs — a simple endpoint may
have 2, a stateful one 6 or more. Don't pad with trivial duplicates, but never drop a real case to hit a
number. The team relies on these most; keep them precise and testable.

- Keep each bullet to a single behavior, whole on its own: the condition and the outcome in one sentence.
- Exhaustive low-level permutations belong in the test suite; the criteria name every case a reader needs.

**Gherkin is the developer's choice**, never the default. When they ask for it, write the draft's `Fields:`
line with `Criteria: Gherkin` and each case as a scenario. It changes the criteria section and nothing else:
```gherkin
Scenario: [short description]
  Given [initial context]
  When [action or event]
  Then [expected outcome]
```

Requirements that arrive written in Given/When/Then are not that choice: the developer makes it, not the
source text.

### 1.4 Definition of Ready / Done

- **Ready** (before work starts): story follows the template, has criteria covering its real cases, passes INVEST,
  is sized (if estimation is on), and dependencies are noted.
- **Done** (after work completes): code merged, AC met, tests passing at/above the coverage
  thresholds, reviewed via `/full-review`.

### 1.5 Writing Style — Plain, Precise, and Human (epics, stories, AND sub-tasks)

In `references/writing-style.md`: read it before writing any epic, story or sub-task, and when reviewing one (`story-review`).

---

## 2. The Hierarchy — Epic → Story → Sub-task

Jira (and standard agile) enforces a specific three-level hierarchy. Getting this right is
critical for the CSV export to import correctly.

```
Epic                          ← large body of work / a feature or capability
 └── Story                    ← user-facing increment of value (INVEST)
      └── Sub-task            ← technical step inside a story
```

**Critical Jira constraint:** Stories and Tasks sit at the SAME level — you cannot nest a Task
directly under a Story. The valid three-level nesting is **Epic → Story → Sub-task**. When you
need technical steps under a story, they are **Sub-tasks**, not Tasks. (A team whose format says its steps
are Tasks links them to the story instead; its `story-format.md` says how.)

### 2.0 Up-Front Questions (ask these first, before generating)

Ask both at the start, together — they shape the whole output:

1. **How many epics?** "How many epics should this be? (1, 2, 3, or more — or I can decide.)"
   - Given a number → produce exactly that many epics and group the stories under them (split by
     capability, service, or user journey to fit the count).
   - "You decide" → pick a sensible number (usually one epic per cohesive capability/service) and
     say what you chose in one line.

2. **How to split into stories?** "How should I split the work into stories — one story per
   component (each endpoint / background job / consumer / cron job), or group related ones into
   fewer stories?"
   - Default and recommended: **one story per component** (see §2.1 — a component is the unit, not
     an endpoint specifically).
   - If they say "group," combine closely related components into fewer stories and note how you
     grouped them.

**Style mode:** `/stories` runs in **simple** mode by default (the plain, tight style — see §1.5
and `skills/simplicity/`). Note it to the developer ("Generating in simple style — say 'full' for
the detailed version"); switch to **full** only if they ask. Don't make it a question — simple is
the default for stories.

These questions run in both directions (requirements → stories and code → stories).

### 2.1 What Is an Epic vs Story vs Sub-task

| Level | Represents | Code mapping (code → stories) | Example |
|-------|-----------|-------------------------------|---------|
| **Epic** | A feature, capability, or bounded context | A feature folder / service / module | "Notification Delivery" |
| **Story** | One meaningful component the system runs | An endpoint, background job, consumer, cron/console job | "Tell a participant when their tournament completes" |
| **Sub-task** | A technical step to deliver the story | A class/method/integration/SP the story needs | "Add Firebase batch-chunking to NotificationConsumer" |

**Epic — give it a real description, not just a title.** The epic describes everything underneath
it: a short, plain summary of what all its stories add up to (the whole capability), in human
voice. Two or three sentences that tell a reader what this group of work delivers. Not a bare
title like "Notification Delivery" — say what the stories beneath it actually give people.

**Story — one per meaningful COMPONENT, written at the behavior level.** A story is not strictly
"one endpoint." The unit is whatever meaningful thing the system does:
- an API endpoint
- a background job / worker
- a console or cron job
- a Kafka consumer / message handler
- a scheduled task

Write the story by **what that component does for the user or the business** — the behavior and
why it matters. A nightly leaderboard-recalc job is "the standings stay up to date overnight," not
a list of DTOs. **Never drop to artifact-level value statements** like "this DTO helps the user
because…" — that's wrong. Stay at the component level.

Each story has: one verb-led line with a real actor (a role or named service, never a UI), or in full style
a short behavior description (NO controller/method/SP/DTO names in either); and its acceptance
criteria (§1.3).

**Translate jargon, keep the reference.** When the code uses an internal or cryptic name — a route
word like `funnel`, a terse method or job name — write the story text in plain words that say what
it actually does, but **keep the real endpoint/component identifier** as a reference (in the
endpoint line and the sub-tasks). Translate the prose; never delete the real name.
- ❌ "Returns the funnel."
- ✅ "Shows the tournament admin how participation broke down — joined, withdrew, invited, viewers — and
  so where people dropped off." *(endpoint `GET /…/funnel` still referenced)*

**Sub-task — a title, shaped to the real work.** Every sub-task:
- **Is a heading under its story**, `#### Sub-task: …`, with no tag.
- **Simple style: the title, and one plain line when the title isn't enough** (§1.5). **Full style: the
  title, then a short written description of the work** — even two lines, but a real paragraph.
- **Carries the technical detail** the story doesn't — the controller/service/repo/SP/DTO work,
  which layer, what to add or change.
- **Is shaped to the actual work, NOT a fixed template.** Group thin layers together (service +
  repo as one), split out anything substantial (a non-trivial SP, a tricky integration). Don't
  make every DTO its own sub-task. Let the work decide the breakdown and the count.

Example sub-task in full style (one valid shaping — not a template):

```markdown
#### Sub-task: Add the membership endpoint and service
Add `POST /api/groups/{id}/members`. It takes the user id, calls `AddUserToGroupAsync`, and
returns the result — mapping group full → 409, no permission → 403, group/user missing → 404.
The service checks the group exists, isn't full, and the user isn't already in it before the
insert. Repo + Dapper detail lives in the next sub-task.
```

### 2.2 Splitting Heuristics

- An epic that would take more than ~2 sprints → consider splitting into multiple epics
- A story that can't be demoed in one increment → split (by workflow step, by CRUD operation,
  by happy-path vs edge-case, by data variation)
- Sub-tasks: shape them to the endpoint's real work, not a fixed count. Split when a step is big
  enough to stand alone (e.g. a non-trivial stored procedure, a tricky integration); combine thin
  layers (service + repo) when they're naturally one piece of work.

---

## 3. Direction A — Requirements → Stories

Driven by the **business-analyst** agent. The developer or PO describes a feature; you elicit
detail and produce the hierarchy.

### 3.1 Elicitation

Before generating, ask only what's needed to write good stories (one round, focused):
- **Personas/roles**: who uses this? (the actor)
- **Goal/benefit**: what value, for whom?
- **Scope boundaries**: what's explicitly in and out?
- **Constraints**: compliance, performance, existing systems to integrate with

Don't over-interrogate. If the developer gave a detailed prompt, infer and state assumptions
inline rather than asking.

### 3.2 Generation

1. Identify the epic(s) — the capability/feature being requested
2. Decompose into stories — each a user-facing slice of value, INVEST-compliant
3. For each story, write acceptance criteria covering its real cases, one bullet each (see §1.3)
4. Break each story into sub-tasks — the technical steps (kept implementation-light; the build
   pipeline fleshes these out)
5. Note dependencies and (if estimation on) story points
6. Run the INVEST gate over every story; fix violations

### 3.3 Hand-off to Build

Requirements-driven stories often feed straight into building. The stories → code path (§5)
hands the approved stories to `/plan-feature`.

---

## 4. Direction B — Code → Stories (with ADR Rationale)

In `references/code-to-stories.md`: read it before generating stories from code (Direction B).

## 5. Direction C — Stories → Code

In `references/handoff-and-export.md`: read it when handing stories to the build, estimating, or exporting Markdown or a Jira CSV.

## 6. Estimation (Optional — Default Off)

In `references/handoff-and-export.md`: read it when handing stories to the build, estimating, or exporting Markdown or a Jira CSV.

## 7. Export Formats and Tickets

In `references/handoff-and-export.md`: read it when handing stories to the build, estimating, or exporting Markdown or a Jira CSV.
Read its §7.3 before writing a story too: it has the steps before writing one and before creating a ticket.

## 8. Output File Handling

In `references/handoff-and-export.md`: read it when handing stories to the build, estimating, or exporting Markdown or a Jira CSV.
