"""How well CodeQL understood our C#: the two numbers behind GitHub's "Low C# analysis quality" warning.

    python3 tools/ci/codeql-quality.py <extraction-information.csv>

The CSV is CodeQL's own `cs/telemetry/extraction-information` query (Telemetry/ExtractorInformation.ql in
the C# query pack), run on the scan's database and decoded with `codeql bqrs decode --format=csv`: one
`key,value` row per measure. CodeQL warns when the share of calls whose target it resolved, or of
expressions whose type it knows, is under 85% (Telemetry/DatabaseQualityDiagnostics.ql); this check holds
the scan to the same line. Prints both as Markdown and exits 1 when either is under it or missing.
"""
import csv
import sys

THRESHOLD = 85.0
MEASURES = {
    "Percentage of calls with call target": "Calls with a resolved target",
    "Percentage of expressions with known type": "Expressions with a known type",
}


def read(path):
    found = {}
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.reader(f):
            if len(row) >= 2 and row[0] in MEASURES:
                try:
                    found[row[0]] = float(row[1])
                except ValueError:
                    pass
    return found


def judge(found):
    lines = ["| Measure | Value | CodeQL's line |", "|---|---|---|"]
    failures = []
    for key, label in MEASURES.items():
        value = found.get(key)
        shown = f"{value:.1f}%" if value is not None else "missing"
        lines.append(f"| {label} | {shown} | {THRESHOLD:.0f}% |")
        if value is None:
            failures.append(f"{label}: the query gave no value")
        elif value < THRESHOLD:
            failures.append(f"{label}: {value:.1f}% is under {THRESHOLD:.0f}%")
    return "\n".join(lines), failures


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    table, failures = judge(read(argv[0]))
    print("## CodeQL: how well the C# was understood\n")
    print(table)
    for f in failures:
        print(f"::error title=CodeQL C# analysis quality::{f}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
