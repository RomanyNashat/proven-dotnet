"""An eval suite: a fixed set of fix evals run the same way before and after a change to the harness.

    python3 tools/suite.py plan <suite.json> [runs [arms]]           # the runs, as a JSON matrix
    python3 tools/suite.py collect <suite.json> <runs> <results> [arm]   # one result file (JSON, to stdout)
    python3 tools/suite.py versus <with> <without> [<first> <second>]    # what the harness changed, in one round
    python3 tools/suite.py report <result.json> [<baseline.json>]    # Markdown; exit 1 if a case got worse
    python3 tools/suite.py noise <first.json> <second.json>          # the noise floor of two runs of one SHA
    python3 tools/suite.py merge <result.json> <result.json>...      # one result from several rounds at one SHA (JSON)
    python3 tools/suite.py limit <run folder>                        # exit 1 if the usage limit stopped this run, 2 on a fault

`<runs>` holds what each run kept, one folder per run named `suite-<fixture>-<n>` (its `usage.json`,
`stderr.txt`, `transcript.jsonl`); `<results>` holds what each fixture's `grade-one.sh` wrote, under `<results>/<fixture>/`,
the runs graded as `<arm>-<n>`. A suite's result is a baseline once it is committed beside the suite as
`<name>-baseline.json`, and only a result of the suite's own arm is offered as one; `report` compares against it with the eval gate's rule (`gate.py check`): a case
that passes in fewer runs than before fails, and so do fewer runs.

`noise` reads two results of the same suite with the harness at the same commit (each run keeps the SHA
it installed, in `ref.txt`): whatever differs between them is noise, not the harness. Per fixture it lists
each case whose pass rate differs and the floor, the largest difference (`gate.py noise`). A later
before-and-after difference no larger than the floor is not shown by the suite. It refuses two results
of different suites, arms or commits, or a result whose runs installed more than one commit.

`versus` compares two arms of one round: the harness, and the model alone (`no-rules`), at one commit. It counts the
cases that pass more often with the harness and those that pass less often, and names them. Given the two results
that set the noise floor, a difference no larger than a fixture's floor is counted apart. It is something to read:
a worse case doesn't fail it.

Each run gets tags for why it lost points, so a drop says where to look: `left-nothing` (no service copy
came back), `limit` (it hit a usage or rate limit), `error` (Claude Code ended in an error), `no-build`,
`regression` (a test of what already worked failed), `missed` (a planted problem stayed).

A run tagged `left-nothing`, `limit` or `error` says nothing about the harness, so it isn't counted: it is out of the
averages, `noise` and `versus`, and each of them lists it under "Not counted" with the reason. When the limit stops a run
its message is in the text of the result, with `success` for a subtype and only an exit code in stderr, so that text,
the result's `api_error_status` and `error`, and the session's last message are read too. `limit` lets the workflow stop a
round there.

`merge` joins results of the same suite, arm and commit, run in pieces, into the result one round would have given; runs
are numbered again in the order given. It refuses, and says why, parts that differ in suite, arm, commit, fixtures, cases,
model, effort or Claude Code version, a counted run that can't prove its isolation, and a run that is there twice (the same
session, or, in a result that kept none, the same usage to the last token and cent).

Each run also keeps what it loaded (`loaded.json`, by loaded.py). A run that can't prove it loaded its own arm and
nothing else is tagged `not-isolated`, isn't scored, and fails the report and the noise floor: its score may be good or
bad for a reason that isn't the harness.

Beside its verdict each run shows the production code it left: lines of C# that hold code, without tests, comments,
blank lines, generated files or build output, and the change from the original. It is there to read (two runs that both
did the job, one in 40 lines and one in 400), and no rule here passes or fails on it.
"""
import json
import pathlib
import re
import statistics
import sys
import traceback

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import gate  # noqa: E402
import grade  # noqa: E402
import loaded  # noqa: E402

EVALS = pathlib.Path(__file__).resolve().parent.parent
TEST_PROJECT = re.compile(r"Microsoft\.NET\.Test\.Sdk|<IsTestProject>\s*true|xunit|NUnit|MSTest", re.IGNORECASE)
TEST_FOLDER = re.compile(r"^[Tt]ests?$|\.\w*Tests?$")
NOT_PRODUCTION = re.compile(r"(Tests|\.g|\.g\.i|\.Designer|\.generated)\.cs$", re.IGNORECASE)
# Strings are matched before comments, so a // inside one stays: raw, verbatim, plain, char.
CODE = re.compile(r'(?P<text>(?P<q>"{3,}).*?(?P=q)|\$?@\$?"(?:""|[^"])*"|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])+\')|//[^\n]*|/\*.*?(?:\*/|\Z)',
                  re.DOTALL)
LIMIT = re.compile(r"usage limit|rate.?limit|limit reached|429|overloaded", re.IGNORECASE)
# The final text of a run the limit stopped. Only at its start: a review's own report may talk about rate limits.
LIMIT_TEXT = re.compile(r"\s*(?:you['\u2019]ve hit your [\w -]*limit|(?:claude ai )?usage limit reached|[\w-]+ limit reached)", re.IGNORECASE)
RESETS = re.compile(r"\bresets\s+(?:at\s+)?([^\n.|]+)", re.IGNORECASE)
NOT_COUNTED = {"limit": "the usage limit ran out", "error": "Claude Code ended in an error", "left-nothing": "no service copy came back"}


def load(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def keep_as(suite, arm):
    """What a run's folder starts with: `suite` for the suite's own arm, the arm's name for another."""
    return "suite" if arm == suite["arm"] else arm


def own_arm(result):
    """The arm this result's suite measures: the only one whose result can be its baseline."""
    specs = map(load, (EVALS / "suites").glob("*.json"))
    return next((spec["arm"] for spec in specs if spec.get("name") == result["suite"]), "with-proven")


def plan(suite, runs=None, arms=None):
    n = int(runs or suite["runs"])
    # The fixtures take turns, so a slow or limited hour doesn't fall on one of them alone.
    # The arms of one round do too.
    return [{"fixture": f, "n": i, "arm": arm, "keep": f"{keep_as(suite, arm)}-{f}-{i}"}
            for i in range(1, n + 1) for f in suite["fixtures"] for arm in arms or [suite["arm"]]]


def tokens(usage):
    """Every token the run used, its subagents included (modelUsage counts them), cache reads apart."""
    models = usage.get("modelUsage") or {}
    if models:
        used = sum((m.get("inputTokens") or 0) + (m.get("outputTokens") or 0) + (m.get("cacheCreationInputTokens") or 0)
                   for m in models.values())
        cached = sum(m.get("cacheReadInputTokens") or 0 for m in models.values())
        return used, cached
    u = usage.get("usage") or {}
    if not u:
        return None, None
    return ((u.get("input_tokens") or 0) + (u.get("output_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0),
            u.get("cache_read_input_tokens") or 0)


def production_lines(service):
    """Lines of C# that hold production code in a service's folder, or None when there is no folder."""
    if not service.is_dir():
        return None
    tests = {p.parent for p in service.rglob("*.csproj") if TEST_PROJECT.search(p.read_text(encoding="utf-8", errors="replace"))}
    total = 0
    for path in service.rglob("*.cs"):
        folders = path.relative_to(service).parts[:-1]
        if (path.is_symlink() or NOT_PRODUCTION.search(path.name) or tests & set(path.parents)
                or any(f in ("bin", "obj") or TEST_FOLDER.search(f) for f in folders)):
            continue
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        code = CODE.sub(lambda m: m["text"] or "\n" * m[0].count("\n"), text)
        total += sum(1 for line in code.splitlines() if line.strip())
    return total


def ending(kept):
    """How a run ended: its usage.json, its stderr, the transcript's result, and the error on its last message, if any."""
    def text(name):
        return (kept / name).read_text(encoding="utf-8", errors="replace") if (kept / name).exists() else ""

    usage, result, last = loaded.read(kept / "usage.json") or {}, {}, {}
    if (kept / "transcript.jsonl").exists():
        for event in loaded.rows(kept / "transcript.jsonl"):
            kind = event.get("type") if isinstance(event, dict) else None
            if kind == "result":
                result = event
            elif kind == "assistant":
                last = event
    return usage, text("stderr.txt"), result, last.get("error")


def limit_hit(usage, stderr, result, last_error):
    """Whether the usage limit stopped the run, and when it resets if the message says so."""
    said = [str(end.get("result") or "") for end in (usage, result)]
    hit = (LIMIT.search(stderr) or LIMIT.search(str(usage.get("subtype") or "")) or any(map(LIMIT_TEXT.match, said))
           or any(end.get("api_error_status") == 429 for end in (usage, result))
           or "rate_limit" in (usage.get("error"), result.get("error"), last_error))
    resets = next((m[1].strip() for text in said if hit and (m := RESETS.search(text))), None)
    return bool(hit), resets


def limit_line(resets):
    return "The usage limit ran out." + (f" It resets {resets}." if resets else "")


def run_record(kept, graded, manifest, arm):
    usage, stderr, result, last_error = ending(kept)
    limited, resets = limit_hit(usage, stderr, result, last_error)
    used, cached = tokens(usage)
    proof = loaded.read(kept / "loaded.json")
    isolation = loaded.problems(proof, arm)
    tags = ["not-isolated"] if isolation else []
    if graded is None:
        tags.append("left-nothing")
    if limited:
        tags.append("limit")
    if usage.get("is_error") or (not usage and kept.exists()):
        tags.append("error")
    failed = []
    if graded is not None:
        if not graded["built"]:
            tags.append("no-build")
        failed = sorted(k for k, ok in graded["results"].items() if not ok)
        if any(k in manifest["regressions"] for k in failed):
            tags.append("regression")
        if any(k in manifest["findings"] for k in failed):
            tags.append("missed")
    return {"turns": usage.get("num_turns"), "minutes": round((usage.get("duration_ms") or 0) / 60000, 1),
            "cost": usage.get("total_cost_usd"), "tokens": used, "cache_reads": cached,
            "failed": failed, "tags": tags, "production_lines": production_lines(kept / manifest["service"]),
            "isolation": isolation, "loaded": loaded.summary(proof), "resets": resets, "session": result.get("session_id")}


def why_not_counted(run):
    """Why this run says nothing about the harness, or an empty string when it does."""
    why = next((reason for tag, reason in NOT_COUNTED.items() if tag in run["tags"]), "")
    return why + (f", resets {run['resets']}" if "limit" in run["tags"] and run.get("resets") else "")


def not_counted(*results):
    """A table of the runs left out of the numbers, with the reason; no lines when every run counts."""
    rows = [f"| {result['arm']} | {name} | {n} | {why} |" for result in results for name, fx in result["fixtures"].items()
            for n, run in fx["runs"].items() if (why := why_not_counted(run))]
    return ["", "**Not counted** (they say nothing about the harness, so no number here includes them):", "",
            "| Arm | Fixture | Run | Why |", "|---|---|---|---|", *rows] if rows else []


def isolation_problems(run):
    """A result from before the record has none, so none of its runs is proven."""
    return run.get("isolation", ["no record of what it loaded"])


def refused(result):
    """The runs that would count but don't prove their isolation."""
    return [f"{name} run {n}: {'; '.join(why)}" for name, fx in result["fixtures"].items() for n, run in fx["runs"].items()
            if (why := isolation_problems(run)) and not why_not_counted(run)]


def counted(fx):
    return [run for run in fx["runs"].values() if not why_not_counted(run) and not isolation_problems(run)]


def scores(fx, arm):
    """The gate's scores for a fixture, from the runs that count. With none, the arm is still there, at no runs."""
    runs, cases = counted(fx), fx["findings"] + fx["regressions"]
    return {"arms": {arm: {"runs": len(runs), "built": sum("no-build" not in run["tags"] for run in runs),
                           "passes": {case: sum(case not in run["failed"] for run in runs) for case in cases} if runs else {}}}}


def load_result(path):
    """A result file. Its scores are worked out again, so one kept when dead runs still counted reads the same way."""
    result = load(path)
    for fx in result["fixtures"].values():
        fx["scores"] = scores(fx, result["arm"])
    return result


def refs(runs_dir, prefix="suite"):
    """The commits the runs installed, from each run's ref.txt."""
    found = set()
    for kept in pathlib.Path(runs_dir).glob(f"{prefix}-*"):
        ref = kept / "ref.txt"
        if ref.exists() and ref.read_text(encoding="utf-8").strip():
            found.add(ref.read_text(encoding="utf-8").strip())
    return sorted(found)


def collect(suite, runs_dir, results_dir, evals=EVALS, arm=None):
    arm = arm or suite["arm"]
    prefix = keep_as(suite, arm)
    out = {"suite": suite["name"], "arm": arm, "planned": suite["runs"], "refs": refs(runs_dir, prefix), "fixtures": {}}
    for fixture in suite["fixtures"]:
        manifest = load(evals / fixture / "fixture.json")
        folder = pathlib.Path(results_dir) / fixture
        table = grade.grade(evals / fixture, folder)[1] if folder.is_dir() else {}
        graded = {name: {"built": c["built"], "results": {k: ok for k, (ok, _) in c["results"].items()}}
                  for name, c in table.items()}
        kept_runs = sorted(pathlib.Path(runs_dir).glob(f"{prefix}-{fixture}-*"), key=lambda p: int(p.name.rsplit("-", 1)[1]))
        runs = {}
        for kept in kept_runs:
            n = kept.name.rsplit("-", 1)[1]
            runs[n] = run_record(kept, graded.get(f"{arm}-{n}"), manifest, arm)
        out["fixtures"][fixture] = {
            "findings": manifest["findings"], "regressions": manifest["regressions"],
            "fixture_problems": grade.problems(manifest, table) if table else ["not graded"],
            "runs": runs, "production_lines": production_lines(evals / fixture / manifest["service"]),
        }
        out["fixtures"][fixture]["scores"] = scores(out["fixtures"][fixture], arm)
    return out


def same_run(a, b):
    """Two records of one run: the same session or, where one of them kept none, the same usage exactly."""
    if a.get("session") and b.get("session"):
        return a["session"] == b["session"]
    if why_not_counted(a) or why_not_counted(b):
        return False  # runs that never started all look alike
    keys = ("turns", "minutes", "cost", "tokens", "cache_reads", "failed")
    return all(a.get(key) == b.get(key) for key in keys)


def mixed(parts):
    """Why these results can't be one; empty when they can."""
    first, found = parts[0], []
    for i, part in enumerate(parts, 1):
        found += [f"part {i} is the {key} {part[key]}, not {first[key]}" for key in ("suite", "arm") if part[key] != first[key]]
        if len(part["refs"]) != 1:
            found.append(f"part {i}'s runs installed {len(part['refs'])} commits, not one")
        elif len(first["refs"]) == 1 and part["refs"] != first["refs"]:
            found.append(f"part {i} ran the harness at {part['refs'][0][:7]}, not {first['refs'][0][:7]}")
        if set(part["fixtures"]) != set(first["fixtures"]):
            found.append(f"part {i} has other fixtures: {', '.join(part['fixtures'])}, not {', '.join(first['fixtures'])}")
        found += [f"part {i}'s {name} checks other cases than part 1's" for name, fx in part["fixtures"].items()
                  if name in first["fixtures"] and any(fx[key] != first["fixtures"][name][key] for key in ("findings", "regressions"))]
        found += [f"part {i}'s {r}" for r in refused(part)]
    for key in ("model", "effort", "version"):
        values = {str((run.get("loaded") or {}).get(key)) for part in parts for fx in part["fixtures"].values() for run in counted(fx)}
        if len(values) > 1:
            found.append(f"different {key}: {', '.join(sorted(values))}")
    return found


def merge(parts):
    """The one result these parts of a round make together, and the refusals if they can't be joined."""
    refusals = mixed(parts)
    if refusals:
        return None, refusals
    first = parts[0]
    out = {"suite": first["suite"], "arm": first["arm"], "refs": first["refs"],
           "planned": max(part.get("planned", 1) for part in parts), "fixtures": {}}
    for name, fx in first["fixtures"].items():
        taken = []
        for i, part in enumerate(parts, 1):
            for n, run in part["fixtures"][name]["runs"].items():
                refusals += [f"part {i}'s {name} run {n} is part {j}'s run {m}" for j, m, other in taken if same_run(run, other)]
                taken.append((i, n, run))
        joined = {**fx, "runs": {str(n): run for n, (_, _, run) in enumerate(taken, 1)},
                  "fixture_problems": sorted({p for part in parts for p in part["fixtures"][name]["fixture_problems"]})}
        out["fixtures"][name] = {**joined, "scores": scores(joined, first["arm"])}
    return (None, refusals) if refusals else (out, [])


def summary(fx, arm):
    s = fx["scores"]["arms"].get(arm, {"runs": 0, "built": 0, "passes": {}})
    runs = counted(fx)
    n = s["runs"] or 1

    def median(key):
        values = [r[key] for r in runs if r.get(key) is not None]
        return statistics.median(values) if values else None

    finding_passes = sum(s["passes"].get(k, 0) for k in fx["findings"])
    regression_passes = sum(s["passes"].get(k, 0) for k in fx["regressions"])
    return {"runs": s["runs"], "built": s["built"], "fixed": finding_passes / n, "kept": regression_passes / n,
            "turns": median("turns"), "tokens": median("tokens"), "cost": median("cost"), "minutes": median("minutes")}


def fmt(value, kind):
    if value is None:
        return "?"
    if kind == "tokens":
        return f"{value / 1000:,.0f}k"
    if kind == "cost":
        return f"${value:.2f}"
    if kind in ("fixed", "kept"):
        return f"{value:.1f}"
    return f"{value:g}" if isinstance(value, float) else str(value)


def lines_cell(run, original):
    now = run.get("production_lines")
    if now is None:
        return "?"
    return str(now) if original is None else f"{now} ({now - original:+d})"


def report(result, baseline=None):
    arm = result["arm"]
    lines = [f"## {result['suite']}: {arm}", ""]
    head = "| Fixture | Runs | Built | Fixed (avg) | Kept (avg) | Turns | Tokens | Cost | Minutes |"
    lines += [head, "|---|---|---|---|---|---|---|---|---|"]
    failures = []
    not_isolated = refused(result)
    for name, fx in result["fixtures"].items():
        now = summary(fx, arm)
        was = summary(baseline["fixtures"][name], arm) if baseline and name in baseline.get("fixtures", {}) else None

        def cell(key, total=None):
            text = fmt(now[key], key) + (f" / {total}" if total is not None else "")
            return f"{fmt(was[key], key)} → {text}" if was else text

        lines.append(f"| {name} | {now['runs']} | {cell('built')} | {cell('fixed', len(fx['findings']))} | "
                     f"{cell('kept', len(fx['regressions']))} | {cell('turns')} | {cell('tokens')} | {cell('cost')} | {cell('minutes')} |")
        if was:
            bad, _ = gate.check(baseline["fixtures"][name]["scores"], fx["scores"])
            failures += [f"{name} {line}" for line in bad]
    lines += ["", "Turns, tokens, cost and minutes are the median run. Tokens leave out cache reads; cost is Claude Code's "
              "own estimate (on a subscription it is usage, not a bill).", "", "| Fixture | Run | Tags | Failed cases | Production lines |",
              "|---|---|---|---|---|"]
    for name, fx in result["fixtures"].items():
        for n, r in fx["runs"].items():
            lines.append(f"| {name} | {n} | {', '.join(r['tags']) or 'clean'} | {', '.join(r['failed']) or '-'} | "
                         f"{lines_cell(r, fx.get('production_lines'))} |")
    lines += ["", "Production lines are C# lines that hold code (no tests, comments or generated files), with the change "
              "from the original. The number is there to read beside the failed cases; it isn't a pass or a fail."]
    lines += not_counted(result)
    if not_isolated:
        lines += ["", "**Refused, not scored** (the run doesn't prove it loaded its own arm and nothing else):"]
        lines += [f"- {r}" for r in not_isolated]
    problems = [f"{name}: {p}" for name, fx in result["fixtures"].items() for p in fx["fixture_problems"]]
    if problems:
        lines += ["", "**The fixture itself is off** (its original or reference graded wrong):"] + [f"- {p}" for p in problems]
    if baseline:
        lines += ["", "### Against the baseline", ""]
        lines += [f"- **worse:** {f}" for f in failures] or ["- No case got worse."]
    elif arm != own_arm(result):
        lines += ["", f"This is {'the model alone' if arm == 'no-rules' else f'the {arm} arm'}. Set it beside the harness's own result with `suite.py versus`."]
    elif not_isolated:
        lines += ["", "No baseline yet, and this result can't be one: run the refused runs again first."]
    elif short := [f"{name} has {fx['scores']['arms'][arm]['runs']} of {result['planned']}" for name, fx in result["fixtures"].items()
                   if fx["scores"]["arms"][arm]["runs"] < result.get("planned", 1)]:
        lines += ["", f"No baseline yet, and this result can't be one: too few runs count ({', '.join(short)}). Run the "
                  "missing ones at the same commit and join the results with `suite.py merge`."]
    else:
        lines += ["", "No baseline yet: commit this result as the suite's baseline to compare the next change against it."]
    return "\n".join(lines), failures + [f"{r} (not isolated)" for r in not_isolated]


def noise(first, second):
    """Markdown on the noise floor of two results at one commit, and the refusals if they can't be compared."""
    refusals = []
    for key in ("suite", "arm"):
        if first.get(key) != second.get(key):
            refusals.append(f"different {key}: {first.get(key)} and {second.get(key)}")
    for name, result in (("first", first), ("second", second)):
        if len(result.get("refs", [])) != 1:
            refusals.append(f"the {name} result's runs installed {len(result.get('refs', []))} commits, not one")
        refusals += [f"the {name} result's {r}" for r in refused(result)]
    if not refusals and first["refs"] != second["refs"]:
        refusals.append(f"different commits: {first['refs'][0]} and {second['refs'][0]}")
    if refusals:
        return "", refusals
    arm = first["arm"]
    lines = [f"## {first['suite']} noise floor: {arm} at {first['refs'][0][:7]}", "",
             "| Fixture | Runs | Floor | Cases that differ (first, second) |", "|---|---|---|---|"]
    for name, fx in first["fixtures"].items():
        other = second["fixtures"].get(name)
        a = fx["scores"]["arms"].get(arm, {"runs": 0})
        b = (other or {}).get("scores", {}).get("arms", {}).get(arm, {"runs": 0})
        if not a["runs"] or not b["runs"]:
            lines.append(f"| {name} | {a['runs']} and {b['runs']} | can't measure: a result has no runs | - |")
            continue
        differ, floor = gate.noise({"arms": {"first": a, "second": b}}, "first", "second")
        cases = ", ".join(f"{c} ({x:.2f}, {y:.2f})" for c, x, y in differ) or "none"
        lines.append(f"| {name} | {a['runs']} and {b['runs']} | {floor:.2f} | {cases} |")
    lines += ["", "A floor is the largest difference in a case's pass rate between the two results. A later "
              "before-and-after difference no larger than it is not shown by the suite."]
    lines += not_counted(first, second)
    return "\n".join(lines), []


def versus(with_, without, first=None, second=None):
    """Markdown on what the harness changed between two arms of a round, and the refusals if they can't be compared."""
    refusals = []
    if with_["suite"] != without["suite"]:
        refusals.append(f"different suite: {with_['suite']} and {without['suite']}")
    if with_["arm"] == without["arm"]:
        refusals.append(f"both results are {with_['arm']}")
    for result in (with_, without):
        refusals += [f"{result['arm']} {r}" for r in refused(result)]
    if len(set(with_["refs"] + without["refs"])) > 1:
        refusals.append(f"different commits: {', '.join(sorted(set(with_['refs'] + without['refs'])))}")
    if first:
        refusals += [f"the noise floor: {r}" for r in noise(first, second)[1]]
    if refusals:
        return "", refusals
    lines = [f"## {with_['suite']}: {with_['arm']} against {without['arm']}", "",
             "| Fixture | Runs | Better with it | Worse with it | Within the noise | Cost, median |", "|---|---|---|---|---|---|"]
    total, compared = {"better": 0, "worse": 0, "noise": 0}, 0
    for name, fx in with_["fixtures"].items():
        a, b = fx["scores"]["arms"][with_["arm"]], without["fixtures"][name]["scores"]["arms"][without["arm"]]
        if not a["runs"] or not b["runs"]:
            lines.append(f"| {name} | {a['runs']} and {b['runs']} | can't compare: an arm has no runs | - | - | - |")
            continue
        compared += 1
        floor = None
        if first:
            pair = [r["fixtures"][name]["scores"]["arms"][r["arm"]] for r in (first, second)]
            floor = gate.noise({"arms": {"first": pair[0], "second": pair[1]}}, "first", "second")[1] if all(p["runs"] for p in pair) else None
        found = {"better": [], "worse": [], "noise": []}
        for case, before, after in gate.noise({"arms": {"without": b, "with": a}}, "without", "with")[0]:
            kind = "noise" if floor is not None and abs(after - before) <= floor else "better" if after > before else "worse"
            found[kind].append(f"{case} ({before:.2f} → {after:.2f})")
        for kind, cases in found.items():
            total[kind] += len(cases)

        def cell(kind):
            return f"{len(found[kind])}" + (f": {', '.join(found[kind])}" if found[kind] else "")

        within = "not measured" if floor is None else f"{floor:.2f}" + (f": {', '.join(found['noise'])}" if found["noise"] else "")
        cost = [fmt(summary(r["fixtures"][name], r["arm"])["cost"], "cost") for r in (without, with_)]
        lines.append(f"| {name} | {a['runs']} and {b['runs']} | {cell('better')} | {cell('worse')} | {within} | {' → '.join(cost)} |")
    change = f"{total['better']} better, {total['worse']} worse" + (f", {total['noise']} within the noise" if first else "")
    which = "All fixtures" if compared == len(with_["fixtures"]) else f"{compared} of {len(with_['fixtures'])} fixtures compared"
    lines += ["", f"**{which}: {change}.**", "", "Each case shows its pass rate without the harness, then with it."]
    if not first:
        lines += ["No noise floor was given, so some of these differences may be the model varying from run to run."]
    lines += not_counted(with_, without)
    return "\n".join(lines), []


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["plan"] and len(argv) in (2, 3, 4):
        print(json.dumps(plan(load(argv[1]), argv[2] if len(argv) > 2 else None, argv[3].split() if len(argv) > 3 else None)))
        return 0
    if argv[:1] == ["collect"] and len(argv) in (4, 5):
        print(json.dumps(collect(load(argv[1]), argv[2], argv[3], arm=argv[4] if len(argv) > 4 else None), indent=2, sort_keys=True))
        return 0
    if argv[:1] == ["report"] and len(argv) in (2, 3):
        text, failures = report(load_result(argv[1]), load_result(argv[2]) if len(argv) == 3 else None)
        print(text)
        return 1 if failures else 0
    if argv[:1] == ["noise"] and len(argv) == 3:
        text, refusals = noise(load_result(argv[1]), load_result(argv[2]))
        for r in refusals:
            print(f"::error title=eval noise::{r}", file=sys.stderr)
        if refusals:
            return 2
        print(text)
        return 0
    if argv[:1] == ["versus"] and len(argv) in (3, 5):
        text, refusals = versus(*(load_result(path) for path in argv[1:]))
        for r in refusals:
            print(f"::error title=eval versus::{r}", file=sys.stderr)
        if refusals:
            return 2
        print(text)
        return 0
    if argv[:1] == ["merge"] and len(argv) > 2:
        merged, refusals = merge([load_result(path) for path in argv[1:]])
        for r in refusals:
            print(f"::error title=eval merge::{r}", file=sys.stderr)
        if refusals:
            return 2
        print(json.dumps(merged, indent=2, sort_keys=True))
        return 0
    if argv[:1] == ["limit"] and len(argv) == 2:
        try:
            hit, resets = limit_hit(*ending(pathlib.Path(argv[1])))
        except Exception:  # Python's own exit code for this is 1, which here means the limit
            traceback.print_exc()
            return 2
        if hit:
            print(limit_line(resets))
        return 1 if hit else 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
