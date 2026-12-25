"""An eval suite: a fixed set of fix evals run the same way before and after a change to the harness.

    python3 tools/suite.py plan <suite.json> [runs]                  # the runs, as a JSON matrix
    python3 tools/suite.py collect <suite.json> <runs> <results>     # one result file (JSON, to stdout)
    python3 tools/suite.py report <result.json> [<baseline.json>]    # Markdown; exit 1 if a case got worse
    python3 tools/suite.py noise <first.json> <second.json>          # the noise floor of two runs of one SHA

`<runs>` holds what each run kept, one folder per run named `suite-<fixture>-<n>` (its `usage.json`,
`stderr.txt`); `<results>` holds what each fixture's `grade-one.sh` wrote, under `<results>/<fixture>/`,
the runs graded as `<arm>-<n>`. A suite's result is a baseline once it is committed beside the suite as
`<name>-baseline.json`; `report` compares against it with the eval gate's rule (`gate.py check`): a case
that passes in fewer runs than before fails, and so do fewer runs.

`noise` reads two results of the same suite with the harness at the same commit (each run keeps the SHA
it installed, in `ref.txt`): whatever differs between them is noise, not the harness. Per fixture it lists
each case whose pass rate differs and the floor, the largest difference (`gate.py noise`). A later
before-and-after difference no larger than the floor is not shown by the suite. It refuses two results
of different suites, arms or commits, or a result whose runs installed more than one commit.

Each run gets tags for why it lost points, so a drop says where to look: `left-nothing` (no service copy
came back), `limit` (it hit a usage or rate limit), `error` (Claude Code ended in an error), `no-build`,
`regression` (a test of what already worked failed), `missed` (a planted problem stayed).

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


def load(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def plan(suite, runs=None):
    n = int(runs or suite["runs"])
    # The fixtures take turns, so a slow or limited hour doesn't fall on one of them alone.
    return [{"fixture": f, "n": i} for i in range(1, n + 1) for f in suite["fixtures"]]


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


def run_record(kept, graded, manifest, arm):
    usage_file = kept / "usage.json"
    text = usage_file.read_text(encoding="utf-8").strip() if usage_file.exists() else ""
    usage = json.loads(text) if text else {}
    stderr = (kept / "stderr.txt").read_text(encoding="utf-8", errors="replace") if (kept / "stderr.txt").exists() else ""
    used, cached = tokens(usage)
    proof = loaded.read(kept / "loaded.json")
    isolation = loaded.problems(proof, arm)
    tags = ["not-isolated"] if isolation else []
    if graded is None:
        tags.append("left-nothing")
    if LIMIT.search(stderr) or LIMIT.search(str(usage.get("subtype") or "")):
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
            "isolation": isolation, "loaded": loaded.summary(proof)}


def refused(result):
    """The runs that don't prove their isolation. A result from before the record has none, so all its runs are."""
    return [f"{name} run {n}: {'; '.join(why)}" for name, fx in result["fixtures"].items() for n, run in fx["runs"].items()
            if (why := run.get("isolation", ["no record of what it loaded"]))]


def refs(runs_dir):
    """The commits the runs installed, from each run's ref.txt."""
    found = set()
    for kept in pathlib.Path(runs_dir).glob("suite-*"):
        ref = kept / "ref.txt"
        if ref.exists() and ref.read_text(encoding="utf-8").strip():
            found.add(ref.read_text(encoding="utf-8").strip())
    return sorted(found)


def collect(suite, runs_dir, results_dir, evals=EVALS):
    out = {"suite": suite["name"], "arm": suite["arm"], "refs": refs(runs_dir), "fixtures": {}}
    arm = suite["arm"]
    for fixture in suite["fixtures"]:
        manifest = load(evals / fixture / "fixture.json")
        folder = pathlib.Path(results_dir) / fixture
        table = grade.grade(evals / fixture, folder)[1] if folder.is_dir() else {}
        graded = {name: {"built": c["built"], "results": {k: ok for k, (ok, _) in c["results"].items()}}
                  for name, c in table.items()}
        kept_runs = sorted(pathlib.Path(runs_dir).glob(f"suite-{fixture}-*"), key=lambda p: int(p.name.rsplit("-", 1)[1]))
        runs = {}
        for kept in kept_runs:
            n = kept.name.rsplit("-", 1)[1]
            runs[n] = run_record(kept, graded.get(f"{arm}-{n}"), manifest, arm)
        scored = gate.scores({f"{arm}-{n}": graded.get(f"{arm}-{n}") or
                              {"built": False, "results": {k: False for k in manifest["findings"] + manifest["regressions"]}}
                              for n in runs if not runs[n]["isolation"]})
        # A fixture whose runs all vanished still has the arm, at no runs, so the gate sees fewer runs.
        scored["arms"].setdefault(arm, {"runs": 0, "built": 0, "passes": {}})
        out["fixtures"][fixture] = {
            "findings": manifest["findings"], "regressions": manifest["regressions"],
            "fixture_problems": grade.problems(manifest, table) if table else ["not graded"],
            "scores": scored, "runs": runs, "production_lines": production_lines(evals / fixture / manifest["service"]),
        }
    return out


def summary(fx, arm):
    s = fx["scores"]["arms"].get(arm, {"runs": 0, "built": 0, "passes": {}})
    runs = list(fx["runs"].values())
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
    if not_isolated:
        lines += ["", "**Refused, not scored** (the run doesn't prove it loaded its own arm and nothing else):"]
        lines += [f"- {r}" for r in not_isolated]
    problems = [f"{name}: {p}" for name, fx in result["fixtures"].items() for p in fx["fixture_problems"]]
    if problems:
        lines += ["", "**The fixture itself is off** (its original or reference graded wrong):"] + [f"- {p}" for p in problems]
    if baseline:
        lines += ["", "### Against the baseline", ""]
        lines += [f"- **worse:** {f}" for f in failures] or ["- No case got worse."]
    elif not_isolated:
        lines += ["", "No baseline yet, and this result can't be one: run the refused runs again first."]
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
    return "\n".join(lines), []


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["plan"] and len(argv) in (2, 3):
        print(json.dumps(plan(load(argv[1]), argv[2] if len(argv) == 3 else None)))
        return 0
    if argv[:1] == ["collect"] and len(argv) == 4:
        print(json.dumps(collect(load(argv[1]), argv[2], argv[3]), indent=2, sort_keys=True))
        return 0
    if argv[:1] == ["report"] and len(argv) in (2, 3):
        text, failures = report(load(argv[1]), load(argv[2]) if len(argv) == 3 else None)
        print(text)
        return 1 if failures else 0
    if argv[:1] == ["noise"] and len(argv) == 3:
        text, refusals = noise(load(argv[1]), load(argv[2]))
        for r in refusals:
            print(f"::error title=eval noise::{r}", file=sys.stderr)
        if refusals:
            return 2
        print(text)
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
