#!/usr/bin/env python3
"""The handoff an agent in a story's flow ends with (Stop in the agent's frontmatter, SubagentStop).

The agent's last answer ends with a ```json block in the shape of `skills/story-flow/handoff.schema.json`:
done, files, decisions, open, next_needs, evidence (and `stopped` when it stopped early, e.g. the context
would not fit, which lets evidence be empty). A missing or wrong field sends the agent back with what is
missing; after two asks it lets it finish, so a stuck agent can still report.
"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

SCHEMA = Path(__file__).resolve().parent.parent / "skills" / "story-flow" / "handoff.schema.json"
BLOCK = re.compile(r"```json\s*\n(.*?)\n\s*```", re.S | re.IGNORECASE)
MAX_ASKS = 2
TYPES = {"string": str, "array": list}


def first(event: dict, *keys: str):
    return next((event[k] for k in keys if event.get(k)), None)


def last_answer(event: dict) -> str:
    message = first(event, "last_assistant_message")
    if isinstance(message, str):
        return message
    path = first(event, "agent_transcript_path", "subagent_transcript_path")
    texts: list[str] = []
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            content = (row.get("message") or {}).get("content")
            if row.get("type") == "assistant" and isinstance(content, list):
                said = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
                if said:
                    texts = said
    except (OSError, TypeError):
        return ""
    return "\n".join(texts)


def problems(text: str, schema: dict) -> list[str]:
    blocks = BLOCK.findall(text.replace("\r\n", "\n"))
    if not blocks:
        return ["no handoff block at the end of the answer"]
    try:
        handoff = json.loads(blocks[-1])
    except ValueError as e:
        return [f"the last ```json block isn't valid JSON ({e.msg})"]
    if not isinstance(handoff, dict):
        return ["the handoff is a JSON object"]
    found = []
    for name in schema["required"]:
        spec = schema["properties"][name]
        if name not in handoff:
            found.append(f"{name}: missing")
        elif not isinstance(handoff[name], TYPES[spec["type"]]):
            found.append(f"{name}: a {'list' if spec['type'] == 'array' else 'text'}")
        elif spec.get("minLength") and not str(handoff[name]).strip():
            found.append(f"{name}: empty")
        elif spec.get("minItems") and len(handoff[name]) < spec["minItems"] and not str(handoff.get("stopped", "")).strip():
            found.append(f"{name}: at least one (a test name or an output line), or `stopped` saying why there is none")
    return found


def asked(event: dict) -> int:
    """How many times this agent was sent back, kept per session and agent in the temp folder."""
    key = re.sub(r"[^\w-]", "_", f"{event.get('session_id', '')}-{event.get('agent_id') or event.get('agent_type') or 'x'}")
    path = Path(tempfile.gettempdir()) / "proven-handoff" / key
    path.parent.mkdir(parents=True, exist_ok=True)
    count = int(path.read_text()) + 1 if event.get("stop_hook_active") and path.exists() else 1
    path.write_text(str(count))
    return count


def main() -> int:
    try:
        event = json.loads(sys.stdin.buffer.read() or b"{}")
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return 0  # a broken event or a missing schema never blocks an agent
    found = problems(last_answer(event), schema)
    if not found or asked(event) > MAX_ASKS:
        return 0
    shape = json.dumps({name: ("" if schema["properties"][name]["type"] == "string" else [])
                        for name in schema["required"]})
    print("Handoff: end your answer with a ```json block the next agent and the ledger can use.\n  "
          + "\n  ".join(found) + f"\nThe shape: {shape}\nAdd \"stopped\": \"<where and why>\" when you stopped early "
          "(the context would not fit): say so, never cut the work short quietly.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
