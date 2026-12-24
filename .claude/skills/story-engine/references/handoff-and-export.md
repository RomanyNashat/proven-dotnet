# story-engine: hand-off, estimation, export and output

Part of the `story-engine` skill, kept here so the skill itself stays whole after a compact.

## 5. Direction C — Stories → Code

Take approved stories and route them into the existing build pipeline rather than
reinventing planning.

1. For each story, hand the story + its acceptance criteria to **`/plan-feature`** (the planner agent),
   which decomposes it into ordered, agent-assigned tasks
2. Implementation flows through **`/tdd`** (test-first for the NEW code)
3. Review via **`/full-review`**, verify via **`/verify`**

Note the clean split: stories → code uses **TDD** (new code, test-first). This is the opposite
of code → stories' characterization approach. The story engine produces the stories; the build
pipeline builds them.

The known LLM weakness here is jumping straight to "build everything at once". Always go through
`/plan-feature` so work is sequenced into a logical, incremental order — that's exactly what the
planner agent exists to prevent.

---

## 6. Estimation (Optional — Default Off)

Story points are **optional** and **off by default**. Ask once: "Add story point estimates?
(Fibonacci 1/2/3/5/8/13 — default: no)".

If on:
- Use the Fibonacci scale: 1, 2, 3, 5, 8, 13 (and 21 for "too big — split it")
- Estimate relative effort/complexity/uncertainty, not hours
- A story at 13 is a signal to split before committing
- Put the value in the story's points field (and the CSV "Story Points" column)

If off: leave the field blank everywhere. Never invent points the developer didn't ask for.

---

## 7. Export Formats

Three formats. The developer chooses one or more. **Markdown and Jira CSV always available; Jira MCP
direct-push is offered when an Atlassian/Jira MCP connector is detected (§7.3).**

### 7.1 Markdown

Human-readable hierarchy tree. Filename: `stories.md`.

````markdown
# [Feature / Service] — Story Map

## Epic: Add users to groups
Everything about putting a user into a group and keeping that membership correct: adding a
member, blocking it when the group is full or the caller has no permission, and making sure a
user can't be added twice.

### Story: Add a user to a group
Endpoint to give the admin the ability to add a user to a group, so they can take part in its tournaments.

Reference: `POST /api/groups/{id}/members`

**Points:** 3

**Acceptance criteria**
- A user who isn't in the group is added when it has room, and the answer is 200.
- When the group is at its member limit, nothing is added and the answer is 409.
- A caller who isn't allowed to manage the group gets 403.
- A group or a user that doesn't exist gives 404.

#### Sub-task: Add the membership endpoint and service
Add `POST /api/groups/{id}/members`. It takes the user id, calls `AddUserToGroupAsync`, and returns
the result — mapping group full → 409, no permission → 403, group/user missing → 404. The service
checks the group exists, isn't full, and the user isn't already in it before handing off to the repo.

#### Sub-task: Add the repo and stored procedure
Add the repo method that inserts the membership row through Dapper, and the guard/insert stored
procedure it calls. The SP does the full/duplicate checks in one place so the rule lives in a single
spot.

#### Sub-task: Add the tests
Unit-test the service rules (full group, duplicate member, no permission) and add one integration
test that hits the endpoint end to end and checks the status codes above.

**Design note** (ADR group-membership.md): membership goes through a stored proc so the full/
duplicate checks happen in one place.
````

Notes on the example above: it is in full style (simple style keeps each sub-task to its title and at most
one line). The story's line is plain behavior with a real actor (no controller/method/SP names); the
criteria cover the real cases; no title carries a tag; and the sub-tasks are grouped by real work (service
folded in with the endpoint, repo with the SP) rather than one per code artifact. The points line is there
only when estimation is on, and the design note only when an ADR applies.

A draft that carries a choice says so in a `Fields:` line above the first heading (`Fields: Criteria:
Gherkin`). That line is for the reviewer and for `story_format.py`; it never goes into a ticket or the CSV.

### 7.2 Jira CSV

A CSV that imports cleanly into Jira via the external-system importer (which supports
multi-level hierarchy; the simple bulk-create importer does NOT). Filename: `stories-jira.csv`.

**Required columns** for hierarchy to import correctly:

| Column | Purpose |
|--------|---------|
| `Issue id` | A unique sequential number you assign to every row (1, 2, 3, …) |
| `Issue Type` | `Epic`, `Story`, or `Sub-task` |
| `Summary` | The title, with no tag |
| `Parent` | The `Issue id` of the parent row (story's parent = epic's id; sub-task's parent = story's id). Empty for epics. |
| `Epic Name` | **Epics only** — a short epic name (Jira requires this in addition to Summary) |
| `Description` | The story's line + acceptance criteria + Design Rationale |
| `Story Points` | Only if estimation is on; else omit the column |
| `Labels` | Optional — service name, `code-generated`, etc. |

**Hierarchy mechanics:**
- Give every row a unique `Issue id` (sequential integer).
- A Story's `Parent` = the Epic's `Issue id`. A Sub-task's `Parent` = the Story's `Issue id`.
- Epics need an `Epic Name` as well as a `Summary`.
- Put multi-line content (a Description with criteria) in quoted CSV fields; escape embedded quotes
  by doubling them (`""`).

**Example:**

```csv
Issue id,Issue Type,Summary,Parent,Epic Name,Description,Labels
1,Epic,Notification Delivery,,Notification Delivery,"Deliver push/SMS notifications from domain events.",notification-service
2,Story,Tell a participant when their tournament completes,1,,"Sends the participant a push notification when a tournament they are in completes.

Acceptance criteria
- A participant whose tournament completes gets one push notification within 5 seconds.
- When the push provider is down, the notification is sent once it is back.

Design Rationale (ADR kafka-migration.md): Kafka chosen for retry semantics.",notification-service
3,Sub-task,Add the completion-event consumer,2,,"Add a Kafka consumer for the tournament-completion event. It reads the event, builds the notification, and hands off to the sender. Wire it into the consumer registration.",notification-service
4,Sub-task,Apply Firebase batch chunking,2,,"Chunk notification batches to Firebase's 500-message limit before sending, so a large batch doesn't get rejected. Split, send each chunk, and aggregate the results.",notification-service
```

In the CSV, no `Summary` carries a tag, and a sub-task's `Description` carries its short body (the same
content as the Markdown).

Tell the developer to import via **Jira → System → External System Import → CSV** (not the
simple in-project CSV importer), and to map the `Parent` / `Epic Name` columns during the import
wizard.

### 7.3 Jira MCP Direct Push (future: not in this version)

> **Not implemented.** `/stories` exports Markdown and Jira CSV only. When asked to push, say so and
> give the CSV with the import steps (§7.2). This section is the design for when it's added.

When an Atlassian/Jira MCP connector is available, `/stories` can push the epics → stories → sub-tasks
directly into Jira instead of (or in addition to) exporting a CSV.

**How it works:**
1. **Detect the connector first.** Check whether an Atlassian/Jira MCP is connected. If it is **not**,
   don't offer this option — fall back to the Jira CSV (§7.2) and tell the developer the CSV is the
   path when no Jira MCP is connected. Never assume the connector exists.
2. **Confirm the target before pushing.** Ask the developer for the **project key** and confirm the
   issue-type scheme (Epic / Story / Sub-task names can differ per Jira project). Never push blind.
3. **Create parent-first** so child links resolve: **epics → stories → sub-tasks**, capturing each
   created issue's key and setting it as the `Parent` on its children. A sub-task created before its
   story exists will fail to link.
4. **Map the same fields as the CSV:** Summary, Issue Type, Parent, Epic Name (for epics), Description
   (the plain story body + acceptance criteria), and Points when Fibonacci points are enabled.
5. **Push in Plan Mode with approval** — present exactly what will be created (counts + hierarchy)
   and get a go-ahead before creating anything. Creating Jira issues is a real side effect; treat it
   like any write: confirm, then act. Report the created issue keys afterward.
6. **Auth note:** prefer API-token authentication (the stable path) if the connector asks; the older
   SSE/OAuth endpoint is being retired.

**Fallback:** if the push partially fails (e.g. rate limit mid-way), report which issues were created
(with keys) and which weren't, so the developer can resume or finish via CSV — never leave it
ambiguous.

CSV (§7.2) remains the default, connector-free path; MCP push is the direct option when the connector
is present.

---

## 8. Output File Handling

- Markdown → `stories.md` at the project root (or a path the developer specifies)
- Jira CSV → `stories-jira.csv` at the project root
- Present results inline first; write files on confirmation
- Never push to Jira or any external system in this version — export files only
- Never commit the generated files automatically (the developer commits, per the git rules)
