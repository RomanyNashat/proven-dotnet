---
name: story-flow
description: "Run a story through prepare, build and review with a ledger: next_step.py says the next agent or question, a task closes on QA's pass, three fails stop."
version: 1.0.0
---

# A story from start to MR

For a story with more than a few lines of behaviour: "work on PROJ-123", "pick up the story", "where was
I on this story". A change that looks small (3 production files or fewer) starts with `--touches` and may take
the short path below: small goes by the risk, not by the number of lines.

The main session runs it. Nothing decides on its own: `next_step.py` reads the story's ledger and says one
step, the main session does it, records the result with `ledger.py`, and asks again. Between stages it
always asks the developer. Commit, push, the MR and any tracker write stay the developer's.

```bash
S=~/.claude/skills/story-flow/scripts
python $S/ledger.py start PROJ-123 --title "Cancel a visit" --risk high   # high: a patient, money, another's data
python $S/next_step.py PROJ-123                                           # what to do now, and why
```

## The stages

| Stage | What runs | Then the developer decides |
|---|---|---|
| prepare | where the story starts (asked once); `story-check`; its open questions to the developer; the API answer and the contract; the tech note; `qa-engineer` (with `adversary` at the same time when the risk is high) | the questions answered, the note read, the tests red: build? |
| build | `planner` splits it into tasks; for each in turn: `tdd-guide`, then `qa-engineer`'s verdict on it | every task passed QA: review? |
| review | `code-reviewer`, `security-reviewer`, `dba-reviewer` at the same time; a fresh agent runs each finding's case; `qa-scan`; the verdict | READY: open the MR? NEEDS WORK: back to build for those tasks? NOT READY: back to prepare with the question? |

One agent writes the code. Running agents side by side is for reading, review and checks: writers
working at once make choices the others don't know about.

## The short path

```bash
python $S/ledger.py start PROJ-123 --title "Show the clinic's name" --from origin/main \
  --touches "src/Visits/VisitList.cs" --request .qa/story.md
```

`small_story.py` looks at the files, the title and the story's text (`--request`), and `next_step.py` asks the developer with the reason, before
anything is skipped. On their yes (`ledger.py size PROJ-123 small --decision "..."`): the test first and the code
(`tdd-guide`), who calls what changed (`find_callers`, recorded with `ledger.py callers`), one read of the change
by the session, then "commit it?". The ledger, the three-tries stop and QA's pass on the task are the same.

- **Always the full flow,** nobody asked: a high-risk story, more than 3 production files, a `.sql` file, a
  migration, a path on a `high-risk-paths.txt` (the base branch's copy counts).
- **The developer's call each time,** short or full, since every story is its own case: a word such as payment,
  consent or auth in a path, the title or the story's text; an API contract or endpoint, configuration, messaging,
  a new package; more than 50 production lines; code called from more than 3 production files outside the change.
- The change is looked at again at every step. If it grew into the first list, the session records
  `size KEY full --why` and starts at the story check, keeping the code. A story never comes back from the full
  flow. If it reached the second list, the developer is asked again.
- Roslyn not there: `ledger.py callers KEY --not-checked "why"`, and the last question says so.
- `small_story.py --since <ref> --tip <ref>` says what it would have said about an old change, and writes nothing.

## Recording

```bash
python $S/ledger.py base PROJ-123 --from origin/main             # the branch it goes into: it can ship on its own
python $S/ledger.py base PROJ-124 --on PROJ-123                  # or on top of another story's branch
python $S/ledger.py epic PROJ-123 PROJ-100
python $S/ledger.py step PROJ-123 story-check                    # a step of this stage done
python $S/ledger.py question PROJ-123 add "Do guardians get the notice?"
python $S/ledger.py question PROJ-123 answer Q1 --answer "yes, both"
python $S/ledger.py stage PROJ-123 build --decision "answers in, build it"   # the developer's words
python $S/ledger.py task PROJ-123 add T1 "Free the slot" --criteria AC1,EC1
python $S/ledger.py task PROJ-123 attempt T1 --result pass --evidence "CancelVisitTests green"
python $S/ledger.py task PROJ-123 qa T1 --result pass --evidence "AC1 and EC1 each fail on a wrong slot"
python $S/ledger.py ruling PROJ-123 "A cancel frees the slot at once" --why "the story names no delay" \
  --cost "a slot booked that should have waited"                 # a call the story didn't settle
python $S/review_verdict.py --qa .qa/verdict.json --findings .qa/findings.json --record PROJ-123
python $S/ledger.py defer PROJ-123 "No visit id in the cancel log" --severity should --where VisitService.cs:88
python $S/ledger.py show PROJ-123
python $S/ledger.py mr-notes PROJ-123                             # for the MR description
python $S/ledger.py agent PROJ-123 done tdd-guide                 # only if a finished agent still stops a commit
```

- **No commit while an agent works.** The hooks mark each agent as it starts and see when it really ended, one a
  gate sent back included, so there is nothing to call. `ledger.py start` writes a pre-commit hook in the clone's
  own `.git/hooks` that refuses a commit while one of the story's agents works and says who; tell the developer
  when it does. Any agent that can change files counts, for the story open in this repo, even one asked something
  else: both write the same tree. So does one from another session; if that session died, the refusal's command
  clears it. In the trial a commit made mid-rework took
  half-done work and a red test. A repo with its own pre-commit hook or a `core.hooksPath` gets none, and
  is told; a mark older than three hours no longer stops a commit; `git commit --no-verify` always gets past.

- **A story says where it starts, once.** The first question is the branch it goes into (`--from`) or another
  story's branch (`--on`; its key and commit are kept). Stories of an epic can sit side by side or on top of
  each other: the developer picks for each. From then on the change is read from that point, not from the main
  branch: the risk, the tech note check, and `since` in `next_step.py --json`, which goes to the reviewers
  (`change_diff.py --base`), `qa-scan` and `scope_check.py --since`. So a story isn't judged on the one below
  it, and taking in the story below or the main branch doesn't count as its change.
- **The other open stories are checked at the start and before each question between stages:** a conflict with
  the branch it goes into or with another story here (`git merge-tree`, nothing is merged), the same files in
  two stories that sit side by side, and a story below that changed after this one began. The question to the
  developer carries what was found: put it to them as it is, and don't merge or rebase for them. Only the
  branches in this clone are seen, so `git fetch` first when someone else pushes to them.
- **An epic at a glance:** `epic_status.py --epic PROJ-100` lists its stories in order, each with its start,
  stage, next step and warnings. It is gathered on each run and kept nowhere.
- **The task list is the ledger's view.** `next_step.py PROJ-123 --todos` prints the list to show: the whole
  path from the first step (story check, each open question, the failing tests, the developer's go, the
  planner's split, then each task with its criteria, the review and the verdict), exactly one item in
  progress, the step `next_step.py` names. After every ledger write, set Claude Code's task list to it
  (TaskCreate for new items, TaskUpdate for status). The done gate sends a turn back once when the
  ledger changed and the list didn't follow. Nothing is kept twice: a compact or a new session rebuilds the
  list from the ledger.
- **A story that adds or changes an endpoint draws its contract first.** After the story check,
  `ledger.py api KEY changes|none --why` records whether it does; when it does, the `contract` step draws
  the final contract as code with no logic, exports it and sends it as a file (`api-contract-evolution`,
  Contract first), and the failing tests are written against it.
- **Each story has a build style.** `minimal` by default (a change to what's there: the least structure
  that passes), `normal` for a high-risk story; `ledger.py style KEY normal --why "a new feature area"`
  changes it. `next_step.py` gives it to `tdd-guide`, and the scope check holds a minimal build to it.
- **A five-line tech note before the tests.** After the API answer (and the contract), the session writes
  `ledger.py note KEY --approach --touches --risks --wont --proof`: the way it will be built, the folders
  or files it changes, what could go wrong, what it leaves alone, the journey that shows it works. "Build
  it?" shows it for the developer to correct; the MR text carries it (`mr-notes`); in review, the reviewers
  are told which changed files no `--touches` line covers (tests aside): each needs a ruling or is a finding.
- **The risk follows the code, up only.** In build and review, `next_step.py` reads the files the branch
  touches (`risk_floor.py`): a normal story whose code reaches a payment, refund, consent, guardian, auth,
  token, secret or migration path, a `.sql` file, or a path in the repo's `.claude/high-risk-paths.txt` or
  the installed harness's `high-risk-paths.txt` (a layer ships its domain's words in its `files/`), is
  told to record `ledger.py risk KEY high --why "touches ..."` first, and `adversary` writes the abuse
  cases before the next task. Test files don't count. Only the developer lowers a risk, with the reason and
  their words (`ledger.py risk KEY normal --why "..." --decision "..."`), and never for a `.sql` file, a migration
  or a listed path. A risky file added later raises it again.
- **The build can start in a fresh session.** At "Build it?" the ledger already holds the story, the
  answers and the red tests, so a new session (`/wake-up`) starts the build with an empty context instead of
  one full of the prepare stage.
- **A task closes only on QA's pass.** Green tests alone leave it "awaiting QA". A QA fail counts as a
  failed attempt and sends it back to tdd-guide with QA's evidence.
- **Three failed attempts stop the task.** A fourth is refused; `ledger.py escalation PROJ-123 T1` prints
  the report: what was tried and what each attempt produced, then two sections to fill (what you think
  blocks it, what you need from the developer). Show it and wait.
- **A finding blocks only with a case somebody ran.** Each blocker or should names one: the input or the state, what
  the code does, what it should do. The fresh agent runs it (a throwaway test or a command in a scratch copy, or a
  read of the line when nothing can be run) and writes what it saw in `.qa/findings.json`. A case that doesn't
  happen drops the finding. One with no case, or one not run, isn't counted, and the "Open the MR?" question and the
  MR text say so. A real problem nobody could show is still worth the developer's look.
- **Evidence is a test name or an output line,** not "looks good".
- **The verdict** (`review_verdict.py`): NOT READY when a confirmed blocker is in the story or the design,
  or criteria are only inferred; NEEDS WORK when the code has a confirmed blocker or should, a criterion
  isn't proven, a change went unnoticed by every test, or the tests weren't measured; else READY. A big
  change with no finding at all gets a note to look again. The TDD gate holds push commands or an MR once
  while a story's ledger isn't at READY.
- **A call the story or the plan doesn't settle is a ruling,** recorded with why and what it costs if
  wrong. An agent's handoff `decisions` that go beyond the story are recorded the same way. The reviewers
  read them (`ledger.py show`), and a ruling a reviewer disagrees with is a finding like any other.
- **What review lets through is kept:** `review_verdict.py --record` keeps each nit, and a should the
  developer chooses to leave is `ledger.py defer`. `ledger.py mr-notes` prints the rulings and what was left,
  for the MR description, so neither depends on what a compact remembers.
- **Each agent ends with the handoff block** (`handoff.schema.json`: done, files, decisions, open,
  next_needs, evidence). planner, qa-engineer, adversary and tdd-guide carry a hook that sends an answer
  back when a field is missing. Record from it: its `evidence` goes into `attempt`/`qa`, its `open` into
  `question add`. An agent that ran out of room says `stopped`, and the step runs again from there.
- **The ledger** is `.claude/story/<KEY>/ledger.json` in the service's repo, kept out of git through
  `.git/info/exclude`. `ledger.py start` puts QA's `.qa/` and `nuget.config` there too, so the story's working
  files and a nuget.config made on this machine to restore stay out of the commit. A nuget.config the repo
  already tracks stays tracked; a story that must add one adds it with `git add -f nuget.config`. A compact or a new session resumes from it: `/wake-up` runs `next_step.py`.
