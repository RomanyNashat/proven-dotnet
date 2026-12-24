# story-engine: Direction B, code to stories

Part of the `story-engine` skill, kept here so the skill itself stays whole after a compact.

## 4. Direction B — Code → Stories (with ADR Rationale)

Driven by the **code-analyst** agent. This is the reverse-engineering path. **Code drives
structure; ADRs drive rationale.**

### 4.1 What to Read

Three inputs, in priority order:
1. **Code (primary)** — defines the hierarchy. Walk the selected service(s).
2. **ADRs (rationale)** — `docs/decisions/*.md` (or wherever the repo keeps them). Supply the "why".
3. **Git history (optional context)** — recent commits for recency/activity signal. Only if the
   developer opts in.

Service selection reuses the handover scoped directory-picker (see `skills/handover/` §1.5.1):
ask for a source path → list subdirectories → multi-select → "another path?" loop.

### 4.2 Hierarchical Extraction (code → hierarchy)

Walk the code from coarse to fine and map each level:

| Code element | Becomes | How |
|--------------|---------|-----|
| Feature folder / bounded context / service | **Epic** | One epic per cohesive capability |
| A meaningful component: endpoint, background job, consumer, cron/console job, scheduled task | **Story** | Phrase as what the component does for the user/business |
| Class / method / repo / SP / integration that implements the story | **Sub-task** | The technical pieces the story is built from |

Extraction method (proven approach — analyze hierarchically, not line-by-line):
1. **Module/service level** → identify epics (what capabilities does this service provide?)
2. **Component level** → identify stories. A component is any meaningful unit the system runs: an
   endpoint, a background job/worker, a Kafka consumer, a cron/console job, a scheduled task. One
   story per component (unless the developer chose "group" in the up-front question). Describe what
   it does for the user/business — never at DTO/artifact level.
3. **Class/method/repo/SP level** → identify sub-tasks (what technical steps deliver each story).

For each story, reconstruct the form by inferring the persona and benefit from:
- The component's trigger + effect (endpoint route + verb, job schedule, consumer topic) →
  e.g. `GET /api/reports/{id}/participants` → "look up who joined a tournament"; a nightly recalc
  job → "keep the standings up to date overnight"
- Auth attributes / roles (who is allowed → the persona — a real role or named service, never a UI)
- Method/handler/job names and XML doc comments (intent)
- DTO shapes (what data comes back — informs the description, NOT a per-DTO story)

**Translate jargon in the story, keep the real reference.** If the component's name is cryptic
(e.g. a `funnel` route), write the story prose in plain words but keep the real route/job name in
the reference line and sub-tasks (see §2.1).

**Keep the implementation detail in the sub-tasks, not the story.** The controller/method/
stored-proc chain you read from the code (e.g. "GetFunnel → GetFunnelAsync → sp_GetTournamentFunnel")
must NOT appear in the story sentence OR its description paragraph. It goes into the sub-tasks for
that component. The story
stays plain behavior; the sub-tasks carry the code detail.

**Shape the sub-tasks to the endpoint's real build, not a fixed template.** From the code, derive
the technical steps it actually took (or would take) to deliver this endpoint — endpoint method,
service logic, repo/SP, tests — and group them the way the work naturally falls (see §2.1). Each
sub-task gets a short, human description about the code. Don't force the same step list on every
endpoint.

### 4.3 Acceptance Criteria from Code

Derive the criteria from what the code actually enforces, one bullet per case (scenarios only when the
developer chose Gherkin, §1.3):
- Validation rules → "An invalid page size is refused with 400."
- Happy path → "A valid request returns [observed response]."
- Branch/guard clauses → the edge cases the code already handles
- Existing tests (if any) → the strongest source of real, intended behavior

These are **characterization-style** criteria — they describe what the code does today. If
something looks like a bug, flag it (don't encode it as intended). This mirrors the
`skills/test-coverage/` characterization principle.

### 4.4 ADR Rationale Layer

For each ADR found, attach its reasoning to the story/epic it relates to (match by service +
subject):

```
Story: Tell a participant when a tournament they're in completes

  📐 Design Rationale (from ADR kafka-migration.md):
  Chose Kafka over RabbitMQ — existing Kafka infra, natural retry via consumer offsets,
  decouples API latency from provider latency. Trade-off: added consumer/DLQ complexity.
```

This is the unique value of code → stories: the stories don't just say *what* the
system does, they carry *why* it was built that way. An ADR with no matching code element becomes
a note on the parent epic (a decision not yet reflected in code).

### 4.5 Uses of Code → Stories

- Documenting a legacy/undocumented service as a story backlog
- Migration planning (what exists, so you know what to rebuild)
- Validation — does the built system match the intended stories? (divergence detection)
- Onboarding — a story-level map of an unfamiliar service

---
