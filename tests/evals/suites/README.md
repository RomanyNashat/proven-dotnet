# Eval suites

A suite is a fixed set of fix evals, run the same way before and after a change to the harness. A change
is kept only if no case got worse.

**EV1** (`ev1.json`) is four fixtures, one per kind of work: review and fix a service (`fix-labs`), build
a desk that refuses abuse (`fix-abuse`), write tests that catch planted bugs (`fix-qa`), and move a
service to .NET 10 (`fix-upgrade`). Each runs three times with the whole harness installed, and hidden
tests the run can't see grade it.

## Running it

Actions → `eval-suite` → Run workflow. `ref` is the harness to install (empty: the branch it runs on).
It needs the `CLAUDE_CODE_OAUTH_TOKEN` secret (`claude setup-token` on the account whose usage it
spends) or `ANTHROPIC_API_KEY`. Twelve runs go one after another; each is about $9 to $11 of Claude Code's
own estimate. One run per fixture (`runs: 1`) checks the plumbing.

## Reading the result

The summary has one row per fixture: runs, builds, planted problems fixed and old behaviour kept (the
average run), and the median run's turns, tokens (subagents included, cache reads left out), cost and
minutes. With a baseline, each cell reads `before → after`, and any case that passes in fewer runs than
before is listed as worse and fails the job.

Each run that lost points is tagged:

| Tag | Means |
|---|---|
| `not-isolated` | the run can't prove it loaded its own arm and nothing else, so it isn't scored (below) |
| `left-nothing` | no service copy came back to grade |
| `limit` | the run hit a usage or rate limit |
| `error` | Claude Code ended in an error, or left no usage |
| `no-build` | the hidden tests couldn't build against it |
| `regression` | a test of what already worked failed |
| `missed` | a planted problem stayed |

A run tagged `left-nothing`, `limit` or `error` says nothing about the harness, so no average, median, noise floor or
comparison includes it. The report lists it under **Not counted**, with the reason.

## When the usage limit runs out

The run it stops is kept, its job fails with the time the limit resets (when Claude Code gives one), and the runs after it
fail without starting. The runs that finished still count. Later, run what is missing with the same commit's full SHA in
`ref`, download each round's `suite-result`, and join them:

```
python3 tests/evals/tools/suite.py merge first/ev1-result.json second/ev1-result.json > ev1-result.json
```

A round can be split on purpose this way: three rounds of `runs: 1` give what one round of three gives. `merge` refuses
parts that differ in suite, arm, commit, fixtures, cases, model, effort or Claude Code version, a counted run that can't
prove its isolation, and the same run twice. It can't see a change to a fixture's own files, so join only rounds started
from branches where `tests/evals/<fixture>/` is the same.

## How much code a run left

Beside each run's tags and failed cases the report shows its production lines: C# lines that hold code, without tests,
comments, blank lines, generated files or build output, and the change from the original service. Two runs can both do the
job, one in 40 lines and one in 400, and the verdict alone doesn't show it. It is a number to read. No rule passes
or fails on it, and fewer lines with a failed case is not better.

## What each run loaded

A run counts only if it loaded its own part of the harness and nothing of the machine it ran on. Each run keeps
`loaded.json`: its arm, commit, model, effort and settings, and what the session itself reported (skills, agents,
plugins, servers, the memory folder, each instruction file it read). Auto memory and MCP servers are off in every arm.

- A run folder with a `CLAUDE.md`, rules or skills in a folder above it is refused before Claude starts, and so is a
  machine with managed settings.
- A run whose record is missing, or shows something else, is tagged `not-isolated`. It isn't scored, the report
  fails, and the result can't be a baseline or set a noise floor. `run-queue.sh` stops there, before the next run.
- The fixtures take turns, and in `run-queue.sh` the arms do too, so a slow hour or a usage limit falls on all
  of them alike.

`python3 tests/evals/tools/loaded.py check <run>/loaded.json <arm>` says why one run is refused. Runs from before
0.3.150 kept no record, so they can't be compared with new ones here.

## The noise floor

Two runs of the same harness don't score the same: the model varies. Before comparing a change, run the
suite twice at one commit, with that commit's full SHA in `ref` both times, and compare the two results:

```
python3 tests/evals/tools/suite.py noise first/ev1-result.json second/ev1-result.json
```

Per fixture it gives the floor, the largest difference in a case's pass rate between the two, and the
cases that differed. A before-and-after difference no larger than the floor is not shown by the suite.
It refuses two results of different commits, or a result whose runs installed more than one (each run
keeps the SHA it installed, and the result lists them as `refs`).

## With and without the harness

`arms: with-proven no-rules` runs each fixture twice as often in one round: with the whole harness, and the model alone.
The arms take turns. The report ends with how many cases pass more often with the harness and how many less often, by
name, and what each arm cost. A worse case doesn't fail the job: it is what the round is for.

`arms: no-rules` runs the model alone, for the half of a round that is still missing; compare the two results with
`versus`. Both arms double the runs, so that isn't the default. To set the differences beside the noise, download both rounds and add
the two results that measured the floor:

```
python3 tests/evals/tools/suite.py versus ev1-result.json ev1-no-rules-result.json first/ev1-result.json second/ev1-result.json
```

## The baseline

Download `suite-result` from a run at `main`, and commit its `ev1-result.json` here as
`ev1-baseline.json`. Later runs compare against it. Move it forward only after a change passed.

On the laptop the same pieces run by hand: `tools/run-round.sh` for each run into
`runs/suite-<fixture>-<n>`, each fixture's `tools/grade-one.sh runs/suite-<fixture>-<n>/work with-proven-<n>
results/<fixture>`, then `python3 tools/suite.py collect suites/ev1.json runs results` and `report`.
