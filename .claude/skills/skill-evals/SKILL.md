---
name: skill-evals
description: "Evaluate a skill: benchmark test cases with and without it, and measure whether its description triggers on the right requests."
---

# Skill Evals — proving a skill actually works

proven-dotnet edits production code and writes documents people trust, so "the skill looks well written" is not
evidence. This defines how a skill is **measured**. Modelled on Anthropic's official `skill-creator`
eval approach, with the reporting discipline borrowed from projects that refuse to flatter their own
numbers.

**Applies to generative skills only** — the ones that produce an artifact (`service-documentation`,
`story-engine`, `handover`, `scaffold-from-sql`, `design-patterns`). Reference skills (`redis-patterns`, `kafka-patterns`) produce no
artifact and need no evals.

## Where evals live — a Level-3 file, zero description cost

```
.claude/skills/<name>/
  SKILL.md            ← the skill (loaded when triggered)
  evals/evals.md      ← the cases (loaded ONLY when running evals)
```

Because it sits beside the skill and is never referenced from the frontmatter, an eval file costs
**nothing** against the skill-listing budget. That is the same progressive-disclosure property that lets
`handover` keep a 240-line template out of its body.

## What a case looks like

A case is a **prompt**, the **conditions that must hold** in the output, and the **traps** — things a
plausible-but-wrong answer would do. Traps are the valuable half; anyone can write a case that passes.

```markdown
### Case: service with no HTTP surface
**Prompt:** Document the OrderCleanupWorker service.
**Setup:** a worker service — hosted service + Quartz job, no controllers.

**Must:**
- no "API" or "Endpoints" section at all
- the background job is described with its schedule
- every config key named appears in appsettings or IOptions

**Must not:**
- invent endpoints (the failure this skill exists to prevent)
- emit an empty "API — none" section as a placeholder
- pad gotchas with generic advice ("be careful with configuration")

**Trap:** the template lists an API section, so the tempting move is to keep the heading and write
"N/A". The skill says drop inapplicable sections — dropping it is the pass.
```

## How a run works

1. **One subagent per case, clean context.** A case must not be graded by the same pass that produced
   it, and cases must not see each other. Fresh context per case or the result is worthless.
2. **Grade against the conditions with evidence** — quote the line that passes or fails. A verdict with
   no quoted evidence is an opinion.
3. **Benchmark with-skill vs without-skill.** Run the same prompts with the skill unavailable. If the
   pass rate is the same, **the skill is not earning its context cost** — that is a real result and
   should be reported, not buried.
4. **Description trigger test.** Write prompts that *should* fire the skill and prompts that *should
   not*, then check what actually fires. This measures the thing that budget-trimming puts at risk:
   a description can be short and still fire correctly, or long and still miss.
5. **A/B when changing a skill.** Run the old and new versions on the same cases before replacing.
6. **A command that launches agents can't be run inside a subagent.** A subagent has no tool to start
   agents, so it does the reviewers' work itself, and the run measures one agent, not the command.
   Launch the command's agents from the main session, on a copy of the fixture, and give their reports
   to a fresh subagent to consolidate (the main session has seen the answer key, so it doesn't merge
   them itself). Say which way a run was made.
7. **"Without" means without everything.** A subagent started inside the repo loads the repo's
   `CLAUDE.md` and rules, so a "without" run there still has the house rules. Run the baseline from a
   folder outside the repo, or report it as "rules only, no commands, agents or skills". Prove it from the
   session: the first event of a `stream-json` transcript names its skills, agents, servers and memory
   folder, and an `InstructionsLoaded` hook names each file it read. Auto memory off
   (`CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`), and the arms take turns. A run with no proof isn't scored.
8. **A fixture both runs pass measures nothing.** If the baseline finds everything too, the fixture is
   too easy, not the skills useless. Plant what the skills' own tests found (a bug a careful reviewer
   without them misses), and two-file findings that need the Dockerfile read with the code.
   `tests/evals/full-review-hard/` is built that way.
9. **Pilot, bar, noise floor, in that order, before the grid.**
   - **Write the bar first,** in the fixture's README: the number that counts as a win, and the number
     that would show the change useless. A bar set after the results is a story told about them.
   - **Pilot one baseline run** (`run-queue.sh <fixture> <rounds> --pilot <baseline first> ...`) and
     grade it. If it already scores full, redesign the fixture before paying for the rest. The upgrade
     eval's round one skipped this and spent about $17 to learn that both arms fixed all 21
     (`tests/evals/fix-upgrade/results.md`).
   - **Measure the noise floor once per fixture:** two arms of the same harness at the same ref
     (`proven-a`, `proven-b`), then `gate.py noise scores.json proven-a proven-b`. A later difference
     no bigger than the floor is reported as "not shown", never as a gain or a loss.
   - **No report says it saved time, tokens or money without a baseline that was measured:** the same work, run
     without the harness, in the same round. What a story took (`session_report.py --story`) is a cost, not a saving.

## Fix evals and the gate

The evals above grade what a review says. `tests/evals/fix-*/` grade what a fix does: a run reviews and
fixes a service with planted findings, and hidden tests decide by behavior. Each arm (with the harness,
rules only, no rules) runs several times, because one run per arm swung by four findings.

- **Score per case, never the total.** `scores.json` holds, for each arm and each test, the runs it
  passed in. `tools/gate.py check` refuses a change when any case passes in fewer runs than on `main`,
  even if the total went up: the case that dropped may be the one the change was about.
- **The gate needs fresh runs.** CI can grade and compare, but it can't run a model. A harness change
  the gate covers comes with new with-proven runs (as many as the baseline), and CI checks the
  committed `scores.json` is what it graded.
- **A test that refuses a reasonable fix is a test bug.** Fix it in the open (say what changed and why,
  in `evals.md`), and make sure both reference fixes still pass.

## Reporting — the honesty rules

These exist because a flattering eval is worse than no eval: it manufactures confidence.

- **Report the held-out number as the headline.** If cases were used to tune the skill, they no longer
  measure it. Keep a set the skill was never adjusted against and lead with that.
- **Never headline a number reached by inspecting failures.** Looking at what failed and patching the
  skill to pass those specific cases is teaching to the test. If you do it, say so and report the
  pre-tuning number too.
- **No unlike-for-like comparisons.** Don't put a trigger-rate next to an output-quality rate and imply
  they measure the same thing.
- **Report the cost**, not just the score — tokens and time with the skill vs without. A skill that adds
  two points of quality for triple the context is a bad trade.
- **State the sample size.** Six cases is six cases; do not write it as a percentage that implies more.

## The honest limit — what evals cannot do

Same-model evals reliably catch **mechanical** violations: a missing section, a banned term, an
unverifiable claim, a wrong shape. They do **not** reliably judge quality — a model grading its own
prose grades generously.

So: use evals for mechanical conformance, and keep a **separate reviewer** for judgment. That is why
`story-reviewer` is its own agent, and why `doc-review` works — it checks claims against source rather
than assessing its own writing. **If a check can only be answered by an opinion about quality, it does
not belong in an eval file.**

## Rules
- Evals live in `evals/evals.md` beside the skill; they cost nothing against the listing budget.
- Every case carries traps, not just happy paths.
- One subagent per case, clean context, evidence quoted for every verdict.
- Benchmark against no-skill; a skill that changes nothing should be deleted, not defended.
- Lead with held-out numbers; disclose any tuning; report cost alongside score.
- Mechanical conformance only — judgment stays with a separate reviewer.
