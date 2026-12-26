#!/usr/bin/env bash
# TRIAL BRANCH ONLY, never merged: stands in for run-round.sh and never starts Claude Code. It leaves what a run the
# usage limit stopped leaves, with the limit's own message, and exits 1.
#   run-round.sh <fixture> <arm> <ref> <run folder>
set -euo pipefail
FIXTURE="$1"; ARM="$2"; REF="$3"; RUN="$4"
REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
SRC="$REPO/tests/evals/$FIXTURE"
SERVICE="$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['service'])" "$SRC/fixture.json")"
mkdir -p "$RUN/work"
cp -R "$SRC/$SERVICE" "$RUN/work/$SERVICE"
git -C "$REPO" rev-parse "$REF" > "$RUN/ref.txt"
echo "claude exited 1" > "$RUN/stderr.txt"
python3 - "$RUN" "$ARM" <<'PY'
import json, pathlib, sys
run, arm = pathlib.Path(sys.argv[1]), sys.argv[2]
said = "You've hit your 5-hour limit · resets 11pm (UTC)"
end = {"duration_ms": 900, "num_turns": 1, "total_cost_usd": 0, "usage": {}, "modelUsage": {}, "is_error": True, "subtype": "success",
       "result": said, "api_error_status": 429, "error": "rate_limit"}
(run / "usage.json").write_text(json.dumps(end, indent=2, ensure_ascii=False), encoding="utf-8")
events = [{"type": "assistant", "error": "rate_limit", "message": {"content": [{"type": "text", "text": said}]}}, {"type": "result", **end}]
(run / "transcript.jsonl").write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n", encoding="utf-8")
(run / "loaded.json").write_text(json.dumps({"arm": arm, "stand_in": True}), encoding="utf-8")
PY
echo "stand-in: no Claude Code was started" >&2
exit 1
