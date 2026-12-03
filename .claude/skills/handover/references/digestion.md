# handover: reconstructed journal entries and context digestion

Part of the `handover` skill, kept here so the skill itself stays whole after a compact.

## 1.8 Reconstructed journal entries

For work in the period a repo's journal doesn't cover, the analyst proposes entries in the normal journal
format, marked with their origin:

```markdown
## Reconstructed history — 2026-09-30 (from git/sessions/checkpoints)

## 2026-07-14 — Refund validation (reconstructed from git + session 2026-07-14)
Did: added the refund validator and idempotency key handling on feat/PAY-12-refunds.
Why: duplicate refund requests from the mobile client (developer confirmed during handover).
Open: PR still waiting for QA.
```

They are written only after the developer approves the list, only to `<repo>/.claude/journal.md`, and
only once that file is git-ignored (`git -C <repo> check-ignore`; if not ignored, add it to
`.git/info/exclude` — local, no tracked change). Anything the developer corrected during the questions is
written as corrected. No patient data, secrets or credentials, same as every journal entry.

---

## 1.6 Context Digestion

When the developer provides a free-form context dump (Step 0.5), Claude must parse
unstructured natural language into structured handover data. This section defines
the extraction and routing rules.

### 1.6.1 What to Extract

Scan the developer's input for these data types:

| Data Type | Signals to Look For | Example |
|-----------|-------------------|---------|
| **Tickets** | `#123`, `PROJ-456`, "ticket", "issue", "story", "bug" | "PROJ-456 is the order batching work" |
| **Service references** | Service names, project names, repo names | "the catalog service has a Redis memory issue" |
| **Status indicators** | "on hold", "blocked", "waiting for", "paused", "done", "in progress", "deployed", "merged" | "ticket #123 is on hold because..." |
| **Blockers** | "blocked by", "waiting on", "depends on", "can't proceed until" | "blocked by the gateway team" |
| **Cross-team dependencies** | Team names, external contacts, "they need to", "we're waiting for them" | "mobile team expects the API changes by next sprint" |
| **Environment state** | "deployed to staging", "not in prod yet", "feature flag", "config change" | "patched in staging but not prod" |
| **Risks and concerns** | "worried about", "might break", "keep an eye on", "could be a problem" | "memory leak we found last week" |
| **Timelines** | Dates, "by next week", "end of sprint", "Thursday" | "load test window on Thursday" |
| **People** | Names, roles, "talk to", "ask", "contact" | "check with Ahmed on the gateway status" |

### 1.6.2 Section Routing

Once extracted, route each piece of data to the appropriate handover section(s).
A single piece of context can map to multiple sections.

| Extracted Data | Primary Section | Secondary Section(s) |
|---------------|----------------|---------------------|
| Ticket with status | 3 (Active Tickets) | — |
| Ticket that is blocked | 3 (Active Tickets, status: Blocked) | 15 (Known Risks) |
| Service current state | 4 (Services Owned, known issues) | 8 (Environment) |
| Deployment not yet in prod | 8 (Environment) | 15 (Known Risks) |
| Cross-team dependency | 10 (Communications) | 12 (Deadlines) if timeline given |
| Pending conversation | 10 (Communications) | — |
| Risk or concern | 15 (Known Risks) | — |
| Upcoming deadline | 12 (Deadlines) | — |
| Person to contact about X | 13 (Escalation) | — |
| Monitoring concern | 6 (Monitoring) | 15 (Known Risks) |
| Job/process issue | 5 (Scheduled Jobs) | 15 (Known Risks) |

### 1.6.3 Merging with Other Sources

Context dump data is **additive** — it supplements git, ADR, and non-code-context data,
it doesn't replace them. During document generation (Step 5):

1. If the context dump mentions a ticket that also appears as a git branch, **merge** them:
   use the git data for commit details and the context dump for reasoning/blockers.
2. If the context dump mentions something already in `non-code-context.md`, the context
   dump takes precedence (it's more recent — the developer just said it).
3. If the context dump introduces entirely new information (no git branch, no ADR, no
   non-code-context entry), create new entries in the appropriate sections.

### 1.6.4 De-duplication in Step 4

During Interactive Enrichment (Step 4), skip questions the developer already answered
in the context dump. For example:
- If they said "feature/kafka-migration is blocked on infrastructure team" → don't ask
  about that branch's status or reasoning again. Confirm what you have and move on.
- If they mentioned a risk → don't ask "any known risks?" without acknowledging it first.

---
