# story-engine: writing style

Part of the `story-engine` skill, kept here so the skill itself stays whole after a compact.

### 1.5 Writing Style — Plain, Precise, and Human (epics, stories, AND sub-tasks)

**Use the shared `skills/simplicity/` layer** — it holds the verb bank (use "returns/lists/ranks",
avoid "emit/surface/hardening"; say "request/response"), the do/don't pairs, and the simple-vs-full
modes. `/stories` defaults to **simple** mode. Everything below refines it for story maps.

**Simple mode shape (the default):**
- **No `As a / I want / so that` sentence in simple mode.** That template is **full mode only**,
  and only after the mode question is asked. Simple mode uses this shape: "Endpoint(s) to give
  the [actor] the ability to [verb]…", third-person (the Admin / the caller), or lead straight with
  the verb ("Returns…", "Lists…", "Ranks…"). Keep it to **one line**, and **drop it entirely** when
  the title + Reference + scenarios already say it.
- **Epic** is 2–3 plain lines, no essay.
- **Sub-tasks** are one short plain line each in simple mode (still `[BE]`); the header+body block
  form is **full** mode.
- **Never "synthetic" or "preamble"** — use "test" and "shared facts". (See `skills/simplicity/`.)
- The **Gherkin is never simplified** — full scenario coverage in both modes.

Examples (verb-led, simple):
- ✅ "Returns a tournament's full report in one call."
- ✅ "Lists the participants with their contact details, paginated."
- ✅ "Ranks the members inside one group against each other."
- ❌ "a new endpoint that surfaces a comprehensive view…" (AI tell + same opener every time)

Everything you write — epic descriptions, stories, scenarios, and sub-tasks — should read like a
**clear ticket a teammate could pick up cold**: plain and human, but exact. Like a good team lead
wrote it, not like an AI — and not like loose hallway slang either. This is a hard requirement, not a
preference, and it applies to **all three levels**.

The target register is a senior dev writing a precise ticket: conversational, but every word
means one thing. There are **two ways to fail it**, and you must avoid both:
1. **Too stiff (AI/corporate).** Sounds like a machine.
2. **Too loose (slang/figurative).** Sounds casual but says nothing exact — vague, ambiguous,
   or borrowing UI metaphors a backend story has no business assuming.

**Guardrail 1 — Not stiff (no AI tells):**
- Write conversationally. Short sentences. One idea each.
- No AI/corporate words: avoid "leverage, utilize, facilitate, robust, seamless, comprehensive,
  holistic, paradigm, synergy, streamline, ensure, enable." Use the plain version (use, help,
  strong, smooth, make sure, let).
- No flowery phrasing, no grand "deep quote" statements, no marketing words ("converted",
  "regardless of state", "page-numbered", "frozen snapshot").

**Guardrail 2 — Not loose (plain ≠ vague — be exact):**
- **Name the real thing.** Say what the component actually returns or does, in literal terms —
  not a figure of speech. "Returns the whole summary in one call," not "the dashboard paints."
- **No figurative / hallway shorthand.** These read human but mean nothing precise — banned:
  *drill into, drill-down, one-shot, fan out, fans out, bubble up, paints / first paint, noisy
  caller, drown out, loud at startup, carrying the group, lagging, hides (for a 404).* Replace
  each with the literal action (see the table below).
- **Don't presume a UI.** A backend reporting/data story describes the **data and behavior** the
  component produces. The actor can be an admin, but the *benefit* must not lean on a specific
  frontend widget — **no "breadcrumb", "badge", "tile", "card", "screen paints", "first paint"** —
  unless the code itself dictates it. If you must point at a consumer, say "an admin tool" /
  "an admin screen" generically; better, describe the data ("so a header view has the basics
  without pulling the whole report").
- **No ambiguous nouns.** "header" alone is ambiguous (HTTP header? UI header?) — say "the summary
  payload" or "the tournament's basics". Use "round-trip" sparingly and only literally ("one
  request instead of four").
- If a word isn't doing exact work, cut it. Don't pad the benefit, and don't dress it up.

**Real actors only (stories):**
- The actor is a real person/role ("As an admin", "As an operator", "As a participant") or a
  *specific named* caller acting on something else ("As the Appointment service" calling the Scheduling service).
- **Never a UI or a screen** — "As an admin reporting UI" is wrong; a UI is not an actor.
- **Never the system describing itself** — "As the platform / As the system / As the service, I
  want every route to require a token" is wrong. That's the system stating its own internal rule,
  not an actor doing something. Rewrite from the human's side ("As an admin, I get 401 when my
  token is missing or expired"), or demote it (next point).
- **Cross-cutting conventions are shared facts, not stories.** Auth-required, the pagination/sort/
  filter shape, the response envelope, the error→HTTP map — state these ONCE in a short
  **Shared facts** block at the top of the map, not as their own `As a…` stories. Don't manufacture a system-actor story
  just to house a convention.

**Keep implementation OUT of the story sentence:**
- The story says *what* the user gets and *why* — in behavior terms. No controller names, method
  names, stored-proc names, or class names in the story body. Those belong in the sub-tasks.
- A `Code:` / "calls X → Y → sp_Z" line does not go in the story. Put that detail in a sub-task.

**Before/after — story wording (stiff AND loose both fixed):**

- ❌ *Stiff:* "As an admin reporting UI, I want counts of joined / withdrawn / invited / viewers
  plus an acceptance rate, so I can show how participation converted regardless of tournament state."
- ✅ "As an admin, I want to see how many people joined, withdrew, were invited, or only viewed a
  tournament — plus the acceptance rate — so I can see how take-up went at any stage."

**Before/after — loose/figurative wording (the trap this codebase fell into):**

| ❌ Loose / figurative / UI-borrowed | ✅ Plain and exact |
|---|---|
| "the whole header in one call so the dashboard paints" | "the whole summary in one call so an admin tool can show it without four separate requests" |
| "a one-shot report header" | "the full tournament summary in a single request" |
| "so a header or breadcrumb can show context" | "so an admin screen can show the tournament's basics without pulling the whole report" |
| "a 'leading now' badge" | "the current rank-1 leader" |
| "drill into one group's members" | "list and rank the members of one group" |
| "the procedure fans out to the atomic procedures" | "the procedure calls the smaller per-section procedures and returns their results together" |
| "results bubble up in a single round-trip" | "all the result sets come back from one database call" |
| "who is carrying the group and who is lagging" | "which members have the most points and which have the fewest" |
| "one noisy caller can't drown out the rest" / "loud at startup" | "one heavy caller can't use up everyone else's rate limit" / "logs a clear warning at startup" |
| "the tournament is hidden the moment it's missing" | "a missing or deleted tournament returns 404" |

Plain beats clever, and exact beats either — at every level. Conversational, never vague.
