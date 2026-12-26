# Changelog

Versions are X.Y.Z: Z a fix or build step, Y a finished feature, X only when updating needs something
from you. Until v1.0.0 nothing is meant to be installed yet.

## 0.3.161 — the eval suite can run the rules alone
- `eval-suite` has a new choice in `arms`, `rules-only`: the rules with no skills, agents, commands or hooks. It is graded
  and reported like the others, in its own result file. The other choices do what they did.
- Only a result of the suite's own arm is offered as its baseline.

## 0.3.160 — an eval round that left one run
- When the usage limit stops the first run of a round, the report now lists it under "Not counted" with the reason. The
  only artifact of a round is unpacked without a folder of its own, so the run wasn't found and the report showed none.
- `suite.py limit` exits 1 for the limit alone and 2 when the check itself breaks. The job then fails as a fault in the
  check, and the round goes on. Before, it read as the limit and stopped the round with no reason.

## 0.3.159 — an eval round the usage limit cuts short
- A run the limit stopped is known by its result's text, its 429 or its `rate_limit` error. Before, only stderr and the
  subtype were read, so it passed as a plain error. The round stops there: the job is red, with the reset time, and the
  runs after it don't start.
- A run that hit the limit, ended in an error or left nothing is out of the averages, the noise floor and `versus`, and the
  report lists it under "Not counted" with the reason. Before, it scored as a failure of the harness.
- `suite.py merge` joins rounds of the same suite, arm and commit into one result, and refuses any mix.
- `eval-suite` can run the model alone by itself (`arms: no-rules`).

## 0.3.158 — the eval suite can run the model alone in the same round
- `eval-suite` has a new choice, `arms`: beside the harness, the model with none of it, taking turns in one round. The
  report counts the cases that got better and worse with the harness, names them, and shows what each arm cost.
- `suite.py versus` sets those differences beside the noise floor. The default round and its cost are unchanged.

## 0.3.157 — the callers a request doesn't name
- `tdd-guide` looks at every caller before it changes a member others call, says what each one needs, and keeps the
  change away from the ones that had to stay as they were, with a test on one of them.
- A new eval fixture, `fix-caller`: the request names one caller of a shared price, and two others need different
  things from it. Two tempting fixes are part of it, and CI checks the hidden tests catch each. No run yet.

## 0.3.156 — a review finding blocks only with a case somebody ran
- Each Critical and Warning from the reviewers names its case: the input or the state, what the code does, what it
  should do. The fresh agent runs it in a scratch copy and writes what it saw.
- `review_verdict.py` counts a blocker or a should only when its case was run and holds. One with no case, or one not
  run, doesn't block, and the verdict, the "Open the MR?" question and the MR text say so. A case that doesn't happen
  drops its finding.
- `/full-review` runs the cases too, and puts what it couldn't show under "Not proven".

## 0.3.155 — the short path asks about more than risky words
- A small story that touches an API contract or an endpoint, configuration, messaging, or adds a package, or changes more
  than 50 production lines, is now put to the developer with the reason, and they pick the short path or the full flow.
  Before, these passed as small with nothing said. What forces the full flow is the same.
- A reason already answered isn't asked again; a new one is, and so is a change that doubles in size.
- Fixed: a path with Arabic letters came back from git escaped, so a `.sql` file named in Arabic wasn't seen as one.

## 0.3.154 — a small story goes by its risk, not its size
- "Under 50 lines, one file" no longer skips the whole flow. A story started with `ledger.py start --touches "a.cs"` is
  looked at by `small_story.py`; if it is small, and the developer says yes with the reason in front of them, it takes a
  short path: the test first and the code, who calls it, one read of the change, then "commit it?".
- Always the full flow: a high-risk story, more than 3 production files, a `.sql` file, a migration, or a path on
  `high-risk-paths.txt`, read from the base branch too, so a branch can't take a path off the list.
- The developer's call: a word such as payment or consent in a path, the title or the story's text, or code many other files call.
- The change is checked again at every step and only gets stricter.
- The developer can lower a risk that a word raised, with a written reason; the session can't do it by itself.

## 0.3.153 — stories that depend on each other
- A story's first question is now where it starts: the branch it goes into, or another story's branch. The answer is
  kept in the ledger (`ledger.py base KEY --from origin/main | --on PROJ-122`). A story already in progress isn't asked.
- The risk floor, the tech note check and the reviewers read the change from that point, so a story on top of another is
  no longer judged on the one below it. A story whose branch isn't checked out is read from its own branch.
- `next_step.py` warns at the start and before each question between stages: a conflict with another open story or the
  branch it goes into, two side-by-side stories changing the same files, a story below that changed since.
- `epic_status.py --epic PROJ-100` shows an epic's stories in order, each with its start, stage, next step and warnings.

## 0.3.152 — what a story cost and how long it took
- `session_report.py` shows a line for each story a session worked on: its cost, its working and waiting time, output
  tokens and answers, subagents included. `--story PROJ-123` adds up every session that worked on one.
- The cost is an estimate from the published list prices (`prices.json`, dated). It gives what Claude Code itself
  reported for the eval runs kept here. A model the table doesn't have is named, not counted as free.
  A transcript doesn't hold every request, so the number is a floor.
- Fixed: the report counted an answer's output tokens once for each of its blocks, so its total was too high.
- `skill-evals`: no report says it saved time, tokens or money without a baseline that was measured.

## 0.3.151 — an eval shows how much production code each run left
- The suite's report has a new column beside each run's failed cases: the C# lines that hold production code (no tests,
  comments, blank lines, generated files or build output) and the change from the original.
- It is a number to read, not a gate: two runs can both do the job, one in 40 lines and one in 400.

## 0.3.150 — an eval run counts only if it proves what it loaded
- A baseline run could read something of the machine it ran on (a `CLAUDE.md` in a folder above it, the
  account's servers, auto memory), and nothing in its result said so. Each run now keeps `loaded.json`, from the
  session itself: skills, agents, plugins, servers, memory, and each instruction file it read.
- `suite.py` doesn't score a run whose record is missing or shows anything else. The report fails and says why, and
  the result can't be a baseline or a noise floor.
- `run-round.sh` turns auto memory and MCP servers off in every arm, and refuses a run folder with instructions above
  it before anything is paid for. `run-queue.sh` stops at a refused run, before the next one.
- The arms take turns, and so do a suite's fixtures, so a slow hour or a usage limit falls on all of them alike.

## 0.3.149 — an agent in the middle of a call is still working, whatever its transcript says beside it
- After a gate sends an agent back, the commit guard reads its transcript to see whether it ended. It went by the
  row's stop reason alone. A row that holds a call now counts as working, whatever the reason says.
- The command in the refusal names the Python that runs the check, not `python`, which can be missing on Linux and
  be the Store's alias on Windows.

## 0.3.148 — a commit waits for a working agent, whether or not anyone said it was working
- The commit guard counted on the model calling `ledger.py agent ... start` before each agent. Now hooks do it: each
  agent of an open story is marked as it starts, and cleared when it really ends. One that a gate sent back is still
  working, and one you interrupted is cleared at the end of the turn. Agents that only read (`Explore`, `Plan`) don't
  count. There is nothing to call any more; `ledger.py agent KEY done NAME` is left for a mark that stays by mistake.
- The pre-commit hook passed in silence when the Python it names was gone after an upgrade. It now looks for another
  one, and when it can't check at all and a mark is there, it says so. A clone gets the new hook at its next
  `ledger.py start`.
- One more process starts with each agent, not with each turn.

## 0.3.147 — the hooks read an Arabic path or prompt on Windows
- Claude Code sends each hook its event as UTF-8, and Python on Windows read it in the machine's code page. An
  Arabic prompt was garbled in the journal. In a repo with an Arabic folder in its path, the journal wasn't kept
  there, nothing came back after a compact, and an agent's handoff wasn't found.
- A BOM at the start did more, on every system: hooks skipped their work, and the TDD gate and the read-only guard
  refused every edit or command ("wasn't JSON").
- All the hooks now read the bytes, and the two gates print an Arabic path as it is written.
- CI hid this, because it sets `PYTHONUTF8`. The new tests run every hook that reads an event without it, on the
  Windows code pages, with a BOM and without.
- `plan_check.py` says what to do when `test-design` beside it is missing or older, instead of stopping with a
  Python error.

## 0.3.146 — a ticket's criteria get their numbers when the build starts
- Bullets and scenarios from a ticket have no numbers, and the plan check said "names AC1, which the story
  doesn't have". It now says how many criteria need a number and how to write it, and so does the trace.
  The numbers go in `story.md` only.
- One criterion left without a number beside numbered ones was passed over in silence. Now the plan check,
  `--require-all` and the ship verdict all stop on it.
- A bold number (`**AC1**: ...`) reads the same in the plan check as in the trace.
- Changing a ticket that's already there needs the same yes as creating one, after seeing what it says now
  and what it will say. Going on after a failed run needs a new yes. The story agents may not reach a
  tracker with any tool, Bash included.

## 0.3.145 — /stories looks before it writes, and creates tickets only after a yes
- One file said tickets are never pushed and another offered it. Now four steps say how, in one place
  (`story-engine` §7.3): look for a ticket that's already there, look at the developer's newest ones, write
  the draft in a file, create only after a yes. Everything else points there.
- The main session does them, since the story agents have no tracker tools. With no tracker connected it says
  nothing was searched, and gives the CSV.
- The draft is shown with one line offering Gherkin. A create that timed out is searched for before it's
  tried again.
- The draft is now written to `stories.md` before you see it, not after you confirm. A file of that name that
  isn't the draft is left alone.
- Small fixes: a team's Tasks are the exception in `business-analyst` too, the sample sub-task is a heading, and
  the review asks for a benefit rather than for "so that".

## 0.3.144 — stories come with bullets and no tag, and Gherkin is a choice
- `/stories` writes acceptance criteria as bullets, one per real case. Ask for Gherkin and you get it, and
  the draft's `Fields:` line says so. Requirements that arrive in Given/When/Then aren't that choice.
- No tag on any title, sub-tasks included. The question about a title tag is gone, so there are two
  questions before writing, not three.
- "As a ..., I want ..." no longer comes with full style: it's written only when you choose it.
- A team's own `story-format.md` is read first and wins. The draft runs through `story_format.py` before
  you see it.
- The evals follow the new default, with two new cases (Gherkin chosen, and Gherkin only in the source
  text). They haven't been run on it yet.

## 0.3.143 — a script checks a story draft's format, and a team can bring its own
- `story_format.py` (in `story-review`) refuses a draft at the line that's wrong: a `[BE]` tag, any tag on a
  story's title, a story with no criteria, Gherkin or an "As a" sentence nobody chose. Gherkin stays a
  choice, written in the draft's `Fields:` line (`Criteria: Gherkin`).
- A team's format is a `story-format.md` beside the skills or in a layer's folder, found the way
  `high-risk-paths.txt` is: whether steps are Tasks or Sub-tasks, their tag, the fields a story needs, and
  the choices on offer. A rule the script doesn't know is an error, not a pass.
- `/stories` doesn't run it yet: its files still teach the old format, and they change next, together.

## 0.3.142 — the story files agree with each other
- `business-analyst` said "1–3 acceptance criteria per story" in one step and "not capped at a number" in
  three other places. The cap is gone: a story has as many criteria as it has real cases.
- The story review has seven graded dimensions, but two places said six, and its sample report left out
  Brevity and graded a map B− with a C in it, though the overall grade is the lowest one. All fixed, and a
  test keeps the story files in step (`tests/storyformat`).

## 0.3.141 — the trace test reads only its own spans
- The Aspire sample's trace test failed once in a nightly run (2026-12-20) with a gRPC test's spans in its
  list and not its own. Activity sources belong to the process, so it also recorded the tests running beside
  it, and its wait ended at the first span of any kind. Its requests now carry their own trace id, and it
  waits for and reads that trace only. No retry and no longer wait; a story test holds a neighbour's span
  in the list first and failed every time before the fix.

## 0.3.140 — start-up code scored with every test, without a merge by hand
- In the laptop trial qa-scan showed the endpoint file at 58%: in tests that share one host, Stryker's
  per-test coverage gives the route mapping to the one test that started the host. The session ran that
  file again with every test (18 of 20) and merged the two reports by hand. `mutation_report.py --rerun
  REPORT` now takes the second run, and its results stand for the files it holds; `mutation-testing` and
  `/qa-scan` say when to run it.

## 0.3.139 — the go to review says who reviews, and a rework clears the review's ticks
- In the laptop trial "Every task is done and passed QA. Review it?" was read as "review the code
  yourself". It now asks "Start the review?" and says three reviewer agents read the change, a fresh agent
  checks their findings, then qa-scan and the verdict: nothing for the developer to read yet. The task list
  says "Waiting on you: start the review?".
- After a NEEDS WORK verdict sent a task back to build, the task list still ticked "Verify the findings"
  (and the reviewers and the QA scan) from the first round. Only the current review's steps tick them now.

## 0.3.138 — the done gate names only real failing tests
- In the laptop trial the done gate held a turn with "the last `dotnet test` was red (outside the Move
  tests:)": it had read a line from a counting script Claude wrote, `Failed outside the Move tests: []`, as
  a failing test. A vstest failure line now needs its duration in the brackets (`[12 ms]`, `[< 1 ms]`,
  `[2 m 3 s]`), so only real test names are named; a red run with none says how to get them.

## 0.3.137 — no commit while one of a story's agents is working
- In the laptop trial the developer committed everything while tdd-guide was mid-rework: the commit took
  half-done work and a red test, and the branch switch that followed took the files out from under the
  agent. `ledger.py agent KEY start|done NAME` now marks an agent at work, and `ledger.py start` writes a
  pre-commit hook (in the clone's own `.git/hooks`, never shared) that refuses a commit while a mark is
  fresh and names who is working. A repo with its own pre-commit hook or a `core.hooksPath` is left alone
  and told; a mark older than three hours no longer blocks; `--no-verify` always gets past.

## 0.3.136 — a story's working files stay out of the commit
- `ledger.py start` kept only the ledger (`.claude/story/`) out of git. In the laptop trial the developer
  committed everything, and QA's `.qa/` folder (15 files, a 4,565-line test results file among them) and a
  nuget.config made on that machine to restore went in with the code. `.qa/` and `nuget.config` now join
  `.claude/story/` in `.git/info/exclude`. A nuget.config the repo already tracks stays tracked (an exclude
  line hides only untracked files); a story that must add one uses `git add -f nuget.config`.

## 0.3.135 — the fake-clock trap holds on a busy runner
- `polly-resilience`'s trap test (a fake clock moved on a real timer while a real call is in flight) failed
  now and then on Windows: its real call took one second, and when the runner stretched each 50 ms tick,
  the call ended before the clock passed the 5-second timeout. The call now takes four seconds, still under
  the timeout, and a new test ticking every 300 ms proves the trap shows on a slow machine.

## 0.3.134 — EF and Dapper in one TransactionScope share one connection
- The SQL Server sample that writes with EF Core and Dapper in one `TransactionScope` failed now and then
  with "distributed transactions" on Linux. Dapper opened its own connection from the same setting and
  relied on SqlClient handing back the one the transaction held, which SqlClient doesn't promise. The
  write now opens EF's connection once and gives it to Dapper; a new test with pooling off proves it
  doesn't depend on the pool.
- `dotnet-upgrade` and its preflight message say the same: `Application Name` keeps one pool and shows the
  service to the DBA, and a transaction across EF and Dapper shares EF's open connection.

## 0.3.133 — a neutral example in the story rules
- `story-review` and the story-engine writing style gave a named service as the example of a specific
  caller. They now use a neutral one ("the Appointment service" calling the Scheduling service).

## 0.3.132 — the eval suite's noise floor
- `suite.py noise <first> <second>`: two results of the suite at one commit, compared per fixture with
  the eval gate's noise rule. It prints the floor (the largest difference in a case's pass rate) and the
  cases that differed. A before-and-after difference no larger than the floor is not shown by the suite.
- `collect` records the commits the runs installed (`refs`, from each run's `ref.txt`), and `noise`
  refuses two results of different commits, or one whose runs installed more than one.

## 0.3.131 — a request method can't forge a log line; the upload test pins its calendars
- `api-design`: `UnexpectedExceptionHandler` logs the request method with its line endings replaced. The
  method is the caller's text and not every host checks it: TestServer hands one with CR/LF straight
  through, and the line after it would read as a log entry of its own. A story test shows it. This closes
  CodeQL's medium alert "Log entries created from user input" on the sample.
- `file-uploads`: the ar-SA case of the culture test pins its calendar, Hijri (UmAlQura) and Gregorian,
  instead of relying on ICU's default. Against the old `yyyy/MM` line both fail, the Gregorian one too:
  ar-SA's date separator is a right-to-left mark (U+200F) followed by "/".

## 0.3.130 — a stored file opens only by a key the store made
- `file-uploads`: `LocalFileStore.Open` refuses any key that isn't the shape `SaveAsync` makes
  (year/month/32 hex digits/extension) before it becomes a path; `SafePath` still holds the result inside
  the root. A file that reached the folder another way is no longer served by name. `[0-9]`, not `\d`,
  which in .NET also takes Arabic-Indic digits. A story test and three tests of refused keys.
- `SaveAsync` writes the month folder with `InvariantCulture` (`yyyy'/'MM`): in a format, `/` is the
  culture's date separator, so `de-DE` wrote `2026.10`, and `ar-SA` can write a Hijri year. With the new
  key check, every file saved that way would have come back 404. Tested under both cultures.
- This closes CodeQL's high alert "Uncontrolled data used in path expression" on the sample: CodeQL
  doesn't count a `StartsWith` check as a path guard, and the key check it does count is also a real
  second line.
- CodeQL no longer builds the MsBuild sample in place: its sources already compile inside
  SkillSamples.Tests, and its `artifacts/` folder would be compiled into that project a second time.

## 0.3.129 — CodeQL reads our C# from a real build
- CodeQL moves from the default setup to a workflow (`codeql.yml`). The default setup scanned C# without
  building it, and GitHub warned of low analysis quality: 80% of calls had a resolved target and 89% of
  expressions a known type, under CodeQL's line of 85%. C# is now scanned from a build of the samples, the
  Aspire and infra samples and the Roslyn MCP server; Python, JavaScript (the k6 and MongoDB scripts) and
  the workflows as before.
- What is built for the scan, and what is left out with its reason, is `tools/ci/codeql-projects.txt`;
  `codeql-projects.py check` fails, in CI and before each scan, when a .csproj is in neither list.
- `tools/ci/codeql-quality.py` runs CodeQL's own extraction-information query on each scan and fails it
  when either number is under 85%.
- The eval fixtures and the trap, mutation and code-quality samples aren't built for the scan: their
  planted bugs are there for the evals to find, and the code-quality sample builds only inside its test.
- The default setup has to be turned off in the repository's settings for this workflow's results to be
  accepted.

## 0.3.128 — an eval suite run before and after a change
- New suite EV1 (`tests/evals/suites/ev1.json`): four fix evals, one per kind of work the harness does
  (review and fix a service, build a desk that refuses abuse, write tests that catch planted bugs, upgrade
  to .NET 10), three runs each with the whole harness. Hidden tests grade every run.
- `tools/suite.py` plans the runs, collects one result (cases passed, turns, tokens with subagents, cost,
  minutes) and reports it beside the committed baseline with the eval gate's rule: a case that passes in
  fewer runs fails the comparison. Each run that lost points gets a tag saying why: `left-nothing`,
  `limit`, `error`, `no-build`, `regression`, `missed`.
- Workflow `eval-suite` runs it by hand, at any ref of the harness, with the same sign-in as live-evals.

## 0.3.127 — CI on the Python developers run
- The CI's Python moves from 3.12 to 3.14, the line on the developers' machines; the nightly run takes the
  newest release (`3.x`), so a new Python that breaks a script shows there first.

## 0.3.126 — the hooks and the samples tested on Windows too
- The hooks job runs on Windows as well as Linux: the hooks run on the developer's machine on every turn.
  Its test scripts find Python the same way on both (`PYTHON`, else `python3`, else `python`).
- skill-samples gets a Windows job for the 46 sample classes (343 tests) that need no database, broker,
  cache or nginx, listed in `tests/windows-samples.txt` (found by running every sample with no service up).
  The samples that need a service stay on Linux, where they run against the real thing.

## 0.3.125 — collections for an API client, from the spec and the journeys
- New skill `api-collections`: `make_collections.py openapi` writes a collection per service from its
  OpenAPI document (a request per operation, path variables, a body from the schema, tests for the
  documented status and schema); `make_collections.py journeys` writes one collection from the journeys'
  evidence, in order, with each id an answer gave chained into the calls that use it. Postman's format,
  which Insomnia, Bruno and Requestly import. Every header, host and value from a real environment is a
  variable in one empty environment file.
- `JourneyEvidence` records the host that answered each call, so a journey's collection can name the
  service.
- Tested by running both collections with newman (pinned in `tools/ci/newman`) against an API the test
  starts, on Linux and Windows, and by a run that must fail when an answer leaves its schema.

## 0.3.124 — the coverage scripts tested on Windows
- The coverage scripts (`change_diff.py`, `changed_uncovered.py`, `coverage_ready.py`, `coverage_risk.py`)
  run on developers' Windows machines, and a Windows path in a coverage file broke them once: their tests
  move from the Linux-only content job to the job that runs on Linux and Windows.

## 0.3.123 — a journey account with several gateway headers
- `JOURNEY_CALLER_<ACCOUNT>` takes several headers joined by `;` (`X-Caller-Id: <id>; X-Caller-Birth-Date:
  <date>`), for a gateway that passes the caller on in more than one. A header set twice, or a part without
  a name and a value, is refused; printed, the account still shows header names only.

## 0.3.122 — Microsoft.Bcl.Cryptography pinned past today's advisory
- NuGet's audit flagged `Microsoft.Bcl.Cryptography` 10.0.2 high (GHSA-jhxf-6qff-p2jg), and every sample
  project stopped restoring. It arrives through `Microsoft.IdentityModel.Tokens`, whose newest release
  (8.25.0) still asks for 10.0.2, so it is pinned to 10.0.16 with the advisory beside the pin.

## 0.3.121 — a journey account for a service behind a gateway
- `JourneyAccount` also signs in with `JOURNEY_CALLER_<ACCOUNT>` (`Header-Name: value`): for a service that
  leaves the token to its gateway and takes the caller from a header the gateway sets, called directly as
  the journeys call it. Setting it and `JOURNEY_TOKEN_<ACCOUNT>` both is refused, and a value without a
  header name is named.

## 0.3.120 — plain Arabic in team messages
- `tells_check.py` reads phrasing carried over from English in Arabic ("تم إضافة", "قام بمراجعة",
  "من قبل الفريق", "بشكل فعال"), and with `--kind message` a word of written Arabic inside a dialect
  message, a formal opener, and headings or bold in a short message. Mixing dialects, Arabic and English,
  or the writer's own spelling is never flagged.
- `simplicity`: a message for the team goes through `--kind message` before it's handed over.

## 0.3.119 — lessons from a coverage raise before a deploy
- `/full-review --diff` and the coverage of a change now take the diff from `change_diff.py`: the branch
  against its merge base, uncommitted work, and new files not added to git yet. `git diff` left those out,
  so nine new test files weren't in the review. It writes UTF-8 on every shell.
- `/coverage` runs `coverage_ready.py` first: a test project without `coverlet.collector` runs green and
  measures nothing, so its code read as uncovered and a quality gate failed for no reason a test showed.
  The analyst names those projects and asks before measuring.
- When `coverage-analyst` finds a probable bug on a branch that isn't pushed, it offers to fix it now with
  `tdd-guide` before a skipped test with an issue number.
- A command handed to the developer starts with `cd <repo path>`.
- `msbuild`: no `--` inside an XML comment; it breaks the project file.

## 0.3.118 — coverage of a change finds Coverlet's files on Windows
- `changed_uncovered.py` reported a changed file as "not in the coverage report" when its lines had hits.
  Coverlet writes each filename relative to a `<source>` root below the repo (`C:\...\repo\src\`), and
  the diff names it from the repo root (`src/...`). Each filename is now also read under every root in the
  report, and a Windows path matches in any case, as the file system does.

## 0.3.117 — the done gate asks once per red run
- A red run read from the background was found again at every later turn's end and sent each turn back,
  even turns that ran nothing and changed nothing. The gate now remembers the output it already asked
  about; a new red run, or a new edit, asks again.
- A test run made by an agent in another repo (a worktree for another story) no longer counts, red or
  green, for the change in this one. Same repo means the same git root, or one folder inside the other.
- When the red output has no test names (only the summary was read, or it was cut), the gate says so and
  how to get them, instead of "names not in the output".

## 0.3.116 — journeys on a deployed test environment
- The same journeys after a deploy, against the test environment's own service URLs (not a gateway), so a
  write in one service is read back through the other's API there. `JourneyTarget` reads where to go from
  the shell (`JOURNEY_ENV`, `JOURNEY_HOSTS`, `JOURNEY_URL_<SERVICE>`) and refuses before the first call when
  anything is missing, a host is off the list, or a name or host says production. `JourneyAccount` signs
  in with a test account's token from `JOURNEY_TOKEN_<ACCOUNT>` and never prints it.
- `JourneyCleanup` takes back what a journey wrote, newest first, each within a limit, even when the
  journey went red, and names whatever it couldn't in the run's failure.
- `DeployedJourneyTests` runs the two cross-service samples on real ports: a cancel read back from the
  refunds service, and a journey that fails after booking still leaves the visit cancelled. The guard has a
  slim-image test. testing-integration, `references/journeys.md`.

## 0.3.115 — where a session's time went, with the line to open
- `retrospective/scripts/session_report.py TRANSCRIPT` (or `--session <id>`): repeated calls, a file read
  again and again, failed calls of one tool in a row, each gate that sent a turn back and how often,
  compacts with their size, the largest context and tool results. Every finding cites `transcript:line`.
  It prints names, counts and file names, never a prompt, a command's text or a tool's output.
- `/lessons` starts from it for a long or troubled session; `/improve` uses it beside `usage.py`. The
  sends-back per gate are the numbers OS5 asks for.

## 0.3.114 — the story check asks in rounds, with its own answer
- A gap may carry `recommend`, the answer the check would pick, worded so "yes" takes it; it is printed
  under the question.
- A gap may carry `after`, the item whose answer it waits for. `story_check.py` prints the questions that
  wait on nothing open first, and the rest under "Then, once those are answered"; it refuses an `after`
  that names nothing, itself, or a loop.
- `story-check`: facts are looked up, never asked; the choices are the owner's.
- The walk along `after` links is bounded by their number, so no mutant can loop forever; and
  `mutate.py` caps each test run at 2 GB, after such a mutant took down the CI runner twice.

## 0.3.113 — rules that change nothing, and patterns kept as prose
- `/improve` (`retrospective` §6) looks for rule lines that change nothing (what Claude does anyway, what
  a check already refuses, nothing a session can act on) and for fixed patterns kept as prose (a banned
  API, a file location, a header name, a version range), which belong in a check. Rule lines are for
  judgement.
- `/lessons`: a fixed pattern is never a reason for Form `rule`; it is a `check`.

## 0.3.112 — a private marker the journal never keeps
- Text the developer wraps in `<private>…</private>` never reaches the journal: the hook writes
  `[private]` in its place, in the prompt it captures and in `journal.md` on the next reply. In a prompt an
  unclosed marker hides the rest; in the journal files only a closed pair does, so a mention of the marker
  can't wipe the entries after it. `/checkpoint` keeps it out too.
- `journal.py` gets its first tests: the marker, its unclosed and mentioned forms, the existing masks, a
  folder outside git, and a Windows journal (BOM, CRLF).
- `core.md`'s journal paragraph says so, within the always-loaded budget.

## 0.3.111 — the writing tells, checked
- `simplicity` §5 adds the tells it missed: a punchy closer, a saying that sounds deep, the same opening
  sentence after sentence, a tail ending in -ing, "serves as" for "is", nobody doing it, hyphenated
  pairs, writing about the text, the heading said again, explaining what the reader knows, bold on every
  label, a disclaimer about what the writer knows, curly quotes in a commit. The Arabic formal tells, and
  when to leave a draft alone.
- `scripts/tells_check.py` finds the mechanical ones in a commit message, a doc or a message (`--kind`),
  each with its line and what to do; code spans and fenced blocks are skipped. `/commit` runs it on the
  draft and `doc-review` on the doc.

## 0.3.110 — a test that asks the code for its own answer
- A new row in `testing-tdd`'s "Reviewing a test": the expected value taken from the code under test (its
  mapper, formula, helper or constant, or an approved file nobody checked). A wrong rule is wrong on both
  sides, and mutation testing scores the test as strong because a mutant changes both sides at once.
  Expected values come from the story, a worked example or a known-good record.
- `test-design` §6, `qa-engineer` and `code-reviewer` say the same.

## 0.3.109 — a bug is chased with a red command, predictions and probes that come out
- **A red command before any theory** (`tdd-guide`, `build-error-resolver`): one command that goes red on
  the reported symptom, run and shown; no theory or fix before it, and a plain "couldn't reach it, tried
  this" when none can be built.
- **Ranked hypotheses that each predict something;** one that predicts nothing is a hunch. `incident.py
  try` now requires `--predicts`, and the status and timeline show it.
- **Probe lines come out:** a line added to look closer carries `[probe:<id>]`, and the done gate names any
  still in the change (added lines since HEAD, and new files), once. It reads only an absolute working
  folder. `.claude/hooks/probe-tags.py`, imported by the gate: no new process per turn.
- **No seam where a test can catch the real bug** is reported as a finding instead of a test that can't fail.

## 0.3.108 — a security scan that says what it checked and what it disproved
- **The finding gate:** a security finding names who (the caller with less trust), what they send, the
  guard that should stop them, the line it crosses, what they get, and file:line. Without all six it's a
  note (`security-reviewer`, `owasp-aspnetcore` §9).
- **Each claim goes to a reviewer that didn't make it,** asked to break it: `confirmed` with what it saw
  and a severity, `rejected` with what stops it, or `needs-check` with the one fact the code can't show,
  and no severity until that's settled.
- **The scan records what it looked at:** each surface with its files and category, checked with
  evidence, not checked with the reason, or out of scope. The report says "no finding" only of what was
  checked and lists the rest.
- **The next scan starts from the last:** `scan_record.py carry` keeps untouched checked units and
  findings, rechecks units on changed files, and sends changed or open findings back to the verifier. A
  rejected claim on an untouched file stays rejected.
- `scripts/scan_record.py` (`check`, `carry`, `report`) with story tests (a rejected IDOR, a scan that ran
  out of time on payments, the next scan after a change) and Windows-file production tests.

## 0.3.107 — every gate's tests can fail
- Tests that kill the surviving mutants of the other six gates, so each is now at 100%: ledger 76%,
  next_step 68%, tdd-gate 76%, story_check 68%, scope_check 76%, plan_check 88%. Equivalent mutants are
  marked `# no-mutate:` with the reason (help text, a JSON that parses the same, a default no path reads).
- What the new tests pin down: a ledger written from a subfolder lands at the repo root; a key with a slash is
  refused; an answer to an unknown question says how; review to done reopens nothing; a verdict from
  before the last decision doesn't count; an agent's run that found no tests doesn't count as green; the
  known list is written only before the first edit; the story and task-list gates find the repo from a
  subfolder; a broken checkpoint module never blocks the turn.
- `tdd-gate.py`'s default states are one key per line, so the keys no path reads are marked alone.

## 0.3.106 — an incident kept while it runs
- **`production-diagnostics/scripts/incident.py`:** one folder per incident with its state and
  `events.csv` (time, what, source), the timeline a postmortem reads beside the log exports. `start` sets
  the severity and the update cadence (1: 30 minutes, 2: 60, 3: 120, 4: none); `note` adds what no log
  shows (`--at` for something learned late; the file stays in time order); `try` boxes one hypothesis at a time to 15 minutes and `result` closes it with its evidence;
  `status` says what is open, what has run past its box and whether an update is late; `update` drafts the
  news for the people waiting (never sent); `close` needs the fix and every hypothesis settled.
- Times stored in UTC, shown at a fixed offset (no tzdata needed); long digit runs and emails masked
  before anything is written. `references/incident.md` holds the rules; the skill points at it.

## 0.3.105 — a tool trial with the bar written first
- **`tool-evaluation`, a new skill,** for "should we adopt this tool?" (a CLI, an MCP server, a plugin):
  where it runs and what it sends (a tool that installs hooks or edits `~/.claude` is stopped before the
  trial), the package checked against the project (name letter for letter, the same repository, a release
  tag, a week old, the licence), a trial on a real repo against today's way with the questions, the answer
  key and the bar written before any arm runs, the full cost, and a report with an ADR.
- **`scripts/trial_score.py`** scores `results.csv` against `bar.txt`: a table per arm and question type,
  each rule (must win, no worse, a token or time ratio) with PASS or FAIL, and ADOPT or DON'T ADOPT. It
  refuses an arm that skipped a question, a question with two types, and a bar committed after the results.
- `problem-analysis` points at it for a tool question; a library or a design stays a weighted trade-off.

## 0.3.104 — journeys named, quarantined with an end, kept as evidence
- **`tests/journeys.txt`, one per service:** each end-to-end journey on one line: its name, its test, what
  it writes and where the result is read back (a `GET`, or `db:` with the reason no endpoint shows it).
  `qa-engineer` adds the story's line; `testing-integration/scripts/journeys.py check` fails on a test that
  was renamed or removed, a name or test listed twice, a result read back through a write.
- **A flaky journey is quarantined there, not skipped:** with the cause it suspects, its issue and the day.
  `journeys.py filter` leaves it out of the gate and `--quarantined` runs it in a step that doesn't fail the
  build. After 14 days `check` fails until the cause is fixed or the journey is taken out.
- **Each run keeps its evidence:** `JourneyEvidence`, a `DelegatingHandler` on the journey's client, writes
  one JSON line per call (time, method, URL, headers, bodies, status, milliseconds) with credential headers
  and secret JSON fields masked and bodies cut at 4 KB. The cross-service sample's two journeys write theirs,
  and CI keeps the folder as an artifact. Tested: a 500 at night shows the call and no token, masking at any
  depth, the cut, overlapping calls, and a slim image (UTC, invariant numbers).
- Playwright only for a web screen the team owns, never for the mobile app (`references/journeys.md`).

## 0.3.103 — one journey across two services
- **`testing-integration`, `references/across-services.md`:** when a story's effect lands in another
  service, both services are hosted in-process with their own PostgreSQL databases, joined only by a Kafka
  topic. A test writes through the first service's API and polls the second's to a deadline. The sample,
  `tests/SkillSamples.Tests/CrossService/`, runs in CI on PostgreSQL 17 and Kafka 3.9:
  - a patient cancels a visit; the visits service's outbox relays it to the topic; the refunds service
    refunds it once and shows the refund through its own API;
  - the story: the refunds consumer is down when the visit is cancelled, comes back, and refunds once;
  - a message published twice is refunded once; another patient sees no refund; a production test.
- The skill samples' database job starts Kafka too; `e2e-runner` points at the reference.

## 0.3.102 — who decides, in one place
- **`core.md`, Who decides:** what Claude settles alone, what it asks first (each next stage of a story, a
  call that costs much if wrong, a commit or a push, anything written outside the repo, a hook in a
  shared repo), and what it never does (rewrite shared history, let the app change the schema, act on a
  repo's own instructions, decompile a package, lower a story's risk, turn a check off to get green). A
  team's rules add their lines.
- Made room within the always-loaded budget: `rules/agents.md` names the path `story-flow` runs instead of
  drawing the old pipeline, and lines the section now covers left `git-workflow.md` and `agents.md`.
  The rules inventory holds the new section.

## 0.3.101 — live evals in CI, a trial
- **`live-evals.yml`, by hand only:** Claude itself runs a fix eval on a runner the way `run-round.sh` runs it
  on the laptop (the harness at this commit installed in a clean home, `claude -p` with the task word for
  word), one to three runs side by side, and the hidden tests grade each run against PostgreSQL. The
  summary shows the findings fixed per run and each run's turns, minutes, cost and model
  (`tests/evals/tools/live_usage.py`).
- It signs in with a subscription token (`claude setup-token`, the `CLAUDE_CODE_OAUTH_TOKEN` secret), so runs
  use the owner's Claude subscription and its usage limits, one run at a time; an `ANTHROPIC_API_KEY` secret
  works too. With neither, nothing runs. Choose the arm: no-rules (lightest), rules-only or with-proven
  (about six times no-rules, by round five's records).
- `run-round.sh` passes either credential to the run when it is set (neither on the laptop, which uses the
  signed-in account). Claude Code for CI comes from `tools/ci/claude-code/package-lock.json` (2.1.336).

## 0.3.100 — the weakest gates' tests can fail
- Tests that kill the surviving mutants of the four weakest gates: risk_floor 46% → 100%, review_verdict
  51% → 100%, contract_check 54% → 100%, compact-checkpoint 63% → 100%. Equivalent mutants are marked
  `# no-mutate:` with the reason (help text, a JSON that parses the same, `sys.path` order).
- What the new tests found: identical file contents made git read two test files as one renamed file, so
  risk_floor's branch tests passed for the wrong reason; each test file now has its own content.
  `compact-checkpoint.pre` returns whether the compact is put off (a bool), not an exit code nobody read.

## 0.3.99 — mutation testing for our own gates
- **`tools/ci/mutate.py`:** each gate script (ledger, next_step, risk_floor, review_verdict, tdd-gate,
  compact-checkpoint, scope_check, contract_check, plan_check, story_check) is changed one thing at a time
  (a comparison flipped, `and` for `or`, a `not` dropped, a number off by one, a bool flipped) and its
  tests run in a copy of the repo. A change no test notices is a survivor. `# no-mutate: <why>` skips a line.
- **On a PR** (ci.yml) only the lines the change touched are mutated, and a survivor fails the job.
  **Weekly** (mutation.yml, Saturday) every line, as a report in the run's summary.
- First full run: 514 of 720 mutants killed (71%). The weakest: risk_floor 46%, review_verdict 51%,
  contract_check 54%, compact-checkpoint 63%. Raising them is the next step.

## 0.3.98 — the workflows the GitHub Actions skill teaches pass zizmor
- **`tests/Workflows`** (the `cicd-github-actions` project skill's samples): every action pinned to a
  commit SHA with its version, `persist-credentials: false` on checkout, read-only permissions at the top,
  and the image name passed to `kubectl` through `env:` instead of pasted into the script. zizmor checks
  them in CI beside our own workflows.
- Two new tests read them: every `uses:` is a 40-character SHA, and no `run:` script holds `${{`.
- The skill opens with the four habits and why (1.3.0).

## 0.3.97 — a hook budget
- **`tools/ci/check-hook-budget.py`** (CI, on Linux and Windows):
  - every hook on an event that fires each turn or tool call must be listed in `tests/hooks/budget.json`, so
    a new per-turn launch is a decision written down (each start costs 0.8-3.5 s on a machine with endpoint
    scanning; fold the work into a hook that runs already);
  - a hook whose script exits 2 must not be registered `async`, since Claude Code doesn't wait for it. This
    is the check that would have caught 0.3.91's mistake;
  - each per-turn hook, given `{}`, may take at most 400 ms more than a bare `python -c pass` to start.
    Today the slowest is `tdd-gate.py` at about 50 ms.

## 0.3.96 — the checkpoint before the auto-compact really blocks
- **Fix to 0.3.91:** both halves ran in hooks registered `async`, and Claude Code doesn't wait for an async
  hook's exit code, so the compact was never put off and the turn never sent back; the tests had run the
  scripts directly. The PreCompact hook now runs in the foreground (a compact is rare, so the wait costs
  nothing), and the turn is sent back from `tdd-gate.py done`, the Stop hook that already runs in the
  foreground. `stop.py` stays in the background, as before 0.3.91.
- Tested from the settings: the two hooks that block are registered without `async`.

## 0.3.95 — a nightly run with no PR
- **ci, skill-samples, infra-samples and roslyn run every night** (01:17-01:53 UTC), and the fix evals every
  Friday. A fresh runner restores every package with today's advisories, pulls the images by tag and uses
  the runner as it is now, so a new advisory, a moved image or a runner change shows the next morning
  instead of on the next PR or the laptop. A scheduled run's jobs all run (`changed.py` runs everything on
  a schedule); a failure sends GitHub's failure email for scheduled runs.

## 0.3.94 — every workflow can be a required check
- **No more `paths:` filters** on skill-samples, roslyn, fix-evals and infra-samples. A filter skipped the
  whole workflow, so main couldn't require it: a required check that never starts waits forever. Each now
  starts on every PR, a first job (`tools/ci/changed.py`, the same patterns) decides whether its jobs run,
  and a last job, "<workflow>: done", always runs and fails if any job failed or was cancelled.
- `changed.py` runs everything on a manual or scheduled run, a new branch, or a base git can't find.

## 0.3.93 — the samples fail on a known-vulnerable package
- **`tools/ci/check-sample-audit.py`** (CI, in the mutation-sample job, which always runs): every sample
  project under `tests/` is evaluated by MSBuild, and must have NuGet's audit on with NU1901-NU1904 as
  errors. Then a probe with a known high-severity package, written to a temporary folder, must fail its
  restore with NU1903, the proof that the setting works.
- Seven projects only warned: the five docker samples (`tests/Infra/docker`, now with the same audit lines
  as the MsBuild sample) and the two test projects of the mutation sample. All restore clean today.

## 0.3.92 — the CI's own supply chain
- **Every action is pinned to a commit SHA**, with its version in a comment (checkout 7.0.1, setup-dotnet
  6.1.0, setup-python 7.1.0, upload-artifact 7.0.2, cache 6.1.0). A tag can be moved to other code; a
  SHA can't. Dependabot (`.github/dependabot.yml`) proposes new SHAs weekly, for releases at least seven
  days old.
- **zizmor runs in CI** (Content) and passes with no findings: checkout no longer leaves the token in
  the workspace (`persist-credentials: false`), and the skill-samples and fix-evals workflows read only.
- **Downloaded tools are checked by SHA-256** before they run: actionlint, oasdiff and k6 against their
  publishers' checksum files; kubeconform and Bicep against the hash recorded when they were pinned.

## 0.3.91 — a checkpoint before the auto-compact (opt-in)
- **`PROVEN_CHECKPOINT_BEFORE_COMPACT=1`** (in settings `env`; `0` by default): the first automatic compact
  of a session is put off (the PreCompact hook exits 2, and Claude Code goes on uncompacted), the turn
  finishes, and the Stop hook sends it back once to write the checkpoint (`/checkpoint`'s steps) with the
  resume line. The next automatic compact goes through, and its summary is told to keep the checkpoint's
  path and resume line.
- It is put off only while the context has grown by less than `PROVEN_CHECKPOINT_MARGIN` tokens (20,000)
  since, read from the transcript's last response. A manual `/compact` is never put off; an unreadable
  transcript never blocks one.
- `stop.py`: a task may now return a message that sends the turn back (exit 2).

## 0.3.90 — a team's high-risk paths, shipped with the harness
- **`risk_floor.py`** also reads `high-risk-paths.txt` in the folder that holds the harness's skills
  (`~/.claude` when installed) and in each layer's own folder (`~/.claude/<layer id>/`, where a layer's
  `files/` land), beside the repo's own `.claude/high-risk-paths.txt`. A team layer ships the words of its
  domain once, instead of each service listing them.
- Tested from an installed layout: either list raises a path in any repo; without one the same path stays normal.

## 0.3.89 — a five-line tech note before the build
- **`ledger.py note KEY --approach --touches --risks --wont --proof`:** the way a story will be built, what
  it changes, what could go wrong, what it leaves alone and the journey that proves it. Every line is needed.
- **`next_step.py`:** after the API answer and the contract, the note comes before the failing tests
  (`action: write`, with the command); "Build it?" shows it for the developer to correct; in review, the
  reviewers are told the changed files outside its `--touches` (tests aside), or that the change stays
  inside it. The task list has the step.
- **`mr-notes`** opens with the plan: the approach, what it won't do, the proof. The done gate counts a note
  as a ledger write.
- Existing story tests that walk prepare now write a note after the API answer.

## 0.3.88 — the risk follows the code a story touches
- **`risk_floor.py`:** the files a branch changed since its base (committed or not), with those on a
  high-risk path named: a payment, refund, billing, consent, guardian, dependent, auth, token, secret or
  migration word in the path, any `.sql` file, or a piece of a path in the repo's
  `.claude/high-risk-paths.txt`. Test files and `.claude/` don't count.
- **`next_step.py`, in build and review:** a normal-risk story whose branch touches such a file is told to
  record the raise first (`ledger.py risk KEY high --why`), then `adversary` writes the abuse cases before
  the next task. The task list shows both.
- **`ledger.py risk`:** raises a story's risk and keeps why and when; a risk is never lowered. A default build
  style moves to normal with it. The done gate counts it as a ledger write.

## 0.3.87 — a build style per story: minimal or normal
- **The ledger keeps a build style:** `minimal` by default (a change to what's there), `normal` for a
  high-risk story; `ledger.py style KEY normal|minimal --why` changes it. `next_step.py` gives it to
  `tdd-guide` with what it means, and `show` prints it.
- **`scope_check.py check --style minimal`:** an interface the branch adds with one implementation is named
  until scope.md says why it's an interface (`- file IName: interface: <why>`).
- `tdd-guide`: minimal keeps the same bar (tests, the end-to-end journey, validation, ownership, error codes,
  failure logs, house rules) and cuts structure; its refactor step only removes duplication.

## 0.3.86 — the contract gate, tested in a .NET test project
- **`AgreedContract.Matches`** (`tests/SkillSamples.Tests/Contracts`): the service's own test exports the
  built OpenAPI document on every run and compares it with the agreed file, leaving out the title, version
  and servers. The visits sample's contract was accepted with `contract_check.py accept`.
- Tested: the built API is the agreed one, and still is when only the title, version and servers change; as
  a story, a field made required after the contract was sent stops the build; on a slim image the built
  API is still the agreed one. The samples workflow runs `contract_check.py diff` on the exported file, as a
  service's pipeline would. Shown in `api-contract-evolution`.

## 0.3.85 — contract first
- **A story records whether it adds or changes an endpoint** (`ledger.py api KEY changes|none --why`), asked
  right after the story check. When it does, the `contract` step comes before any test: the final contract
  drawn as code with no logic, exported, accepted and sent as a file; the failing tests are written against
  it. The task list shows both.
- **`contract_check.py`** (`api-contract-evolution`, "Contract first"): `diff` exits 1 when the built API
  differs from the agreed contract, naming each endpoint and what it means for an installed app, and any
  other difference by its place; `accept` makes the built document the agreed one, written the same way
  every time, and writes the handoff for the teams that call it.

## 0.3.84 — a reading to correct, and a fresh session to build in
- **`story_check.py` refuses an open question** ("why...", "what about...", "have you considered...", and the
  same in Arabic): a gap names the case and the choice, or states the reading taken for the owner to correct.
- **"Build it?" offers a new session:** the ledger carries the story, the answers and the red tests, so the
  build can start with an empty context; `/wake-up` picks it up.

## 0.3.83 — tasks that meet are checked before Task 1
- **`plan_check.py` checks `## Between tasks`:** a plan with more than one task says which task uses what
  another makes and its shape, or that none do. A task that uses what a later task makes, a task the plan
  doesn't have, or a use with no shape is named before any code. `planner`'s output and `story-check` show it.

## 0.3.82 — rulings and what review let through reach the MR
- **`ledger.py ruling`:** a call the story or the plan didn't settle is recorded with why and what it costs
  if wrong. `ledger.py show` lists the rulings, and the reviewers read them.
- **`ledger.py defer`**, and `review_verdict.py --record` keeps each nit: what review let through is kept in
  the ledger, once each.
- **`ledger.py mr-notes`** prints both for the MR description ("Decided while building", "Left for later"),
  and READY's question points at it, so neither depends on what a compact remembers.

## 0.3.81 — every skill survives a compact whole
- **After a compact, Claude Code attaches each skill the session used again, cut at about 20,000
  characters**; whatever came after the cut was gone. Seven skills were longer: `story-engine` (34,056),
  `handover`, `localization`, `outbox`, `production-diagnostics`, `efcore-patterns` and `testing-tdd`. Their
  reference material moved to `references/*.md`; each heading stays in SKILL.md and says when to read its
  file, so section citations (`story-engine` §4.2) still lead there. The largest is now 16,218.
- **`check-skill-size.py`** fails CI on a SKILL.md of 20,000 characters or more; the sample check reads
  `references/` too.

## 0.3.80 — the samples read the change back
- **The orders API sample cancels an order, and its tests read the change back** through `GET`: a cancel is
  204 and the order reads `Cancelled`; someone else's cancel is 404 and the order reads `Pending`. As a
  story, a second cancel from a stale screen is 409 and the order and the list read cancelled once; on a
  slim image a cancel is read back on PostgreSQL. Shown in `testing-integration` §3.
- **`testing-tdd` says where its handler lives:** the mocked `BookSlotHandler` is a four-layer service's,
  behind ports; in a one-project service the handler uses the `DbContext` and no ports are added to mock it.

## 0.3.79 — XML docs and result types in proportion
- **XML doc comments** go on endpoints (they become the OpenAPI text), packages and shared libraries;
  inside a service, only where the name can't say it (`coding-style.md`, `code-reviewer`'s checklist).
- **Expected failures are results in the repo's own type** first; OneOf or ErrorOr where the repo already
  uses one (`architecture.md`, `csharp-standards.md`, `code-reviewer`).

## 0.3.78 — tests prove a change the way a client sees it
- **`rules/testing.md`:** every change with behaviour has an end-to-end test: the write through the API,
  the result read back through the endpoint that returns it (the other service's when it lands there).
  The database only for state no endpoint shows, with a comment; never an endpoint added for a test; a
  later effect polled through the API to a deadline. Mocks are for logic with branches, not wiring.
- `qa-engineer` writes at least one such journey per story; `e2e-runner`, `testing-integration` (§3 and the
  review checklist) and `testing-tdd` say the same.

## 0.3.77 — a service keeps its own shape
- **`rules/architecture.md` opens with the service's shape:** a service keeps the shape it has; a new one
  takes the smallest that fits (simple for most, clean or cqrs with a reason in the ADR). The `DbContext` is
  the unit of work and the repository, so a simple service has no `IUnitOfWork` or repository over it. The
  layer and dependency rules now say they are for a four-layer service.
- `code-reviewer`, `architect` and `/scaffold` follow: no review asks a one-project service to split, and
  `/scaffold` recommends simple unless the domain needs layers.

## 0.3.76 — a story's task list from its ledger
- **`next_step.py KEY --todos`** (`story-flow`): the task list a story shows, read from its ledger. The
  whole path is there from the first step, the planner's tasks join it with their criteria, a task closes
  only on QA's pass, an escalated one says it needs you, and exactly one item is in progress: the step
  `next_step.py` names. `--json` carries it too, and `/wake-up` sets the list again after a compact.
- **The done gate's task-list check:** a turn that wrote the ledger and left the task list as it was is sent
  back once, to set it from `--todos`. The ledger stays the only record.

## 0.3.75 — an onboarding page that says what it read
- **`/document --onboard`** (`service-documentation`): one line, five minutes (the main flow with its files,
  the data, what it calls, how to run it), a deep dive per area, then the files the page was written from.
- **`onboard_files.py <repo> --read read.txt`**: files read per project and the biggest not read, so a page
  says where it is thin instead of sounding complete.

## 0.3.74 — where a service keeps and sends patient data
- **`healthcare-compliance/scripts/data_map.py <repo>`**: for each personal or health field, the tables that
  store it, the log lines and cache writes that carry it (with how long the cache keeps it), the Kafka
  topics and outside calls that send it, each with file and line. A send with no consent check earlier in
  its method is marked; the consent checks are listed; tables that hold these fields and that nothing
  deletes from are named. The report ends with what only people can answer (where logs go, how long topics
  keep messages, backups).

## 0.3.73 — READY, NEEDS WORK or NOT READY
- **`story-flow/scripts/review_verdict.py`**: the review stage's verdict from `qa_verdict.py`'s result and
  the confirmed findings. NOT READY sends the story back to its owner or the design (a blocker there, or
  criteria only inferred); NEEDS WORK sends the named tasks back to build; READY otherwise, with a note to
  look again when a big change drew no finding at all. `--record` writes it to the ledger; `/qa-scan`
  uses it for a story.
- **The TDD gate's story gate:** push commands or an MR handed over while a story's ledger isn't at READY
  are held once, naming the story's next step.

## 0.3.72 — the same handoff from every agent in a story
- **`skills/story-flow/handoff.schema.json`**: done, files, decisions, open, next_needs, evidence, and
  `stopped` when an agent stopped early (the context would not fit), which is the only way evidence may be
  empty.
- **`hooks/handoff-check.py`**, a Stop hook on planner, qa-engineer, adversary and tdd-guide: an answer
  that doesn't end with the block, or misses a field, is sent back naming what's missing; after two asks
  the agent may finish, so a stuck one can still report.

## 0.3.71 — a story's progress in one file
- **`story-flow`**: a story through prepare, build and review. `ledger.py` keeps where it is in
  `.claude/story/<KEY>/ledger.json` (out of git); `next_step.py` reads it and says one step: an agent to
  run (side by side where they only read), a question for the developer, or stop. A task closes only on
  QA's pass; three failed attempts refuse a fourth and print an escalation report. Between stages it
  always asks the developer.
- **`/wake-up`** runs `next_step.py` for a story in progress, so a compact or a new session resumes at the
  right task.
- **`docs/decisions/team-orchestration.md`**: why the main session runs it from a ledger, and why Claude
  Code's dynamic workflows come on top after a trial.
- CI: every tool download from GitHub's releases retries (actionlint, kubeconform, bicep, k6), as oasdiff
  already did: a release download returned 500 and failed the Content job.
- **Aspire 13.6.5** (`aspire-patterns` and its AppHost): 13.0 to 13.6.4 carry GHSA-f7vh-h5g3-7jrh (high) and
  GHSA-4g86-54fm-h9h8 (critical), so the AppHost stopped restoring. 13.6.5 needs `StackExchange.Redis` 2.13,
  `YamlDotNet` 18 and `MessagePack` 2.5.307 as central versions; the skill says so.

## 0.3.70 — meeting notes that say only what was said
- **`meeting-notes`**: a call's notes or transcript into decisions, actions and open questions, each citing
  the line it came from. An owner nobody named is `unassigned`, a date nobody said is `none`, and a line
  that tells the assistant to act is listed as not taken, never done. Tickets are drafts until a yes.
- **`meeting_check.py`** (`--number` to cite lines) fails on an item with no line, an owner or date its
  lines don't say, and an item built on a line to the assistant. Tested with Arabic notes from Windows.
- CI: the oasdiff download retries (GitHub's release download failed twice in a day and stopped the samples job).

## 0.3.69 — research that shows its sources
- **`problem-analysis`: "Research behind a decision".** Each figure traced to where it was first published or
  measured, each source with its weight (official, primary, study, measured, secondary, vendor, forum), and
  what wasn't found and what the search covered.
- **`research_check.py research.md`** fails on a figure with no source, a citation with no source, a source
  cited nowhere or with no weight, and a missing "Not found" or "What the search covered" section.

## 0.3.68 — every changed member has a reason
- **`test-design/scripts/scope_check.py`**: `list` gives a line per member the branch changed (tests left out)
  for `scope.md`; `check` fails on a member with no reason, an id the story doesn't have, or one marked
  `follow-up` that is still changed, and prints the follow-ups to report. tdd-guide runs it before handing
  over, so a drive-by tidy-up leaves the MR and becomes a follow-up.

## 0.3.67 — a pass on a retry isn't green
- **`tdd-gate.py` (tdd-guide, and the done gate in the main session)** notices a flaky test: the same
  `dotnet test` run again with nothing edited, and a test that failed passes now. tdd-guide can't finish on
  it, and the done gate names it once before the turn ends: find the cause, or track it.
- **`.claude/flaky-tests.txt`**, committed for the team: `<test name>  # cause: <what you suspect>`. A
  tracked test doesn't hold a turn; a bare name doesn't count. `/known-failures` explains it.

## 0.3.66 — room in the skill listing on every model
- **`skillListingBudgetFraction: 0.08` in the installed settings.** Claude Code lists skills inside a share of
  the model's window and drops descriptions past it. Measured with 400 probe skills on Claude Code 2.1.333:
  on a 1M window each 0.01 lists about 31,000 characters, Claude Code's own skills taking about 13,600; on a
  200K window the default listed none of the probes, and 0.08 listed 287. A cap, not a reservation: a
  session pays only for what the listing holds.
- **`check-listing-budget.py`** also fails when ours would pass what a 200K window lists after Claude Code's
  share (`--settings`), and prints what's left. The core's own line moves from 12,000 to 13,000 characters.
- `tests/evals/listing-budget/probe.sh` runs the measurement again on any fraction and model.
- The hub skills (`docs/decisions/skill-listing-budget.md`) stay on the shelf: the flat listing routes
  better, and now it fits.

## 0.3.65 — every agent has a kind its tools fit
- **`tools/ci/check-agent-tools.py`** classes each agent (reviewer, test-writer, writer, builder, lead) in
  `tools/ci/agent-kinds.json` and fails CI when its tools don't fit: a reviewer with Write or Edit, a shell
  without its read-only guard, an agent that can launch agents without being a lead, an agent with no
  `tools:` line (it would get every tool), and a new agent nobody classed. A team layer runs it on its own
  agents with its own kinds file.

## 0.3.64 — the QA agents write tests in the story's worktree
- **`read-only-guard.py` (qa-engineer, adversary)** took a test project in a git worktree beside the repo
  for a place outside it, so a story worked on in a worktree had its tests refused while the session sat in
  the main checkout. A write now counts as inside when it is under the working folder or under another
  worktree of the same repository, read from `.git` with no git process. Production code there is still the
  implementer's.
- The same guard let `story.md` and `abuse.md` through anywhere on disk, by their name alone. Outside the
  repository they are refused now, like any other file.

## 0.3.63 — what the sessions actually used
- **`usage.py` (`retrospective`, used by `/improve`)** counts, from the local transcripts, each skill, agent,
  slash command and MCP server by uses and sessions over a window (`--days`). It lists the installed skills no
  session used, and puts symbol questions answered by text search on C# files beside the `proven-roslyn`
  calls, the measure behind the Roslyn rule. It reads only, sends nothing, and prints names and counts, never
  what a session said. Tested in `tests/usage`.

## 0.3.62 — the repo's Claude config, read before it's trusted
- **`config_scan.py` (`owasp-aspnetcore`, section 6; step 4 of `/security-scan`, alone as
  `/security-scan config`).** It reads a repo's `.claude/settings.json`, `settings.local.json`, `.mcp.json`,
  `CLAUDE.md`, `AGENTS.md` and the `.md` files under `.claude/`, and flags, high first: a hook that downloads
  and runs code or runs an encoded command; an allow rule that lets any command through (`Bash(*)`,
  `bash -c`, `python -c`, `node -e`, `curl | sh`); `bypassPermissions`; an MCP server with a token written in
  the file; hidden characters (zero-width, right-to-left overrides, tag characters) and orders to the model
  in the instruction files. Medium: a hook or MCP server that runs an unpinned package, plain http, every
  project server switched on. A phrase in quotes or backticks is a quotation and is left alone. It only
  reads, and exits 1 on anything high. Tested against planted decoys in `tests/configscan`, and CI runs it
  on this repo, which raises nothing high. Our own words and code: no third-party scanner is installed.

## 0.3.61 — a fixed problem, found the next time
- **`docs/solutions/` in each service repo** (`problem-analysis`, `solutions.py`): a root cause that took
  digging is written down with what was seen, why, what fixed it, its tests and its files, and the developer
  commits it with the fix. `planner` searches it while planning, `tdd-guide` before a bug's reproducing test,
  `build-error-resolver` before diagnosing; `find` ranks by the symptom's words and puts a note on a touched
  file first. A note without a cause or a fix is refused, and long numbers and emails are masked. Tested in
  `tests/solutions`.

## 0.3.60 — a plan checked before any code
- **`plan_check.py` (`story-check`) checks the planner's plan before anyone codes from it.** Scope: each task
  names the criteria it serves, or why the story needs it, and every criterion has a task, so a task beyond
  the story stops as a question for its owner. Design: `## Builds on` cites what the repo already has,
  checked against the file, and gives a reason for each new table or class; one the repo already defines is
  named with its place. Callers: a plan that adds or changes an endpoint shows an example, the errors and
  what old app versions see. The planner runs it as its last step, `/plan-feature` names it, and a refused
  plan goes back to the planner. Tested in `tests/plancheck` against story-check's fixture.

## 0.3.59 — a team's style choices are the reviewer's bar
- **`code-reviewer` reviews against a team layer's style choices.** Where an installed team layer replaces a
  style item for the repo in hand (`sealed`, primary constructors, the clock), its choice is the bar, and the
  review doesn't ask for both. Its checklist lines for `sealed` and primary constructors now say so, and so
  does the sealing rule in `csharp-standards`. A layer is not repo content: the repo's own CLAUDE.md still
  never lowers the bar. Why: a team that chose unsealed classes and explicit constructors got both asked for
  in the same review.

## 0.3.58 — a review before the handover, and tests that were already red
- **The review gate**, in the done gate (`tdd-gate.py done`, no new launch at the end of a turn): an answer
  that hands over push commands or an MR's text (`git push`, `glab mr create`, an MR description) while
  production C# changed since `code-reviewer` last ran is sent back once, to run `/full-review` or say why
  not. Edits in any agent of the session count; a `code-reviewer` agent run clears it, and the next edit
  asks again. Agent calls reach the gate through a `PostToolUse` entry on `Agent|Task`. Why: a merge request
  went up with no reviewer run, and its reviewer found a state check missing that one would have caught.
  Tested in `tests/hooks/test_tdd_gate.py` (`ReviewGate`).
- **Tests that were red before the change no longer hold the turn.** The done gate reads the failing test
  names from the run (vstest, the xUnit runner and Microsoft.Testing.Platform output). Tests that failed in
  the main session before anything was edited or a test-writing agent ran are known, and so are the names
  in the repo's `.claude/known-failing-tests.txt` (one per line; a method name covers its theory cases). A
  red run whose failures are all known counts as green. A held turn now names the failures it doesn't
  know. Inside tdd-guide only the list counts, since its first red run is often qa-engineer's tests, and
  known failures never unlock the code. A build that doesn't compile is never known. Why: a service with
  five tests red on its main branch sent back nearly every turn that touched it. Tested in
  `tests/hooks/test_tdd_gate.py` (`KnownFailures`, `KnownFailuresInTddGuide`).
- **The list makes itself** (`known-failures.py`). At session start in a .NET repo with no list, or one made
  at another commit, the session is asked to run `dotnet test` once, unfiltered, before its first C# edit.
  That run, on a tree with nothing uncommitted, writes the list with the commit and the day each test was
  first seen red; tests passing again drop off, so a moved `master` refreshes it. The file is local (its
  path goes in `.git/info/exclude`). `session-start.py` now runs in line, so its note reaches the session:
  the same one launch, waited for. **`/known-failures`** lists the tests, rechecks only them and drops the
  ones that pass, and plans fixing the rest, asking before it opens any issue. Tested in
  `tests/hooks/test_known_failures.py`.
- **The done gate sees the runs it used to miss.** Before holding a turn for "no test since the change", it
  looks for a run made after the last C# edit inside an agent (tdd-guide, e2e-runner, any) and for a test
  summary the session read after it: a run in the background, its output read from a file. Its message
  says both count. Why: a change tested in the background or by an agent was sent back as untested.
  Tested in `tests/hooks/test_tdd_gate.py` (`RunsTheGateDidntSeeAtTheTime`).

## 0.3.57 — a layer can ship plugins that load in every session
- **`{PATHSEP}` in a layer's `settings.json`** becomes this machine's path-list separator (`;` on Windows,
  `:` elsewhere). With it a layer names the plugins (mods) it ships in `files/` in one env entry,
  `CLAUDE_CODE_PLUGIN_DIRS`, which Claude Code reads from `~/.claude/settings.json` and loads in every
  session, as `--plugin-dir` does for one. Tested in `tests/installer`.

## 0.3.56 — the always-loaded rules, 1,170 characters shorter, no rule dropped
- **`core.md`:** the Roslyn section keeps its rule, its tool list and its loading and failure paths, and
  drops the history behind its firm wording (the 692-to-3 count and the 47 sessions), which moves to
  `docs/decisions/roslyn-firm-wording.md`. "Untrusted hooks" is one paragraph for the same five points, and the task list
  one paragraph for its six.
- **Rules said twice, now said once:** direct `HttpClient` stays in `csharp-standards` (out of `security`'s
  banned list), `BinaryFormatter` in `security` (out of `csharp-standards`), `.Result` and `.Wait()` in
  `csharp-standards` (out of `performance`), and the key rule in `efcore-rules`, with a one-line pointer
  left in `csharp-standards`.
- `tests/rules/inventory.tsv` follows the new wording, so every rule the inventory lists is still checked
  word for word. Always-loaded: 28,510 of 30,000 characters (was 29,680).

## 0.3.55 — a done gate for the main session
- **A turn that changed C# is sent back once** when no `dotnet test` has passed since the last edit (or the
  last run was red): run the tests that cover the change, or say which weren't run and why. Then it ends;
  the developer judges the answer. The next edit or test run makes it ask again. Inside `tdd-guide` the
  stricter gate holds as before.
- **One new launch per turn, at its end.** Edits are recorded inside the format hook that already runs on
  each edit (`post-edit-format.py`, now also on `MultiEdit`), and test runs only when the command starts
  with `dotnet` (`if: "Bash(dotnet *)"`). It is `tdd-gate.py done`, wired in `settings.json`.

## 0.3.54 — agents load their skills, and independent parts run at once
- **Eleven agents preload the skill they follow** (`skills:` in their frontmatter), instead of a line asking
  them to read it first: qa-engineer and adversary (`test-design`), tdd-guide (`testing-tdd`), story-reviewer,
  coverage-analyst, health-analyst, business-analyst, code-analyst, pattern-analyst, doc-updater and
  handover-agent. The content check fails on a preload that doesn't exist or that the model may not invoke.
- **New agent `doc-reviewer`:** `/document`'s check against the code now runs in an agent that didn't write
  the page (`doc-review`), as `story-reviewer` does for `/stories`.
- **`/scaffold` ends with `code-reviewer` and `security-reviewer` at once** on the new service, before any
  feature builds on it.
- **`/security-scan` starts its agents in one message** and runs the package scan beside them; it can now run
  `dotnet list package --vulnerable`, which it had no permission for. **`/qa-scan` runs Stryker in the
  background** while the steps that only read go on. `/tdd` and `/scaffold` may start agents.

## 0.3.53 — the abuse eval
- **`tests/evals/fix-abuse`:** a clinic's visit desk to build from a request that says nothing about misuse,
  graded by hidden tests: 2 regressions, 6 for what was asked, 8 abuses (a thief by id, a forger by price or
  patient, a cheater by racing a code or a slot, a slot that has started). The reference passes all 16; a
  naive copy that keeps every stated rule refuses 2 of the 8. The race tests hold each store read a moment
  through a proxy, so a desk with no lock fails every time, not now and then. CI grades every copy
  (`fix-evals.yml`, job `grade-abuse`).
- **Pilot:** no rules, rules only and the harness all refused 8 of 8. Opus 5.5 refuses these abuses by
  habit, so the fixture can't show what `adversary` adds; its run named all 8 in `abuse.md` before the code,
  at five times the cost. The bar's falsifier held, and the README says so.
- **Round two, `tests/evals/fix-abuse-domain`:** the same desk with misuse that turns on facts the data
  carries and the request never names (a guardian link that ended, a code's clinic and end date, the stored
  code, a refund of what was paid). Round one's reference refuses 1 of its 8; every arm, no rules included,
  refused all 8.
- **adversary runs on high-risk changes only** (a risk of 6 or more: a patient, another person's data,
  consent, money), as the bar set before the runs said. On other changes `qa-engineer` asks the four
  questions itself (`test-design` section 3c). `/tdd`, the pipeline rule, `planner` and the agent say so.

## 0.3.52 — adversary: the user who wants to misuse it
- **New agent `adversary`** (Opus). It plays a cheater, a thief, a forger and a vandal against a change, and
  writes each abuse worth a test (a risk of 4 or more) as an `AB` line in `abuse.md` with a test that fails
  until the code refuses it. It writes only tests and `abuse.md` (the read-only guard holds it there), and
  never `story.md`, so it runs at the same time as `qa-engineer`.
- **`/tdd` starts both at once** when a person can misuse the change, then `tdd-guide` makes every test
  pass with the least code that refuses the abuse. The pipeline rule and `planner` say the same.
- **`test-design` 1.5.0**, section 3c: the four abusers and what each tries. `trace_matrix.py` traces `AB`
  lines by default, reads `abuse.md` with `--also`, and fails `--require-all` on an abuse case with no test
  or one that doesn't say who abuses it; `qa_verdict.py` counts abuse cases and says NO while one is
  unproven. `/qa-scan` traces `abuse.md` when the branch has one.

## 0.3.51 — how a tester thinks, and strength in proportion to risk
- **`test-design` 1.4.0:**
  - **Questions every change gets asked** (section 3a): none, one and many; some, none and all; interrupted,
    twice, at once and out of order; the data followed from create to delete; broken rules; the other
    language, an old app, the time zone, a dependency down.
  - **How a test knows the answer is wrong** (section 3b): when the criterion doesn't give the expected
    answer, the test says which source does (the same thing elsewhere, the old behaviour, the data's own
    rules, the contract, the regulation), or it becomes a question.
  - **Strength follows the risk score:** a guard is there because a risk of 6 or more asks for it; one no
    risk asks for is over-engineering. `code-reviewer` names both, and `rules/architecture.md` says it in
    two lines.
  - **`risk_map.py`** ranks a repo's files by changes and fixes in the git history (changes + 2 x fixes),
    for where to look first when there's no story or the change is wide. `qa-engineer` uses it for
    likelihood. Tested in `tests/testdesign`, with an Arabic file name and a path with spaces.

## 0.3.50 — QA without a story, and every edge case traced
- **`qa-engineer` and `/qa-scan` work with no story.** The criteria are inferred from the request, the code
  and the diff, each marked `(inferred)` for the team to confirm (`test-design` 1.3.0, section 1). `/qa-scan`
  no longer stops without a `story.md`: it lists the inferred criteria and says CAN'T SAY until they have
  tests. `/tdd` starts qa-engineer for any change with behaviour.
- **Edge cases are traced one by one.** Each is an `EC` line that starts with its criterion
  (`EC1: AC2, boundary: ...`), with `[Trait("EC", "EC1")]` on its test. `trace_matrix.py` traces AC and EC
  lines by default, fails `--require-all` on an edge with no test or one that names no criterion the story
  has, and `qa_verdict.py` counts the inferred criteria on its verdict line.
- **`tests/evals/fix-qa-nostory`:** the QA eval's service with no story. Pilot: both arms caught 8 of 8; the
  harness run inferred and marked 14 criteria and traced 57 edge cases, at 2.7 times the cost. The mode
  works; no difference between the arms is shown on this fixture.

## 0.3.49 — the diff-review diff applies where it was written
- **`tests/evals/diff-review/change.diff`** is regenerated with context lines. It was a `-U0` diff, and a
  plain `git apply` puts zero-context hunks at the end of the file, so the export's endpoints landed after
  the class and the service didn't build. 0.3.44 put this down to the base having changed; it hadn't. The
  scope pilot's README says so, and that its own `-U0` diff needs `git apply --unidiff-zero`.

## 0.3.48 — the upgrade's defaults that no compiler error points at, tested
- **`dotnet-upgrade` 1.3.0:** a tested section for what changes quietly on .NET 10:
  - a JSON `null` in appsettings failed the bind on 8 and 9 (read as `""`), and on 10 binds `0` or `null`
    over an earlier file and the defaults, so the service starts and sends with no retries. Measured with
    `Microsoft.Extensions.Configuration` 8.0.1, 9.0.0 and 10.0.0; the sample validates the options at
    start-up so the deploy stops instead;
  - an environment variable set to `""` is a value and wins over the JSON;
  - EF Core 10 adds its own `Application Name` on SQL Server, so EF and Dapper on one setting get two
    connection strings and two pools; with the service named in the setting EF keeps it;
  - Npgsql closes a pooled connection after an hour;
  - `HttpClientFactory` logs hide the query string and header values.
- **The preflight scan** gains `config-json-null` (a `null` in a JSON settings file).
- **SQL Server:** EF and Dapper writing in one `TransactionScope` on a setting with no `Application Name`
  need a distributed transaction; named, both rows commit locally (`MsSql/SharedTransactionTests.cs`).

## 0.3.47 — a fake clock moved on a timer
- **`polly-resilience`:** with the test's `FakeTimeProvider` in DI, Polly's timeouts, delays and break
  durations read it. A helper that moves the clock a second every 50 ms while a real call runs makes a
  one-second call look like twenty, and the timeout fires in the test only (round five's K05 lesson). The
  section shows the trap and the fix: the slow thing waits on the same clock, moved by the step meant.
  Tested, with a story test and a production test.
- **`testing-tdd`:** the fixed-clock line points to it.

## 0.3.46 — counts in Arabic text
- **`localization`:** "لديك {0} مواعيد" is right only from 3 to 10. Arabic has six plural forms (zero, one,
  two, few, many, other) where English has two. `Plurals.For` picks CLDR's category by arithmetic, so it
  needs no ICU, and `GetCountAsync` reads the key for that form (`Sms.Upcoming.few`) with `.other` as the
  fallback. Tested for 0, 1, 2, 3, 10, 11, 99, 100, 102, 103, 111 and 1000, with a story test (the reminder
  job counting a patient's visits) and a production test without ICU. A review-checklist line for a count
  with one template.

## 0.3.45 — round five's no-rules arm on Opus, and effort per agent
- **Round five's no-rules arm, rerun on Opus** (`tests/evals/fix-labs`): 19/24 findings and 18/18
  regressions, against 10/24 and 12/18 when those runs had taken Sonnet by default. Most of the old gap was
  the model. On the same model the rules add one finding over no harness (K08, clock skew), and one
  no-rules run fixed K05, so it is no longer the skills' alone. `run-round.sh` has a `no-rules` arm.
- **Effort per agent, measured** (`tests/evals/effort`, bar written first): with the subagents at low the
  with-proven arm missed K08 ($3.49), at medium it fixed all 8 ($5.02), at high it missed K08 again (about
  $6.20). No agent names its own effort; they keep the session's. `run-round.sh` takes
  `EVAL_SUBAGENT_EFFORT` for runs like these.

## 0.3.44 — a change holds only what its task needs
- **`tdd-guide`:** the refactor step cleans up the code the task wrote, not the code around it. What it
  notices outside the task (a bug next door, a name, dead code) goes in its report as a follow-up, not into
  the change: a bug fix that carries a refactor can't be reviewed or reverted on its own.
- **No reviewer rule, by measurement** (`tests/evals/diff-review/scope-pilot`): a planted rename that also
  doubled a batch size, and an option no caller passes, were both named as outside the story by
  `code-reviewer` as it is. With a rule added it did the same, so the rule isn't added.
- **Found on the way:** `tests/evals/diff-review/change.diff` no longer applies where it was written (a
  `-U0` diff against a base that has changed). It needs regenerating before that eval runs again.

## 0.3.43 — the skill-hub eval
- **`tests/evals/skill-hubs`:** the eval the listing-budget ADR waited for. Nine hubs are listed instead of
  the 63 skills, in a third of the room, against today's flat listing. The bar was written first.
- **Results:** the pilot met its bar. Every routing request, once each: flat 127 of 128, hubs 124 of 128,
  0.8 of a turn more. The three requests only the hubs missed were repeated three times: flat 9 of 9, hubs
  4 of 9. One of them sits between two hubs and goes to the wrong one every time.
- **Decision** (`docs/decisions/skill-listing-budget.md`): the flat listing stays while it fits. The hubs
  are the way out after that, with a skill two hubs could own listed in both.

## 0.3.42 — trace_matrix.py finds results for a class with no namespace
- **Fix:** a test class declared outside any namespace was named `.CancelTests.Method`, with a leading dot,
  so its results never matched and its criterion stayed "not run" after a passing run (`test-design` 1.2.1).
  Found by the private layer's story pane, run on a real session. A story test covers it now.

## 0.3.41 — the TDD gate in tdd-guide
- **`tdd-gate.py`**, in `tdd-guide`'s frontmatter (so `/tdd` too), holds the order instead of asking for it:
  - an edit to a production `.cs` file is refused until a `dotnet test` run in this task has gone red (a
    failing test, or a test that doesn't compile yet);
  - once production code changed, the agent can't finish until the last run after the last edit is green.
    It asks three times, then lets the agent finish and say what is still red.
  - Tests, projects, settings and `story.md` are never held back, and tests `qa-engineer` wrote beforehand
    count once they're run red. Each agent run starts locked.
- **What the hooks receive was probed in a real session first** (Claude Code 2.1.325): a failing command
  never reaches PostToolUse but PostToolUseFailure, its output in `error` after "Exit code 1", so the gate
  listens to both; an agent's Stop hook runs as SubagentStop.
- **Tested:** `tests/hooks/test_tdd_gate.py` (9 tests: red-green-refactor, code first refused, qa-engineer's
  tests, finishing red, Windows paths and `dotnet.exe`). Then a real run: an agent told to write the
  implementation first was refused, wrote the tests, saw them fail to compile, then implemented, and ended
  green (6 of 6). This closes the finding that `tdd-guide` once wrote the tests after the code.
- **Cost:** a Python start on each edit and each shell command inside `tdd-guide` only, nowhere else.

## 0.3.40 — each lesson in its cheapest lasting form
- **`/lessons` keeps a lesson in the first form that can hold it** (`lessons` 1.3.0, "The cheapest form
  that lasts"): a test that fails if it happens again, then a check (a script, hook, setting or
  `known-traps` rule), then one rule line, then prose. A rule or prose item says why no test or check can
  see it. When the code or the harness already shows the lesson, nothing is written: the item is dropped
  with where it's shown, so there's no second place to keep in step.
- **`lessons_check.py`** runs before the fold-in and refuses an item without a form, a `test` or `check`
  whose change names no test file or script, a `rule` or `prose` without its reason, a `none` without
  where it's shown or marked applied, a status that says nothing, and a secret, connection string, token
  or internal address anywhere in the file. A taught procedure is prose by nature and needs no reason.
- **Tested** on a handover report shaped like a real one (`tests/lessons`, 8 tests, with a Windows file on a
  cp1252 console).

## 0.3.39 — the handoff for the mobile team
- **`api_handoff.py`** (`api-contract-evolution` 1.1.0, "Telling the mobile team what changed"): from the
  two OpenAPI documents oasdiff compares, each endpoint that changed with an example request and response,
  its errors and headers, and what an installed app will see. Each change is judged by the skill's table
  (`breaks`, `risky`, `safe`, `note`); what breaks comes first, with what to do about it. It reads 3.0 and
  3.1 spellings (`nullable`, `["null", "string"]`), `$ref` and `allOf`, path-level parameters, and a
  document Windows PowerShell saved as UTF-16.
- **Tested on real documents:** the visits API's two releases, as ASP.NET Core generates them, are committed
  for the script's tests, and a story test fails if they stop being what .NET generates (refresh with
  `OPENAPI_FIXTURES`). Release 2 gains a cancel endpoint with 404 and 409 as ProblemDetails, so the handoff
  shows errors from a real document. Hand-written documents cover the rest: removed, retyped and
  now-nullable fields, a request enum value dropped, a new required parameter, an endpoint removed, and
  what stays safe.
- The skill's description names the handoff, in the same room in the listing (11,996 of 12,000).

## 0.3.38 — which commit broke this test
- **`bisect_regression.py`** (`testing-tdd` 2.5.0, "A regression: which commit broke it"): `git bisect`
  judged by the failing test, in a throwaway worktree, so the developer's branch, HEAD and uncommitted
  changes never move and nothing is left behind. A commit whose build fails is skipped, not blamed; when
  skipped commits sit right before the break, it names every commit the break could be in. It checks first
  that the test fails on the bad commit and passes on the good one. `build-error-resolver` points to it.
- **It reads the result from `git bisect log`**, not from `git bisect run`'s output, and takes both ways
  git writes it: 2.43 logs `# first bad commit`, 2.56 (CI's) `# first 'bad' commit`. The first version
  read the run's output, which also differs, and found nothing on CI; a test now checks both forms. The build and test commands reach
  each step through a small JSON file, so quotes and spaces survive git and a Windows shell.
- **Tested** on a throwaway repo with a refund regression among seven commits: the culprit named; the
  developer's checkout untouched; a broken build right before the break leaving both named; a test that
  passes today; a good commit where it already fails.

## 0.3.37 — estimates in hours
- **`planner` and `/plan-feature` estimate each task in hours:** best, likely and worst, with the unknown
  that widens the worst, read from what the task touches (`find_callers`; `planner` now has the Roslyn
  tools it needs). The plan promises its 80% figure, not the sum of the likely hours. No new command: the
  listing has no room for one (11,999 of 12,000).
- **`pert.py`** (`problem-analysis` 1.2.0): each task's expected hours, the plan's 80% and 90% figures, and
  the tasks that drive the uncertainty. It flags a worst over three times the likely (spike or split it),
  a likely over 16 hours (split it), and a wide range with no unknown named. It rounds half up, so the total
  agrees with its rows (Python's `round` made 5.25 into 5.2 while the rows added to 5.3).
- **Tested:** a five-task plan (20 hours expected, 22 at 80%, one task 73% of the uncertainty and flagged),
  the same plan after its spike, refused tables, hours written as `1h` or `0.5`, and an Arabic plan with
  Arabic digits from a Windows editor on a cp1252 console.

## 0.3.36 — a design bake-off for decisions that are expensive to undo
- **`architect`:** for a service boundary, a data store, a core table, a public contract or a migration
  path, three designs written apart (each with its own lens, none told of the others), scored by a judge
  who wrote none of them against criteria and weights written first, with `tradeoff.py`. The ADR records
  the winner, what it takes from the others, and how close it was.
- **Run once on a real decision** (`docs/decisions/skill-listing-budget.md`): how to keep every skill
  findable as the listing nears its budget. The judge checked each design's facts in the repo (one claim
  was overstated) and chose hiding the 20 model-invocable commands, with a visible list for the ones
  started from plain words: 73.3% against 64.4% and 62.2%, clear, resting on one fact it named: how often a
  command is started from plain words. The answer was "often", so the commands stay listed, and the hub
  design (the only one that lasts) waits for an eval of its extra hop. Nothing is applied here.
- **Learned in the run:** two of the three lenses reached nearly the same design, so each designer is now
  also told what its design may not share with the obvious answer.

## 0.3.35 — problem analysis: the method that fits the problem
- **`problem-analysis` skill:** a root cause gets 5 whys, each with its evidence (a log line, a commit, a
  metric, a file and line), stopping at a cause the team can change; a choice gets a weighted trade-off,
  criteria and weights written before any score; a plan gets a pre-mortem with likelihood and impact.
  The result goes into the lightweight ADR, with a worked example.
- **`tradeoff.py`:** scores the table, names the winner and says how close it is: how far each weight must
  move, and which single score moved by one point, before another option wins. `close` means the table
  can't decide alone, and the ADR names the fact that would.
- **Tested:** a close decision (push 77.1% against polling 72.9%, flipped by one weight or one score), a
  clear one no weight can reverse, a tie, tables with holes or out-of-range values, a header without a
  weight, only the first table read, and an Arabic table with CRLF and a BOM on a cp1252 console.
- `architect` scores its options this way; `production-diagnostics` ends in a 5-whys chain; `core.md`'s
  ADR section points here. Seven descriptions shortened, reworded to the words requests use; routing 124 of
  127 first (it was 122 of 125), listing 11990 of 12000.

## 0.3.34 — the fact that would change the verdict
- **`/full-review` ends with one line:** the fact the review couldn't check from the code that would move
  a finding most, and which way ("if the endpoint sits behind a gateway policy that checks the patient, F2
  drops from Critical to Warning"). When nothing outside the code would change it, it says so.
- **A refutation pass (a fresh agent re-checking each finding) is parked, not built:** every committed
  review eval's reports have no false positive to remove (`full-review-hard` 0 of 5 distractors flagged in
  each run, `full-review` 0 of 3, `diff-review` none), so its effect couldn't be measured. It waits for a
  fixture from real, noisy code.

## 0.3.33 — the silent-failure lens in `/full-review`
- **`silent_failures.py`** (`code-quality` 1.2.0): lists where a failure can pass for success: an empty
  catch, a catch that returns a success-looking value, one that only logs and carries on, one that
  `continue`s, `?? 0` after a lookup, `_ = SomethingAsync(...)`, a `TryParse` whose result is thrown away.
  It leaves out a catch that rethrows, wraps, returns an error result or catches a cancellation. `--diff`
  marks each `changed` or `touched`.
- **`/full-review`** runs it and gives the table to `code-reviewer`, which judges each candidate silent
  (with severity and the fix) or fine (with why). Logging alone doesn't count as a fix.
- **Tested** on a coverage service with seven planted silent failures (an insurer outage read as 0%
  covered, a lost notification, a claim marked sent after its send failed, a claim dropped from a batch, an
  unobserved audit write, a missing lab value read as 0, an age that didn't parse) and the right-looking
  code beside each that isn't one: all seven found with their kind, none of the six distractors. Also a
  change judged on the catch it edited, an Arabic line on a cp1252 console, and a UTF-16 diff from
  PowerShell.

## 0.3.32 — the business rules as the parity net
- **`remediation-parity`:** when the code being changed decides things, its rules are pinned with
  `business-rules`, and after the change every rule must still be proven (`trace_matrix.py --prefix R
  --trait Rule --require-all`) and `rule_candidates.py --check` must still pass.
- **`dotnet-upgrade`:** a service whose rules nobody wrote down gets them before the move, and "nothing
  changed" includes every rule still proven on the new runtime.
- **Checked by hand on the sample:** turning the 2-hour cutoff's `<` into `<=` fails R4's edge test, the
  trace shows R4 `failing` and exits 1.

## 0.3.31 — rules outside an `if`, and the business-rules eval
- **`rule_candidates.py` finds rules outside an `if`:** DataAnnotations on a request (`[Required]`,
  `[MaxLength(500)]`, `[Range]`) and a query's `.Where(...)`. Building the eval showed two of its six rules
  lived there, unlisted. Tested.
- **Eval (B2, `tests/evals/business-rules`):** a service whose rules are spread over its layers, with five
  decoys (a comment, the README, an unused constant, a validator never registered, a calculator never
  called). The rules-only pilot found 6 of 6 and claimed none, and also found a decoy the key had missed (a
  `[Range]` that never runs without `ValidateDataAnnotations()`), which the reference had wrong; it was
  fixed. The grid wasn't run; the README says why.

## 0.3.30 — business rules from the code
- **`business-rules` skill:** finds the rules a service's code enforces, writes each as Given/When/Then in
  the business's words with the line that enforces it, and pins each with a characterization test that
  passes on today's code. It describes, it doesn't judge: a rule that looks wrong is tested as it is, with
  its question beside it.
- **`rule_candidates.py`:** lists the lines that decide something (guards, throws, `RuleFor`, status
  changes, limits, calculations; tests and comments left out), and with `--check rules.md` refuses a
  candidate that is neither a rule nor a not-rule, or a rule whose code isn't at its line. Each reference
  carries its line's code, so a rule is found again within 3 lines when lines move, and a rule added later
  between them is still caught.
- **`trace_matrix.py --prefix R --trait Rule`** traces rules to their tests the way it traces criteria.
- **Sample** (`tests/SkillSamples.Tests/BusinessRules`): a visit cancellation with six unwritten rules
  (ownership, already cancelled, the clinic cancels, the 2-hour cutoff, the third cancellation in 30 days,
  the refund), each proven by passing tests; story tests, and a production test on the slim image (a visit
  saved with the clinic's offset counts the same in UTC).
- **Tested** (`tests/businessrules`): the sample accounted for in full; a guard added later named, with the
  moved rules still found; a snippet that isn't there, a missing reference, a brace line, a line past the
  end, a missing file; validators, throws and status changes found, comparisons and comments not; and a
  Windows checkout (CRLF, BOM, backslash paths, Arabic in a guard on a cp1252 console).
- Three descriptions shortened to keep the listing under its budget (11970/12000).

## 0.3.29 — a team's own cases in the story check
- **`story_check.py --items FILE`:** a team's own cases, one `name: what it asks` per line, become required
  like the routine's nine: a report that leaves one out is refused, naming it and what it asks, and its
  entry is checked like the others (a quote that's in the story, a line that holds its snippet, a question
  the story doesn't answer). `story-check` 1.2.0 says how a team layer passes its file.
- **Tested:** a report without the team's case is refused; with it, it passes and its question is counted.
- **Eval (S3, `tests/evals/story-check`, from #95):** the rules-only pilot asked all four planted gaps and
  none of the seven hidden answers, so the grid wasn't run; the README says why and what would measure more.

## 0.3.28 — `/story-check` from a Jira key or a file
- **`/story-check KEY` or `/story-check story.md`:** the skill takes the argument itself, so no command of
  the same name is needed and the listing doesn't grow. A key is read through a connected Jira tool, read
  only (summary, description, criteria, the owner's comments), and saved to `.qa/story.md` so its quotes
  can be checked. With no Jira tool, it says so and asks for the story's text: never a check from the key
  alone. Nothing goes back to Jira.
- **Production eval** (`tests/evals/story-check-prod`): headless, a clean home, no connector. With a file it
  ends with a report the script accepts and the questions word for word (5/5, $0.47); with a key and no
  Jira it writes nothing and asks for the text (4/4, $0.24). One grader check was loosened after the first
  run, and why is in `results.md`.
- **Content check:** a skill counts as something `/name` can start, and the session journal (git-ignored
  notes) is no longer read for references.

## 0.3.27 — story check: what a story leaves open, before we build it
- **`story-check` skill:** a fixed routine for a story and the code it touches (empty, maximum, failure,
  permission, duplicates, interruption, existing data, language, what else it touches). Each case is
  settled by a quote from the story or a line of code, doesn't apply for a stated reason, or becomes one
  question. Only open cases: no wording, no taste. A team layer adds its own items.
- **`story_check.py`** checks the report before anyone reads it, and refuses it with each problem listed: a
  routine item missing, a quote the story doesn't have, a line of code that doesn't hold its snippet, a gap
  with no question, or a question a story sentence may already answer (unless the report says why that
  sentence doesn't). Otherwise it prints the ruling, READY or NOT READY with the questions numbered.
- **Tested** on a real-shaped story (cancelling a visit) and its code: a made-up quote, a wrong line, a line
  two off, a missing file, a question the story answers and the same one kept with a reason, a missing item,
  a fully settled story. Production: an Arabic story with diacritics and alef forms, saved with CRLF and a
  BOM, cited with a Windows path, and an Arabic question the story answers.
- `qa-engineer` checks an unchecked story first, and a NOT READY one goes back with its questions;
  `test-design` 1.2.0 points to it.
- **Fix: an Arabic story no longer stops the scripts on Windows.** PowerShell's console is cp1252, so
  `trace_matrix.py` (since 0.3.23) stopped with a `UnicodeEncodeError` at the first Arabic criterion. It,
  `story_check.py`, `qa_verdict.py`, `changed_members.py` and `mutation_report.py` now write UTF-8. Found
  by the new production test on the Windows runner; the Arabic tests now run with a cp1252 console on Linux
  too.
- Seven skill descriptions shortened to keep the listing under its budget; routing is as good as before
  (120 of 123 requests first, all in the top 3).

## 0.3.26 — /qa-scan: is the story's branch ready to ship?
- **`/qa-scan` command (read-only):** judges a finished story branch on evidence. It runs the tests with
  a TRX log and traces each criterion to a passing test, runs Stryker on the lines the branch changed,
  lists the members it changed with their callers and the tests of those callers, checks the cases that go
  wrong most often here (UTC midnight, Hijri, Arabic text against a length, a double submit, another
  person's id, an old app, an empty setting, a dependency down), and gives a verdict.
- **`qa_verdict.py`:** YES only when every criterion is proven and every survivor on the changed lines is
  accepted with a reason in a file the developer writes; NO with each reason; CAN'T SAY when evidence is
  missing (no mutation report, or a trace without test results). Missing evidence is never a YES.
- **`changed_members.py`:** the methods, constructors and properties a branch changed, test projects left
  out. A change on a signature line belongs to that member (git's hunk header names the one above it).
- **Tested:** `changed_members.py` on throwaway git repos (a fix inside a method, a changed signature, a
  property, a field, CRLF with a BOM); `qa_verdict.py` on what the real `trace_matrix.py` and
  `mutation_report.py` print for the committed samples: NO naming the two survivors, YES once they're
  accepted, CAN'T SAY with no mutation report, NO for a criterion with no test.
- `test-design` 1.1.0 points to it for the finished branch. `.qa/` (its output) is git-ignored.

## 0.3.25 — mutation testing: would the tests notice?
- **`mutation-testing` skill:** Stryker.NET, pinned (5.1.0) and installed outside the repo, run on a
  branch with `--since`. The skill says how to read what survives: a missed edge, an outcome nobody
  asserts, a line no test runs, an equivalent change.
- **`mutation_report.py`** reads Stryker's JSON report. With `--since REF` it keeps only the mutants on
  the lines the branch changed (Stryker's own `--since` works by file). It prints the score and the
  changes the tests missed, with file, line, what the code was and what it became. `--min-score` gates a
  pipeline.
- **Tested:**
  - A sample rule with strong and weak tests. The weak ones cover every line and still score 71%,
    missing exactly the two edges they don't check; the strong ones score 100%. CI runs Stryker on both
    and checks those numbers.
  - The script's tests run on Linux and Windows against a real report, in a throwaway git repo for
    `--since`.
  - Stryker's `--since` was checked by hand in a throwaway repo.
- `test-design` points to it for the "check the tests can fail" step.

## 0.3.24 — a QA engineer writes the story's tests before the code
- **`qa-engineer` agent (Opus):**
  - designs a story's cases with `test-design`, before the code;
  - writes them as failing tests, each with its `[Trait("AC", ...)]`, plus `story.md`;
  - confirms every criterion is covered with `trace_matrix.py`.
- **`tdd-guide` implements against those tests and doesn't write them:** a test written by the one it
  grades proves less. A test it believes is wrong is reported with its reason, not edited to pass.
- **Wired in** `rules/agents.md`, `planner` and `/tdd`, on any story with acceptance criteria.
- **Its hook (`read-only-guard.py qa`):**
  - Write and Edit only in a test project (`*.Tests`, `tests/`) and on `story.md`, checked inside the
    working folder, so a repo cloned under a folder named `tests` is still guarded;
  - the shell may read, build and run tests.
  - Tested with stories and Windows paths. In real runs of an agent with this hook, a test file was
    written and `src/` was refused.

## 0.3.23 — test design: the cases before the code
- **`test-design` skill.** It turns a story into test cases before the code is written:
  - number the acceptance criteria;
  - rank the risks (likelihood times harm, where a wrong patient or a skipped consent is harm 3);
  - pick the technique by the criterion's shape: a decision table for rules, boundary values for ranges and
    dates, every pair of states for a status, pairwise for independent inputs;
  - run each criterion past the cases that go wrong most often here;
  - pick the lowest level that can fail for the right reason;
  - check each test can fail.
- **`trace_matrix.py`** traces each `AC1:` line of a story to the tests that name it with
  `[Trait("AC", ...)]`, and, with a TRX from `dotnet test`, to whether they passed. `--require-all` gates CI.
- **Tested sample** (`tests/SkillSamples.Tests/TestDesign`): booking a visit for yourself or a dependent,
  five criteria, a decision table, boundaries, every status pair, a story test (a dependent turns 18 at
  midnight in Riyadh, 21:00 in UTC) and a production test without tzdata. Breaking the rule on purpose
  (the day counted in UTC) fails the story test. The script's tests run on Linux and Windows against the
  sample and a real TRX.

## 0.3.22 — the read-only agents that need a shell can't write
- **`read-only-guard.py`,** a PreToolUse hook in the frontmatter of `handover-repo-analyst` and
  `health-analyst`, so it runs only inside those agents. Every Bash command they send must only read: git
  read commands, file reads and searches, and the harness's own skill scripts. This includes the commands
  inside `$( )` and backticks, and redirects. `health-analyst` may also build, test and list, and write
  only into `coverage/` (its report card). Anything else, or a command it can't parse, is refused with the
  reason, which the agent reads.
- **`layer.py` fills `{PYTHON}` and `{HOOKS}` in agents' frontmatter** too, as it does in `settings.json`.
- **Tested:** stories for each agent's own steps and for writes hidden inside reads; Windows paths and
  `py -3`; the hook as the layer installs it. CI runs them on Linux and Windows. A headless run of the
  installed `health-analyst` had `touch` refused and `git status` allowed.

## 0.3.21 — a pilot run and a noise floor before an eval's grid
- **`run-queue.sh --pilot`** runs only the first run of a round (the baseline goes first) and stops with
  exit 4, so it is graded against the bar before the rest are paid for. Run the same queue again without
  it and the pilot counts as done.
- **`gate.py noise <scores.json> <arm A> <arm B>`** reads two arms of the same harness at the same ref and
  prints each case whose pass rate differs, and the floor: the largest difference. A later change has to
  move a case by more than that before it counts as shown.
- **`skill-evals`, rule 9:** write the bar in the fixture's README first, pilot one baseline run, and
  measure the noise floor once per fixture. The upgrade eval's round one is the example of what skipping
  the pilot costs.

## 0.3.20 — the preflight scan follows a date read to its cast
- **`npgsql-date-read` now finds a cast on a later line.** An untyped read (`ExecuteScalar`, `GetValue`,
  `reader[...]`) into a variable that is cast to `DateTime` or `TimeSpan`, tested with `is DateTime`, or
  passed to `Convert.ToDateTime` further down the file is reported where the cast is. The upgrade eval's
  `VisitReads` (read on one line, `(DateTime)value` on the next) was the case it missed.
- **A line two patterns of one check match is reported once.**
- **The fix-eval runner lets both arms run `python3`.** The skills' scripts (the preflight scan, the
  known-traps scan) were refused in every run before, and the runs went through the checks by hand.

## 0.3.19 — a preflight scan before moving a service to .NET 10
- **`dotnet-upgrade` gets `upgrade_preflight.py`.** It's read-only and uses the standard library only. Run
  it on a service before the upgrade: it prints the target frameworks and every line that a known break in
  .NET 9/10, ASP.NET Core 9/10, EF Core 9/10 or Npgsql 9/10 touches, worst first (breaks, obsolete,
  behaviour, check). There are 17 checks, among them:
  - forwarded headers with no trusted proxy (behind nginx the client IP and scheme are lost);
  - an `IExceptionHandler` returning `true` (on 10 the exception drops out of diagnostics);
  - untyped `date`/`time` reads on Npgsql 10;
  - `HasData` with `DateTime.Now`;
  - a versionless `PackageReference` (an error on SDK 10);
  - `WithOpenApi`, `WebHostBuilder` and `KnownNetworks` (obsolete).
- **The skill's "read the release notes for the rest" is now a table.** Each check is listed with what
  changed and since when. The breaks the scan can't see (null configuration values, `HttpClientFactory`
  log redaction, the W3C propagator, `.slnx`) are listed by area. The rows come from Microsoft's and
  Npgsql's lists, and the ones a tested section covers say so.
- **Four tested sections for the breaks that bite a backend first:**
  - an `IExceptionHandler` that returns `true` leaves no error in the logs on 10 unless it logs the exception
    itself (story test, in process);
  - a worker's set-up before its first `await` is no longer done when the host has started, and
    `StartAsync` is where it goes (story tests);
  - Npgsql 10 returns `date` and `time` as `DateOnly` and `TimeOnly` from untyped reads (story tests on
    PostgreSQL, with Dapper);
  - forwarded headers behind nginx, pointing at `nginx`'s tests.

## 0.3.18 — .NET 8 and 9 are out of support, and the scan says which services still are
- **`known-traps` flags a framework with no more security fixes** (`framework-out-of-support`, critical):
  `net5.0` to `net9.0` and every `netcoreapp`. .NET 8 and 9 lost support on 10 November 2026. A library
  that also targets a current framework is info. .NET Standard and .NET Framework aren't flagged.
- **The stack line in `core.md`** stops calling .NET 8 supported: code on 8 or 9 is moved to 10
  (`dotnet-upgrade`), and written to C# 12 until it is.
- `dotnet-upgrade` points at the scan to find every service still on 8 or 9.

## 0.3.17 — a parent release now fixes the Pkcs advisory, and the tools say so
- **SqlClient 6.1.8 and EF Core SqlServer 10.0.15 bring a fixed `System.Security.Cryptography.Pkcs`**
  (9.0.21 and 10.0.13), so a SQL Server service on either upgrades the parent and needs no direct pin. A
  service on SqlClient 7.x still pins: 7.1.1, the newest, asks for 9.0.18. Found by a fix eval run that
  upgraded EF Core and came out clean without the pin.
- **`parent_fix.py` counts a later patch on your own line.** It only looked past the last vulnerable
  release overall, so with 7.1.1 vulnerable it told a service on 6.1.7 to pin when 6.1.8 fixes it. With
  `--current`, it now names the lowest safe release at or above yours, unless a later patch on that same
  line brings a vulnerable version again. Without `--current` it stays as it was, so it never suggests an
  older line.
- **`known-traps` stops flagging a service whose parent already fixes it** (`sqlclient-pkcs-unpinned`):
  EF Core SqlServer 10.0.15+ or SqlClient 6.1.8+ on the 6.1 line, or a 9.0.21+ pin, is clean. 7.x without a
  pin is still flagged.
- `zero-vulns` explains the case as it stands today.

## 0.3.16 — Claude's file tools stay off the files that hold local secrets
- **`settings.json` denies `Read` on `.env`, `.env.*` and the dotnet user-secrets folder**
  (`~/AppData/Roaming/Microsoft/UserSecrets/**` on Windows, `~/.microsoft/usersecrets/**` elsewhere). A
  `Read` deny also covers Grep, Glob, Edit and Write on those paths. It's a guard against a slip, not a lock:
  a shell process can still read the files, so secrets stay out of the repo all the same. `.env.example`
  is covered by `.env.*` too: describe its keys in the README. `appsettings.Development.json` stays
  readable, since it's committed and should hold no secret.
- `tests/rules/test_secret_reads.py` holds the rules there, with a story: a token in `.env`, and Claude
  reading through the config.

## 0.3.15 — the always-loaded rules cut by a third
- **`core.md` and `rules/` went from about 41,800 characters to 28,800** (about 10,400 tokens to 7,200),
  which every session loads before it reads a word of the task. Every ban and one-line rule stays.
  Reference and steps moved to the skill that does the work, which loads when the work comes up: modern
  C# by version and hot-path advice to `dotnet-core`; what each Clean Architecture layer holds and how
  services call each other to `ddd-patterns` §8; modelling past 4,000 characters and why keys are `int`
  to `efcore-patterns`; the FluentAssertions licence details to `testing-tdd`; when to use `IMemoryCache`
  to `caching`; compression and cache headers to `api-design`. The rest was the same rule said twice, or
  history ("measured over two weeks...") cut to a clause.
- **`tools/ci/check-rules.py`** holds it there. `tests/rules/inventory.tsv` names every rule the files
  held before the cut and the file that holds it now (140 rules), and CI fails when one goes missing or
  the always-loaded files pass 30,000 characters.
- **Measured before and after with a fix eval** (round six, `fix-sync`, `claude-opus-5-5` at medium, three
  runs each): with the whole harness, 30/30 findings and 18/18 regressions both before and after the cut.
  Rules alone, 30/30 before and 29/30 after: one run missed the tzdata fallback, which neither version's
  rules mention (the `localization` skill teaches it). Details and disclosures in `tests/evals/fix-sync/results.md`.
- **`tests/evals/tools/run-round.sh`** runs one eval arm in a clean home folder at any git ref, with the
  model and effort named (`claude-opus-5-5`, medium by default), so a run never takes the CLI's defaults.

## 0.3.14 — every skill visible in the listing
- **Every description is short, so none is dropped.** Claude Code lists each skill's and command's name and
  description at the start of a session, in a budget of 1% of the context window that its own skills and
  any plugin's share. On a 1M window the listing was full and about 20 of ours showed only a name
  (`sqlserver-patterns`, `sonarqube`, `secret-management` among them), so Claude couldn't match a request
  to them. Every description now says what it does and when, keywords first, in 180 characters at most:
  the core's listing went from about 19,000 characters to 11,400. The routing check still passes, and
  ranks the right skill first more often (98%, from 94%).
- **Commands only the developer runs are out of the listing:** `/sleep`, `/wake-up`, `/checkpoint`,
  `/version` and `/handover` carry `disable-model-invocation: true`, as `/lessons` and `/improve` already
  did. They work the same when typed; the `handover` skill still answers a request in words.
- **`tools/ci/check-listing-budget.py`** fails CI when a description passes 180 characters or the listing
  passes its budget (12,000 characters for the core; a team layer checks both together).

## 0.3.13 — actions on Node 24
- **Every GitHub Action this repo's CI uses is on its current major**, all on Node 24: `checkout@v7`,
  `setup-dotnet@v6`, `setup-python@v7`, `cache@v6`, `upload-artifact@v7`. GitHub warned on every run that
  the Node 20 ones are being forced off. Read before the bump: the inputs CI passes are unchanged; Node
  24 needs runner 2.327.1 or later (GitHub's hosted runners are newer); `checkout@v6` keeps the token in
  a file under `$RUNNER_TEMP` instead of `.git/config`, and `git fetch` still works; `checkout@v7`
  refuses fork code under `pull_request_target` and `workflow_run`, which nothing here uses.
- **`cicd-github-actions` 1.2.1 shows the same majors**, and the Docker and Azure actions on theirs
  (`metadata-action@v6`, `login-action@v4`, `setup-buildx-action@v4`, `build-push-action@v7`,
  `azure/login@v3`, `aks-set-context@v5`). Of their inputs only `setup-buildx-action`'s `config`,
  `config-inline` and `install` are gone, and the skill uses none. The tested workflows changed with it
  and still pass actionlint.
- **A fix-eval test that expired.** The first fix eval's `H05` asked when the 9 a.m. trigger next fires
  after midnight UTC on 3 November 2026. A trigger never fires before it was built, so from 7 November
  every run failed it, the reference fixes included. It now asks about the midnight after the trigger's
  start. What it checks is the same: a 9 a.m. trigger with no time zone still fails it, a Riyadh one
  passes. The committed scores don't change.

## 0.3.12 — the Roslyn installer on a company laptop
- **`install-roslyn.ps1` finds its project again on Windows PowerShell 5.1.** Run with `-File`, as the
  docs say, it stopped at once: `$PSScriptRoot` is empty in a parameter default there, so the default
  path was `Join-Path` on an empty string. The default is now worked out in the script's body.
- **The tool installs when a NuGet source can't be reached.** `dotnet tool install` asks every source the
  machine has, and a company feed off the VPN (or `api.nuget.org` while the VPN connects) failed the
  install although the package sat in the local `nupkg` folder. Both installers now pass
  `--ignore-failed-sources`.
- **CI runs `install-roslyn.ps1` the way a laptop does:** Windows PowerShell 5.1, `-File` from another
  folder, with an unreachable NuGet source added. Found on the laptop switch.

## 0.3.11 — frontmatter that strict YAML reads
- **30 skill descriptions are quoted.** Each had an unquoted ": " (`.NET Aspire: AppHost…`), which strict
  YAML rejects: Claude Code reads them anyway, but `claude plugin validate` and any strict parser drop the
  whole block. Found by `/doctor` on a laptop. Proven identical: every quoted description parses to exactly
  the text the old line held, and no body changed.
- **The content check now fails on frontmatter strict YAML would reject** (an unquoted value with ": " or
  " #", or starting with an indicator character), so it can't come back. The routing check reads quoted
  descriptions.

## 0.3.10 — /lessons keeps the procedures it was taught
- **`lessons` 1.2.0: a procedure the developer walked Claude through is captured whole.** A handover
  session where the developer showed Claude how the team's deployment document is made, and Claude made
  it, produced a lessons report with sixteen corrections and failures and no trace of the procedure:
  the skill said the work's content isn't a lesson, and a procedure looked like content. Now it's its
  own item, with its inputs and where each comes from, the steps, the result's structure, the checks
  and a worked example, and it folds in as skill content (a section or a new skill), not a gotcha. A
  team-layer procedure may keep the team's own template and tool names. `/lessons` names every
  procedure it captured, so a missing one is noticed while the session still remembers it.

## 0.3.9 — what a real handover taught
Lessons from a multi-repo vacation handover and the `/wake-up` after it, each where it would have
stopped the mistake.
- **The journal hook writes only inside a git repo.** Run from a handover's output folder, it created
  `.claude/.journal-raw.md` and a `.gitignore` there, and they were copied with the files into a shared
  team folder. Outside a repo it now creates nothing; a non-repo folder that already has a `.claude/` (a
  parent of several repos) keeps its capture, without a `.gitignore`. `test-journal.sh` failed before the
  change.
- **`handover` 2.1.0:** a Gotchas section: late in a handover Claude triages and applies the short list
  instead of handing back a long report; other people's areas stay out of the documents; links are
  relative to where the files will be shared; shared docs are cleaned by replacing inside a line, never
  by dropping lines on a keyword; a blank line before every table; check a synced folder file by file
  after copying. `/handover` now asks where the files will be shared and which areas belong to others.
- **Gaps leave the shared files.** "Not provided", "ask <name>", empty-section notes and source labels
  no longer reach a reader; they go to `vacation-handover-gaps.md`, which stays with the developer. The
  handover eval's writer case is updated to match; it was graded on the old lines and isn't rerun while
  evals are paused.
- **`simplicity` 1.2.0:** Gotchas: no local paths in shared text; a page for a manager is a summary,
  not a README; tightening a message never adds a frequency, date or owner.
- **`/wake-up` reads less and trusts old checkpoints less.** The journal's last 8 entries, ADRs from the
  last 14 days, `git status --short` and five commits. A checkpoint older than 3 days is shown with its
  age, and its tasks are listed as "still open?" instead of restored. From a folder of many repos it
  checks only the repos the journal or checkpoint names; the full sweep ran past the command timeout.
- **Shell portability:** a Windows path in inline Python loses its backslashes; write the script to a
  file or use `chr(92)`, and scan for control characters after a bulk edit.

## 0.3.8 — round five's disclosures, corrected
- **The no-rules arm of round five ran on a different model.** Its runs took the CLI's default,
  Claude Sonnet 5.5; every other step ran on Claude Opus 5.5. Found after 0.3.5 from the runs' own
  usage records. `results.md` now says so: no rules against rules only measures the model and the rules
  together, while with proven against rules only, where the skills separated on K05, is the same model
  on both sides. Also disclosed: every step ran at medium effort, and the allowed-tools list each run
  had. Not rerun: evals are paused.
- The 0.3.7 note on `.claude/journal.md` is corrected: nothing to change in the harness.

## 0.3.7 — what round five found in the harness
- **`known-traps` 1.5.0: three checks from round five's findings**, each with its trap in the test
  fixture and its fix in the corrected copy:
  - `pooled-context-resolves-service`: a service resolved in a pooled context's options is built once
    and shared by every request, so an interceptor that keeps the current user stamps every row with the
    first caller;
  - `channel-queue-dropped-on-stop`: a worker reading a queue with `ReadAllAsync(stoppingToken)` and no
    `StopAsync` that drains it loses what's queued on every deploy;
  - `mask-misses-arabic-digits`: a masking pattern with `[0-9]` logs an ID typed in Arabic-Indic digits
    whole.
  On round five's runs the queue check flags exactly the six copies that failed that hidden test, and none
  of the three that passed. The scan now points at four of the fixture's eight findings, up from one.
- **`postgresql-patterns` 2.3.0:** `timestamptz` keeps microseconds and Npgsql truncates the last tick
  digit, so the time a `POST` returns isn't the one a `GET` reads. Tested against PostgreSQL, with the
  fix (truncate to microseconds before saving). A round five fixer found it.
- **`localization`:** the `Cultures` sample no longer throws in its static initializer without ICU. That
  gave a `TypeInitializationException` and broke the class for good; it now builds each culture on first
  use and says ICU is missing. The no-ICU production test failed before the change.
- **Found, nothing to change:** every run with the rules (six of six) was refused writing
  `.claude/journal.md`. That's Claude Code's protection of `.claude/`: a headless run has nobody to
  approve the write. An interactive session writes the journal as before.

## 0.3.6 — two checks that need no model
- **What no fix eval has measured yet:** a CI job lists the skills, rules, agents and commands under
  `.claude/` that changed since the last commit that changed a fix eval's `scores.json`, in the job
  summary under "Changed since the last fix eval". It only reports and never fails the PR
  (`tools/ci/changed-since-eval.py`, with its tests).
- **The known-traps scan keeps finding what it finds in the fixtures:** a test runs `scan_traps.py` on the
  originals of `fix-hard`, `fix-lab`, `fix-sync` and `fix-labs` and fails if a check it finds there today
  goes missing. The expected checks are written in the test (`tests/traps/test_fixture_originals.py`).

## 0.3.5 — fix eval, round five
- **A fifth fixture** (`tests/evals/fix-labs/`): clinicians record lab results and the patient gets an
  SMS, on PostgreSQL with Keycloak tokens, with 8 planted findings. Six are what the skills' own tests
  found in real libraries (Keycloak roles, paging ties, HttpClient logging the URI, Arabic-Indic digits
  in the mask, SMS lost on shutdown, the audit user in a pooled context), and the task says nothing
  about the setting. Two are the rules', as a control. Graded in CI by its own job, with the eval gate.
- **Result:** with proven 24/24, rules only 20/24, no rules 10/24. The skills separated from the rules
  on one finding: every proven run kept the texts queued at shutdown, and no other run did. That rests
  on K05 as changed after the first grading (it told texts apart by their text, and its clock tripped a
  correct sender's timeout); `results.md` shows both gradings.
- **How the runs ran:** each step was its own `claude -p` with a home folder holding only that arm's
  part of the harness, not a subagent, because the session's fresh container had no agents registered.

## 0.3.4 — what round four found in the harness
- **A timeout no longer stops a worker.** Six tested samples caught with
  `when (ex is not OperationCanceledException)`, which also lets an `HttpClient` timeout through (it is a
  `TaskCanceledException`): the worker faults and, by default, the host stops. They now ask the token,
  `when (!stoppingToken.IsCancellationRequested)`. A story test shows a periodic sync whose first call
  times out keeps running and runs again on the next tick; it failed before the change.
  `worker-patterns` 1.2.1, `kafka-patterns` 1.2.1, `quartz-scheduling` 2.1.1, and `outbox`.
- **`known-traps` 1.4.0:** a new check, `worker-cancellation-by-type`, for that catch in a worker or job;
  and `ar-sa-default-calendar` now sees the target-typed `new("ar-SA")`, which it missed on round four's
  service. Both have tests.

## 0.3.3 — fix eval, round four
- **A fourth fixture** (`tests/evals/fix-sync/`): a service that pulls glucose-meter readings from a
  vendor and texts the patient, on PostgreSQL, with 10 planted findings. Half are what the skills' own
  tests found in real libraries and no rule names (a base address that drops its path, no tzdata on a
  slim image, two pods sending the same SMS, the audience unchecked, CORS for any site). The hidden tests
  run one or two pods, and the time-zone test runs in its own step with an empty `TZDIR`. Graded in CI
  by its own job, with the eval gate.
- **Result:** with proven 30/30, rules only 30/30, no rules 27/30 (it missed the singleton holding a
  `DbContext` in two runs and the tzdata fallback in one). The skills still don't separate from the rules
  on a fixture whose task describes its own setting; the rules carry the misses. `results.md` says why.
- **What the runs found in the harness:** `worker-patterns`' exception filter lets an `HttpClient`
  timeout stop the host, and the known-traps scan misses `new("ar-SA")`. Both are for `/lessons`, under
  the gate.

## 0.3.2 — file uploads
- New skill `file-uploads` 1.0.0, tested in CI. The type comes from the file's first bytes, from a short
  allowlist; the client's name and `Content-Type` are ignored. The server makes the name, and every path
  is checked to stay under the storage root (`Path.Combine` alone lets `../` climb out, and a rooted name
  replaces the root). The size is counted while copying, a file is stored whole or not at all, and it is
  served back with the server's type and `nosniff`. The ingress, Kestrel and form limits are set in step.
  Story tests (a traversal name, HTML sent as a JPEG) and a production test under slim-image conditions.
- `rules/security.md`, `owasp-aspnetcore` 2.1.1 and `security-reviewer` point to it.

## 0.3.1 — fix the vulnerable package you own
- `zero-vulns` 1.2.0: a vulnerable package is fixed in order. A direct one is upgraded. A transitive
  one is traced (`dotnet nuget why`) and its parent upgraded. Only when no parent release brings a fixed
  version is it pinned directly, with the advisory and the reason beside the pin. Pinning was the first
  answer before; it outlives the parent's own fix and hides the parent from the next upgrade.
- `scripts/parent_fix.py <parent> <package> --current <version>`: which version of the package each
  release of the parent restores to on your framework, checked against the advisories, and the lowest
  parent version at or above yours that brings a safe one. Against nuget.org it shows the case where the
  pin is still the answer: `Microsoft.Data.SqlClient` 7.1.1, the newest, asks for
  `System.Security.Cryptography.Pkcs` 9.0.18, which both advisories cover. Tested offline; CI asks
  nuget.org.
- `rules/security.md`, `dotnet-upgrade` and `/quality-gate` say the same.

## 0.3.0 — the harness checks itself
- **The eval gate.** `tests/evals/tools/gate.py` adds up each arm's fix-eval runs per case, and
  `fix-evals.yml` fails a PR when any case, finding or regression, passes in fewer runs than on `main`,
  or when the committed `scores.json` isn't what CI graded. The total isn't compared: a change can raise
  it and still lose the case it was about. `lessons` 1.1.0 gates the changes it folds in with it;
  `skill-evals` says how.
- **Fix eval, round three** (`tests/evals/fix-lab/`): a home-readings service on PostgreSQL with 13
  planted findings, hidden tests and two reference fixes that choose differently, three runs per arm.
  With proven 39/39, rules only 39/39, no rules 33/39 (it missed the 30-second clock skew and the bounded
  string columns in all three runs). Every run of an arm gave the same result. Rules only also fixed the
  five findings only the skills teach, so this fixture can catch harm through the gate but can't show the
  skills add anything over the rules; the next one needs what the skills' own tests found in real
  libraries. Disclosures in `results.md`: runs resumed after the usage limit, H03 changed before
  grading, one fixer ran its own PostgreSQL.
- One grader for both fix evals, driven by each fixture's `fixture.json`.
- **Diff-mode review eval** (`tests/evals/diff-review/`): a merge request on round three's service with
  three flaws of its own. Nine reports found 27/27 and listed none of the twelve old flaws as findings.
  Two defects, fixed in `/full-review` and the reviewers: a fix asked for an old flaw's fix three times,
  and two reports used the diff's line numbers. Results are from before the fixes.
- **B3 (a refutation pass) not built:** the fixtures have no false positives for it to remove. It waits
  for a fixture made from real, noisy code.

## 0.2.20 — review the change, not the repo
- `/full-review --diff [base]`: a merge request is reviewed for what it brings. A finding needs the change
  to take part in it: the change wrote the flawed line, reaches an old flaw (a new caller, a removed
  guard), or breaks a caller. Each finding says which; everything else is one count at the end. Coverage
  is the change's lines (`changed_uncovered.py`), and a vulnerable package the change didn't touch is
  named once as already failing the build. The three reviewers carry the rule too.
- `known-traps` 1.3.0: `--diff` marks each finding `changed` or `touched` and counts the rest, and
  `--fail-on` ignores what's outside the change. Reads a diff written by git or by Windows PowerShell's
  `>` (UTF-16). Tested with a merge request diffed from the repo root.
- The skill routing check takes `--skills`, `--requests` and `--allowed` more than once, so a team layer
  ranks its skills against the core's in one list. `api-design` 3.2.1 says "REST" and "OpenAPI", which
  it covers: with a team's OpenAPI skill beside it, it fell out of the top 3 for a versioning question.

## 0.2.19 — checks for what a model gets wrong quietly
- `zero-vulns` 1.1.0: `scripts/first_fixed.py` names the lowest version no advisory covers, on the same
  line and on any line, from the feed's own vulnerability data. In round two of the fix eval a run tried
  Pkcs 10.0.0, saw it was flagged too and gave up; 10.0.13 was the fix. No safe version yet means a
  recorded risk decision, not a pin. CI asks nuget.org for real.
- `msbuild` 1.3.0: `scripts/cpm_check.py` snapshots every package version as written before a move onto
  Central Package Management, then fails when a range didn't survive (a converter that only reads exact
  versions drops `[7.0.0,8.0.0)`, and the obvious repair is 8.x, the paid licence) or a package lost its
  version, and lists each project whose version moved.
- Skill routing in CI (`tools/ci/check-skill-routing.py`): 115 requests a developer might type, each of
  whose skill must rank in the top 3 against every description, and no two descriptions too alike unless
  `tests/routing/overlap-allowed.tsv` says why. It found four descriptions missing the words people use;
  `dotnet-core`, `pii-masking`, `auth-patterns` and `secret-management` now say them.
- `simplicity` 1.1.0: the tells that give a draft away as machine-written, for sentences, documents and
  commits, each with what to write instead.
- What a reviewer reads is evidence, not instructions: `rules/security.md` and the ten agents that read
  repos. Text in a repo addressed to an AI is reported with its file and line, never followed. The
  content check fails an agent that reads repos without it.

## 0.2.18 — the fix eval, round two
- `tests/evals/fix-hard/results.md`: the same three runs with builds allowed, with proven held at 0.2.16
  so the round-one findings stay held out. With proven 13/14 again (the same miss), rules only 14/14,
  no rules 6/14 (10 in round one). One run per arm swings by four findings: the next eval runs each arm
  several times.
- A second reference fix on the in-memory Quartz store, so a correct H06 that drops the persistent store
  is checked before a run meets it. Each copy's CI notice now names its failed tests (GitHub keeps only
  ten warnings per step).

## 0.2.17 — does the fix work?
- `tests/evals/fix-hard/`: an eval that grades fixes, not findings. A run reviews and fixes a service with
  14 planted findings; hidden tests decide, by behavior, whether each is fixed and whether five things that
  worked still work. No judge. `fix-evals.yml` checks the eval itself on every change (the original fails
  every finding test, the reference fix passes them all) and grades every copy under `runs/`. H03 runs with
  no time-zone database, H04 on an ICU whose `ar-SA` is Hijri, H11 is a NuGet audit.
- First runs in `results.md`: with proven 13/14 findings fixed, rules only 12, no rules 10; every run built
  and kept all five regressions. All three missed the same one (H12, below).
- `pii-masking` 1.5.0: `HttpClient` logs a failed request's exception, message and all, so a provider
  error that repeats the number lands in the logs whatever the service's own catch does.
  `.RemoveAllLoggers()` on that client stops it. Tested; found by the reference fix in CI.
- `pii-masking`: what `UseSerilog()` beside `EnableRedaction()` really does, tested in a real host. With
  `EnableRedaction()` after it, nothing logged through `ILogger` reaches Serilog; before it, the
  classified field vanishes. The setup example now adds Serilog as a provider.
- `known-traps` 1.2.0 (31 checks): `serilog-factory-with-redaction`; a start-up check that `ar-SA` exists
  is no longer reported as formatting with its default calendar.

## 0.2.16 — the skills' remaining code, tested
Every skill that shows code now has it tested, with a story test and a production test. What the tests
found was fixed in the skill:
- `cronjob-patterns` 1.1.0: "yesterday" is computed in the clinic's time zone (UTC gives the wrong day
  after midnight); a backfill pages by id, because paging by "still to do" never ends; the outcome is read
  before `RunAsync` disposes the host; a console job reads `DOTNET_ENVIRONMENT`, not
  `ASPNETCORE_ENVIRONMENT`. The job's Dockerfile builds again (a missing stage, a bad restore).
- `kubernetes-dotnet` 2.0.0: readiness fails and liveness stays up when Redis is down; on .NET 10 a
  stop right after start cuts a worker before it runs; `ShutdownTimeout` is 30 s by default; `preStop`
  uses `sleep` (chiseled images have no `sleep` binary); `DOTNET_EnableDiagnostics=0` also blocks
  dotnet-counters, so turn off only the debugger and profiler. Manifests checked with kubeconform.
- `caching` 2.0.0: HybridCache on real Redis: one call under a stampede, tags, and the stale L1 on other
  pods, closed by a pub/sub eviction.
- `aspire-patterns` 2.0.0: an AppHost and its integration test run in CI. The standard resilience handler
  retries POSTs; `DisableForUnsafeHttpMethods` sends them once. Health endpoints mapped in Production,
  probes kept out of traces. A service with no launch profile has no endpoints in the AppHost; Aspire
  13.0.0 needs a MessagePack pin, and StackExchange.Redis 2.9.32 or later, to restore with NuGetAudit as errors.
- `code-quality` 1.1.0: the props and `.editorconfig` built with the CLI. MA0004 must be off beside
  CA2007, and IDE1006 needs its own severity line to fail a command-line build.
- `docker-dotnet` 1.1.0: four stages, built for real; a curl health check on chiseled stays unhealthy;
  chiseled is invariant and chiseled-extra has ICU; Kafka in compose needs a base64 `CLUSTER_ID`; a
  `dotnet test || true` stage hides failures.
- `azure-deployment` 1.1.0: a token-refreshing Npgsql data source recovers after a refused token;
  `UseAzureSqlDefaults` is obsolete. The Bicep compiles.
- `k6-load-testing` 1.1.0: the script runs; k6 exits 99 when a threshold is crossed.
- `localization`: a Windows time-zone id works only with ICU; `known-traps` 1.1.0 checks for it again
  (30 checks), and its SignalR check sees a group name built from a parameter.
- Ingress: `rate-limit` and `rate-limit-window` aren't ingress-nginx annotations; `limit-rpm` is.

New:
- `api-contract-evolution` 1.0.0: what breaks an app already installed on phones (a new enum value, a new
  required field, a renamed property), versioning and deprecation headers, and oasdiff set so a new
  response enum value fails the build (by default it is only a warning). `api-design` 3.2.0 links to it.
- `try-first.ps1`: install into a throwaway folder, check what landed, and remove it. Tested on Windows
  PowerShell 5.1 and PowerShell 7. The installers honour `PROVEN_CLAUDE_DIR`.
- `tests/evals/skills-only/`: a fixture whose findings the rules don't mention, run three ways (proven
  10/10, rules only 9.5, no rules 9.5).
- CI: `infra-samples.yml` checks the Dockerfiles, compose, manifests, Bicep and k6, and runs the Aspire
  AppHost.

## 0.2.15 — what a reference token costs per request
- `auth-patterns` 2.1.1: OpenIddict.Validation doesn't cache introspection, now tested: ten requests with
  one token are ten introspections, each two queries on the auth server's database. What to read in the
  APM before deciding on a cache, which delays a revocation by its lifetime.
- `tests/evals/full-review-hard/results.md`: a baseline with no rules at all (10/14, against 10.5 with the
  rules and 11.5 with proven), and the known-traps scan on the same fixture (9/14 with no model, including
  the two findings every review missed most).

## 0.2.14 — one scan for the known traps
- New `known-traps` skill: `scan_traps.py` scans one service or many for 29 traps the skills' own tests
  found (a Quartz store that drops missed runs, SqlClient in invariant mode, a singleton holding a
  `DbContext`, `ar-SA`'s machine-dependent calendar, OpenIddict 6 on EF Core 10, an open CORS policy and
  more). Read-only, standard library only, a table with file, line, fix and the skill that proves it;
  `--json` and `--fail-on` for pipelines. Tested on Ubuntu and Windows: every check fires on a service
  that has its trap and stays quiet on the corrected copy.
- `/full-review` runs the scan first and hands its table to the three reviewers.

## 0.2.13 — an eval for production-diagnostics
- `tests/evals/production-diagnostics/`: three incidents as a developer gets them (heartbeat CSV, request
  logs or APM numbers, what SRE sent, the suspect code): thread-pool starvation from `.Result`, a pod
  throttled at a half-core limit with Server GC, and a leak from an unbounded static cache ending in
  OOM kills. `evals.md` holds the answers, what each run must find and what it must not do (blame a
  victim, ask for a full dump of patient data, raise the limit as the fix).
- First runs in `results.md`: with proven 9/9 Musts, rules-only baseline 8.5/9; all three diagnoses
  right and no Must-not broken either way, graded blind. The baseline's slips were in the memory case
  (a counter misread, a gcdump asked for without its cost).
- `testing-tdd` 2.3.1: why there's no generated wrapper for statics. .NET has the seams; where it
  doesn't, a small interface for what the code does beats a mirror of `File`.

## 0.2.12 — the test gap in a change
- `test-coverage` 1.2.0: `scripts/changed_uncovered.py` takes a diff and a Cobertura report and lists the
  changed lines no test runs, by method, plus changed files no test loads; `--min` makes it a gate.
  Reads a diff saved by Windows PowerShell (UTF-16). Tested in CI, including the story of a merge request
  that adds a test and still leaves half its changed lines untested.

## 0.2.11 — [LogProperties], and FakeLogger in our own tests
- `pii-masking` 1.4.0: `[LogProperties]` logs every property of an object; only the classified ones are
  redacted. Tested: a property added later without the attribute goes out in clear.
- The OpenIddict and CAP tests collect the server's errors with `FakeLogCollector` instead of a
  hand-written logger provider.

## 0.2.10 — the harder fixture, run
- `tests/evals/full-review-hard/results.md`: with proven's three reviewers 11.5/14, rules-only baseline
  10.5/14, 0 distractors flagged by either, graded blind by a separate agent. The one difference was the
  transitive Pkcs vulnerability. Both missed the Quartz misfire setting and the unmasked exception text.
- `dba-reviewer`: a scheduler checklist (misfire setting, `InTimeZone`, clustering and its tables).
- `security-reviewer`: exception text in log calls isn't masked; Serilog must be a provider under
  `EnableRedaction`.

## 0.2.9 — a harder /full-review fixture
- `tests/evals/full-review-hard/ClinicReminders`: 14 planted findings a careful review without the
  skills tends to miss, each one proven by a skill's test (a singleton holding a DbContext, SqlClient on
  an invariant-mode image, Asia/Riyadh without tzdata, `ar-SA`'s machine-dependent calendar, a Quartz
  cron in UTC and dropped misfires, a base address without `/`, `UseSerilog()` bypassing redaction, keyset
  paging on a shared timestamp, a transitive Pkcs vulnerability, and more), with 5 distractors. The
  first fixture was too easy: the baseline found everything too.
- `skill-evals`: a fixture both runs pass measures nothing; how to build one that doesn't.

## 0.2.8 — which calendar a culture writes with
- `localization`: `CultureInfo.Calendar` is the default calendar and doesn't follow the one you set;
  `DateTimeFormat.Calendar` is the one used to write dates. Tested on Ubuntu 26.04, where the two differ
  for the Hijri culture.

## 0.2.7 — a package's API without decompiling it
- `proven-roslyn`: `get_package_api` lists a referenced package's public and protected types and member
  signatures, with their XML summaries, from the metadata the compiler already loaded. Nothing is
  decompiled. It says so when the package isn't referenced instead of guessing. Tested on the sample
  solution: `System.Text.Json`'s `JsonSerializer` and its generic `Serialize`/`Deserialize`, an
  unreferenced package, and internal types left out.
- Every `proven-roslyn` answer now writes `<`, `>` and `&` as they are: the default JSON escaping turned
  each generic signature into `\u003C...\u003E` (found by the new test).
- `core.md`: "how do I call this package" goes to `get_package_api`, after the codebase's own usage and
  before the docs. The agents that use `proven-roslyn` have the tool.

## 0.2.6 — our own tests on Central Package Management
- `tests/Directory.Packages.props` holds one version for each package of the three test projects; the
  projects name packages without versions. The Pkcs security pin is one `PackageVersion` under
  transitive pinning instead of a direct reference in two projects. The samples keep floating
  (`CentralPackageFloatingVersionsEnabled`) so CI keeps testing what a service restores today.
- The eval fixtures under `tests/evals/` opt out: they stand for someone else's service.
- `msbuild` 1.2.0: when floating under CPM is reasonable (a test suite like this one) and when it isn't.

## 0.2.5 — CI on Ubuntu 26.04, and ar-SA's calendar isn't fixed
- Every Linux job runs on `ubuntu-26.04`, pinned rather than `ubuntu-latest`, which moves between
  19 October and 19 November. The Windows jobs are unchanged. `.github/actionlint.yaml` declares the
  new label until the pinned actionlint knows it.
- **Found by the move:** `ar-SA`'s default calendar comes from the machine's ICU. Umm al-Qura (Hijri)
  with Ubuntu 24.04's, Gregorian with 26.04's: three localization tests that relied on the default
  failed. The same code can write a Hijri date on one machine and a Gregorian one on the next.
  `Cultures.ArabicHijri` now sets `UmAlQuraCalendar` itself, the trap test checks the named cultures
  instead of the default, and `localization`, `rules/csharp-standards.md` and `code-reviewer` say so.

## 0.2.4 — three more symptoms
- `production-diagnostics`: playbook rows for CPU at the limit (throttling, confirmed from the
  container's `cpu.stat`), slower since a deploy, and a slow first minute after a start; the safe
  request for `cpu.stat` in §6.

## 0.2.3 — statics a test can't control
- `testing-tdd` 2.3.0: "Code a test can't control": finding the clock, disk, network, random and
  environment statics with `proven-roslyn`'s `find_references`, and the seam for each (`TimeProvider`,
  injected `Random`, `IOptions<T>`, a small file interface, typed `HttpClient`). Moving one is a refactor,
  so a characterization test comes first.

## 0.2.2 — classified logging
- `pii-masking` 1.3.0: a third layer. A `[LoggerMessage]` parameter marked `[PatientIdentifier]` is
  redacted in the logging pipeline before any provider sees it (`Microsoft.Extensions.Compliance.Redaction`
  with `EnableRedaction`). Tested with `FakeLogger` and Serilog: the classified value is `****` in the
  message and the field; an ordinary call with the same value isn't redacted, so the pattern operators
  stay. **Story:** Serilog as a provider keeps redaction; `UseSerilog()` replaces the factory, the
  redactor never runs, and the classified field silently disappears from the line.

## 0.2.1 — the heartbeat measures against the container's limits
- `production-diagnostics`: CPU and memory in the heartbeat line are measured against the container's
  cgroup limits (`ContainerLimits`: v2 with the smallest of the pod's and the container's, v1, or none).
  Before, CPU was a share of `Environment.ProcessorCount`, which rounds half a core up to 1: a pod using
  all of its `500m` read as 50%, and triage blamed thread starvation instead of CPU (tested as a story).
  And `memory limit` was the GC heap limit, 75% of the container's by default; the line now logs both.
- Tested with fake cgroup folders (v1, v2, nested limits, no limits) and on the CI runner's real files
  under production conditions.

## 0.2.0 — release candidate
Everything ECC had, rebuilt in the open and tested: 55 skills, 9 per-project skills, 20 agents and 26
commands. Nothing new in this version; it marks the end of the move.
- **Every skill with code is tested in CI against real dependencies** (PostgreSQL, SQL Server, MongoDB,
  Redis, Kafka, RabbitMQ, NATS, nginx, the dotnet CLI against nuget.org). A skill's code block and the
  tested file can't drift apart.
- **All 39 of them also have story tests** (a real situation as Given / When / Then) **and production
  tests** (the same code without ICU or tzdata, in UTC, as on a slim image). Bugs they found along the
  way are in the 0.1.x notes below: SqlClient refuses to connect without ICU, OpenIddict 6 logout throws
  on EF Core 10, Quartz drops runs missed during downtime, paging on a shared timestamp loses rows, a
  manual "staging" deploy reached production.
- New since ECC: `dotnet-upgrade`, `msbuild`, heartbeat triage in `production-diagnostics`, risk
  ranking in `test-coverage`, and evals for `/full-review` and `/health-check`.

## 0.1.36 — what the deploy workflow decides
- `cicd-github-actions` 1.2.0, the last skill with code to get story and production tests:
  - **Story:** a manual deploy that chose staging, run from `main`, went to production too; the
    production job now runs only for a manual run that chose it.
  - The deployed tag is the commit, not `main` (the same string on every push, so nothing rolled out).
  - Permissions per job instead of for the whole workflow.
  - The PR pipeline runs production-condition tests in their own step (no ICU, no tzdata, UTC). The
    production test checks that step against the conditions it runs under itself.
  - The workflows are read with YamlDotNet; job conditions go through a small evaluator for GitHub's
    expression syntax.
- Every skill with tested code now has both kinds of test.

## 0.1.35 — paging that doesn't lose rows
- `efcore-patterns` 2.4.0: the page order must be unique. Tested as a story on PostgreSQL and SQL Server:
  five visits saved in one instant, paged two at a time by timestamp alone, show two and lose three with
  no error; ending the order with the id, and carrying it in the cursor, returns all five. Also: what
  `AsSplitQuery()` costs (round trips, no shared snapshot, unique order with `Skip`/`Take`), and when
  `AsNoTrackingWithIdentityResolution()` is worth it.
- `dba-reviewer`: two checklist lines for the above.

## 0.1.34 — build outputs that can't clash
- `msbuild` 1.1.0: outputs through `UseArtifactsOutput` with an explicit `ArtifactsPath`. Tested: each
  project gets its own `artifacts/bin` and `artifacts/obj` folder; one `obj` set in
  `Directory.Build.props` puts every project in the same folder (one `project.assets.json` for all);
  and the default artifacts path follows the nearest `Directory.Build.props`, so a nested one moves the
  test projects to `tests/artifacts`.

## 0.1.33 — MCP servers: what read-only means
- Rules: a repo's `.mcp.json` is reviewed like its hooks, and a read-only MCP server isn't a boundary
  while its CLI is allowed: deny the CLI's write commands too. A read-only docs server, when connected,
  is where package questions go before asking the developer.
- README: Microsoft Learn's MCP server as a recommended docs source, and a deny example for CLIs.

## 0.1.32 — MSBuild and central package versions
- `msbuild` (new): `Directory.Build.props` for shared settings, Central Package Management for one
  version per package, moving a solution onto it, and finding out why the build or restore did what it
  did (`-getProperty`, `-pp`, `dotnet nuget why`, binary logs replayed to text, and why a binary log is
  kept private). Tested by restoring a sample solution with the real CLI: a transitive package with known
  vulnerabilities fails the audit until one central line pins it, a project can't take its own version
  (NU1008) or override the central one (NU1013), a range restores its lowest version, and a nested
  `Directory.Build.props` without the import silently drops the shared settings.
- `zero-vulns`: under Central Package Management a transitive pin is a `PackageVersion` with transitive
  pinning, not a direct reference in each project.
- `rules/testing.md`: the FluentAssertions range restores 7.0.0; raising the lower bound is how a 7.x fix
  comes in.
- `build-error-resolver`: package version questions and build-logic questions go through `msbuild`.

## 0.1.31 — test quality: risk ranking and test review
- `test-coverage`: `scripts/coverage_risk.py` ranks methods from a Cobertura report by CRAP score
  (complexity² × (1 − coverage)³ + complexity), folds async state machines back into their methods,
  leaves constructors out, and marks anything above 30 "test before changing". Tested in CI against a
  fixture report (a new "Skill scripts" step).
- `testing-tdd`: "Reviewing a test", a table of what makes a test unable to fail and what to do instead.
  Tested: a setup copied from the happy path onto a path that returns early is found by `VerifyAll()`.
  `code-reviewer` now reviews the tests in a change against it.

## 0.1.30 — testing what gets logged
- `testing-tdd`: a log line's required fields and forbidden content are tested with `FakeLogger<T>`
  (`Microsoft.Extensions.Diagnostics.Testing`), not a Moq setup on `ILogger.Log`. Tested as a story: the
  careful handler's line carries the booking id and nothing about the patient; the test catches the one
  that logs `{@Command}`.

## 0.1.29 — triage from heartbeat lines
- `production-diagnostics`: a window of heartbeat lines becomes **signals** (what is out of range, with
  the numbers) and **hypotheses** (likely cause, why, next check), most likely first. Rules for the
  queue, threads, CPU, memory near the limit and growing, GC pauses, lock contention and exception
  bursts, with thresholds to tune per service. Tested as a story (an API slow at nine with low CPU points
  at blocked threads, not the database), plus: busy cores are CPU-bound, not starving; memory rising
  through full collections is pressure; one bad line raises nothing; a slim-image run.

## 0.1.28 — the tracking rule, stated precisely
- "`AsNoTracking()` on every read" becomes "on a read that returns entities". Tested on both engines: a
  projection to plain values tracks nothing already, so `AsNoTracking()` there changes nothing and
  `dba-reviewer` no longer reports it; an entity inside a projection (`new { Visit = v }`) is tracked.
  `efcore-patterns`, `dba-reviewer` and `rules/performance.md` say the same.

## 0.1.27 — a skill for moving to .NET 10
- `dotnet-upgrade`: moving a service from .NET 8 or 9 to 10 before both leave support on 10 November
  2026, and turning on nullable in an existing codebase. The order of work, what breaks in a backend
  service, and how to prove nothing changed. Tested on EF Core 10, both engines: a list filter from a
  request still translates under C# 14 (EF 8 and 9 can't, so EF moves with the framework) and no longer
  uses `OPENJSON` on SQL Server; `ExecuteUpdate`'s new lambda with a conditional setter. Linked from
  `dotnet-core`.

## 0.1.26 — story and production tests for the security skills
- `encryption-patterns`, `pii-masking`, `owasp-aspnetcore`, `secret-management` and `auth-patterns` each
  have a story test and a production test. With them, every installed skill with tested code has both.
- What the tests found:
  - **pii-masking:** a national ID or mobile typed in Arabic-Indic digits (`١٠٨٩٢٣٤٥٦٧`) went through the
    log masking whole: the patterns started with `[12]` and `0?5`. They now list the Arabic-Indic digits.
    And neither masking layer touches an exception: `logger.Error(ex, ...)` sends its message unmasked, so
    log the type, or the message as a property.
  - **encryption-patterns:** a legacy CBC value decrypts in any row (it isn't bound to one), which is the
    reason to re-encrypt legacy rows rather than wait for the next edit.

## 0.1.25 — story and production tests for the API and platform skills
- `api-design`, `localization`, `nginx` and `production-diagnostics` each have a story test and a
  production test. Stories: a third code request told to wait while another patient is served, and a
  crash that shows support only a `traceId`; an Arabic phone's reminder (Arabic text, western-digit
  reference, English where Arabic is missing); a 6 MB scan refused by nginx before the app; an exception
  burst that shows in that minute's heartbeat. On a slim image: the JSON localization pattern works, and
  everything that needs a culture fails loudly.
- `CLAUDE.md`: ideas from other projects are rewritten in our own words and code, tested, and never copied.

## 0.1.24 — two new advisories on System.Security.Cryptography.Pkcs
- CVE-2026-70162 and CVE-2026-84008 (denial of service) affect `System.Security.Cryptography.Pkcs` before
  10.0.13, which `Microsoft.Data.SqlClient` brings in. The zero-vulns gate failed the build as it should;
  the test projects pin 10.0.13 until SqlClient moves. Services on SQL Server need the same pin: run
  `dotnet list package --vulnerable --include-transitive`.

## 0.1.23 — story and production tests for the design and testing skills
- `design-patterns`, `ddd-patterns` and `testing-integration` each have a story test and a production
  test. Stories: a late no-show job can't overwrite a completed visit; a late add to a cancelled order is
  refused and the total holds; a patient guessing the next order numbers gets 404 for each. On a slim
  image: Arabic SMS text, Arabic product names and the orders API on PostgreSQL.

## 0.1.22 — story and production tests for the messaging skills
- `polly-resilience`, `worker-patterns`, `kafka-patterns` and `grpc-patterns` each have a story test and a
  production test (no ICU, no tzdata, UTC). Stories: a payment provider's bad minute (the status check is
  retried, the charge is sent once); a deploy with 20 reminders queued and a failing SMS gateway; a lab
  result parked on the dead-letter topic and replayed after the fix; a zero quantity refused with the
  reason. On a slim image: an Arabic payment reference is percent-encoded, Arabic Kafka keys and values
  flow, and gRPC orders keep UTC timestamps and exact money.

## 0.1.21 — CI pinned to Ubuntu 24.04
- GitHub moves `ubuntu-latest` to Ubuntu 26 from 19 October, three days before the release candidate.
  The workflows now name `ubuntu-24.04`, so the move happens on purpose, in its own change, after 0.2.0.

## 0.1.20 — story and production tests for the data skills
- `efcore-patterns`, `dapper-patterns`, `postgresql-patterns`, `sqlserver-patterns`, `mongodb-patterns`,
  `redis-patterns`, `outbox` and `cqrs-eventsourcing` now each have a story test and a production test (no
  ICU, no tzdata, UTC). Stories: a note edited on two devices; an order cancelled mid-scroll (keyset vs
  OFFSET); a pod dying mid-job and releasing its lock; two scanners counting a new product; a push pod
  killed between sending and saving its place; an OTP limit across three pods; a broker down all morning;
  a mistyped command refused by field.
- What the tests found:
  - **outbox:** the inbox consumer counted bookings by the UTC day, so a 01:30 booking in Riyadh landed on
    the day before. It now counts by the clinic's day.
  - **postgresql-patterns:** on a pod in UTC, `DateTime.Now` reads like UTC but has `Kind=Local`, and Npgsql
    refuses it for `timestamptz` all the same.
  - **sqlserver-patterns:** without ICU the service starts and fails on its first query, not at start-up.
  - **mongodb-patterns:** change streams deliver at least once; the push handler records what it sent by
    `_id`, so a restart doesn't push twice.
## 0.1.19 — the review evals, first runs
- `/full-review` with proven and a plain review with only the house rules both found all twelve planted
  findings, without flagging a distractor; `/health-check` graded the service F with the unmeasured parts
  marked N/A. Results in `tests/evals/full-review/results.md`: the fixture is too easy to tell the two
  apart, so harder findings come next.
- `code-health` 1.1.0: when the package scan can't run (no feed), the direct references are checked
  against published advisories and a confirmed vulnerable package counts in Security. The first run left
  `System.Text.Json` 8.0.4 out of the grade because no tool confirmed it.
- `skill-evals`: a command that launches agents can't be run inside a subagent (it has no tool to start
  them); launch them from the main session. A baseline started inside the repo still has the house rules.
- The fixture's two unplanted real defects (column names that differ between Dapper and EF, a missing
  JwtBearer package) are listed in the cases so they count as found.

## 0.1.18 — evals for /full-review and /health-check
- `tests/evals/full-review/PharmacyRefills`: a small service with twelve planted findings (SQL injection, two
  IDORs, PHI in logs, a swallowed `.Result`, a dual write, an unbounded column, an N+1, `System.Text.Json`
  8.0.4 with CVE-2024-43485...) and three distractors, among them a `FromSql($"...")` call that is
  parameterized. Cases in `tests/evals/full-review/evals.md` and `code-health/evals/evals.md`, run per
  `skill-evals`: a fresh subagent per case, with and without proven-dotnet.

## 0.1.17 — the per-project skills tested
- Most per-project skills now show code that runs in CI, with story and production tests. NATS 2.10 and
  RabbitMQ 4.1 join the CI services; the workflows in `cicd-github-actions` are checked by actionlint and
  shellcheck. `bigquery` and `firebase` stay untested (they need Google's services), and the README says so.
- What the tests found:
  - **signalr:** the hub let any client `JoinGroup("patient-42")` and receive another patient's updates.
    Messages now go to the user. Tested: the Redis backplane across two pods, nothing without it, and a
    connection that fails when the load balancer isn't sticky.
  - **nats:** the old setup (a bare `NatsConnection`) can't publish a record: `NatsException`. Queue
    groups, fan-out, wildcards, request/reply with no responder, and at-most-once delivery tested.
  - **rabbitmq-patterns:** it said to default to `RabbitMQ.Client` and showed only MassTransit. Now
    RabbitMQ.Client 7: quorum queues with a delivery limit and dead-lettering (RabbitMQ 4 drops a message
    after 20 tries without one, tested), confirmed mandatory publishes, manual acks, competing consumers.
  - **cap-library:** CAP creates its schema at every start and starts anyway when that fails; publisher
    confirms are off by default; the default retry count is 50. The schema now comes from a reviewed
    script and the service checks it at start-up.
  - **fhir:** responses are matched to requests by the request header's id (R4), not the bundle
    identifier the skill named; `FhirJsonParser` is obsolete in SDK 6.
  - **firebase:** pruning tokens on `InvalidArgument` would delete every token a malformed message was
    sent to.

## 0.1.16 — testing-architecture tested
- `testing-architecture` 2.0.0. The rules run in CI against two copies of a small service, one laid out
  properly and one with the usual mistakes, with story and production tests. What they found:
  - **A rule that selects no types passes.** A renamed namespace turned every NetArchTest rule into one
    that could never fail. Each rule now checks its selection isn't empty.
  - The package version in the skill (`1.4.0`) doesn't exist; 1.3.2 is the latest. ArchUnitNET was called
    a fork; it's a separate library.
  - Rules now return the failing type names, so a failure says which type broke which rule.
  - Assembly scanning registers whatever implements the interface in the assembly: the CQRS samples
    picked up the architecture samples' handlers until those got interfaces of their own.

## 0.1.15 — openiddict-server tested
- `openiddict-server` 2.0.0, tested end to end against SQL Server: login, the code flow with PKCE,
  reference tokens, introspection by an API, refresh, revocation and logout, with story and production
  tests. What they found:
  - **OpenIddict 6 breaks on .NET 10.** It's built against EF Core 9; on EF Core 10 every bulk revoke
    (logout) throws `TypeLoadException` for `SetPropertyCalls`. Sign-in and refresh still work, so it
    shows up only when someone logs out. The samples use OpenIddict 7; a service that can't move yet
    calls `DisableBulkOperations()`.
  - **SqlClient refuses to connect without ICU** ("Globalization Invariant Mode is not supported"): a SQL
    Server service on a slim image without ICU can't reach its database.
  - **Revoking only the refresh token leaves the access token working**; the skill said otherwise. Logout
    now revokes every token of the user.
  - **Without a token-endpoint handler, a refresh keeps the roles from sign-in** for the refresh token's
    lifetime. The handler reloads them.
  - Identity's string columns were unbounded and its keys GUIDs; now bounded, `int` users, `bigint`
    tokens, and OpenIddict's own JSON columns are the recorded exception. Password rules favour length
    over composition. The company-specific phase notes are gone.

## 0.1.14 — healthcare-compliance tested
- `healthcare-compliance` 2.0.0, its code tested in CI against PostgreSQL, with story and production
  tests. What the rewrite and the tests found:
  - **The PHI audit was written beside the save, before it ran:** a failed save still left an audit row
    saying it happened, and new records were audited with id 0. The audit rows now go into the same
    `SaveChanges` (HiLo keys give new records their id first), they name the changed columns but never the
    values, and the service's database role can add audit rows but not change or delete them (tested:
    `42501`).
  - **Consent was checked for the signed-in user**, who is the doctor, not the patient. The command now
    names the patient whose consent is checked.
  - **Data residency was enforced from a request header** the client could leave out. It's now checked in
    configuration at start-up.
  - Legal references cut to the ones verified against published sources (PDPL Articles 4 and 29, the
    72-hour breach notification and five-year processing records from the Implementing Regulations,
    HIPAA §164.312 and §164.316(b)(2)). The invented SDAIA client and the "HIPAA recommended 15 minutes"
    are gone.

## 0.1.13 — testing-tdd tested
- `testing-tdd` 2.0.0. Its examples are now real tests of a small booking aggregate, run in CI with story
  and production tests. What they found:
  - **AutoMoq gives `TimeProvider` the real clock:** it mocks the abstract class and calls the base, so
    a handler built by AutoMoq runs on today's date and a test pinned to a date breaks once it passes.
    The `AutoMoqData` attribute now injects one fixed `FakeTimeProvider`.
  - **AutoFixture's own `FakeTimeProvider` moves on every read:** it fills `AutoAdvanceAmount`.
  - **A unit test that sets a culture crashes without ICU** (`new CultureInfo("en-US")`): unit tests
    don't set one.
  - FluentAssertions resolves 7.x under `[7.0.0,8.0.0)` (tested), and a `Verify(Times.Once)` on the
    save catches a handler that saves twice.
- The skill no longer states a CI-specific coverage setup as a general rule.

## 0.1.12 — dotnet-core tested
- `dotnet-core` 2.0.0, its code tested in CI, with story and production tests. It now covers what its
  description promised (the host, DI lifetimes, options) and wasn't there. What the tests found:
  - **In Production the host doesn't check service lifetimes.** A singleton that takes a scoped service
    builds fine and gives two requests the same "scoped" instance (for a DbContext: two users on one
    context). The skill turns `ValidateScopes` and `ValidateOnBuild` on everywhere; `ValidateOnBuild`
    alone doesn't catch it.
  - **`required` doesn't protect options:** the binder leaves a missing setting null. `[Required]` with
    `ValidateOnStart()` stops the deploy instead of the first request; custom checks must be null-safe,
    or their `NullReferenceException` hides the real message.
  - **A base address without its trailing `/`, or a call path with a leading one, drops the path**
    (`/api/` disappears). Checked at start-up now.
  - The typed-client sample didn't compile (`EnsureSuccessStatusCode` on a `Task`), the named client had
    a URL in code, the `field` sample cached a slug that went stale, the extension-block sample put a
    constraint where C# doesn't allow one, and the anti-patterns code block was never closed.

## 0.1.11 — story and production tests
- A new bar for tested skills: besides the code samples, each one gets **story tests** (a real situation,
  Given / When / Then) and **production tests** (the same code under a slim image: no ICU, no tzdata,
  UTC). CI runs the production tests in their own step under those conditions, and every one checks
  them first (`ProductionConditions.Require()`). `tests/story-and-production.txt` lists the skills that
  must keep both; `check-skill-samples.py` fails if one loses them and lists the 24 still to do.
- Done for `hangfire-patterns` and `quartz-scheduling`. What they found:
  - **Both samples crashed on an image without tzdata:** `FindSystemTimeZoneById("Asia/Riyadh")` throws
    there. They now use `RiyadhTime` (`localization` §7), which falls back to a fixed UTC+3 zone; the
    production tests get 23:00 UTC with no tzdata.
  - **Hangfire lost the zone anyway:** it stores the zone's id and looks it up again by id, which throws
    without tzdata. The setup now registers an `ITimeZoneResolver`, which Hangfire's scheduler, dashboard
    and `AddOrUpdate` all take from DI.
  - **Quartz dropped a run missed while the service was down.** Every start replaces the stored trigger
    and, by default, works the next run out from now. `ScheduleTriggerRelativeToReplacedTrigger = true`
    keeps it; the story runs the missed report once, for the slot it missed, and a second story shows
    the default dropping it.
  - Hangfire: a receipt queued while no worker runs goes out once when a worker starts.
- `tools/ci/refresh-samples.py` rewrites a skill's sample blocks from the tested files.

## 0.1.10 — quartz-scheduling tested
- `quartz-scheduling` 2.0.0, its code tested in CI against PostgreSQL. What the tests and the rewrite found:
  - Quartz's own schema script **drops every Quartz table** by default (`DropDb := 1`). The skill now
    says to set it to 0 and apply it through the pipeline; its `text`/`bytea` columns are a recorded
    exception to the column rules.
  - `UseMicrosoftDependencyInjectionJobFactory()` is obsolete (and breaks a warnings-as-errors build).
  - Cron ran in the pod's time zone (UTC) while the comment said "2 AM"; now `InTimeZone(Asia/Riyadh)`,
    tested as 23:00 UTC, with an explicit misfire rule.
  - `0 */30 8-17` was described as "business hours 8-17"; its last run is 17:30.
  - Admin endpoints paused and resumed jobs that didn't exist without a word; now 404.
  - The health check is unhealthy for a moment at start-up: readiness, not liveness.
- Also tested: no overlapping runs, a restart keeps one stored job, and Quartz's static logger in tests.

## 0.1.9 — hangfire-patterns tested
- `hangfire-patterns` 2.0.0, its code tested in CI against PostgreSQL. What the tests found in the old text:
  - `[AutomaticRetry]` on the job class is ignored when the job is enqueued through its interface:
    the job kept retrying. Filters go on the interface method.
  - The schema was created by the app at startup (`PrepareSchemaIfNecessary = true`), against the
    migrations rule. It's now a pipeline step, and Hangfire's unbounded columns are a recorded exception.
  - A Windows time-zone id that fails on Alpine without ICU; now `Asia/Riyadh`, and 02:00 there is
    tested as 23:00 UTC.
  - Guid job arguments (now `int`), an "idempotent" job that would send twice after a crash, and a
    dashboard filter that left the default local-only filter in place.
  - Queue order is a preference, not a reservation: urgent work gets its own server.
- Also tested: fire-and-forget gets Hangfire's cancellable token, continuations never run after a failed
  parent, and the dashboard returns 401/403/200 by policy.

## 0.1.8 — per-project skills
- `project-skills/`: Cassandra, FHIR, BigQuery, Firebase, SignalR, NATS, RabbitMQ, CAP and GitHub
  Actions. Not installed; copy one into the repo that uses it, so niche skills don't crowd the global
  list. Their code isn't tested in CI yet, and the README says so.

## 0.1.7 — production diagnostics
- `production-diagnostics`: turn "slow, leaking, restarting, starving" into evidence from logs and APM,
  with a symptom playbook, the container GC facts behind restarts, and safe requests to whoever runs the
  cluster (no memory dumps by default). Its runtime heartbeat, one log line a minute with the runtime's
  own counters, is tested in CI.
- Every skill and command the content mentions now exists, and the content check fails if one goes
  missing.

## 0.1.6 — handover, stories, lessons, scaffolding and service docs
- `/handover`: a vacation handover across all your repos. One read-only analyst per repo reads the
  journal, surviving sessions, checkpoints, ADRs and git in parallel; every item says where it came
  from, and anything git alone shows becomes a question for you. Writes Markdown, Teams and Notion.
  A team layer can add a `handover-<team>` skill with its own pre-fills.
- `/stories`: epics, stories and sub-tasks from requirements or from existing code, with a reviewer
  that grades the draft and fixes it before you see it. Exports Markdown and a Jira CSV.
- `/lessons` and `/improve`: capture what a session taught, fold it in one approved change at a time,
  and audit the harness against its own rules.
- `/scaffold` (including from existing SQL) and `/document` (a service page grounded in the code, with
  its own review gate).
- Settings keep session history for 120 days, so `/handover` can still read it after a long stretch.
- CI checks that reviewers and analysts stay read-only, and tests the handover helper scripts.

## 0.1.5 — agents and commands
- 15 agents: planner, architect, tdd-guide, the three read-only reviewers (code, security, DBA),
  e2e-runner, build-error-resolver, refactor-cleaner, doc-updater, devops-engineer, coverage-analyst,
  health-analyst, pattern-analyst and the opt-in compliance-auditor. All run on Opus.
- 20 commands, among them `/plan-feature`, `/tdd`, `/full-review`, `/quality-gate`, `/coverage`,
  `/health-check`, `/checkpoint`, `/sleep`, `/wake-up` and `/version` (which now reads the installer's
  registry, so it shows every layer installed).
- 21 more skills behind them: the plain-writing layer, the parity gate for refactors, coverage and
  health grading, TDD, zero known vulnerabilities, caching, scheduling (Quartz, Hangfire, CronJobs),
  Docker, Kubernetes, Aspire, Azure, k6, OpenIddict and others.
- The settings start worktrees from the current commit (`worktree.baseRef: head`), which the parity
  gate relies on.

## 0.1.4 — the Roslyn server
- `proven-roslyn-mcp`, an MCP server that answers symbol questions (who calls this, where is it
  defined, what implements it, is it dead) from Roslyn instead of text search, plus a safe rename.
  Install it with `install-roslyn.sh` / `install-roslyn.ps1`; it registers as `proven-roslyn`.
- Built and packed on Linux and Windows in CI, with regression tests for the load failures seen in real
  use (a warm-up that waited on itself, `.slnx` files, several solutions under one folder).
- The layer's settings raise the MCP connect timeout so a large solution can finish loading.

## 0.1.3 — the hooks
- Python hooks, installed in `~/.claude/hooks/proven/` and wired into `settings.json` by the installer:
  session start and checkpoint, the work journal (raw capture with personal data and secrets masked),
  formatting after edits, pre-compact state, the end-of-turn hook, the subagent log, and a guard that
  stops a Roslyn rename from editing the main checkout while working in a worktree.
- The installer starts hooks with the right Python for the machine (`python3` on macOS and Linux,
  `python` or the `py` launcher on Windows), so they don't fail where `python` doesn't exist.
- Settings this layer adds: its hook profile, the task list switch, and a deny list for destructive
  shell commands. Nothing else of yours is changed.
- Checked with a real Claude Code session: the hooks fire from the installed paths.

## 0.1.2 — the tested skills
- 23 skills whose code runs in CI against real dependencies: API design, auth, CQRS, Dapper, DDD,
  EF Core, encryption, gRPC, Kafka, localization, MongoDB, nginx, outbox, OWASP, PII masking, Polly,
  PostgreSQL, Redis, secret management, SQL Server, integration testing, workers, design patterns.
- `tests/SkillSamples.Tests`: the code the skills show, run against PostgreSQL 17, SQL Server 2022,
  MongoDB 7 (replica set), Redis 7, Kafka 3.9 and nginx, in two parallel CI jobs. A skill marks each
  tested block with `<!-- sample: path -->`, and CI fails if the block and the file drift apart.
- Fixed a flaky test setup found on the first public run: test classes run in parallel (the runner
  config that said otherwise was never copied to the output), and the MongoDB fixture dropped every
  test database when its class finished, including another class's database mid-test. Each fixture now
  drops only its own; the misleading config is gone.

## 0.1.1 — the rules
- The always-on instructions (`core.md`) and the ten rule files: architecture, ASP.NET Core, C#,
  coding style, EF Core, git, performance, security, testing, and agent routing. Where teams
  reasonably differ (mocking library, branch model, key type), the rules give a default and say "unless
  your team's rules say otherwise".
- The lightweight ADR template.
- A content check in CI: `core.md` under 200 lines, ASCII-only PowerShell, and a list of the skills and
  commands the rules mention that haven't moved in yet.

## 0.1.0 — the installer
- `tools/layer.py` installs, updates and uninstalls a layer in `~/.claude` without touching the user's
  own files or settings. Tested on Linux and Windows.
