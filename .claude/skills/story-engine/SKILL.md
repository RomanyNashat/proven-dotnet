---
name: story-engine
description: "Turn requirements or code into epics, user stories and sub-tasks with Gherkin acceptance criteria; export Markdown or a Jira CSV."
version: 1.1.0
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

---

## 1. Story Format Standards

### 1.1 User Story Template

In **full** mode, every story uses the canonical form (simple mode drops it, see §1.5):

```
As a [role/persona],
I want [capability],
so that [benefit/business value].
```

The "so that" is mandatory in full mode — a story without a benefit is a task, not a story. If the benefit
can't be articulated, question whether the story belongs.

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

### 1.3 Acceptance Criteria — Gherkin

Acceptance criteria use Given/When/Then (BDD). **Cover the component's real cases** — the happy
path plus every meaningful branch the code actually handles: success, each error/status code
(400/403/404/409/204…), edge cases (empty page, out-of-range, deleted/missing), and important
variations (live vs ended, group vs individual). Write as many scenarios as the behavior needs —
a simple endpoint may have 2, a stateful one may have 6+. Don't pad with trivial duplicates, but
never drop a real case to hit a number. These scenarios are the part the team relies on most;
keep them precise and testable.

```gherkin
Scenario: [short description]
  Given [initial context / precondition]
  When [action or event]
  Then [expected outcome]
  And [additional outcome, if needed]
```

Keep each scenario to a single behavior. Exhaustive low-level permutations still belong in the test suite, but the
story's scenarios should name every real case a reader needs to know.

### 1.4 Definition of Ready / Done

- **Ready** (before work starts): story follows the template, has scenarios covering its real cases, passes INVEST,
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
need technical steps under a story, they are **Sub-tasks**, not Tasks.

### 2.0 Up-Front Questions (ask these first, before generating)

Ask all three at the start, together — they shape the whole output:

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

3. **Title tag?** "Want a tag on the titles? Default `[BE]` for backend — or none, or a custom
   tag." Apply the chosen tag to epic and story titles. (Sub-tasks ALWAYS get `[BE]` regardless —
   see §2.1.)

**Style mode:** `/stories` runs in **simple** mode by default (the plain, tight style — see §1.5
and `skills/simplicity/`). Note it to the developer ("Generating in simple style — say 'full' for
the detailed version"); switch to **full** only if they ask. Don't make it a question — simple is
the default for stories.

These questions run in both directions (requirements → stories and code → stories).

### 2.1 What Is an Epic vs Story vs Sub-task

| Level | Represents | Code mapping (code → stories) | Example |
|-------|-----------|-------------------------------|---------|
| **Epic** | A feature, capability, or bounded context | A feature folder / service / module | "Notification Delivery" |
| **Story** | One meaningful component the system runs | An endpoint, background job, consumer, cron/console job | "As a participant, I get a push notification when a tournament completes" |
| **Sub-task** | A technical step to deliver the story | A class/method/integration/SP the story needs | "[BE] Add Firebase batch-chunking to NotificationConsumer" |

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

Each story has: in full mode a plain `As a / I want / so that` sentence, in simple mode one verb-led
line (§1.5), either way with a real actor (a role or named service, never a UI); a short behavior
description (NO controller/method/SP/DTO names in it); and its acceptance-criteria scenarios (§1.3).

**Translate jargon, keep the reference.** When the code uses an internal or cryptic name — a route
word like `funnel`, a terse method or job name — write the story text in plain words that say what
it actually does, but **keep the real endpoint/component identifier** as a reference (in the
endpoint line and the sub-tasks). Translate the prose; never delete the real name.
- ❌ "As a tournament admin, I want the funnel…"
- ✅ "As a tournament admin, I want to see how participation broke down — joined, withdrew, invited,
  viewers — so I can see where people dropped off." *(endpoint `GET /…/funnel` still referenced)*

**Sub-task — `[BE]`, header + body, shaped to the real work.** Every sub-task:
- **Starts with `[BE]`** — always (backend sub-task), regardless of the story title tag.
- **Full mode: a header + body block, not a bare bullet.** A title line, then a short written
  description of the work — even two lines, but a real paragraph with a heading. **Simple mode: one
  plain line**, still starting with `[BE]` (§1.5).
- **Carries the technical detail** the story doesn't — the controller/service/repo/SP/DTO work,
  which layer, what to add or change.
- **Is shaped to the actual work, NOT a fixed template.** Group thin layers together (service +
  repo as one), split out anything substantial (a non-trivial SP, a tricky integration). Don't
  make every DTO its own sub-task. Let the work decide the breakdown and the count.

Example sub-task (header + body, one valid shaping — not a template):

> **[BE] Add the membership endpoint and service**
> Add `POST /api/groups/{id}/members`. It takes the user id, calls `AddUserToGroupAsync`, and
> returns the result — mapping group full → 409, no permission → 403, group/user missing → 404.
> The service checks the group exists, isn't full, and the user isn't already in it before the
> insert. Repo + Dapper detail lives in the next sub-task.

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
- **Personas/roles**: who uses this? (drives the "As a ___")
- **Goal/benefit**: what value, for whom? (drives the "so that ___")
- **Scope boundaries**: what's explicitly in and out?
- **Constraints**: compliance, performance, existing systems to integrate with

Don't over-interrogate. If the developer gave a detailed prompt, infer and state assumptions
inline rather than asking.

### 3.2 Generation

1. Identify the epic(s) — the capability/feature being requested
2. Decompose into stories — each a user-facing slice of value, INVEST-compliant
3. For each story, write Gherkin acceptance criteria covering its real cases (see §1.3)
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

## 7. Export Formats

In `references/handoff-and-export.md`: read it when handing stories to the build, estimating, or exporting Markdown or a Jira CSV.

## 8. Output File Handling

In `references/handoff-and-export.md`: read it when handing stories to the build, estimating, or exporting Markdown or a Jira CSV.
