"""The live evals' cost and effort per run, from each run's usage.json (what `claude -p` reported), as Markdown.

    python3 tests/evals/tools/live_usage.py <folder holding live-run-<n>/usage.json>
"""
import json
import pathlib
import sys


def rows(folder: pathlib.Path) -> list[dict]:
    out = []
    for d in sorted(folder.glob("live-run-*"), key=lambda p: int(p.name.rsplit("-", 1)[1])):
        f = d / "usage.json"
        u = json.loads(f.read_text(encoding="utf-8")) if f.exists() and f.read_text(encoding="utf-8").strip() else {}
        out.append({"run": d.name.rsplit("-", 1)[1], "turns": u.get("num_turns"), "minutes": (u.get("duration_ms") or 0) / 60000,
                    "cost": u.get("total_cost_usd"), "error": bool(u.get("is_error")) or not u,
                    "models": ", ".join(sorted((u.get("modelUsage") or {}).keys()))})
    return out


def table(found: list[dict]) -> str:
    lines = ["| Run | Turns | Minutes | Cost (USD, Claude Code's estimate) | Model | Ended in an error |", "|---|---|---|---|---|---|"]
    for r in found:
        cost = f"{r['cost']:.2f}" if r["cost"] is not None else "?"
        lines.append(f"| {r['run']} | {r['turns'] if r['turns'] is not None else '?'} | {r['minutes']:.1f} | {cost} | "
                     f"{r['models'] or '?'} | {'yes' if r['error'] else 'no'} |")
    total = sum(r["cost"] or 0 for r in found)
    lines.append(f"\nTotal: ${total:.2f} for {len(found)} run(s) (an estimate: on a subscription token it is usage, not a bill).")
    return "\n".join(lines)


if __name__ == "__main__":
    print(table(rows(pathlib.Path(sys.argv[1]))))
