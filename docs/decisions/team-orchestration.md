# Who runs the team on a story

**Status:** decided (2026-12-01)

## Decision
The main session runs a story, from a plan written in code, not from prose rules. A story's ledger
(`.claude/story/<KEY>/ledger.json`, out of git) keeps where it is; `next_step.py` reads it and says one
step; hooks hold the gates; the developer decides between stages. There is no orchestrator agent.

We start with the form that needs nothing switched on: the main session runs each agent itself, as
`next_step.py` says. Claude Code's dynamic workflows (a script per stage that runs the agents, side by
side where it can, resumes inside a stage and checks each agent's output against a schema) come on top
once a trial on the developer's laptop shows they work there: they are off by default, a company can turn
them off in managed settings, and they are new. Both forms share the ledger, the handoff shape, the
three-way verdict and `next_step.py`, so a story can start in one and carry on in the other.

## Why
- An agent that decides the next step for itself repeats steps, doesn't know when to stop and grades its
  own work. A script that reads a file gives the same answer after a compact or in a new session.
- One agent writes code. Several writing at once make choices the others don't see; side by side is for
  reading, review and checks.
- A task closes only on QA's verdict, and three failed attempts stop with a report, because a fourth
  guess is how a session spirals.

## Still to do
- The trial: Dynamic workflows on in `/config`, a small workflow on a demo service; it passes if the saved
  workflow shows up and a result missing a field is refused. Then the stage scripts, tested with a stub
  `agent()` in CI.
The handoff shape (`skills/story-flow/handoff.schema.json`) is checked by a hook on the story's agents
now, and is the schema a stage script will pass to `agent()`. The review's three-way verdict comes from
`review_verdict.py` (in `/qa-scan` for a story), and the TDD gate holds an MR while a ledger isn't at READY.
