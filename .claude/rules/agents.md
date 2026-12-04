# Agent Delegation Rules

## Model selection (non-negotiable)

**Any agent that transforms, reviews or diagnoses code runs on Opus**: a missed issue or a subtle bad
edit is the cost this harness exists to avoid. That covers design, planning, refactors, migrations, TDD,
every reviewer and analyst, build errors, and voice-sensitive writing. Sonnet only for work that neither
changes nor judges code and has a check after it; today no agent qualifies. A new agent defaults to Opus.

## The standard path
A story runs through `story-flow`, whose `next_step.py` names each step from the ledger: story check, the
API answer and contract, the tech note, qa-engineer (with adversary when the risk is high), planner,
tdd-guide per task, the three reviewers side by side, a fresh agent to verify their findings, qa-scan,
the verdict. Outside a story, the same order: tests first, then the code, then review.

## Rules
- Reviewers (code-reviewer, security-reviewer, dba-reviewer) are READ-ONLY — they report findings, they don't modify code.
- For small changes (< 50 lines, single file), review inline without delegating.
- For bug fixes, always start with tdd-guide to write a reproducing test first.
- For production incidents (slow, leaking, restarting, starving), gather evidence with the `production-diagnostics`
  skill first (logs, APM traces, safe requests to the platform team), then tdd-guide for the fix. build-error-resolver is for
  build, test and pipeline failures, or a single exception with its stack trace.
- compliance-auditor is opt-in — only invoke for healthcare or regulated industry features.
