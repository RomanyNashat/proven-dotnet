---
name: simplicity
description: "Plain writing for what others read: docs, READMEs, emails, release notes, commit messages. Short, verb first, nothing that reads like a bot."
version: 1.2.0
---

# Simplicity Skill

The job of this skill: anything proven-dotnet writes for **other people to read** must sound like a
developer wrote it — short, plain, human — not like an AI. This is the layer that got Romany's
story map approved after an AI-sounding draft was rejected.

It is shared. `/stories` uses it, and so should any command that produces a shareable artifact
(documentation, README, email, write-up, doc package). It does **not** apply to reader-only
internal reports like `/health-check` and `/full-review` — those are for the developer's eyes and
don't need it.

---

## 1. Two modes — simple and full

Both modes keep the **same structure** (nothing is dropped — epic, stories, sub-tasks, flags,
rationale all stay). The difference is density.

- **simple** — tight and human. Each part is as short as it can be while still complete. One-line
  story descriptions, 2–3 line epics, one-line sub-task notes. No explainer prose, no padding.
  This is what a developer writes by hand.
- **full** — the detailed style: fuller descriptions, header+body sub-task blocks, longer rationale.
  For when the reader genuinely wants the depth.

**When to ask vs default:**
- `/stories` → **simple is the default.** Still mention it ("Generating in simple style — say
  'full' if you want the detailed version").
- **Any other shareable-writing request** ("document this", "write a readme", "draft an email",
  "write up X") → **ask first: "Simple or full?"** Don't assume.
- Reader-only internal output (`/health-check`, `/full-review`) → don't ask, don't apply this skill.

---

## 2. The template (simple mode — the default)

Simple mode does **not** use the `As a / I want / so that` story sentence. That template belongs
to **full mode only**, and only after the mode question is asked. Simple mode uses Romany's shape:
describe the component plainly, third-person, terse.

```
## Epic: [short name]
[2–3 plain lines: what the service does and who uses it. No essay.]

### Story: [what it does, plainly — verb-led title]
[ONE line in the shape: "Endpoint(s) to give the [actor] the ability to [verb] …" — or lead
 straight with the verb ("Returns …", "Lists …", "Ranks …"). Third-person (the Admin / the
 caller), NOT "As a … I want …". Skip this line entirely when the title + Reference + scenarios
 already say it.]

Reference: `[METHOD /route]`
[At most one extra line, and only for a real rule the scenarios don't show — e.g.
 "Invited = status 4 (Pending)". Otherwise nothing.]

```gherkin
[scenarios — UNCHANGED, full coverage of the real cases]
```
```

Examples of the simple description line (Romany's voice):
- "Endpoints to give the Admin the ability to create, read, edit, and archive campaigns."
- "Returns a challenge's full report in one call."
- "Ranks the members inside one group against each other."

**Full mode** (only when asked): may use the `As a [role], I want [x], so that [y]` sentence plus a
fuller description. The mode question offers this; simple never uses it.

The Gherkin is never simplified or trimmed in either mode. Simplicity applies to the prose around
it, not the scenarios.

---

## 3. The verb bank — use these, avoid those

Seeded from Romany's own approved writing. Lead with the left column; never reach for the right.

| Use (plain — Romany's voice) | Avoid (AI tells) |
|------------------------------|------------------|
| returns, gives, reads, lists, ranks, fetches, shows, sends | surfaces, exposes, emits, leverages, facilitates, provides |
| request / response, returns a response | round-trip, emit, responds with a payload |
| reads from, runs through (a stored procedure) | is backed by, is powered by, orchestrates |
| limit / check / protect / block (name the real action) | hardening, harden transport, operational hardening |
| in one call, paginated, by status, per caller | seamlessly, in a single round-trip, comprehensively, holistically |
| returns 400 / 404 / 204 | rejects with a, responds with an error of |
| handles, checks, rejects | ensures, guarantees, enforces, validates that |

**Hard rules (Romany's explicit asks):**
1. **Use "request" / "response".** The API speaks in requests and responses. Never "emit",
   "round-trip", or "surface".
2. **Never "hardening".** If you'd write "hardening", instead name what you actually do —
   "rate-limit per caller, set strict response headers, return safe errors that don't leak SQL,
   and fail fast at startup" — and only mention it if it's needed at all.
3. **Never "synthetic".** Use "test" (a test user, a test context), not "synthetic".
4. **Never "preamble".** Use "shared facts" (or just "shared") for the up-front conventions block.

Also avoid jargon-as-noun in general: "surface", "hardening", "synthetic", "preamble", "the funnel"
(translate it). If a word is a noun that's really a piece of jargon, swap it for the plain thing it
means.

---

## 4. Do / Don't — real pairs

From the rejected AI draft vs Romany's approved file. Copy the right column's habits.

| ❌ Don't (AI-bloat) | ✅ Do (Romany's style) |
|---------------------|------------------------|
| "This composite reads one stored procedure that emits meta, funnel, performance, and the rank-1 leader in a single round-trip. Performance and the current leader are only filled in when the challenge actually has step data…" | "Returns a challenge's full report in one call." |
| "A read-only reporting **surface** over the Steps_DB challenge data." | "A read-only reporting **service** that reads from Steps_DB." |
| "The service adds the operational **hardening** a gateway-fronted PII endpoint needs…" | "Behind the gateway it limits requests per caller, sets strict response headers, and returns safe errors that don't leak SQL." |
| Story description running 4–6 lines | Story description = one line (or none) |
| "…**emits** meta, funnel, performance…" | "…**returns** meta, funnel, and performance…" |
| Restating in prose what the Gherkin already says | Let the scenarios carry it — cut the prose |
| "a new endpoint that does X" (every story opens the same) | Vary it, lead with the verb: "Returns…", "Lists…", "Ranks…" |

---

## 5. Tells: what gives a draft away as machine-written

A reader who spots one of these stops reading the content and starts reading the author. Check a draft
against this list before it goes out. Each line is the tell, what it looks like, and the fix.

**In a sentence**
| Tell | Looks like | Instead |
|------|-----------|---------|
| Announcing the point | "It's worth noting that…", "Let's take a look at…", "Here's the thing:" | Delete the announcement. The point is the first sentence. |
| The question-and-reveal | "The result? Builds in half the time." "Why does this matter?" | Say it: "Builds take half the time." |
| Knocking down what nobody said | "This isn't just a cache, it's a strategy." | Say what it is: "It caches the lookups." |
| Groups of three for rhythm | "fast, reliable and scalable", three clauses in a row | Keep the one that's true and you can measure. |
| Inflating it | "plays a crucial role", "a key part of", "robust", "powerful", "a testament to" | Say what it does, with the number if there is one. |
| Stacked hedges | "may potentially help to somewhat reduce" | One hedge, or the measured figure. |
| A dash in every sentence | "The job runs nightly — and it retries — so nothing is lost." | Two sentences. A period is fine. |
| A new name each time | "the service", then "the platform", then "the solution", for one thing | One name, used every time. |
| Nobody in particular said it | "It's widely considered…", "Experts recommend…" | Name who said it, or drop it. |
| Claiming what the code does without saying how | "This ensures data integrity." | "The insert and the audit row commit together." |
| A punchy closer | "And that changes everything." "Simple. Fast. Done." | End on the last fact. |
| A saying that sounds deep | "At the end of the day, the lock wins." | Say what the lock does. |
| The same opening again and again | "It runs. It retries. It logs." | Join them, or start them differently. |
| A tail ending in -ing | "…, highlighting its importance." "…, ensuring nothing is lost." | End the sentence; say the effect as its own sentence, with how. |
| "Serves as" for "is" | "The table serves as a queue." | "The table is a queue." |
| Nobody doing it | "Mistakes were made." "The cache was cleared." | Name who or what: "the deploy cleared the cache". |
| Hyphenated pairs everywhere | "a fast-moving, well-tested, team-owned service" | One plain description. |

**In a document or message**
| Tell | Looks like | Instead |
|------|-----------|---------|
| A wrap-up that repeats the body | "In summary…", "Overall, this change…" | Stop when you're done. |
| Offering more at the end | "Let me know if you'd like me to…", "Hope this helps!" | Cut it. People ask when they want more. |
| Structure the content doesn't need | Headings and bullets on a five-line note; every bullet the same length with a bold label and a colon | Write it as a few sentences. Use a list only for things a reader scans or compares. |
| Decoration | Emoji as bullets or headings, ✅ on every line | Plain text. A ✅/❌ table for do/don't is fine. |
| Opening by restating the ask | "You asked about X. X is…" | Start with the answer. |
| Writing about the text | "This document describes…", "In this section we will…" | Start with the subject. |
| The heading said again | "## Retries" then "Retries are…" | The first sentence adds something. |
| Explaining what the reader knows | Defining a REST API for the backend team | Write for the person reading it. |
| Bold on every label | Each bullet opening with a bold word and a colon | Bold one thing, or none. |
| A disclaimer about what the writer knows | "As of my last update…" | Check it, or leave it out. |
| Curly quotes in a commit or a config | “slot” | Straight quotes. |

**In a commit or MR**
| Tell | Looks like | Instead |
|------|-----------|---------|
| Narrating the commit | "This commit adds…", "In this PR we…" | The subject is the change: "add retry to the SMS client". |
| A benefit instead of the change | "refactor to improve maintainability" | Name the change: "split OrderService into reader and writer". |
| A body that lists the files | "Updated X.cs, Y.cs and Z.cs" | Say why. The diff already lists the files. |

**In Arabic** the same habits show up in formal words a person wouldn't use in a team message:
"تجدر الإشارة إلى", "لا يقتصر … بل", "يلعب دورًا محوريًا", "في عالم اليوم", "في الختام". Say it the
way you'd say it to the team. Phrasing carried over from English reads the same way: "تم إضافة",
"قام بمراجعة", "من قبل الفريق", "بشكل فعال". In a message written in dialect, a word of written Arabic
("سوف", "لقد", "الذي", "لكي") stands out, and so does a formal opener ("عزيزي الفريق") or a heading in
five lines. Mixing Egyptian and Gulf words, Arabic and English terms, or the writer's own spelling is how
teams write, and is left alone.

**The mechanical ones are checked:** `scripts/tells_check.py FILE --kind commit|doc|message` (or `-` for
stdin) names each with its line and what to do; code spans and fenced blocks are skipped. `/commit` runs
it on the drafted message and `doc-review` on the doc; a message for the team (a comment, a reply, a
Jira update) goes through `--kind message` before it's handed over. It can't judge the rest of this table: a wrap-up
that repeats the body, three items for rhythm, structure a short note doesn't need.

**When to leave it alone:** a quote, a log line, an error message, a name the team uses, or a term of
art ("idempotent") stays as it is. Don't trade a clear sentence for a shorter one that says less.

**The last check:** read it as if a colleague said it to you at your desk. Anything they wouldn't say
out loud comes out.

---

## 6. Tone — what "sounds like Romany"

- Short. One idea per line. If a sentence is doing two jobs, split or cut.
- Lead with the verb and name the real thing (the route, the table, the status).
- No selling, no hedging, no AI throat-clearing ("This endpoint is designed to…").
- Plain over clever, every time.
- It's fine — often better — to say less. A title + reference + Gherkin with no description is a
  perfectly good story.

---

## 7. Applies beyond stories

For documentation, READMEs, emails, and write-ups, the same rules hold: lead with the point, use
the verb bank, keep it short, drop the padding. A README section is a few plain lines, not an
essay. An email says the thing and stops. The template in §2 is story-shaped, but §3–§6 (verb
bank, do/don't, tells, tone) apply to everything shareable.

---

## 8. Gotchas

- **No local paths in anything shared.** `C:\Users\<you>\...` or a folder only you can open is a
  broken link for every reader. Before writing a shareable document, ask where it will be shared (a
  team folder, a wiki, a channel) and write links relative to that place.
- **Name a document for its reader.** A page for a manager is a "summary", never a "README". Lead it
  with what a manager acts on: dates, contacts, owners and the few items to watch.
- **Tightening adds nothing.** When you shorten a message, don't fill a gap with a plausible value: no
  frequency ("weekly"), date or owner that isn't in the source. If the source says "not recorded",
  leave the fact out or ask.
- **Gaps stay out of shared text.** "Not provided", "ask <name>", "TBD" and source labels are notes
  for the writer. In the shared version, leave out what you don't have; tell the author separately.
